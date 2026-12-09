"""Typed boundary for ScanPipeline phase collaborators."""

from __future__ import annotations

from typing import Any, Protocol


class ScanPipelinePorts(Protocol):
    """Subset of ScanPipeline used by phase workers.

    Keeping private names here is intentional: phases are collaborators of
    ScanPipeline, not a public API.
    """

    @property
    def _cancel_event(self) -> Any: ...
    _file_queue: Any
    _extract_queue: Any
    _max_hash_workers: int
    _max_extract_workers: int
    _rd_directory: str
    _hash_service: Any
    _tracker: Any
    _accounting: Any
    _batch_writer: Any
    _buffer_loss: Any
    _event_bus: Any
    _error_recorder: Any
    @property
    def _extract_worker(self) -> Any: ...
    _plan_processor: Any
    _scan_executor: Any
    _correlation_id: str
    _hash_snapshot: Any
    _extract_snapshot: Any
    @property
    def _record_scan_error(self) -> Any: ...

    @property
    def _classify_hash_error(self) -> Any: ...

    @property
    def _hash_worker(self) -> Any: ...
