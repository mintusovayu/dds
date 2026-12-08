"""Извлечение и skeleton-канонизация технических идентификаторов.

Формат тегов в РД не фиксирован, поэтому кандидаты выделяются по
признакам (цифры, разделители, смешанные алфавиты, заглавные), а не
по одному регулярному шаблону. Skeleton нужен только для сопоставления;
оригинал и offsets сохраняются для отображения/подсветки.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_TOKEN_RE = re.compile(r"\S{3,64}")
_DIGIT_RE = re.compile(r"\d")
_LETTER_RE = re.compile(r"[A-Za-zА-Яа-яЁё]")
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_SEPARATOR_RE = re.compile(r"[-_./\\:]")

# Канонические классы визуально/цифро-буквенно неоднозначных символов.
_CONFUSABLE_GROUPS: tuple[str, ...] = (
    "aа",
    "bв",
    "eе",
    "kк",
    "mм",
    "hн",
    "oо0",
    "pр",
    "cс",
    "tт",
    "yу",
    "xх",
    "zз3",
    "4ч",
    "6бb",
    "1il",
    "5s",
    "8b",
    "9g",
    "2z",
    "7t",
)
_CONFUSABLE: dict[str, str] = {}
for group in _CONFUSABLE_GROUPS:
    canonical = next((ch for ch in group if ch.isdigit()), group[0])
    for ch in group + group.upper():
        _CONFUSABLE[ch] = canonical


@dataclass(frozen=True)
class IdentifierCandidate:
    """Кандидат-идентификатор в тексте страницы."""

    start: int
    end: int
    original: str
    skeleton: str
    features: str


def skeletonize(value: str) -> str:
    """Канонизирует идентификатор для сопоставления (не для показа)."""
    lowered = value.lower()
    chars = [_CONFUSABLE.get(ch, ch) for ch in lowered]
    normalized = "".join(chars)
    return _SEPARATOR_RE.sub("-", normalized)


def _has_code_features(value: str) -> bool:
    has_digit = bool(_DIGIT_RE.search(value))
    has_letter = bool(_LETTER_RE.search(value))
    has_separator = bool(_SEPARATOR_RE.search(value))
    mixed_scripts = bool(_CYRILLIC_RE.search(value)) and bool(_LATIN_RE.search(value))
    return (
        (has_digit and has_letter)
        or (has_separator and has_letter and (has_digit or mixed_scripts))
        or (mixed_scripts and (has_digit or has_separator))
    )


def _strip_edges(value: str) -> str:
    return value.strip(".,;:!?()[]{}\"'«»")


def extract_identifiers(text: str) -> list[IdentifierCandidate]:
    """Извлекает кандидатов из оригинального текста страницы."""
    result: list[IdentifierCandidate] = []
    for match in _TOKEN_RE.finditer(text):
        token = match.group(0)
        stripped = _strip_edges(token)
        if not stripped:
            continue
        leading = len(token) - len(token.lstrip(".,;:!?()[]{}\"'«»"))
        trailing = len(token) - len(token.rstrip(".,;:!?()[]{}\"'«»"))
        start = match.start() + leading
        end = match.end() - trailing
        raw = stripped
        if not _has_code_features(raw):
            continue
        features: list[str] = []
        if _DIGIT_RE.search(raw):
            features.append("digit")
        if _SEPARATOR_RE.search(raw):
            features.append("separator")
        if _CYRILLIC_RE.search(raw) and _LATIN_RE.search(raw):
            features.append("mixed")
        if any(ch.isupper() for ch in raw):
            features.append("upper")
        result.append(
            IdentifierCandidate(
                start=start,
                end=end,
                original=raw,
                skeleton=skeletonize(raw),
                features=",".join(features),
            )
        )
    return result


def is_identifier_query(query: str) -> bool:
    """Похож ли запрос на тег/идентификатор (без формата)."""
    value = _strip_edges(query.strip())
    if not value:
        return False
    if _has_code_features(value):
        return True
    return any(_has_code_features(part) for part in value.split())


def edit_distance(left: str, right: str) -> int:
    """Расстояние Левенштейна для skeleton-строк (без внешних зависимостей)."""
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list[Any](range(len(right) + 1))
    for i, left_ch in enumerate(left, 1):
        current = [i]
        for j, right_ch in enumerate(right, 1):
            cost = 0 if left_ch == right_ch else 1
            current.append(
                min(
                    current[-1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + cost,
                )
            )
        previous = current
    return previous[-1]


def is_letter_tag_query(query: str) -> bool:
    """Похож ли запрос на pure-letter тег (``РЗА``, ``RZA``)."""
    value = _strip_edges(query.strip())
    if not value or len(value) < 2 or len(value) > 10:
        return False
    if any(ch.isdigit() or ch in "-_./\\:" or ch.isspace() for ch in value):
        return False
    return value.isalpha() and value.isupper()


def confusable_query_variants(query: str, limit: int = 16) -> list[str]:
    """Генерирует ограниченные confusable-варианты для pure-letter тега."""
    variants = [query]
    for index, char in enumerate(query):
        if char not in _CONFUSABLE:
            continue
        new_values: list[str] = []
        for value in variants:
            chars = list[Any](value)
            for alternative in _CONFUSABLE[char]:
                if alternative == chars[index]:
                    continue
                mutated = "".join([*chars[:index], alternative, *chars[index + 1 :]])
                if mutated not in variants and mutated not in new_values:
                    new_values.append(mutated)
        variants.extend(new_values)
        if len(variants) >= limit:
            return variants[:limit]
    return variants
