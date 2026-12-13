"""Immutable query-understanding contracts.

The query aspect owns semantics: it says what the user asked, which
technical identifiers must stay exact, and which terms downstream code
may search and highlight. It never knows about FTS5 or SQL.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class QueryIdentifier:
    """A technical identifier that must not be lemmatized or corrected."""

    raw: str
    canonical: str
    start: int
    end: int


@dataclass(frozen=True)
class QueryFix:
    """A user-visible normalization/trace item."""

    original: str
    replacement: str
    reason: str


@dataclass(frozen=True)
class QueryAnalysis:
    """One reading of one user query."""

    raw: str
    canonical: str
    lexical: str
    tokens: tuple[str, ...]
    phrases: tuple[str, ...]
    identifiers: tuple[QueryIdentifier, ...] = ()
    intent: str = "lookup"
    filters: Mapping[str, str] = field(default_factory=dict)
    expansions: tuple[str, ...] = ()
    highlight_terms: tuple[str, ...] = ()
    fixes: tuple[QueryFix, ...] = ()
    confidence: float = 0.5


@dataclass(frozen=True)
class SearchPlan:
    """What the search layer should execute.

    ``match_query`` is still a query string understood by the existing
    FTS5 match builder. It is derived from QueryAnalysis and contains no
    backend-specific escaping. ``highlight_terms`` is the single source
    for snippets and highlights.
    """

    match_query: str
    highlight_terms: tuple[str, ...]
    identifiers: tuple[QueryIdentifier, ...] = ()
    filters: Mapping[str, str] = field(default_factory=dict)
    debug: Mapping[str, str] = field(default_factory=dict)
