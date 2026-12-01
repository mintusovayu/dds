"""Схемы сканирования."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScanStatusResponse(BaseModel):
    """Ответ на запрос статуса сканирования."""

    phase: str
    status: str
    documents: int = Field(default=0, description="Количество документов в БД")
    index_refresh_running: bool = Field(
        default=False,
        description="Идёт пересчёт состояния индекса",
    )
    total_files: int
    processed_files: int
    current_file: str
    progress_percent: float
    indexed_files: int = Field(description="Количество проиндексированных файлов")
    duplicate_files: int = Field(description="Количество дубликатов")
    skipped_files: int = Field(description="Количество пропущенных файлов")
    error_files: int = Field(description="Количество файлов с ошибками")
    stage: str = Field(default="", description="Текущий этап конвейера")
    elapsed_seconds: float = Field(default=0.0, description="Время с начала сканирования")
    rate_files_per_second: float = Field(
        default=0.0, description="Средняя скорость обработки, файлов/с"
    )
    secondary_pending: bool = Field(
        default=False,
        description="Требуется вторичное заполнение метаданных/связей после рестарта",
    )
    eta_seconds: float | None = Field(
        default=None, description="Оценка оставшегося времени, секунды"
    )


class ScanStartResponse(BaseModel):
    """Ответ на запуск сканирования."""

    task_id: str
    message: str
