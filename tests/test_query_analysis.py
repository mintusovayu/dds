"""QueryAnalysis/SearchPlan contracts for the query-understanding aspect."""

from __future__ import annotations

import ast
from pathlib import Path

from dds_core.application.search.query_analyzer import QueryAnalyzer
from dds_core.application.search.query_planner import QueryPlanner
from dds_core.infrastructure.query.dictionary import StaticSynonymProvider


class _StubLemmatizer:
    def lemma(self, word: str) -> str:
        return {"армированию": "армирование", "армирования": "армирование"}.get(word, word)


def _analyzer() -> QueryAnalyzer:
    return QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_StubLemmatizer())


def test_analysis_keeps_clean_and_canonical_representations() -> None:
    analysis = _analyzer().analyze("  Резервная   КОПИЯ  ")
    assert analysis.raw == "  Резервная   КОПИЯ  "
    assert analysis.lexical == "резервная копия"
    assert analysis.canonical
    assert analysis.highlight_terms


def test_synonym_expansion_reaches_plan() -> None:
    analysis = _analyzer().analyze("резервная копия")
    plan = QueryPlanner().plan(analysis)
    assert "backup" in analysis.expansions
    assert "backup" in plan.match_query
    assert "backup" in plan.highlight_terms


def test_lemma_is_an_expansion_not_a_replacement() -> None:
    analysis = _analyzer().analyze("армированию")
    plan = QueryPlanner().plan(analysis)
    assert "армирование" in analysis.expansions
    assert "армированию" in plan.match_query
    assert "армирование" in plan.match_query


def test_identifier_is_protected_from_lemma_and_synonyms() -> None:
    analysis = _analyzer().analyze("1161-FSC-1021")
    assert analysis.identifiers
    assert analysis.identifiers[0].raw == "1161-FSC-1021"
    assert not analysis.fixes


def test_filter_extraction_and_debug_plan() -> None:
    analysis = _analyzer().analyze("последняя ревизия по объекту 1800")
    plan = QueryPlanner().plan(analysis)
    assert analysis.filters["object"] == "1800"
    assert analysis.filters["latest"] == "true"
    assert plan.debug["intent"] == "lookup"


def test_query_analyzer_has_no_infrastructure_imports() -> None:
    source = Path("dds_core/application/search/query_analyzer.py").read_text(encoding="utf-8")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not any(name.startswith("dds_core.infrastructure") for name in imported)
