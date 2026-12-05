"""Тесты JSONL-формата логов, контекста запуска и HTTP-уровней."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

from dds_core.domain import config as core_config
from dds_core.infrastructure import logging_subscriber as ls
from dds_core.infrastructure.log_context import reset_log_context, set_log_context
from dds_core.infrastructure.log_format import JsonLogFormatter


def _record(message: str, level: int = logging.INFO) -> logging.LogRecord:
    return logging.LogRecord("dds.test", level, __file__, 1, message, None, None)


def test_json_formatter_produces_one_json_line_with_context() -> None:
    token = set_log_context(
        run_id="run-1",
        app_version=core_config.APP_VERSION,
        build_hash="build-1",
        db_schema_version=15,
        db_schema_target=15,
    )
    try:
        raw = json.dumps(
            {
                "event_type": "app.started",
                "timestamp": 123.0,
                "source": "",
                "stage": "",
            }
        )
        line = JsonLogFormatter().format(_record(raw))
        assert "\n" not in line
        payload = json.loads(line)
        assert payload["ts"]
        assert payload["level"] == "INFO"
        assert payload["logger"] == "dds.test"
        assert payload["run_id"] == "run-1"
        assert payload["app_version"] == core_config.APP_VERSION
        assert payload["db_schema_version"] == 15
        assert "timestamp" not in payload
        assert "source" not in payload
    finally:
        reset_log_context(token)


def test_plain_message_wrapped_as_json() -> None:
    line = JsonLogFormatter().format(_record("stage-done"))
    payload = json.loads(line)
    assert payload["message"] == "stage-done"
    assert payload["level"] == "INFO"


def test_http_event_levels_are_dynamic(caplog) -> None:
    subscriber = ls.LoggingSubscriber(level=logging.DEBUG)
    cases = [
        (200, 10.0, logging.DEBUG),
        (401, 10.0, logging.WARNING),
        (500, 10.0, logging.ERROR),
        (200, 1500.0, logging.WARNING),
    ]
    with caplog.at_level(logging.DEBUG, logger="dds.events"):
        for status, duration, _expected in cases:
            event = SimpleNamespace(
                event_type="http.request_completed",
                status_code=status,
                duration_ms=duration,
                to_dict=lambda s=status: {
                    "event_type": "http.request_completed",
                    "status_code": s,
                },
            )
            subscriber.handle_event(event)
    assert [r.levelno for r in caplog.records] == [c[2] for c in cases]


def test_http_completed_remains_subscribed_at_warning() -> None:
    subscriber = ls.LoggingSubscriber(level=logging.WARNING)
    types = subscriber.event_types_for_level(logging.WARNING)
    assert "http.request_completed" in types


def test_scan_batch_lost_is_structured() -> None:
    from dds_core.domain.events import ScanBatchLost

    payload = ScanBatchLost(
        scan_id=7,
        batch_size=500,
        duration_ms=120000.0,
        error_type="TimeoutError",
        error_message="batch timeout",
    ).to_dict()
    assert payload["event_type"] == "scan.batch_lost"
    assert payload["scan_id"] == 7
    assert payload["batch_size"] == 500
    assert payload["error_type"] == "TimeoutError"


def test_slow_sql_warning_uses_preview() -> None:
    raw = json.dumps(
        {
            "event_type": "db.query_slow",
            "query": "SELECT " + ("x" * 1000),
            "query_preview": "SELECT x...",
            "duration_ms": 5000,
        }
    )
    payload = json.loads(JsonLogFormatter().format(_record(raw, logging.WARNING)))
    assert payload["query"] == "SELECT x..."


def test_file_data_issue_logs_as_warning(caplog) -> None:
    subscriber = ls.LoggingSubscriber(level=logging.DEBUG)
    event = SimpleNamespace(
        event_type="file.processing_failed",
        error_code="too_big",
        to_dict=lambda: {"event_type": "file.processing_failed", "error_code": "too_big"},
    )
    with caplog.at_level(logging.DEBUG, logger="dds.events"):
        subscriber.handle_event(event)
    assert caplog.records[0].levelno == logging.WARNING
