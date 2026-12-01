"""Сопоставление редактируемых копий с PDF-документами.

Сопоставление выполняется по имени без расширения. Учитываются
частые суффиксы ``_NATIVE``, ``-NATIVE``, ``_NATIVE_1`` и т.п.,
а при неполном совпадении — высокая похожесть имени и расположение
в том же каталоге. Неоднозначные совпадения не принимаются.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import PurePosixPath

from ..domain.native_formats import NATIVE_EXTENSION_PRIORITY

_SUFFIX_RE = re.compile(
    r"(?:[\s_-]+(?:native|original|source|editable|edit|archive|архив))+(?:[\s_-]*\d+)?$",
    re.IGNORECASE,
)
_EXTENSIONS = NATIVE_EXTENSION_PRIORITY


@dataclass(frozen=True)
class NativeMatch:
    """Связь PDF-документа с лучшей native-копией."""

    doc_id: str
    file_path: str
    extension: str
    match_kind: str
    confidence: float


def normalize_stem(path: str) -> str:
    """Нормализует имя файла для сравнения.

    Удаляет расширение, известный суффикс native и все
    не-алфанумерические символы. Регистр и Unicode приводятся
    к единому виду.
    """
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = stem.casefold()
    stem = _SUFFIX_RE.sub("", stem)
    return "".join(ch for ch in stem if ch.isalnum())


def _parent(path: str) -> str:
    return str(PurePosixPath(path.replace("\\", "/")).parent)


def _extension(path: str) -> str:
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1].casefold() if "." in name else ""


def match_native_files(
    pdf_paths: dict[str, str],
    native_paths: list[str],
) -> list[NativeMatch]:
    """Возвращает лучшую native-копию для каждого PDF.

    Args:
        pdf_paths: ``{relative_pdf_path: doc_id}``.
        native_paths: относительные пути редактируемых файлов.

    Returns:
        Список связей; один документ получает не более одной связи.
    """
    pdfs = []
    by_norm: dict[str, list[dict]] = {}
    prefix_lengths = (8, 16, 24, 32, 48)
    pdfs_by_prefix: dict[int, dict[str, list[dict]]] = {length: {} for length in prefix_lengths}
    for path, doc_id in pdf_paths.items():
        norm = normalize_stem(path)
        if len(norm) < 8:
            continue
        item = {
            "path": path,
            "doc_id": doc_id,
            "norm": norm,
            "parent": _parent(path),
        }
        pdfs.append(item)
        by_norm.setdefault(norm, []).append(item)
        for length in prefix_lengths:
            pdfs_by_prefix[length].setdefault(norm[:length], []).append(item)
    if not pdfs:
        return []

    matches: dict[str, NativeMatch] = {}
    for native_path in native_paths:
        ext = _extension(native_path)
        if ext not in _EXTENSIONS:
            continue
        norm = normalize_stem(native_path)
        if len(norm) < 8:
            continue
        parent = _parent(native_path)

        exact = by_norm.get(norm, [])
        if exact:
            same_dir = [item for item in exact if item["parent"] == parent]
            candidate = (same_dir or exact)[0]
            kind = "exact"
            confidence = 1.0
        else:
            # ZIP — это контейнер, а не документ с тем же кодом. Похожие
            # имена EDS/TBE и т.п. легко дают ложную связь, поэтому для
            # архивов допускаем только точное нормализованное совпадение.
            if ext == ".zip":
                continue
            # Names usually differ only in a suffix. Restrict similarity
            # candidates to the longest prefix bucket small enough for
            # difflib; fall back to the shortest non-empty bucket.
            candidates: list[dict] = []
            for length in prefix_lengths:
                bucket = pdfs_by_prefix[length].get(norm[:length], [])
                if bucket and len(bucket) <= 256:
                    candidates = bucket
                    break
            if not candidates:
                # Too many equally-prefixed PDFs: similarity would be
                # O(N*M) and ambiguous. Native files normally match by
                # exact normalized name; skip the unsafe fallback.
                continue
            scored = []
            for item in candidates:
                ratio = SequenceMatcher(None, norm, item["norm"]).ratio()
                if item["parent"] == parent:
                    ratio += 0.02
                scored.append((ratio, item))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            if not scored:
                continue
            best_score, best = scored[0]
            second_score = scored[1][0] if len(scored) > 1 else 0.0
            if best_score < 0.90 or best_score - second_score < 0.02:
                continue
            candidate = best
            kind = "similar"
            confidence = min(0.99, round(best_score, 3))

        current = matches.get(candidate["doc_id"])
        if current is not None:
            current_priority = _EXTENSIONS.get(current.extension, 0)
            new_priority = _EXTENSIONS.get(ext, 0)
            if new_priority < current_priority:
                continue
            if new_priority == current_priority and current.confidence >= confidence:
                continue
        matches[candidate["doc_id"]] = NativeMatch(
            doc_id=candidate["doc_id"],
            file_path=native_path,
            extension=ext,
            match_kind=kind,
            confidence=confidence,
        )

    return sorted(matches.values(), key=lambda item: item.doc_id)
