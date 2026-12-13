"""Query analyzer: one reading of a user query before FTS5.

This module is the application owner of query semantics. It composes
domain contracts with optional ports (lemmatizer, synonyms) and never
imports FTS5, SQL or HTTP.
"""

from __future__ import annotations

import re

from ...domain.query import (
    ILemmatizer,
    ISynonymProvider,
    QueryAnalysis,
    QueryFix,
    QueryIdentifier,
    canonicalize,
    find_identifiers,
    is_protected,
    lexicalize,
)
from ...domain.query_tokenizer import PhraseToken, WordToken, tokenize_search_query

_CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
_OBJECT = re.compile(r"\bобъект[а-я]*\s*(\d{4})\b", re.IGNORECASE)
_LATEST = re.compile(r"\b(последн\w*|актуальн\w*|latest)\b", re.IGNORECASE)
_INTENT_PATTERNS = (
    ("procedure", re.compile(r"\b(как|инструкц\w*|настро\w*|восстанов\w*|запуст\w*)\b", re.I)),
    ("definition", re.compile(r"\b(что такое|расшифр\w*|объясн\w*)\b", re.I)),
    ("compare", re.compile(r"\b(сравн\w*|разниц\w*|или)\b", re.I)),
    ("error", re.compile(r"\b(ошиб\w*|не работает|падает|код)\b", re.I)),
    ("smalltalk", re.compile(r"^\s*(привет|здравств\w*|спасибо|благодар\w*)\b", re.I)),
)


class QueryAnalyzer:
    """Build one immutable QueryAnalysis from a raw query."""

    def __init__(
        self,
        *,
        synonyms: ISynonymProvider | None = None,
        lemmatizer: ILemmatizer | None = None,
    ) -> None:
        self._synonyms = synonyms
        self._lemmatizer = lemmatizer

    def analyze(self, text: str) -> QueryAnalysis:
        raw = str(text or "")
        canonical = canonicalize(raw)
        lexical = lexicalize(raw)
        identifiers = find_identifiers(raw)
        tokens, phrases = self._tokens(lexical)
        expansions: list[str] = []
        fixes: list[QueryFix] = []
        for token in tokens:
            if is_protected(token, identifiers):
                continue
            if self._synonyms is not None:
                for expansion in self._synonyms.expansions(token):
                    semantic = _clean_expansion(expansion)
                    if semantic and semantic not in expansions:
                        expansions.append(semantic)
            if self._lemmatizer is not None and _CYRILLIC.search(token):
                lemma = self._lemmatizer.lemma(token)
                if lemma and lemma != token and lemma not in expansions:
                    expansions.append(lemma)
                    fixes.append(QueryFix(token, lemma, "lemma"))
        if self._synonyms is not None and lexical:
            for expansion in self._synonyms.expansions(lexical):
                semantic = _clean_expansion(expansion)
                if semantic and semantic not in expansions:
                    expansions.append(semantic)
        highlight = _unique((*tokens, *expansions))
        intent = _intent(raw)
        filters = _filters(raw)
        return QueryAnalysis(
            raw=raw,
            canonical=canonical,
            lexical=lexical,
            tokens=tokens,
            phrases=phrases,
            identifiers=identifiers,
            intent=intent,
            filters=filters,
            expansions=tuple(expansions),
            highlight_terms=highlight,
            fixes=tuple(fixes),
            confidence=0.8 if canonical else 0.0,
        )

    @staticmethod
    def _tokens(canonical: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        words: list[str] = []
        phrases: list[str] = []
        for token in tokenize_search_query(canonical):
            if isinstance(token, WordToken):
                words.append(token.text)
            elif isinstance(token, PhraseToken):
                phrases.append(token.text)
                words.extend(token.text.split())
        return _unique(words), _unique(phrases)


def _clean_expansion(value: str) -> str:
    return " ".join(str(value or "").casefold().split())


def _unique(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)


def _intent(text: str) -> str:
    for intent, pattern in _INTENT_PATTERNS:
        if pattern.search(text):
            return intent
    return "lookup"


def _filters(text: str) -> dict[str, str]:
    filters: dict[str, str] = {}
    object_match = _OBJECT.search(text)
    if object_match:
        filters["object"] = object_match.group(1)
    if _LATEST.search(text):
        filters["latest"] = "true"
    return filters


__all__ = ["QueryAnalyzer", "QueryIdentifier"]
