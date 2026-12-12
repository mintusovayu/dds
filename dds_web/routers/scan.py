"""Маршруты сканирования."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from dds_core.domain import config as core_config
from dds_core.domain.event_bus import IEventBus
from dds_core.domain.events import (
    BackgroundTaskFailed,
    DatabaseError,
    DatabaseQuerySlow,
    EventStreamGap,
    FileProcessingFailed,
    ModuleError,
    OperationTimedOut,
    PdfTextlessDetected,
    ScanCancelled,
    ScanCancelRequested,
    ScanCompleted,
    ScanProgressUpdated,
    ScanSecondaryCompleted,
    ScanSecondaryProgressUpdated,
    ScanSecondaryStarted,
    ScanStarted,
)
from dds_core.domain.models import ScanStatus
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from ..api_errors import ApiError
from ..auth import AdminSessionDep
from ..context import ScanDeps, ScanDepsDep
from ..scan_admin import scan_admin
from ..schemas.scan import (
    ScanDeleteErrorsResponse,
    ScanErrorCount,
    ScanErrorItem,
    ScanErrorsResponse,
    ScanErrorStatsResponse,
    ScanMessageResponse,
    ScanMetricItem,
    ScanMetricsResponse,
    ScanRefreshMetadataResponse,
    ScanStartResponse,
    ScanStatusResponse,
)

_logger = logging.getLogger("dds.scan_api")

router = APIRouter()


def _on_scan_done(
    deps: ScanDeps,
) -> Callable[[asyncio.Future[Any]], None]:
    """Возвращает callback завершения задачи сканирования.

    Фабрика callback'а для ``asyncio.Task.add_done_callback``.
    Возвращаемая функция проверяет, что завершилась именно
    текущая задача контекста (а не устаревшая), сбрасывает
    ссылку ``deps.get_scan_task()`` и извлекает исключение (если было),
    чтобы asyncio не логировал его как «необработанное».

    Args:
        deps: Узкие зависимости router-а.

    Returns:
        Callable, совместимый с ``add_done_callback``: принимает
        завершившийся :class:`asyncio.Future`, не возвращает
        значимого значения.
    """

    def _callback(task: asyncio.Future[Any]) -> None:
        if deps.get_scan_task() is not task:
            return
        deps.set_scan_task(None)
        deps.search_engine.invalidate_search_cache()
        if task.cancelled():
            return
        # Извлечение исключения подавляет вывод «Task exception was
        # never retrieved» в логах asyncio. Обработка ошибки — в
        # самом корутине _scan_coroutine (публикация событий).
        _ = task.exception()

    return _callback


@router.get("/scan/status", response_model=ScanStatusResponse)
async def get_scan_status(
    *,
    deps: ScanDepsDep,
) -> ScanStatusResponse:
    """Возвращает статус текущего или последнего сканирования."""
    # get_scan_status / secondary_recovery_required читают БД и могут
    # быть небесплатными на большой базе. Выполняем их в api_executor,
    # чтобы десятки одновременных polling не блокировали event loop.
    loop = asyncio.get_running_loop()

    async def _call(fn: Callable[[], Any]) -> Any:
        if deps.api_executor is None:
            return fn()
        return await loop.run_in_executor(deps.api_executor, fn)

    progress = await _call(deps.scan_orchestrator.get_scan_status)
    documents = await _call(
        lambda: getattr(scan_admin(deps.scan_orchestrator), "get_document_count", lambda: 0)()
    )
    index_refresh_running = bool(
        getattr(scan_admin(deps.scan_orchestrator), "is_index_refreshing", lambda: False)()
    )
    try:
        secondary_pending = bool(
            await _call(
                getattr(
                    deps.scan_orchestrator,
                    "secondary_recovery_required",
                    lambda: False,
                )
            )
        )
    except Exception:
        secondary_pending = False
    return ScanStatusResponse(
        phase=progress.phase.value,
        secondary_pending=secondary_pending,
        status=progress.status.value,
        documents=int(documents or 0),
        index_refresh_running=index_refresh_running,
        total_files=progress.total_files,
        processed_files=progress.processed_files,
        current_file=progress.current_file,
        progress_percent=progress.progress_percent,
        indexed_files=progress.indexed_files,
        duplicate_files=progress.duplicate_files,
        skipped_files=progress.skipped_files,
        error_files=progress.error_files,
        stage=progress.stage,
        elapsed_seconds=progress.elapsed_seconds,
        rate_files_per_second=progress.rate_files_per_second,
        eta_seconds=progress.eta_seconds,
    )


@router.post("/scan/start", response_model=ScanStartResponse)
async def start_scan(
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
) -> ScanStartResponse:
    """Запускает сканирование каталога РД."""
    _ = session
    current_task = deps.get_scan_task()
    if current_task is not None and not current_task.done():
        raise ApiError(status_code=409, detail="Сканирование уже выполняется.")
    orchestrator = deps.scan_orchestrator
    if orchestrator is not None and bool(
        getattr(scan_admin(orchestrator), "is_index_refreshing", lambda: False)()
    ):
        raise ApiError(
            status_code=409,
            detail="Идёт обновление состояния индекса. Дождитесь завершения.",
        )

    if deps.scan_queue_enabled and deps.scan_command_store is not None:
        loop = asyncio.get_running_loop()
        current_status = await loop.run_in_executor(
            deps.api_executor,
            deps.scan_orchestrator.get_scan_status,
        )
        if current_status.status.value == "running":
            raise ApiError(
                status_code=409,
                detail="Сканирование уже выполняется.",
            )
        command_id = deps.scan_command_store.enqueue("start")
        return ScanStartResponse(
            task_id=f"command-{command_id}",
            message="Сканирование поставлено в очередь.",
        )

    async with deps.scan_lock:
        current_task = deps.get_scan_task()
        if current_task is not None and not current_task.done():
            raise ApiError(
                status_code=409,
                detail="Сканирование уже выполняется.",
            )

        loop = asyncio.get_running_loop()
        current_status = await loop.run_in_executor(
            deps.api_executor,
            deps.scan_orchestrator.get_scan_status,
        )
        if current_status.status.value == "running":
            raise ApiError(
                status_code=409,
                detail="Сканирование уже выполняется.",
            )

        correlation_id = str(uuid.uuid4())

        async def _scan_coroutine() -> None:
            try:
                progress = await deps.scan_orchestrator.run_primary_scan(
                    deps.rd_directory,
                    correlation_id=correlation_id,
                )
            except asyncio.CancelledError:
                return
            except Exception:
                _logger.exception("Primary scan task failed")
                bus = deps.event_bus or deps.sse_event_bus
                if bus is not None:
                    bus.publish(
                        ScanCompleted(
                            scan_id=0,
                            status="error",
                            phase="primary",
                            error_files=0,
                        )
                    )
                return

            if progress.status in (
                ScanStatus.COMPLETED,
                ScanStatus.COMPLETED_WITH_ERRORS,
            ):
                scan_loop = asyncio.get_running_loop()
                await scan_loop.run_in_executor(
                    deps.scan_executor,
                    deps.scan_orchestrator.run_secondary_scans,
                )

        task: asyncio.Task[None] = asyncio.create_task(_scan_coroutine())
        deps.set_scan_task(task)
        task.add_done_callback(_on_scan_done(deps))
        deps.search_engine.invalidate_search_cache()
        task_id = str(uuid.uuid4())

    return ScanStartResponse(
        task_id=task_id,
        message="Сканирование запущено.",
    )


@router.post("/scan/cancel", response_model=ScanMessageResponse)
async def cancel_scan(
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
) -> ScanMessageResponse:
    """Отменяет текущее сканирование."""
    _ = session
    if deps.scan_queue_enabled and deps.scan_command_store is not None:
        command_id = deps.scan_command_store.enqueue("cancel")
        return ScanMessageResponse(message=f"Отмена поставлена в очередь (command-{command_id}).")

    task = deps.get_scan_task()
    if task is None or task.done():
        raise ApiError(
            status_code=409,
            detail="Нет активного сканирования для отмены.",
        )

    # Cooperative cancellation only: the pipeline stops after the
    # current file/batch and drains its writers. A hard task.cancel()
    # can leave in-flight index writes running after the API already
    # reports the scan as finished.
    deps.scan_orchestrator.cancel_scan()

    return ScanMessageResponse(message="Отмена сканирования запрошена.")


@router.post("/scan/refresh-metadata", response_model=ScanRefreshMetadataResponse)
async def refresh_document_metadata(
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
) -> ScanRefreshMetadataResponse:
    """Запускает повторное обновление метаданных документов."""
    _ = session
    loop = asyncio.get_running_loop()
    try:
        count = await loop.run_in_executor(
            deps.scan_executor,
            deps.scan_orchestrator.refresh_document_metadata,
        )
    except Exception as e:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка обновления метаданных: {e}",
        ) from e

    return ScanRefreshMetadataResponse(
        message="Метаданные документов обновлены.",
        processed=count,
    )


# ----------------------------------------------------------------------
# Отчёт об ошибках сканирования (ADR-009)
# ----------------------------------------------------------------------


@router.get("/scan/errors/stats", response_model=ScanErrorStatsResponse)
async def get_scan_error_stats(
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
) -> ScanErrorStatsResponse:
    """Возвращает статистику отчёта об ошибках (только администратор).

    Returns:
        Словарь с ключами ``rows_total``, ``scans_total``,
        ``size_bytes`` и ``scans`` — списком
        ``{"scan_id": int, "errors": int}`` (по убыванию ``scan_id``).
    """
    _ = session
    repository = deps.scan_error_repository
    if repository is None:
        raise ApiError(status_code=503, detail="Отчёт об ошибках недоступен.")

    loop = asyncio.get_running_loop()
    try:
        stats, counts = await loop.run_in_executor(
            deps.api_executor,
            lambda: (repository.get_stats(), repository.get_scan_counts()),
        )
    except Exception as e:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка чтения отчёта об ошибках: {e}",
        ) from e

    return ScanErrorStatsResponse(
        rows_total=int(stats.get("rows_total", 0)),
        scans_total=int(stats.get("scans_total", 0)),
        size_bytes=int(stats.get("size_bytes", 0)),
        scans=[
            ScanErrorCount(scan_id=scan_id, errors=count)
            for scan_id, count in sorted(counts.items(), reverse=True)
        ],
    )


@router.get("/scan/{scan_id}/errors", response_model=ScanErrorsResponse)
async def list_scan_errors(
    scan_id: int,
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> ScanErrorsResponse:
    """Возвращает ошибки сканирования постранично (только администратор).

    Args:
        scan_id: Идентификатор сканирования.
        limit: Максимальное число записей (1..1000).
        offset: Смещение.

    Returns:
        Словарь ``{"scan_id", "total", "errors"}``; каждая ошибка —
        ``{"error_id", "doc_id", "file_path", "stage", "error_code",
        "message", "occurred_at"}``.
    """
    _ = session
    repository = deps.scan_error_repository
    if repository is None:
        raise ApiError(status_code=503, detail="Отчёт об ошибках недоступен.")

    def _load() -> tuple[list, int]:
        return (
            repository.list_by_scan(scan_id, limit, offset),
            repository.count_by_scan(scan_id),
        )

    loop = asyncio.get_running_loop()
    try:
        errors, total = await loop.run_in_executor(deps.api_executor, _load)
    except Exception as e:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка чтения отчёта об ошибках: {e}",
        ) from e

    return ScanErrorsResponse(
        scan_id=scan_id,
        total=total,
        errors=[
            ScanErrorItem(
                error_id=error.error_id,
                doc_id=error.doc_id,
                file_path=error.file_path,
                stage=error.stage,
                error_code=error.error_code.value,
                message=error.message,
                occurred_at=error.occurred_at,
            )
            for error in errors
        ],
    )


@router.delete("/scan/{scan_id}/errors", response_model=ScanDeleteErrorsResponse)
async def delete_scan_errors(
    scan_id: int,
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
) -> ScanDeleteErrorsResponse:
    """Удаляет ошибки сканирования (только администратор).

    Args:
        scan_id: Идентификатор сканирования.

    Returns:
        Словарь ``{"scan_id", "deleted"}``.
    """
    _ = session
    repository = deps.scan_error_repository
    if repository is None:
        raise ApiError(status_code=503, detail="Отчёт об ошибках недоступен.")

    loop = asyncio.get_running_loop()
    try:
        deleted = await loop.run_in_executor(
            deps.api_executor,
            repository.delete_by_scan,
            scan_id,
        )
    except Exception as e:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка удаления отчёта об ошибках: {e}",
        ) from e

    return ScanDeleteErrorsResponse(scan_id=scan_id, deleted=deleted)


@router.get("/scan/{scan_id}/metrics", response_model=ScanMetricsResponse)
async def list_scan_metrics(
    scan_id: int,
    *,
    deps: ScanDepsDep,
    session: AdminSessionDep,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> ScanMetricsResponse:
    """Возвращает метрики сканирования (только администратор).

    Args:
        scan_id: Идентификатор сканирования.
        limit: Максимум записей.
        offset: Смещение.

    Returns:
        Словарь ``{"scan_id", "total", "metrics"}``. Каждая метрика:
        ``{"metric_id", "scan_id", "stage", "duration_ms", "files",
        "errors", "bytes", "avg_file_ms", "p50_file_ms",
        "p95_file_ms", "details", "created_at"}``.
    """
    _ = session
    repository = deps.scan_metrics_repository
    if repository is None:
        raise ApiError(status_code=503, detail="Метрики сканирования недоступны.")

    def _load() -> tuple[list, int]:
        return (
            repository.list_by_scan(scan_id, limit, offset),
            repository.count_by_scan(scan_id),
        )

    loop = asyncio.get_running_loop()
    try:
        metrics, total = await loop.run_in_executor(deps.api_executor, _load)
    except Exception as e:
        raise ApiError(
            status_code=500,
            detail=f"Ошибка чтения метрик сканирования: {e}",
        ) from e

    return ScanMetricsResponse(
        scan_id=scan_id,
        total=total,
        metrics=[
            ScanMetricItem(
                metric_id=metric.metric_id,
                scan_id=metric.scan_id,
                stage=metric.stage,
                duration_ms=metric.duration_ms,
                files=metric.files,
                errors=metric.errors,
                bytes=metric.bytes,
                avg_file_ms=metric.avg_file_ms,
                p50_file_ms=metric.p50_file_ms,
                p95_file_ms=metric.p95_file_ms,
                p99_file_ms=metric.p99_file_ms,
                max_file_ms=metric.max_file_ms,
                processed_files=metric.processed_files,
                indexed_files=metric.indexed_files,
                skipped_files=metric.skipped_files,
                duplicate_files=metric.duplicate_files,
                bytes_read=metric.bytes_read,
                bytes_written=metric.bytes_written,
                config=metric.config,
                details=metric.details,
                created_at=metric.created_at,
            )
            for metric in metrics
        ],
    )


# ----------------------------------------------------------------------
# Прогресс сканирования (SSE через события)
# ----------------------------------------------------------------------


@router.get("/scan/progress")
async def scan_progress_sse(
    request: Request,
    *,
    deps: ScanDepsDep,
    last_event_id: str | None = Query(None, alias="lastEventId"),
) -> StreamingResponse:
    """Возвращает прогресс сканирования через SSE (Server-Sent Events).

    Подписывается на события первичного и вторичного сканирования:
    ``scan.progress``, ``scan.completed``, ``scan.secondary.started``,
    ``scan.secondary.progress``, ``scan.secondary.completed``.

    После отправки начального состояния проверяется наличие активной
    задачи сканирования. Если задача отсутствует или завершена,
    поток закрывается, не оставляя открытых соединений.

    Примечание по ``event_bus``:
        В отличие от большинства обработчиков, SSE-поток **не
        использует** :func:`_require_event_bus`: если шина не
        инициализирована, клиент получает пустой поток (одно
        событие ``{}`` и закрытие), а не 503. Это осознанное
        решение: SSE — длительное соединение, и 503 после
        установки соединения бесполезен для клиента.
    """
    # Захват шины в локальную переменную до создания замыкания:
    # mypy не сохраняет narrowing ``deps.event_bus`` внутри
    # вложенной корутины, но локальная переменная имеет явный тип.
    event_bus: IEventBus | None = deps.sse_event_bus or deps.event_bus

    async def event_generator() -> AsyncIterator[str]:
        if event_bus is None:
            yield (
                'data: {"event":"scan.error","status":"error",'
                '"message":"event bus unavailable"}\n\n'
            )
            return

        # Подписка ДО initial snapshot: иначе события между снимком
        # и subscribe теряются.
        subscription = event_bus.subscribe(
            event_types={
                "scan.started",
                "scan.progress",
                "scan.completed",
                "scan.cancel_requested",
                "scan.cancelled",
                "scan.secondary.started",
                "scan.secondary.progress",
                "scan.secondary.completed",
                "file.processing_failed",
                "background_task.failed",
                "db.error",
                "db.query_slow",
                "operation.timed_out",
                "module.error",
                "event.gap",
            },
            max_queue_size=100,
        )
        try:
            scan_task = deps.get_scan_task()
            # Во время активного сканирования статус находится
            # в in-memory pipeline; не занимаем api_executor
            # отдельной задачей на каждое SSE-подключение.
            if scan_task is not None and not scan_task.done():
                progress = deps.scan_orchestrator.get_scan_status()
            else:
                loop = asyncio.get_running_loop()
                progress = await loop.run_in_executor(
                    deps.api_executor,
                    deps.scan_orchestrator.get_scan_status,
                )
            initial_data = json.dumps(
                {
                    "event": "scan.snapshot",
                    "scan_id": 0,
                    "phase": progress.phase.value,
                    "processed_files": progress.processed_files,
                    "total_files": progress.total_files,
                    "current_file": progress.current_file,
                    "status": progress.status.value,
                    "progress_percent": progress.progress_percent,
                    "indexed_files": progress.indexed_files,
                    "duplicate_files": progress.duplicate_files,
                    "skipped_files": progress.skipped_files,
                    "error_files": progress.error_files,
                    "stage": progress.stage,
                    "elapsed_seconds": progress.elapsed_seconds,
                    "rate_files_per_second": progress.rate_files_per_second,
                    "eta_seconds": progress.eta_seconds,
                }
            )
            yield f"data: {initial_data}\n\n"

            last_sent = 0
            headers = getattr(request, "headers", {})
            last_event_header = str(headers.get("Last-Event-ID", "") or "").strip()
            if not last_event_header and last_event_id:
                last_event_header = str(last_event_id).strip()
            store = deps.scan_event_store
            if store is not None and last_event_header.isdigit():
                cursor = int(last_event_header)
                replayed = 0
                while replayed < 5000:
                    try:
                        replay_rows = await asyncio.get_running_loop().run_in_executor(
                            deps.api_executor,
                            store.fetch_after,
                            cursor,
                            500,
                        )
                    except Exception:
                        replay_rows = []
                    if not replay_rows:
                        break
                    for event_id, event_type, payload in replay_rows:
                        replay_payload = dict(payload)
                        replay_payload["event"] = event_type
                        replay_payload["event_id"] = int(event_id)
                        yield (
                            f"id: {int(event_id)}\n"
                            f"data: {json.dumps(replay_payload, ensure_ascii=False)}\n\n"
                        )
                        cursor = int(event_id)
                        last_sent = int(event_id)
                        replayed += 1
                    if len(replay_rows) < 500:
                        break
                if replayed >= 5000:
                    yield (
                        'data: {"event":"gap","dropped":5000,"message":"replay limit exceeded"}\n\n'
                    )

            if scan_task is not None and scan_task.done():
                return
            if scan_task is None and progress.status.value != "running":
                # No live task and a terminal persistent state: the snapshot
                # is the terminal message. Do not keep an idle stream open.
                return
            # Keep idle streams open with heartbeats: otherwise EventSource
            # treats the clean EOF as an error and reconnects up to 5 times.

            app_state = getattr(getattr(request, "app", None), "state", None)
            shutdown_event = getattr(app_state, "shutdown_event", None)
            while True:
                if shutdown_event is not None and shutdown_event.is_set():
                    break
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(
                        subscription.get(),
                        timeout=core_config.OPERATION_TIMEOUTS["sse.subscription_wait"],
                    )
                except TimeoutError:
                    yield 'data: {"heartbeat": true}\n\n'
                    continue

                if isinstance(event, EventStreamGap):
                    data = json.dumps(
                        {
                            "event": "gap",
                            "dropped": event.dropped,
                            "from_seq": event.from_seq,
                            "to_seq": event.to_seq,
                        }
                    )
                elif isinstance(
                    event,
                    (
                        FileProcessingFailed,
                        BackgroundTaskFailed,
                        DatabaseError,
                        DatabaseQuerySlow,
                        OperationTimedOut,
                        ModuleError,
                        PdfTextlessDetected,
                    ),
                ):
                    if isinstance(event, FileProcessingFailed):
                        message = event.file_path or event.error_message
                    elif isinstance(event, BackgroundTaskFailed):
                        message = event.task or event.error_message
                    elif isinstance(event, PdfTextlessDetected):
                        message = f"{event.file_path}: нет текстового слоя" + (
                            f" ({event.annotation_count} аннотаций)"
                            if event.has_annotations
                            else ""
                        )
                    elif isinstance(event, OperationTimedOut):
                        message = f"{event.operation}: таймаут"
                    elif isinstance(event, DatabaseQuerySlow):
                        message = "медленный запрос к БД"
                    else:
                        message = event.error_message or "ошибка"
                    data = json.dumps(
                        {
                            "event": "warning",
                            "message": message,
                            "severity": (
                                "error"
                                if isinstance(
                                    event,
                                    (
                                        FileProcessingFailed,
                                        BackgroundTaskFailed,
                                        DatabaseError,
                                    ),
                                )
                                else "warning"
                            ),
                        },
                        ensure_ascii=False,
                    )
                elif isinstance(event, ScanStarted):
                    data = json.dumps(
                        {
                            "event": "scan.started",
                            "scan_id": event.scan_id,
                            "phase": event.phase,
                            "status": "running",
                            "stage": "started",
                            "rd_directory": event.rd_directory,
                        }
                    )
                elif isinstance(event, ScanProgressUpdated):
                    data = json.dumps(
                        {
                            "event": "scan.progress",
                            "scan_id": event.scan_id,
                            "phase": event.phase,
                            "processed_files": event.processed_files,
                            "total_files": event.total_files,
                            "current_file": event.current_file,
                            "status": event.status,
                            "progress_percent": (
                                (event.processed_files / event.total_files * 100)
                                if event.total_files > 0
                                else 0.0
                            ),
                            "indexed_files": event.indexed_files,
                            "duplicate_files": event.duplicate_files,
                            "skipped_files": event.skipped_files,
                            "error_files": event.error_files,
                            "stage": event.stage,
                            "elapsed_seconds": event.elapsed_seconds,
                            "rate_files_per_second": event.rate_files_per_second,
                            "eta_seconds": event.eta_seconds,
                        }
                    )
                elif isinstance(event, ScanCancelRequested):
                    data = json.dumps(
                        {
                            "event": "scan.cancel_requested",
                            "scan_id": event.scan_id,
                            "phase": "primary",
                            "status": "cancelling",
                            "stage": "cancel_requested",
                        }
                    )
                elif isinstance(event, ScanCancelled):
                    data = json.dumps(
                        {
                            "event": "scan.cancelled",
                            "scan_id": event.scan_id,
                            "phase": "primary",
                            "status": "cancelled",
                            "stage": "cancelled",
                        }
                    )
                elif isinstance(event, ScanCompleted):
                    data = json.dumps(
                        {
                            "event": "scan.completed",
                            "scan_id": event.scan_id,
                            "phase": event.phase,
                            "status": event.status,
                            "processed_files": event.processed_files,
                            "total_files": event.total_files,
                            "indexed_files": event.indexed_files,
                            "duplicate_files": event.duplicate_files,
                            "skipped_files": event.skipped_files,
                            "error_files": event.error_files,
                            "elapsed_seconds": event.elapsed_seconds,
                        }
                    )
                elif isinstance(event, ScanSecondaryStarted):
                    data = json.dumps(
                        {
                            "event": "scan.secondary.started",
                            "scan_id": event.scan_id,
                            "phase": "secondary",
                            "status": "running",
                            "stage": "started",
                            "rd_directory": event.rd_directory,
                        }
                    )
                elif isinstance(event, ScanSecondaryProgressUpdated):
                    data = json.dumps(
                        {
                            "event": "scan.secondary.progress",
                            "scan_id": event.scan_id,
                            "phase": "secondary",
                            "status": "running",
                            "stage": event.stage,
                            "processed_documents": event.processed_documents,
                            "total_documents": event.total_documents,
                            "module_name": event.module_name,
                            "progress_percent": event.progress_percent,
                        }
                    )
                elif isinstance(event, ScanSecondaryCompleted):
                    data = json.dumps(
                        {
                            "event": "scan.secondary.completed",
                            "scan_id": event.scan_id,
                            "phase": "secondary",
                            "status": event.status,
                            "stage": "completed",
                            "processed_documents": event.processed_documents,
                            "total_documents": event.total_documents,
                            "errors": event.errors,
                        }
                    )
                else:
                    data = json.dumps(event.to_dict())
                event_id = int(getattr(event, "event_id", 0) or 0)
                if event_id and event_id <= last_sent:
                    continue
                if event_id:
                    last_sent = event_id
                    yield f"id: {event_id}\ndata: {data}\n\n"
                else:
                    yield f"data: {data}\n\n"

                if isinstance(event, ScanCancelled):
                    break
                if isinstance(event, ScanSecondaryCompleted):
                    break
                if isinstance(event, ScanCompleted) and event.status != "completed":
                    break
        finally:
            subscription.unsubscribe()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
