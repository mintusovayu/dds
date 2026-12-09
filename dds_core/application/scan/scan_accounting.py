"""Счётчики и тайминги одного запуска сканирования."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ScanAccounting:
    stage_durations_ms: dict[str, float] = field(default_factory=dict)
    file_durations_ms: list[float] = field(default_factory=list)
    write_durations_ms: list[float] = field(default_factory=list)
    total_bytes: int = 0
    hash_skipped: int = 0
    hash_duplicates: int = 0
    hash_errors: int = 0
    hash_to_index: int = 0
    hash_bytes_read: int = 0
    extract_attempted: int = 0
    extract_indexed: int = 0
    extract_errors: int = 0
    textless_with_annotations: int = 0
    textless_without_annotations: int = 0
    write_success: int = 0
    write_failed: int = 0
    write_bytes: int = 0
    queue_wait_ms: list[float] = field(default_factory=list)
    process_overhead_ms: list[float] = field(default_factory=list)

    def reset(self) -> None:
        self.stage_durations_ms.clear()
        self.file_durations_ms.clear()
        self.write_durations_ms.clear()
        self.total_bytes = 0
        self.hash_skipped = 0
        self.hash_duplicates = 0
        self.hash_errors = 0
        self.hash_to_index = 0
        self.hash_bytes_read = 0
        self.extract_attempted = 0
        self.extract_indexed = 0
        self.extract_errors = 0
        self.textless_with_annotations = 0
        self.textless_without_annotations = 0
        self.write_success = 0
        self.write_failed = 0
        self.write_bytes = 0
        self.queue_wait_ms.clear()
        self.process_overhead_ms.clear()
