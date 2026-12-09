"""Runtime snapshot envelope."""

from __future__ import annotations

from dds_web.runtime_snapshot import build_runtime_snapshot


def test_runtime_snapshot_combines_sources() -> None:
    snapshot = build_runtime_snapshot(
        metrics={
            "scan": {"status": "running"},
            "processes": {"rss_mb": 100},
            "alerts": [{"code": "x"}],
        },
        diagnostics={"cache_budget": {"used": 1}},
        telemetry={"size": 2},
    )
    assert snapshot["schema_version"] == 1
    assert snapshot["scan"]["status"] == "running"
    assert snapshot["process"]["rss_mb"] == 100
    assert snapshot["caches"]["budget"] == {"used": 1}
    assert snapshot["telemetry"] == {"size": 2}
