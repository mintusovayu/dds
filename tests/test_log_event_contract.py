"""Structured event log contract: monotonic ids and error fields."""

from __future__ import annotations

import json
import logging

from dds_core.domain.events import DatabaseQuerySlow, DwgSceneFailed, RequestCompleted
from dds_core.infrastructure.logging_subscriber import LoggingSubscriber


def test_event_ids_are_monotonic_and_dwg_fields_are_present(caplog) -> None:
    subscriber = LoggingSubscriber(level=logging.DEBUG)
    with caplog.at_level(logging.DEBUG, logger="dds.events"):
        subscriber.handle_event(RequestCompleted(method="GET", path="/x", status_code=200))
        subscriber.handle_event(
            DwgSceneFailed(doc_id="doc-1", layout="all", reason="sidecar failed")
        )
    rows = [json.loads(record.getMessage()) for record in caplog.records]
    assert [row["event_id"] for row in rows] == [1, 2]
    dwg = rows[1]
    assert dwg["event_type"] == "dwg.scene.failed"
    assert caplog.records[1].levelno == logging.ERROR
    assert dwg["doc_id"] == "doc-1"
    assert dwg["reason"] == "sidecar failed"
    assert dwg["error_code"] == "dwg_scene_failed"


def test_http_error_code_is_serialized(caplog) -> None:
    subscriber = LoggingSubscriber(level=logging.DEBUG)
    with caplog.at_level(logging.DEBUG, logger="dds.events"):
        subscriber.handle_event(
            RequestCompleted(
                method="GET",
                path="/api/x",
                status_code=500,
                error_code="dwg_unavailable",
            )
        )
    row = json.loads(caplog.records[0].getMessage())
    assert row["error_code"] == "dwg_unavailable"


def test_slow_query_has_operation_and_rows() -> None:
    payload = DatabaseQuerySlow(
        query="SELECT 1",
        duration_ms=1200,
        operation="SELECT",
        row_count=3,
        explain_plan="SCAN",
    ).to_dict()
    assert payload["operation"] == "SELECT"
    assert payload["row_count"] == 3
    assert payload["explain_plan"] == "SCAN"
