"""Server-side snippet and highlight-term contracts."""

from __future__ import annotations

from dds_core.domain.snippet_builder import build_snippet


def test_terms_take_priority_and_preserve_original_terms() -> None:
    snippet, terms = build_snippet("The backup source is ready", "query", terms=("backup",))
    assert "DDS_HIGHLIGHT_START" in snippet
    assert "backup" in terms


def test_plan_terms_fall_back_to_query_when_they_do_not_match() -> None:
    snippet, terms = build_snippet("The backup source is ready", "backup", terms=("wrong",))
    assert "DDS_HIGHLIGHT_START" in snippet
    assert "backup" in terms
