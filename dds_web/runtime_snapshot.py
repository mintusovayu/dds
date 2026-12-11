"""Unified runtime snapshot for API/UI and telemetry consumers."""

from __future__ import annotations

import os
import time
from typing import Any

from dds_core.domain import config as core_config


def resource_profile() -> dict[str, Any]:
    """Return configured capacity and non-invasive oversubscription warnings."""
    cpu = max(1, os.cpu_count() or 1)
    try:
        memory_limit_mb = int(os.environ.get("DDS_MEMORY_LIMIT_MB", "0"))
    except ValueError:
        memory_limit_mb = 0
    threads = {
        "api": int(core_config.API_EXECUTOR_MAX_WORKERS),
        "scan": int(core_config.SCAN_EXECUTOR_MAX_WORKERS),
        "preview": int(core_config.PREVIEW_EXECUTOR_MAX_WORKERS),
    }
    total_threads = sum(threads.values())
    warnings: list[str] = []
    if total_threads > max(8, cpu * 8):
        warnings.append(
            f"executor threads {total_threads} > 8x CPU ({cpu})")
    if core_config.SCAN_EXTRACT_WORKERS != core_config.PROCESS_RUNNER_MAX_CONCURRENT:
        warnings.append(
            "process runner effective concurrency uses SCAN_EXTRACT_WORKERS "
            f"({core_config.SCAN_EXTRACT_WORKERS}); configured "
            f"PROCESS_RUNNER_MAX_CONCURRENT={core_config.PROCESS_RUNNER_MAX_CONCURRENT}")
    return {
        "cpu_count": cpu,
        "memory_limit_mb": memory_limit_mb,
        "threads": threads,
        "threads_total": total_threads,
        "process_runner": {
            "effective": int(core_config.SCAN_EXTRACT_WORKERS),
            "configured": int(core_config.PROCESS_RUNNER_MAX_CONCURRENT),
        },
        "render_concurrency": int(core_config.RENDER_MAX_CONCURRENCY),
        "warnings": warnings,
    }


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
        "resources": resource_profile(),
        "caches": {
            "budget": diagnostics.get("cache_budget", {}),
            "render": diagnostics.get("render_cache", {}),
            "word_index": diagnostics.get("word_index_cache", {}),
            "enrichment": diagnostics.get("search_enrichment_cache", {}),
        },
        "telemetry": telemetry,
    }
