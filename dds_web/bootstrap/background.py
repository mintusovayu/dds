"""Фоновые задачи startup/runtime."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import Executor

from dds_core.application.document_relation_service import DocumentRelationService
from dds_core.application.dwg_text_indexing_service import DwgTextIndexingService
from dds_core.application.scan_orchestrator import ScanOrchestrator
from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.domain import config as core_config
from dds_core.domain.maintenance import INativeFileService
from dds_core.domain.scan_event_store import IScanEventStore
from dds_web.auth import AuthService

_LOGGER = logging.getLogger(__name__)


async def native_refresh_task(
    native_service: INativeFileService,
    executor: Executor,
    dwg_text_indexer: DwgTextIndexingService | None = None,
) -> None:
    """Пересобирает native-связи при старте."""
    loop = asyncio.get_running_loop()
    try:
        stats = await loop.run_in_executor(executor, native_service.rebuild)
        print(
            "INFO:     Native-файлы проверены: "
            f"найдено={stats.get('native', 0)}, "
            f"сопоставлено={stats.get('matched', 0)}"
        )
        if dwg_text_indexer is not None:
            indexed = await loop.run_in_executor(
                executor, dwg_text_indexer.index_pending, 100
            )
            if indexed:
                print(f"INFO:     DWG text indexed: {indexed}")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        print(f"  ! Ошибка проверки native-файлов: {exc}")


async def tag_index_refresh_task(
    service: TagLookupService,
    executor: Executor,
) -> None:
    """Builds the tag index on first startup if it is empty."""
    loop = asyncio.get_running_loop()
    try:
        count = await loop.run_in_executor(executor, service.ensure_indexed)
        if count:
            print(f"INFO:     Индекс тегов построен: {count} записей")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        print(f"  ! Ошибка построения индекса тегов: {exc}")


async def secondary_recovery_task(
    orchestrator: ScanOrchestrator,
    executor: Executor,
) -> None:
    """Доводит вторичное заполнение после частичного/аварийного скана."""
    loop = asyncio.get_running_loop()
    try:
        required = await loop.run_in_executor(executor, orchestrator.secondary_recovery_required)
        if not required:
            return
        print("INFO:     Требуется вторичное заполнение после рестарта…")
        await loop.run_in_executor(executor, orchestrator.run_secondary_scans)
        print("INFO:     Вторичное заполнение после рестарта завершено")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        print(f"  ! Ошибка вторичного заполнения после рестарта: {exc}")


async def relation_refresh_loop(
    service: DocumentRelationService,
    executor: Executor,
) -> None:
    """Фоново обновляет family/связи для новых документов."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(core_config.RELATION_REFRESH_INTERVAL_SECONDS)
        try:
            pending = await loop.run_in_executor(executor, service.has_pending_documents)
            if not pending:
                continue
            await loop.run_in_executor(executor, service.refresh_incremental)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"  ! Ошибка фонового обновления связей: {exc}")


async def session_cleanup_loop(auth_service: AuthService, interval: float) -> None:
    """Периодически удаляет истёкшие сессии."""
    while True:
        try:
            await asyncio.sleep(interval)
            auth_service.cleanup_expired_sessions()
        except asyncio.CancelledError:
            break
        except Exception:
            _LOGGER.exception("Ошибка фоновой очистки истёкших сессий")


async def scan_event_cleanup_loop(
    store: IScanEventStore,
    interval_seconds: float,
    retention_seconds: float,
) -> None:
    """Периодически удаляет старые scan-события."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await asyncio.to_thread(store.delete_older_than, retention_seconds)
        except Exception:
            continue
