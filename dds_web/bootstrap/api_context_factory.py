"""Создание preview-сервисов и APIContext."""

from __future__ import annotations

import asyncio
import os
import tempfile
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path

from dds_core.application.cache_budget import CacheBudget
from dds_core.application.document_relation_service import DocumentRelationService
from dds_core.application.documents.office_pdf_preview_service import (
    OfficePdfPreviewService,
)
from dds_core.application.highlights_service import HighlightsService
from dds_core.application.render_cache import PageRenderCache
from dds_core.application.search_enrichment_cache import SearchEnrichmentCache
from dds_core.application.telemetry import TelemetryCollector, TelemetryRing
from dds_core.application.word_index_cache import WordIndexCache
from dds_core.domain import config as core_config
from dds_core.domain.event_bus import IEventBus
from dds_core.domain.scan_command_store import IScanCommandStore
from dds_core.domain.scan_event_store import IScanEventStore
from dds_core.infrastructure.libreoffice_converter import (
    LibreOfficeConverter,
    find_libreoffice_binary,
)
from dds_core.infrastructure.rb_doc_card_importer import RbDocCardImporter
from dds_core.infrastructure.sqlite_file_names_exporter import (
    SqliteFileNamesExporter,
)
from dds_core.infrastructure.tqr_registry_importer import TqrRegistryImporter
from dds_web.context import APIContext

from .components import ApplicationComponents


@dataclass(frozen=True)
class RuntimeContext:
    api_context: APIContext
    word_index_cache: WordIndexCache
    document_relation_service: DocumentRelationService
    telemetry_collector: TelemetryCollector


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def _create_office_pdf_service() -> OfficePdfPreviewService | None:
    """Create the optional LO-backed preview service without failing startup."""
    mode = os.environ.get("DDS_OFFICE_RENDERER", "auto").strip().lower()
    if mode == "native":
        return None
    binary = find_libreoffice_binary(os.environ.get("DDS_LIBREOFFICE_BIN"))
    if binary is None:
        return None
    cache_dir = Path(
        os.environ.get("DDS_OFFICE_CACHE_DIR", "")
        or Path(tempfile.gettempdir()) / "dds-office-cache"
    )
    try:
        converter = LibreOfficeConverter(
            binary,
            profile_root=os.environ.get("DDS_LIBREOFFICE_PROFILE_ROOT") or None,
            version=os.environ.get("DDS_LIBREOFFICE_VERSION", ""),
            command_timeout=float(
                os.environ.get(
                    "DDS_OFFICE_CONVERT_TIMEOUT",
                    str(core_config.OFFICE_CONVERT_TIMEOUT_SECONDS),
                )
            ),
        )
        return OfficePdfPreviewService(
            converter,
            cache_dir,
            temp_dir=os.environ.get("DDS_OFFICE_TMP_DIR") or None,
            max_cache_bytes=_env_int(
                "DDS_OFFICE_CACHE_MAX_MB",
                core_config.OFFICE_CACHE_MAX_BYTES // (1024 * 1024),
            )
            * 1024
            * 1024,
            max_pages=_env_int("DDS_OFFICE_MAX_PAGES", core_config.OFFICE_MAX_PAGES),
            timeout=float(
                os.environ.get(
                    "DDS_OFFICE_CONVERT_TIMEOUT",
                    str(core_config.OFFICE_CONVERT_TIMEOUT_SECONDS),
                )
            ),
            concurrency=_env_int(
                "DDS_OFFICE_CONVERT_CONCURRENCY",
                core_config.OFFICE_CONVERT_CONCURRENCY,
            ),
            queue_timeout=float(
                os.environ.get(
                    "DDS_OFFICE_QUEUE_TIMEOUT",
                    str(core_config.OFFICE_QUEUE_TIMEOUT_SECONDS),
                )
            ),
        )
    except (OSError, ValueError, RuntimeError):
        return None


def create_api_context(
    *,
    config_path: str,
    components: ApplicationComponents,
    event_bus: IEventBus,
    api_executor: Executor,
    scan_executor: Executor,
    preview_executor: Executor,
    sse_event_bus: IEventBus | None = None,
    scan_command_store: IScanCommandStore | None = None,
    scan_queue_enabled: bool = False,
    scan_event_store: IScanEventStore | None = None,
    render_socket: str | None = None,
    original_db_path: str,
    db_override: str | None,
    degraded_reason: str,
    recovery_source: str,
) -> RuntimeContext:
    cache_budget = CacheBudget(name="preview")
    telemetry_ring = TelemetryRing()
    telemetry_collector = TelemetryCollector(event_bus, telemetry_ring)
    render_cache = PageRenderCache(
        max_entries=core_config.RENDER_CACHE_ENTRIES,
        max_bytes=core_config.RENDER_CACHE_MAX_BYTES,
        budget=cache_budget,
    )
    file_names_exporter = SqliteFileNamesExporter(components.db)
    tqr_registry_importer = TqrRegistryImporter(components.db)
    rb_doc_card_importer = RbDocCardImporter(components.db)
    document_relation_service = components.document_relation_service
    highlights_service = HighlightsService()
    word_index_cache = WordIndexCache(
        max_size=core_config.WORD_INDEX_CACHE_SIZE,
        budget=cache_budget,
    )
    print("INFO:     Сервисы предпросмотра документа созданы")

    api_context = APIContext(
        search_engine=components.search_engine,
        search_suggestion_service=components.search_suggestion_service,
        tag_lookup_service=components.tag_lookup_service,
        scan_orchestrator=components.scan_orchestrator,
        module_lifecycle=components.module_lifecycle,
        rd_directory=components.rd_directory,
        config_path=config_path,
        tqr_registry_path=components.tqr_registry_path,
        tqr_registry_importer=tqr_registry_importer.import_file,
        event_bus=event_bus,
        api_executor=api_executor,
        scan_executor=scan_executor,
        preview_executor=preview_executor,
        reference_data_service=components.reference_data_service,
        text_extractor=components.text_extractor,
        word_index_cache=word_index_cache,
        highlights_service=highlights_service,
        render_cache=render_cache,
        document_relation_service=document_relation_service,
        document_set_export_service=components.document_set_export_service,
        native_file_repository=components.native_file_repository,
        editable_file_repository=components.editable_file_repository,
        database_maintenance_service=components.database_maintenance_service,
        database_mode="recovery" if db_override else "normal",
        db_pool_stats=components.db.get_pool_stats,
        active_db_path=components.db.get_db_path(),
        original_db_path=original_db_path,
        degraded_reason=degraded_reason,
        recovery_source=recovery_source,
        file_names_exporter=file_names_exporter,
        scan_error_repository=components.scan_error_repository,
        scan_metrics_repository=components.scan_metrics_repository,
        render_semaphore=asyncio.Semaphore(core_config.RENDER_MAX_CONCURRENCY),
        sse_event_bus=sse_event_bus,
        scan_command_store=scan_command_store,
        scan_queue_enabled=scan_queue_enabled,
        scan_event_store=scan_event_store,
        render_socket=render_socket,
        cache_budget=cache_budget,
        telemetry_ring=telemetry_ring,
        telemetry_collector=telemetry_collector,
        search_enrichment_cache=SearchEnrichmentCache(
            max_entries=core_config.SEARCH_ENRICHMENT_CACHE_SIZE,
            ttl_seconds=core_config.SEARCH_ENRICHMENT_CACHE_TTL_SECONDS,
        ),
        rb_doc_card_importer=rb_doc_card_importer,
        dwg_scene_service=(
            components.dwg_components.scene_service
            if components.dwg_components is not None
            else None
        ),
        dwg_asset_service=(
            components.dwg_components.asset_service
            if components.dwg_components is not None
            else None
        ),
        dwg_mesh_extractor=(
            components.dwg_components.mesh_extractor
            if components.dwg_components is not None
            else None
        ),
        dwg_meta_extractor=(
            components.dwg_components.meta_extractor
            if components.dwg_components is not None
            else None
        ),
        dwg_semaphore=asyncio.Semaphore(2),
        plot_style_service=(
            components.dwg_components.plot_style_service
            if components.dwg_components is not None
            else None
        ),
        office_pdf_service=_create_office_pdf_service(),
    )
    return RuntimeContext(
        api_context, word_index_cache, document_relation_service, telemetry_collector
    )
