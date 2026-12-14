"""Построение сниппетов из оригинального текста страницы.

Поиск выполняется по ``normalized_text``, но отображение должно
сохранять оригинальный регистр, латиницу и технические коды.
Модуль принимает оригинальный ``text_content`` и запрос, находит
совпадение в нормализованном представлении и возвращает окно
оригинального текста с маркерами подсветки.
"""

from __future__ import annotations

from typing import Any

from . import config
from .query_tokenizer import PhraseToken, WordToken, tokenize_search_query
from .text_normalization import normalize_text


def query_terms(query: str) -> tuple[str, ...]:
    """Извлекает нормализованные термины запроса без операторов."""
    terms: list[str] = []
    for token in tokenize_search_query(query):
        if isinstance(token, (WordToken, PhraseToken)):
            value = token.text[:-1] if token.text.endswith("*") else token.text
            for word in normalize_text(value).split():
                if word and word not in terms:
                    terms.append(word)
    return tuple[Any, ...](terms)


def _intervals(original: str, terms: tuple[str, ...]) -> list[tuple[int, int]]:
    """Возвращает интервалы совпадений в координатах оригинала."""
    normalized = normalize_text(original)
    if len(normalized) != len(original):
        # str.lower() для редких Unicode может менять длину; тогда
        # используем регистронезависимый поиск по оригиналу.
        normalized = original.lower()
    found: list[tuple[int, int]] = []
    for term in terms:
        start = 0
        while True:
            index = normalized.find(term, start)
            if index < 0:
                break
            # Для безопасного отображения подсвечиваем только
            # совпадения, укладывающиеся в исходную строку.
            if index + len(term) <= len(original):
                found.append((index, index + len(term)))
            start = index + max(1, len(term))
    found.sort()
    merged: list[tuple[int, int]] = []
    for start, end in found:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def build_snippet(
    original: str,
    query: str,
    max_length: int = config.SEARCH_SNIPPET_LENGTH,
    *,
    terms: tuple[str, ...] | None = None,
) -> tuple[str, tuple[str, ...]]:
    """Строит оригинальный сниппет и термины подсветки.

    Args:
        original: Оригинальный текст страницы.
        query: Поисковый запрос.
        max_length: Максимальная длина окна.
        terms: готовые термины из QueryAnalysis/SearchPlan; если заданы,
            запрос повторно не разбирается.

    Returns:
        ``(snippet, terms)``. Если совпадений нет — начало оригинала
        без подсветки.
    """
    if not original:
        return "", ()
    if terms is not None:
        normalized_terms = tuple(
            word for term in terms for word in normalize_text(term).split() if word
        )
        terms = tuple(dict.fromkeys(normalized_terms))
    else:
        terms = query_terms(query)
    intervals = _intervals(original, terms) if terms else []
    if not intervals and terms is not None:
        # A plan term can be normalized differently from the original
        # page; fall back to the raw query rather than losing the snippet.
        terms = query_terms(query)
        intervals = _intervals(original, terms) if terms else []
    if not intervals:
        return original[:max_length], ()

    first_start = intervals[0][0]
    start = max(0, first_start - max_length // 3)
    end = min(len(original), start + max_length)
    if end - start < max_length:
        start = max(0, end - max_length)

    visible = [(left, right) for left, right in intervals if left >= start and right <= end]
    parts: list[str] = []
    cursor = start
    for left, right in visible:
        parts.append(original[cursor:left])
        parts.append(config.SNIPPET_HIGHLIGHT_START)
        parts.append(original[left:right])
        parts.append(config.SNIPPET_HIGHLIGHT_END)
        cursor = right
    parts.append(original[cursor:end])
    snippet = "".join(parts)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(original) else ""
    original_terms = tuple[Any, ...](
        dict[str, Any].fromkeys(original[left:right] for left, right in visible)
    )
    return f"{prefix}{snippet}{suffix}", original_terms
