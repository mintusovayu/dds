"""DI-контекст FastAPI-слоя DDS."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Protocol

from dds_core.application.cache_budget import CacheBudget
from dds_core.application.documents.office_pdf_preview_service import OfficePdfPreviewService
from dds_core.application.dwg.asset_service import DwgAssetService
from dds_core.application.highlights_service import HighlightsService
from dds_core.application.module_lifecycle import ModuleLifecycle
from dds_core.application.reference_data_service import ReferenceDataService
from dds_core.application.render_cache import PageRenderCache
from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.application.search.engine import SearchEngine
from dds_core.application.search.suggestion_service import SearchSuggestionService
from dds_core.application.search_enrichment_cache import SearchEnrichmentCache
from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.application.telemetry import TelemetryCollector, TelemetryRing
from dds_core.application.word_index_cache import WordIndexCache
from dds_core.domain.documents import ITextExtractor
from dds_core.domain.dwg_scene import (
    IDwgMeshExtractor,
    IDwgMetaExtractor,
    IDwgSceneService,
    IPlotStyleService,
)
from dds_core.domain.event_bus import IEventBus
from dds_core.domain.maintenance import (
    IDatabaseMaintenanceService,
    IEditableFileRepository,
    INativeFileRepository,
)
from dds_core.domain.relations import IDocumentRelationService
from dds_core.domain.repositories import (
    IDocumentSetExportService,
    IFileNamesExporter,
    IScanErrorRepository,
    IScanMetricsRepository,
)
from dds_core.domain.scan_command_store import IScanCommandStore
from dds_core.domain.scan_event_store import IScanEventStore
from fastapi import Depends, Request

from .api_errors import ApiError


class RbDocCardImporterProtocol(Protocol):
    """Preview/apply импорта RB_DocCard без привязки к инфраструктуре."""

    def preview(self, path: Path) -> dict[str, object]: ...
    def apply(self, path: Path) -> dict[str, object]: ...


class APIContext:
    """Контейнер зависимостей для API."""

    def __init__(
        self,
        search_engine: SearchEngine,
        scan_orchestrator: ScanOrchestrator,
        module_lifecycle: ModuleLifecycle,
        rd_directory: str,
        config_path: str = "config.json",
        tqr_registry_path: str = "",
        tqr_registry_importer: Callable[[Path], int] | None = None,
        event_bus: IEventBus | None = None,
        api_executor: Executor | None = None,
        scan_executor: Executor | None = None,
        reference_data_service: ReferenceDataService | None = None,
        text_extractor: ITextExtractor | None = None,
        word_index_cache: WordIndexCache | None = None,
        highlights_service: HighlightsService | None = None,
        scan_error_repository: IScanErrorRepository | None = None,
        scan_metrics_repository: IScanMetricsRepository | None = None,
        document_relation_service: IDocumentRelationService | None = None,
        document_set_export_service: IDocumentSetExportService | None = None,
        native_file_repository: INativeFileRepository | None = None,
        editable_file_repository: IEditableFileRepository | None = None,
        database_maintenance_service: IDatabaseMaintenanceService | None = None,
        db_pool_stats: Callable[[], dict[str, object]] | None = None,
        database_mode: str = "normal",
        active_db_path: str = "",
        original_db_path: str = "",
        degraded_reason: str = "",
        recovery_source: str = "",
        render_cache: PageRenderCache | None = None,
        preview_executor: Executor | None = None,
        file_names_exporter: IFileNamesExporter | None = None,
        render_semaphore: asyncio.Semaphore | None = None,
        sse_event_bus: IEventBus | None = None,
        scan_command_store: IScanCommandStore | None = None,
        scan_queue_enabled: bool = False,
        scan_event_store: IScanEventStore | None = None,
        render_socket: str | None = None,
        search_enrichment_cache: SearchEnrichmentCache | None = None,
        cache_budget: CacheBudget | None = None,
        telemetry_ring: TelemetryRing | None = None,
        telemetry_collector: TelemetryCollector | None = None,
        rb_doc_card_importer: RbDocCardImporterProtocol | None = None,
        search_suggestion_service: SearchSuggestionService | None = None,
        tag_lookup_service: TagLookupService | None = None,
        dwg_scene_service: IDwgSceneService | None = None,
        dwg_asset_service: DwgAssetService | None = None,
        dwg_mesh_extractor: IDwgMeshExtractor | None = None,
        dwg_meta_extractor: IDwgMetaExtractor | None = None,
        dwg_semaphore: asyncio.Semaphore | None = None,
        plot_style_service: IPlotStyleService | None = None,
        office_pdf_service: OfficePdfPreviewService | None = None,
    ) -> None:
        self.search_engine = search_engine
        self.search_suggestion_service = search_suggestion_service
        self.tag_lookup_service = tag_lookup_service
        self.dwg_scene_service = dwg_scene_service
        self.dwg_asset_service = dwg_asset_service
        self.dwg_mesh_extractor = dwg_mesh_extractor
        self.dwg_meta_extractor = dwg_meta_extractor
        self.dwg_semaphore = dwg_semaphore
        self.plot_style_service = plot_style_service
        self.office_pdf_service = office_pdf_service
        self.scan_orchestrator = scan_orchestrator
        self.module_lifecycle = module_lifecycle
        self.rd_directory = rd_directory
        self.config_path = config_path
        self.tqr_registry_path = tqr_registry_path
        self.tqr_registry_importer = tqr_registry_importer
        self.event_bus = event_bus
        self.api_executor = api_executor
        self.scan_executor = scan_executor
        self.reference_data_service = reference_data_service
        self.text_extractor = text_extractor
        self.word_index_cache = word_index_cache
        self.highlights_service = highlights_service
        self.scan_error_repository = scan_error_repository
        self.scan_metrics_repository = scan_metrics_repository
        self.document_relation_service = document_relation_service
        self.document_set_export_service = document_set_export_service
        self.native_file_repository = native_file_repository
        self.editable_file_repository = editable_file_repository
        self.database_maintenance_service = database_maintenance_service
        self.database_mode = database_mode
        self.db_pool_stats = db_pool_stats or (lambda: {})
        self.active_db_path = active_db_path
        self.original_db_path = original_db_path
        self.degraded_reason = degraded_reason
        self.recovery_source = recovery_source
        self.render_cache = render_cache
        self.preview_executor = preview_executor or scan_executor
        self.file_names_exporter = file_names_exporter
        self.render_semaphore = render_semaphore
        # Отдельная шина для событий, прочитанных из общего outbox.
        self.sse_event_bus = sse_event_bus or event_bus
        self.scan_command_store = scan_command_store
        self.scan_queue_enabled = scan_queue_enabled
        self.scan_event_store = scan_event_store
        self.render_socket = render_socket
        self.search_enrichment_cache = search_enrichment_cache
        self.cache_budget = cache_budget
        self.telemetry_ring = telemetry_ring
        self.telemetry_collector = telemetry_collector
        self.rb_doc_card_importer = rb_doc_card_importer
        self._scan_task: asyncio.Task[None] | None = None
        self._scan_lock = asyncio.Lock()

    def get_scan_task(self) -> asyncio.Task[None] | None:
        return self._scan_task

    @property
    def scan_lock(self) -> asyncio.Lock:
        return self._scan_lock


@dataclass(frozen=True)
class ReferenceDeps:
    """Узкие зависимости router-а справочников."""

    api_executor: Executor
    reference_data_service: ReferenceDataService | None


@dataclass(frozen=True)
class IndexDeps:
    """Узкие зависимости index/router-а."""

    api_executor: Executor
    scan_executor: Executor | None
    scan_orchestrator: ScanOrchestrator
    rd_directory: str
    event_bus: IEventBus | None


@dataclass(frozen=True)
class AuthActionDeps:
    """Зависимости action-эндпоинтов аутентификации."""

    api_executor: Executor | None
    event_bus: IEventBus | None


@dataclass(frozen=True)
class PageDeps:
    """Узкие зависимости страничных handler-ов."""

    api_executor: Executor
    event_bus: IEventBus | None
    scan_orchestrator: ScanOrchestrator
    database_mode: str
    degraded_reason: str


@dataclass(frozen=True)
class ScanDeps:
    """Узкие зависимости router-а сканирования."""

    api_executor: Executor | None
    scan_executor: Executor | None
    scan_orchestrator: ScanOrchestrator
    search_engine: SearchEngine
    rd_directory: str
    event_bus: IEventBus | None
    scan_error_repository: IScanErrorRepository | None
    scan_metrics_repository: IScanMetricsRepository | None
    get_scan_task: Callable[[], asyncio.Task[Any] | None]
    set_scan_task: Callable[[asyncio.Task[Any] | None], None]
    scan_lock: asyncio.Lock
    sse_event_bus: IEventBus | None = None
    scan_command_store: IScanCommandStore | None = None
    scan_queue_enabled: bool = False
    scan_event_store: IScanEventStore | None = None


@dataclass(frozen=True)
class SystemDeps:
    """Узкие зависимости системного router-а."""

    api_executor: Executor
    scan_executor: Executor | None
    scan_orchestrator: ScanOrchestrator
    search_engine: SearchEngine
    config_path: str
    tqr_registry_path: str
    rd_directory: str
    rd_directory_setter: Callable[[str], None]
    event_bus: IEventBus | None
    word_index_cache: WordIndexCache | None
    file_names_exporter: IFileNamesExporter | None
    database_maintenance_service: IDatabaseMaintenanceService | None
    database_mode: str
    active_db_path: str
    original_db_path: str
    degraded_reason: str
    recovery_source: str
    tqr_registry_importer: Callable[[Path], int] | None = None
    scan_error_repository: IScanErrorRepository | None = None
    rb_doc_card_importer: RbDocCardImporterProtocol | None = None
    tag_lookup_service: TagLookupService | None = None
    sse_event_bus: IEventBus | None = None
    render_cache: PageRenderCache | None = None
    enrichment_cache: SearchEnrichmentCache | None = None
    cache_budget: CacheBudget | None = None
    telemetry_ring: TelemetryRing | None = None
    db_pool_stats: Callable[[], dict[str, object]] = lambda: {}


@dataclass(frozen=True)
class ModuleDeps:
    """Узкие зависимости router-а модулей."""

    api_executor: Executor
    module_lifecycle: ModuleLifecycle


@dataclass(frozen=True)
class SearchDeps:
    """Узкие зависимости поискового router-а."""

    search_engine: SearchEngine
    search_suggestion_service: SearchSuggestionService | None
    tag_lookup_service: TagLookupService | None
    api_executor: Executor
    document_relation_service: IDocumentRelationService | None
    native_file_repository: INativeFileRepository | None
    event_bus: IEventBus | None
    enrichment_cache: SearchEnrichmentCache | None = None
    editable_file_repository: IEditableFileRepository | None = None


@dataclass(frozen=True)
class DocumentDeps:
    """Узкие зависимости документного router-а."""

    search_engine: SearchEngine
    scan_orchestrator: ScanOrchestrator
    api_executor: Executor
    scan_executor: Executor | None
    preview_executor: Executor | None
    rd_directory: str
    text_extractor: ITextExtractor | None
    word_index_cache: WordIndexCache | None
    highlights_service: HighlightsService | None
    render_cache: PageRenderCache | None
    document_relation_service: IDocumentRelationService | None
    document_set_export_service: IDocumentSetExportService | None
    native_file_repository: INativeFileRepository | None
    event_bus: IEventBus | None
    editable_file_repository: IEditableFileRepository | None = None
    render_semaphore: asyncio.Semaphore | None = None
    render_socket: str | None = None
    dwg_scene_service: IDwgSceneService | None = None
    dwg_asset_service: DwgAssetService | None = None
    dwg_mesh_extractor: IDwgMeshExtractor | None = None
    dwg_meta_extractor: IDwgMetaExtractor | None = None
    dwg_semaphore: asyncio.Semaphore | None = None
    plot_style_service: IPlotStyleService | None = None
    office_pdf_service: OfficePdfPreviewService | None = None


def get_context(request: Request) -> APIContext:
    """Возвращает APIContext из app.state или 503."""
    ctx = getattr(request.app.state, "api_context", None)
    if ctx is None:
        raise ApiError(status_code=503, detail="Приложение не инициализировано.")
    return ctx


CtxDep = Annotated[APIContext, Depends(get_context)]


def get_document_deps(ctx: APIContext = Depends(get_context)) -> DocumentDeps:
    """Собирает узкий контракт зависимостей документного router-а."""
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return DocumentDeps(
        search_engine=ctx.search_engine,
        scan_orchestrator=ctx.scan_orchestrator,
        api_executor=ctx.api_executor,
        scan_executor=ctx.scan_executor,
        preview_executor=ctx.preview_executor,
        rd_directory=ctx.rd_directory,
        text_extractor=ctx.text_extractor,
        word_index_cache=ctx.word_index_cache,
        highlights_service=ctx.highlights_service,
        render_cache=ctx.render_cache,
        document_relation_service=ctx.document_relation_service,
        document_set_export_service=ctx.document_set_export_service,
        native_file_repository=ctx.native_file_repository,
        editable_file_repository=ctx.editable_file_repository,
        event_bus=ctx.event_bus,
        render_semaphore=ctx.render_semaphore,
        render_socket=ctx.render_socket,
        dwg_scene_service=ctx.dwg_scene_service,
        dwg_asset_service=ctx.dwg_asset_service,
        dwg_mesh_extractor=ctx.dwg_mesh_extractor,
        dwg_meta_extractor=ctx.dwg_meta_extractor,
        dwg_semaphore=ctx.dwg_semaphore,
        plot_style_service=ctx.plot_style_service,
        office_pdf_service=getattr(ctx, "office_pdf_service", None),
    )


DocumentDepsDep = Annotated[DocumentDeps, Depends(get_document_deps)]


def get_search_deps(ctx: APIContext = Depends(get_context)) -> SearchDeps:
    """Собирает узкий контракт зависимостей поискового router-а."""
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return SearchDeps(
        search_engine=ctx.search_engine,
        search_suggestion_service=ctx.search_suggestion_service,
        tag_lookup_service=ctx.tag_lookup_service,
        api_executor=ctx.api_executor,
        document_relation_service=ctx.document_relation_service,
        native_file_repository=ctx.native_file_repository,
        editable_file_repository=ctx.editable_file_repository,
        event_bus=ctx.event_bus,
        enrichment_cache=ctx.search_enrichment_cache,
    )


SearchDepsDep = Annotated[SearchDeps, Depends(get_search_deps)]


def get_reference_deps(ctx: APIContext = Depends(get_context)) -> ReferenceDeps:
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return ReferenceDeps(
        api_executor=ctx.api_executor,
        reference_data_service=ctx.reference_data_service,
    )


ReferenceDepsDep = Annotated[ReferenceDeps, Depends(get_reference_deps)]


def get_index_deps(ctx: APIContext = Depends(get_context)) -> IndexDeps:
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return IndexDeps(
        api_executor=ctx.api_executor,
        scan_executor=ctx.scan_executor,
        scan_orchestrator=ctx.scan_orchestrator,
        rd_directory=ctx.rd_directory,
        event_bus=ctx.event_bus,
    )


IndexDepsDep = Annotated[IndexDeps, Depends(get_index_deps)]


def get_module_deps(ctx: APIContext = Depends(get_context)) -> ModuleDeps:
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return ModuleDeps(
        api_executor=ctx.api_executor,
        module_lifecycle=ctx.module_lifecycle,
    )


ModuleDepsDep = Annotated[ModuleDeps, Depends(get_module_deps)]


def get_system_deps(ctx: APIContext = Depends(get_context)) -> SystemDeps:
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return SystemDeps(
        api_executor=ctx.api_executor,
        scan_executor=ctx.scan_executor,
        scan_orchestrator=ctx.scan_orchestrator,
        search_engine=ctx.search_engine,
        config_path=ctx.config_path,
        tqr_registry_path=ctx.tqr_registry_path,
        rd_directory=ctx.rd_directory,
        rd_directory_setter=lambda value: setattr(ctx, "rd_directory", value),
        event_bus=ctx.event_bus,
        tag_lookup_service=ctx.tag_lookup_service,
        word_index_cache=ctx.word_index_cache,
        file_names_exporter=ctx.file_names_exporter,
        database_maintenance_service=ctx.database_maintenance_service,
        database_mode=ctx.database_mode,
        active_db_path=ctx.active_db_path,
        original_db_path=ctx.original_db_path,
        degraded_reason=ctx.degraded_reason,
        db_pool_stats=ctx.db_pool_stats,
        recovery_source=ctx.recovery_source,
        tqr_registry_importer=ctx.tqr_registry_importer,
        scan_error_repository=ctx.scan_error_repository,
        rb_doc_card_importer=ctx.rb_doc_card_importer,
        render_cache=ctx.render_cache,
        enrichment_cache=ctx.search_enrichment_cache,
        cache_budget=ctx.cache_budget,
        telemetry_ring=ctx.telemetry_ring,
    )


SystemDepsDep = Annotated[SystemDeps, Depends(get_system_deps)]


def get_scan_deps(ctx: APIContext = Depends(get_context)) -> ScanDeps:
    return ScanDeps(
        api_executor=ctx.api_executor,
        scan_executor=ctx.scan_executor,
        scan_orchestrator=ctx.scan_orchestrator,
        search_engine=ctx.search_engine,
        rd_directory=ctx.rd_directory,
        event_bus=ctx.event_bus,
        sse_event_bus=ctx.sse_event_bus,
        scan_error_repository=ctx.scan_error_repository,
        scan_metrics_repository=ctx.scan_metrics_repository,
        get_scan_task=ctx.get_scan_task,
        set_scan_task=lambda task: setattr(ctx, "_scan_task", task),
        scan_lock=ctx.scan_lock,
        scan_command_store=ctx.scan_command_store,
        scan_queue_enabled=ctx.scan_queue_enabled,
        scan_event_store=ctx.scan_event_store,
    )


ScanDepsDep = Annotated[ScanDeps, Depends(get_scan_deps)]


def get_page_deps(ctx: APIContext = Depends(get_context)) -> PageDeps:
    if ctx.api_executor is None:
        raise ApiError(status_code=503, detail="API executor не инициализирован.")
    return PageDeps(
        api_executor=ctx.api_executor,
        event_bus=ctx.event_bus,
        scan_orchestrator=ctx.scan_orchestrator,
        database_mode=ctx.database_mode,
        degraded_reason=ctx.degraded_reason,
    )


PageDepsDep = Annotated[PageDeps, Depends(get_page_deps)]


def get_auth_action_deps(ctx: APIContext = Depends(get_context)) -> AuthActionDeps:
    return AuthActionDeps(
        api_executor=ctx.api_executor,
        event_bus=ctx.event_bus,
    )


AuthActionDepsDep = Annotated[AuthActionDeps, Depends(get_auth_action_deps)]


class _EventBusContext(Protocol):
    @property
    def event_bus(self) -> IEventBus | None: ...


def require_event_bus(ctx: _EventBusContext) -> IEventBus:
    """Возвращает шину событий или 503."""
    if ctx.event_bus is None:
        raise ApiError(status_code=503, detail="Шина событий не инициализирована.")
    return ctx.event_bus
