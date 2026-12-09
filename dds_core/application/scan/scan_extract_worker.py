"""Worker формирования планов индексации и буферной записи."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from ...domain import config
from ...domain.event_bus import IEventBus
from ...domain.events import FileProcessingFailed, PdfTextlessDetected, ScanBatchLost
from ...domain.index_plan import DocumentIndexPlan
from ...domain.models import ScanError, ScanErrorCode
from ..progress_tracker import ScanProgressTracker
from .scan_accounting import ScanAccounting
from .scan_batch_writer import ScanBatchWriter
from .scan_buffer_loss import BufferLossHandler
from .scan_error_recorder import ScanErrorRecorder
from .scan_extract import ExtractPlanProcessor
from .scan_queue import QueueSentinel, wait_task_or_cancel
from .scan_tasks import FileTask

_logger = logging.getLogger("dds.scan_pipeline")


class ExtractWorker:
    """Один worker: план → буфер → batch write."""

    def __init__(
        self,
        queue: asyncio.Queue[Any],
        cancel_event: asyncio.Event | None,
        scan_id: int,
        correlation_id: str,
        tracker: ScanProgressTracker,
        event_bus: IEventBus,
        accounting: ScanAccounting,
        error_recorder: ScanErrorRecorder,
        plan_processor: ExtractPlanProcessor,
        batch_writer: ScanBatchWriter,
        buffer_loss: BufferLossHandler,
    ) -> None:
        self._queue = queue
        self._cancel_event = cancel_event
        self._scan_id = scan_id
        self._correlation_id = correlation_id
        self._tracker = tracker
        self._event_bus = event_bus
        self._accounting = accounting
        self._error_recorder = error_recorder
        self._plan_processor = plan_processor
        self._batch_writer = batch_writer
        self._buffer_loss = buffer_loss

    async def _record_error(
        self,
        *,
        file_path: str,
        stage: str,
        error_code: ScanErrorCode,
        message: str = "",
        doc_id: str | None = None,
        page_number: int | None = None,
        error_type: str = "",
        duration_ms: float = 0.0,
        file_size: int = 0,
    ) -> None:
        await self._error_recorder.record_one(
            self._scan_id,
            file_path,
            stage,
            error_code,
            message,
            doc_id,
            page_number=page_number,
            error_type=error_type,
            duration_ms=duration_ms,
            file_size=file_size,
        )

    async def run(self) -> None:
        plan_buffer: list[DocumentIndexPlan] = []

        async def flush_buffer() -> bool:
            if not plan_buffer:
                return True
            plans = list(plan_buffer)
            outcome = await self._batch_writer.write(plans)
            self._accounting.write_durations_ms.append(outcome.duration_ms)
            if outcome.lost:
                self._event_bus.publish(
                    ScanBatchLost(
                        correlation_id=self._correlation_id,
                        source="ScanPipeline",
                        stage="writing",
                        scan_id=self._scan_id,
                        batch_size=len(plans),
                        duration_ms=outcome.duration_ms,
                        error_type=(
                            "TimeoutError" if "Timeout" in outcome.error else "BatchWriteError"
                        ),
                        error_message=outcome.error,
                    )
                )
                await self._buffer_loss.handle(plans, outcome.error, outcome.duration_ms)
                plan_buffer.clear()
                return False

            self._accounting.write_success += outcome.success
            self._accounting.write_failed += outcome.failed
            if outcome.success:
                self._accounting.write_bytes += sum(plan.file_size for plan in plans)
            plan_buffer.clear()
            self._tracker.record_extract_result(outcome.success, outcome.failed)
            if outcome.failed:
                await self._record_error(
                    file_path="",
                    stage="writing",
                    error_code=ScanErrorCode.WRITE_ERROR,
                    message=f"{outcome.failed} планов не записано",
                )
            return True

        while True:
            item = await wait_task_or_cancel(self._queue, self._cancel_event)
            if item is None:
                break
            if isinstance(item, QueueSentinel):
                self._queue.task_done()
                break

            task: FileTask = item
            file_started = time.monotonic()
            self._accounting.extract_attempted += 1
            if task.enqueued_at:
                self._accounting.queue_wait_ms.append(
                    max(0.0, (time.monotonic() - task.enqueued_at) * 1000)
                )

            outcome = await self._plan_processor.build(
                doc_id=task.doc_id,
                relative_path=task.relative_path,
                file_hash=task.file_hash,
                file_size=task.file_size,
                last_modified=task.last_modified,
                abs_file_path=task.abs_file_path,
                file_bytes=task.file_bytes,
            )
            if outcome.process_overhead_ms is not None:
                self._accounting.process_overhead_ms.append(outcome.process_overhead_ms)
            if outcome.timed_out:
                self._tracker.record_stuck_process()
                self._tracker.record_extract_result(0, 1, task.relative_path)
                await self._record_error(
                    file_path=task.relative_path,
                    stage="indexing",
                    error_code=ScanErrorCode.TIMEOUT,
                    message="Превышен таймаут извлечения",
                    doc_id=task.doc_id or None,
                    error_type="TimeoutError",
                    duration_ms=(time.monotonic() - file_started) * 1000,
                    file_size=task.file_size,
                )
                self._accounting.extract_errors += 1
                self._accounting.file_durations_ms.append((time.monotonic() - file_started) * 1000)
                self._queue.task_done()
                continue

            plan = outcome.plan
            file_duration_ms = (time.monotonic() - file_started) * 1000
            if plan is not None:
                self._accounting.extract_indexed += 1
                if plan.page_count > 0 and not plan.pages:
                    if outcome.has_annotations:
                        self._accounting.textless_with_annotations += 1
                    else:
                        self._accounting.textless_without_annotations += 1
                    self._event_bus.publish(
                        PdfTextlessDetected(
                            correlation_id=self._correlation_id,
                            source="ScanPipeline",
                            stage="extracting",
                            scan_id=self._scan_id,
                            file_path=task.relative_path,
                            page_count=plan.page_count,
                            has_annotations=outcome.has_annotations,
                            annotation_count=outcome.annotation_count,
                        )
                    )
                plan_buffer.append(plan)
                if outcome.page_errors:
                    await self._error_recorder.record_many(
                        [
                            ScanError(
                                scan_id=self._scan_id,
                                file_path=task.relative_path,
                                stage="indexing",
                                error_code=page_error.error_code,
                                message=page_error.message,
                                doc_id=task.doc_id or None,
                                page_number=page_error.page_number,
                                error_type=page_error.error_type,
                                duration_ms=file_duration_ms,
                                file_size=task.file_size,
                            )
                            for page_error in outcome.page_errors
                        ]
                    )
                _logger.debug(
                    "Файл %s: план готов (%d стр., %d страниц в индексе)",
                    task.relative_path,
                    plan.page_count,
                    len(plan.pages),
                )
            else:
                self._accounting.extract_errors += 1
                self._tracker.record_extract_result(0, 1, task.relative_path)
                self._event_bus.publish(
                    FileProcessingFailed(
                        correlation_id=self._correlation_id,
                        source="ScanPipeline",
                        stage="indexing",
                        scan_id=self._scan_id,
                        file_path=task.relative_path,
                        file_size=task.file_size,
                        error_code=(outcome.error_code.value if outcome.error_code else ""),
                        error_type=(outcome.error_type or "IndexPlanBuildError"),
                        error_message=(
                            outcome.error_message
                            or "Не удалось построить план индексации документа"
                        ),
                        traceback="",
                    )
                )
                await self._record_error(
                    file_path=task.relative_path,
                    stage="indexing",
                    error_code=(outcome.error_code or ScanErrorCode.INDEX_PLAN_ERROR),
                    message=(
                        outcome.error_message or "Не удалось построить план индексации документа"
                    ),
                    doc_id=task.doc_id or None,
                    error_type=outcome.error_type,
                    duration_ms=file_duration_ms,
                    file_size=task.file_size,
                )

            self._accounting.file_durations_ms.append(file_duration_ms)
            if len(plan_buffer) >= config.SCAN_BATCH_SIZE and not await flush_buffer():
                self._queue.task_done()
                break
            self._tracker.publish_throttled(self._scan_id, "extracting")
            self._queue.task_done()

        if plan_buffer and not (self._cancel_event is not None and self._cancel_event.is_set()):
            try:
                await flush_buffer()
            except asyncio.CancelledError:
                self._buffer_loss.log_loss(len(plan_buffer), "cancelled")
                plan_buffer.clear()
                raise
