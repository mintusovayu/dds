"""High-volume PDF warnings are aggregated, not logged per file."""

from __future__ import annotations

import json
import logging

from dds_core.domain.events import PdfTextlessDetected, ScanCompleted, ScanStarted
from dds_core.infrastructure.logging_subscriber import LoggingSubscriber


def test_pdf_no_text_is_aggregated(caplog) -> None:
    subscriber = LoggingSubscriber(level=logging.INFO)
    with caplog.at_level(logging.INFO, logger="dds.events"):
        subscriber.handle_event(ScanStarted(scan_id=1))
        for i in range(250):
            subscriber.handle_event(PdfTextlessDetected(scan_id=1, file_path=f"f{i}.pdf"))
        subscriber.handle_event(ScanCompleted(scan_id=1))
    rows = [json.loads(record.getMessage()) for record in caplog.records]
    textless = [row for row in rows if row["event_type"] == "pdf.no_text_layer"]
    assert [row["aggregated_count"] for row in textless] == [100, 100, 50]
    assert sum(row["aggregated_count"] for row in textless) == 250
