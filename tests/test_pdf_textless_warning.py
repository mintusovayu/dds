"""Предупреждение о PDF без текстового слоя."""

from __future__ import annotations

import logging

from dds_core.domain.events import PdfTextlessDetected
from dds_core.infrastructure.logging_subscriber import default_level_mapping


def test_textless_event_fields_and_level() -> None:
    event = PdfTextlessDetected(
        scan_id=7,
        file_path="a.pdf",
        page_count=1,
        has_annotations=True,
        annotation_count=117,
    )
    data = event.to_dict()
    assert data["event_type"] == "pdf.no_text_layer"
    assert data["has_annotations"] is True
    assert data["annotation_count"] == 117
    assert default_level_mapping()["pdf.no_text_layer"] == logging.WARNING
