"""Process/hardware metrics collector."""

from __future__ import annotations

from dds_web.process_metrics import collect_process_metrics


def test_process_metrics_have_core_fields() -> None:
    metrics = collect_process_metrics()
    for key in (
        "pid",
        "rss_mb",
        "threads",
        "open_files",
        "cpu_user_seconds",
        "cpu_system_seconds",
    ):
        assert key in metrics
    assert metrics["pid"] > 0
