"""Чистое сопоставление DWG-файлов с PDF.

Модуль не зависит от БД, HTTP и файловой системы: на вход подаются
относительные пути, на выходе — по одной PDF-ассоциации на каждый DWG.

Правила:

* имя нормализуется через NFKC + casefold;
* хвостовой variant-суффикс (``_NATIVE``, ``_NATIVE_EN``,
  ``_TRANSLATION2`` и т.п.) отделяется от базового имени;
* сначала ищется точная база + вариант;
* при равенстве — тот же каталог, затем тот же top-level, затем
  стабильный порядок путей;
* similarity fallback ограничен prefix-bucket и порогами;
* DWG без PDF остаётся unmatched, пара не выдумывается.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any

_VARIANT_RE = re.compile(
    r"(?:[\s_-]+)(?P<kind>native|original|source|editable|edit|translation|translated)"
    r"(?:[\s_-]*(?P<version>v?\d+|rev\d+))?"
    r"(?:[\s_-]+(?P<lang>en|eng|rus|ru|env))?$",
    re.IGNORECASE,
)
_NATIVE_KINDS = frozenset({"native", "original", "source", "editable", "edit"})
_ENGLISH_LANGS = frozenset({"en", "eng", "env"})
_PREFIX_LENGTHS = (8, 16, 24, 32, 48)


class MatchMethod(StrEnum):
    """Способ, которым получена ассоциация."""

    VARIANT_EXACT = "variant_exact"
    EXACT_SAME_PARENT = "exact_same_parent"
    EXACT_SAME_TOP = "exact_same_top"
    EXACT_AMBIGUOUS = "exact_ambiguous"
    SIMILAR = "similar"
    UNMATCHED = "unmatched"


@dataclass(frozen=True, slots=True)
class NameProfile:
    """Разобранное имя файла."""

    original_path: str
    base_key: str
    variant_kind: str = ""
    variant_lang: str = ""
    variant_version: str = ""
    extension: str = ""

    @property
    def is_variant(self) -> bool:
        return bool(self.variant_kind)

    @property
    def variant_label(self) -> str:
        if not self.variant_kind:
            return "base"
        parts = [self.variant_kind]
        if self.variant_lang:
            parts.append(self.variant_lang)
        if self.variant_version:
            parts.append(self.variant_version)
        return "_".join(parts)


@dataclass(frozen=True, slots=True)
class PdfCandidate:
    """PDF-кандидат с уже разобранным профилем."""

    path: str
    profile: NameProfile
    parent: str
    top_level: str


@dataclass(frozen=True, slots=True)
class MatchPolicy:
    """Пороговая политика matcher-а."""

    fuzzy_threshold: float = 0.90
    fuzzy_margin: float = 0.02
    max_fuzzy_bucket: int = 256
    min_base_length: int = 8
    prefix_lengths: tuple[int, ...] = _PREFIX_LENGTHS
    version: str = "v1"

    def __post_init__(self) -> None:
        if not 0.0 <= self.fuzzy_threshold <= 1.0:
            raise ValueError("fuzzy_threshold должен быть в [0, 1]")
        if not 0.0 <= self.fuzzy_margin <= 1.0:
            raise ValueError("fuzzy_margin должен быть в [0, 1]")
        if self.max_fuzzy_bucket <= 0:
            raise ValueError("max_fuzzy_bucket должен быть > 0")
        if self.min_base_length < 1:
            raise ValueError("min_base_length должен быть > 0")
        if not self.prefix_lengths or any(n <= 0 for n in self.prefix_lengths):
            raise ValueError("prefix_lengths должен содержать положительные длины")


@dataclass(frozen=True, slots=True)
class DwgPdfMatch:
    """Результат для одного DWG."""

    dwg_path: str
    pdf_path: str | None
    method: MatchMethod
    confidence: float
    candidate_count: int = 0
    ambiguous: bool = False
    reason: str = ""
    variant: str = "base"

    @property
    def matched(self) -> bool:
        return self.pdf_path is not None


@dataclass(frozen=True, slots=True)
class MatchSummary:
    """Агрегаты по результату matcher-а."""

    total: int
    matched: int
    unmatched: int
    ambiguous: int
    methods: dict[str, int] = field(default_factory=dict[str, Any])
    pdfs_with_multiple_dwg: int = 0


def _basename(path: str) -> str:
    return str(path).replace("\\", "/").rsplit("/", 1)[-1]


def _extension(path: str) -> str:
    name = _basename(path)
    return "." + name.rsplit(".", 1)[-1].casefold() if "." in name else ""


def _parent(path: str) -> str:
    return str(PurePosixPath(str(path).replace("\\", "/")).parent)


def _top_level(path: str) -> str:
    parts = str(path).replace("\\", "/").split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def _normalize_base(stem: str) -> str:
    normalized = unicodedata.normalize("NFKC", stem).casefold()
    return "".join(ch for ch in normalized if ch.isalnum())


def parse_profile(path: str) -> NameProfile:
    """Разбирает имя файла на базовый ключ и variant-профиль."""
    basename = _basename(path)
    extension = _extension(path)
    stem = basename[: -len(extension)] if extension else basename
    stem = unicodedata.normalize("NFKC", stem).casefold()
    kind = lang = version = ""
    match = _VARIANT_RE.search(stem)
    if match:
        kind = (match.group("kind") or "").lower()
        lang = (match.group("lang") or "").lower()
        version = (match.group("version") or "").lower()
        stem = stem[: match.start()]
    return NameProfile(
        original_path=path,
        base_key=_normalize_base(stem),
        variant_kind=kind,
        variant_lang=lang,
        variant_version=version,
        extension=extension,
    )


class DwgPdfIndex:
    """Индекс PDF по базовому ключу и prefix-bucket."""

    def __init__(self, pdf_paths: Iterable[str], policy: MatchPolicy) -> None:
        self.policy = policy
        self._by_base: dict[str, list[PdfCandidate]] = defaultdict(list[Any])
        self._by_prefix: dict[int, dict[str, list[PdfCandidate]]] = {
            length: defaultdict(list[Any]) for length in policy.prefix_lengths
        }
        seen_paths: set[str] = set()
        for path in pdf_paths:
            path_key = str(path).casefold()
            if path_key in seen_paths:
                continue
            seen_paths.add(path_key)
            profile = parse_profile(path)
            if len(profile.base_key) < policy.min_base_length:
                continue
            candidate = PdfCandidate(
                path=path,
                profile=profile,
                parent=_parent(path),
                top_level=_top_level(path),
            )
            self._by_base[profile.base_key].append(candidate)
            for length in policy.prefix_lengths:
                self._by_prefix[length][profile.base_key[:length]].append(candidate)
        for items in self._by_base.values():
            items.sort(key=lambda item: item.path.casefold())
        for buckets in self._by_prefix.values():
            for items in buckets.values():
                items.sort(key=lambda item: item.path.casefold())

    def exact(self, base_key: str) -> list[PdfCandidate]:
        return self._by_base.get(base_key, [])

    def fuzzy_bucket(self, base_key: str) -> list[PdfCandidate]:
        for length in self.policy.prefix_lengths:
            bucket = self._by_prefix[length].get(base_key[:length], [])
            if bucket and len(bucket) <= self.policy.max_fuzzy_bucket:
                return bucket
        return []


def _candidate_score(profile: NameProfile, candidate: PdfCandidate) -> float:
    """Оценка variant/каталога без учёта алфавитного tie-break."""
    pdf = candidate.profile
    score = 0.0
    if profile.variant_kind == "translation":
        score += 5.0 if pdf.variant_kind == "translation" else 0.0
    elif profile.variant_kind in _NATIVE_KINDS:
        if profile.variant_lang in _ENGLISH_LANGS:
            score += 5.0 if pdf.variant_kind == "translation" else 0.0
        elif pdf.variant_kind in _NATIVE_KINDS:
            score += 3.0
        elif not pdf.variant_kind:
            score += 4.0
    else:
        score += 5.0 if not pdf.variant_kind else 0.0
    if pdf.variant_lang and pdf.variant_lang == profile.variant_lang:
        score += 2.0
    if candidate.parent == _parent(profile.original_path):
        score += 2.0
    if candidate.top_level == _top_level(profile.original_path):
        score += 1.0
    return score


def _rank_candidates(
    profile: NameProfile,
    candidates: list[PdfCandidate],
) -> list[tuple[float, str, PdfCandidate]]:
    ranked = [
        (_candidate_score(profile, candidate), candidate.path.casefold(), candidate)
        for candidate in candidates
    ]
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return ranked


def _same_top_candidate(chosen: PdfCandidate, dwg_path: str) -> bool:
    return chosen.top_level == _top_level(dwg_path)


def _choose_exact(
    profile: NameProfile,
    candidates: list[PdfCandidate],
) -> tuple[PdfCandidate, MatchMethod, bool]:
    ranked = _rank_candidates(profile, candidates)
    chosen = ranked[0][2]
    ambiguous = len(ranked) > 1 and ranked[0][0] == ranked[1][0]
    if profile.variant_kind:
        method = MatchMethod.VARIANT_EXACT
    elif chosen.parent == _parent(profile.original_path):
        method = MatchMethod.EXACT_SAME_PARENT
    elif _same_top_candidate(chosen, profile.original_path):
        method = MatchMethod.EXACT_SAME_TOP
    else:
        method = MatchMethod.EXACT_AMBIGUOUS
    return chosen, method, ambiguous


def _fuzzy_match(
    profile: NameProfile,
    index: DwgPdfIndex,
) -> tuple[PdfCandidate | None, float, int, str]:
    candidates = index.fuzzy_bucket(profile.base_key)
    if not candidates:
        return None, 0.0, 0, "no safe fuzzy bucket"
    parent = _parent(profile.original_path)
    scored: list[tuple[float, str, PdfCandidate]] = []
    for candidate in candidates:
        ratio = SequenceMatcher(None, profile.base_key, candidate.profile.base_key).ratio()
        if candidate.parent == parent:
            ratio += 0.02
        scored.append((ratio, candidate.path.casefold(), candidate))
    scored.sort(key=lambda item: (-item[0], item[1]))
    best_score, _path, best = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0.0
    if best_score < index.policy.fuzzy_threshold or best_score - second < index.policy.fuzzy_margin:
        return None, best_score, len(candidates), "fuzzy threshold/ambiguity"
    return best, min(0.99, round(best_score, 3)), len(candidates), ""


def match_dwg_to_pdf(
    dwg_paths: Iterable[str],
    pdf_paths: Iterable[str],
    policy: MatchPolicy | None = None,
) -> list[DwgPdfMatch]:
    """Возвращает по одному результату на каждый DWG.

    Дубликаты DWG запрещены: вход должен быть уникальным, иначе
    невозможно гарантировать правило «один DWG — одна PDF».
    """
    policy = policy or MatchPolicy()
    index = DwgPdfIndex(pdf_paths, policy)
    results: list[DwgPdfMatch] = []
    seen: set[str] = set()
    for dwg_path in dwg_paths:
        if dwg_path in seen:
            raise ValueError(f"Дубликат DWG: {dwg_path}")
        seen.add(dwg_path)
        profile = parse_profile(dwg_path)
        if len(profile.base_key) < policy.min_base_length:
            results.append(
                DwgPdfMatch(
                    dwg_path=dwg_path,
                    pdf_path=None,
                    method=MatchMethod.UNMATCHED,
                    confidence=0.0,
                    reason="base name shorter than min_base_length",
                    variant=profile.variant_label,
                )
            )
            continue
        exact = index.exact(profile.base_key)
        if exact:
            chosen, method, ambiguous = _choose_exact(profile, exact)
            results.append(
                DwgPdfMatch(
                    dwg_path=dwg_path,
                    pdf_path=chosen.path,
                    method=method,
                    confidence=0.99 if ambiguous else 1.0,
                    candidate_count=len(exact),
                    ambiguous=ambiguous,
                    reason="exact base match",
                    variant=profile.variant_label,
                )
            )
            continue
        fuzzy_chosen, confidence, count, reason = _fuzzy_match(profile, index)
        if fuzzy_chosen is None:
            results.append(
                DwgPdfMatch(
                    dwg_path=dwg_path,
                    pdf_path=None,
                    method=MatchMethod.UNMATCHED,
                    confidence=0.0,
                    candidate_count=count,
                    reason=reason,
                    variant=profile.variant_label,
                )
            )
        else:
            results.append(
                DwgPdfMatch(
                    dwg_path=dwg_path,
                    pdf_path=fuzzy_chosen.path,
                    method=MatchMethod.SIMILAR,
                    confidence=confidence,
                    candidate_count=count,
                    reason="similarity fallback",
                    variant=profile.variant_label,
                )
            )
    return results


def summarize_matches(matches: Iterable[DwgPdfMatch]) -> MatchSummary:
    items = list[Any](matches)
    methods: dict[str, int] = {}
    pdfs: dict[str, int] = {}
    ambiguous = 0
    for item in items:
        methods[item.method.value] = methods.get(item.method.value, 0) + 1
        if item.ambiguous:
            ambiguous += 1
        if item.pdf_path:
            pdfs[item.pdf_path] = pdfs.get(item.pdf_path, 0) + 1
    return MatchSummary(
        total=len(items),
        matched=sum(1 for item in items if item.matched),
        unmatched=sum(1 for item in items if not item.matched),
        ambiguous=ambiguous,
        methods=methods,
        pdfs_with_multiple_dwg=sum(1 for count in pdfs.values() if count > 1),
    )


def validate_matches(
    matches: Iterable[DwgPdfMatch],
    expected_dwg_paths: Iterable[str] | None = None,
    known_pdf_paths: Iterable[str] | None = None,
) -> None:
    """Проверяет инварианты результата, не меняя его."""
    items = list[Any](matches)
    seen: set[str] = set()
    known_pdfs = set(known_pdf_paths) if known_pdf_paths is not None else None
    for item in items:
        if item.dwg_path in seen:
            raise ValueError(f"Повторный DWG в результате: {item.dwg_path}")
        seen.add(item.dwg_path)
        if item.matched:
            if not item.pdf_path:
                raise ValueError("matched без pdf_path")
            if known_pdfs is not None and item.pdf_path not in known_pdfs:
                raise ValueError(f"PDF отсутствует в индексе: {item.pdf_path}")
        elif item.pdf_path is not None:
            raise ValueError("unmatched с pdf_path")
    if expected_dwg_paths is not None:
        expected = set(expected_dwg_paths)
        if seen != expected:
            missing = expected - seen
            extra = seen - expected
            raise ValueError(f"Несовпадение DWG: missing={len(missing)} extra={len(extra)}")


__all__ = [
    "DwgPdfIndex",
    "DwgPdfMatch",
    "MatchMethod",
    "MatchPolicy",
    "MatchSummary",
    "NameProfile",
    "PdfCandidate",
    "match_dwg_to_pdf",
    "parse_profile",
    "summarize_matches",
    "validate_matches",
]
