"""Модель задачи, передаваемой между этапами сканирования."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class FileTask:
    """Задача обработки одного файла в конвейере."""

    abs_file_path: str
    relative_path: str
    file_hash: str = ""
    file_size: int = 0
    last_modified: str = ""
    doc_id: str = ""
    enqueued_at: float = 0.0
    file_bytes: bytes | None = None
