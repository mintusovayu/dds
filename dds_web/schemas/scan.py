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


class ScanMessageResponse(BaseModel):
    message: str


class ScanRefreshMetadataResponse(BaseModel):
    message: str
    processed: int | None = None


class ScanErrorCount(BaseModel):
    scan_id: int
    errors: int


class ScanErrorStatsResponse(BaseModel):
    rows_total: int = 0
    scans_total: int = 0
    size_bytes: int = 0
    scans: list[ScanErrorCount] = Field(default_factory=list)


class ScanErrorItem(BaseModel):
    error_id: int
    doc_id: str | None = None
    file_path: str
    stage: str
    error_code: str
    message: str
    occurred_at: str


class ScanErrorsResponse(BaseModel):
    scan_id: int
    total: int
    errors: list[ScanErrorItem] = Field(default_factory=list)


class ScanDeleteErrorsResponse(BaseModel):
    scan_id: int
    deleted: int


class ScanMetricItem(BaseModel):
    metric_id: int
    scan_id: int
    stage: str
    duration_ms: float
    files: int
    errors: int
    bytes: int
    avg_file_ms: float
    p50_file_ms: float
    p95_file_ms: float
    p99_file_ms: float
    max_file_ms: float
    processed_files: int
    indexed_files: int
    skipped_files: int
    duplicate_files: int
    bytes_read: int
    bytes_written: int
    config: str
    details: str
    created_at: str


class ScanMetricsResponse(BaseModel):
    scan_id: int
    total: int
    metrics: list[ScanMetricItem] = Field(default_factory=list)
