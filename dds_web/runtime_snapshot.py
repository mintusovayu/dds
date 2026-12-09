"""Unified runtime snapshot for API/UI and telemetry consumers."""

from __future__ import annotations

import time
from typing import Any


def build_runtime_snapshot(
    *,
    metrics: dict[str, Any],
    diagnostics: dict[str, Any],
    telemetry: dict[str, Any],
) -> dict[str, Any]:
    """Combine independent observability sources into one envelope."""
    return {
        "schema_version": 1,
        "generated_at": time.time(),
        "scan": metrics.get("scan", {}),
        "database": metrics.get("database", {}),
        "disk": metrics.get("disk", {}),
        "process": metrics.get("processes", {}),
        "query": metrics.get("query_latency", {}),
        "event_bus": metrics.get("event_bus", {}),
        "alerts": metrics.get("alerts", []),
        "caches": {
            "budget": diagnostics.get("cache_budget", {}),
            "render": diagnostics.get("render_cache", {}),
            "word_index": diagnostics.get("word_index_cache", {}),
            "enrichment": diagnostics.get("search_enrichment_cache", {}),
        },
        "telemetry": telemetry,
    }
