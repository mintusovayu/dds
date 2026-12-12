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


def test_process_metrics_without_resource(monkeypatch) -> None:
    import dds_web.process_metrics as metrics

    monkeypatch.setattr(metrics, "resource", None)
    data = metrics.collect_process_metrics()
    assert data["pid"] > 0
    assert data["cpu_user_seconds"] is None
    assert data["cpu_system_seconds"] is None
