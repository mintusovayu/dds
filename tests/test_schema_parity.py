"""Parity guards for shared API schemas."""

from __future__ import annotations

from dds_web.schemas.documents import CardEditable, EditableFileResponseItem


def test_card_editable_shares_editable_file_fields() -> None:
    assert CardEditable.model_fields.keys() == EditableFileResponseItem.model_fields.keys()
    for name, field in EditableFileResponseItem.model_fields.items():
        assert CardEditable.model_fields[name].annotation == field.annotation


def test_document_info_shares_document_fields() -> None:
    from dds_core.domain.models import Document, DocumentInfo

    assert DocumentInfo.__dataclass_fields__.keys() == Document.__dataclass_fields__.keys()


def test_highlight_schema_matches_domain_fields() -> None:
    from dds_core.domain.models import PageHighlight
    from dds_web.schemas.documents import HighlightBox

    assert HighlightBox.model_fields.keys() == PageHighlight.__dataclass_fields__.keys()
