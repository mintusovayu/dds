"""Фильтр по ролям документов."""

from __future__ import annotations

from dds_core.application.metadata_filter_query_builder import (
    MetadataFilterQueryBuilder,
)
from dds_core.domain.models import SearchFilters


def test_roles_are_combined_with_or() -> None:
    conditions, params = MetadataFilterQueryBuilder().build(SearchFilters(roles=("fd", "tqr")))
    assert len(conditions) == 1
    assert "document_family_members" in conditions[0]
    assert "IN (?, ?)" in conditions[0]
    assert params == ("fd", "tqr")


def test_unknown_roles_are_ignored() -> None:
    conditions, params = MetadataFilterQueryBuilder().build(SearchFilters(roles=("fd", "unknown")))
    assert "IN (?)" in conditions[0]
    assert params == ("fd",)


def test_file_name_filter_overrides_other_filters() -> None:
    conditions, params = MetadataFilterQueryBuilder().build(
        SearchFilters(
            object_code="1800",
            discipline_code="210",
            roles=("fd",),
            file_name_pattern="plan",
        )
    )
    assert conditions == ["d.file_path LIKE ? ESCAPE '\\'"]
    assert params == ("%plan%",)


def test_file_name_filter_escapes_like_wildcards() -> None:
    _conditions, params = MetadataFilterQueryBuilder().build(
        SearchFilters(file_name_pattern="100%_готово")
    )
    assert params == ("%100\\%\\_готово%",)


def test_tags_only_uses_tag_evidence_prefix_condition() -> None:
    conditions, params = MetadataFilterQueryBuilder().build(
        SearchFilters(tags_only=True, tag_query="1550-XV")
    )
    assert len(conditions) == 1
    assert "tag_evidence" in conditions[0]
    assert "page_text" not in conditions[0]
    assert params == ("1550-XV%",)
