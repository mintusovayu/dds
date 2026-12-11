"""Схемы настроек и системных операций."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, RootModel


class RbDocCardPreviewResponse(BaseModel):
    rows: int
    matched_rows: int
    missing_rows: int
    matched_documents: int
    wbs_changes: int
    discipline_changes: int
    title_changes: int
    object_changes: int
    ambiguous_rows: int
    missing_sample: list[str] = Field(default_factory=list)
    changes_sample: list[dict[str, object]] = Field(default_factory=list)


class RbDocCardApplyResponse(BaseModel):
    rows: int
    matched_rows: int
    missing_rows: int
    matched_documents: int
    updated_documents: int
    ambiguous_rows: int
    missing_sample: list[str] = Field(default_factory=list)


class LogFileInfo(BaseModel):
    """Один файл лога, доступный администратору."""

    name: str
    size_bytes: int
    mtime_utc: str
    download_url: str


class LogsResponse(BaseModel):
    """Содержимое каталога логов."""

    log_directory: str
    files: list[LogFileInfo]
    total_bytes: int


class SettingsResponse(BaseModel):
    rd_directory: str
    db_path: str
    modules_directory: str
    tqr_registry_path: str
    log_directory: str = "dds_logs"


class FileNamesExportInfoResponse(BaseModel):
    path: str
    file_name: str
    document_count: int
    exists: bool


class FileNamesExportResponse(BaseModel):
    path: str
    file_name: str
    document_count: int
    message: str


class SettingsUpdateRequest(BaseModel):
    rd_directory: str | None = Field(default=None)
    db_path: str | None = Field(default=None)
    tqr_registry_path: str | None = Field(default=None)
    log_directory: str | None = Field(default=None)


class SettingsUpdateResponse(BaseModel):
    message: str
    requires_restart: bool
    settings: SettingsResponse


class DatabaseRestoreRequest(BaseModel):
    """Запрос восстановления original БД из backup."""

    backup_path: str = Field(description="Путь из списка кандидатов")
    confirm: bool = Field(default=False, description="Подтверждение замены")


class HealthResponse(BaseModel):
    status: str
    version: str


class ReadyResponse(BaseModel):
    status: str


class OfficeRendererStatusResponse(BaseModel):
    available: bool
    provider: str
    version: str | None = None
    formats: list[str] = Field(default_factory=list)
    max_pages: int | None = None


class SystemConnectionResponse(BaseModel):
    server_time: float
    api: dict[str, object]


class SystemAlertsResponse(BaseModel):
    alerts: list[dict[str, object]] = Field(default_factory=list)


class TelemetryEventsResponse(BaseModel):
    events: list[dict[str, object]] = Field(default_factory=list)
    stats: Mapping[str, object] = Field(default_factory=dict)


class DatabaseHealthResponse(BaseModel):
    """Database health; health implementation may add diagnostic keys."""

    model_config = ConfigDict(extra="allow")

    mode: str | None = None
    degraded_reason: str | None = None
    recovery_source: str | None = None


class DatabaseRestoreCandidatesResponse(BaseModel):
    candidates: list[dict[str, object]] = Field(default_factory=list)


class DatabaseRestoreResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    restart_required: bool | None = None
    message: str | None = None


class DatabaseBackupResponse(BaseModel):
    model_config = ConfigDict(extra="allow")


class TqrRegistryUploadResponse(BaseModel):
    path: str
    file_name: str
    imported: int
    message: str


class SystemMetricsResponse(RootModel[dict[str, object]]):
    """Diagnostic metrics envelope."""


class RuntimeSnapshotResponse(RootModel[dict[str, object]]):
    """Combined runtime/diagnostics telemetry snapshot."""


class DiagnosticsResponse(RootModel[dict[str, object]]):
    """Administrative diagnostics envelope."""
