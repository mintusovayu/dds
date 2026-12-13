"""Ports used by the query-understanding application layer."""

from __future__ import annotations

from typing import Protocol


class ILemmatizer(Protocol):
    """Returns a dictionary form for a Russian word."""

    def lemma(self, word: str) -> str: ...


class ISynonymProvider(Protocol):
    """Returns curated expansions for a normalized query phrase."""

    def expansions(self, phrase: str) -> tuple[str, ...]: ...
