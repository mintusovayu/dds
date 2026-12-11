"""Typed rows returned by scan-state repositories."""

from __future__ import annotations

from typing import NamedTuple


class ScanStateRecord(NamedTuple):
    """Typed row of ``scan_state`` used by status/index readers."""

    scan_id: int
    phase: str
    status: str
    total_files: int
    processed_files: int
    current_file: str
    errors: int


class ScanMetricsRecord(NamedTuple):
    """Typed ``scan_metrics`` total row."""

    indexed_files: int
    duplicate_files: int
    skipped_files: int
    errors: int
    duration_ms: float


class ScanMetaRecord(NamedTuple):
    """Typed scan ownership/heartbeat row."""

    scan_id: int
    status: str
    owner_id: str
    heartbeat_at: str
    cancel_requested: int
    started_at: str
