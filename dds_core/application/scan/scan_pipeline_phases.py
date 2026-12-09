"""Phase collaborators for ScanPipeline (hash/extract workers)."""

from __future__ import annotations

import asyncio
import logging
import time

from ...domain.events import FileProcessingFailed, ScanPhaseCompleted
from ...domain.models import HashOutcome, HashResult
from ..async_utils import run_blocking_in_executor
from .scan_extract_worker import ExtractWorker
from .scan_pipeline_ports import ScanPipelinePorts
from .scan_queue import QUEUE_SENTINEL as _QUEUE_SENTINEL
from .scan_queue import QueueSentinel as _QueueSentinel
from .scan_queue import put_or_cancel, wait_task_or_cancel
from .scan_tasks import FileTask as _FileTask

_logger = logging.getLogger("dds.scan_pipeline")


async def hash_worker_pool(pipeline: ScanPipelinePorts, scan_id: int) -> None:
        """Этап 2: пул асинхронных воркеров для ленивого хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Запуск воркеров в ``TaskGroup``.                    |
        +---+-----------------------------------------------------+
        | 2 | Отправка ``_QUEUE_SENTINEL`` в ``_extract_queue``    |
        |   | через ``_put_or_cancel`` (по одному на              |
        |   | extract-воркера). При отмене — выход.               |
        +---+-----------------------------------------------------+

        Примечание:
            Отправка сентинелов вынесена за пределы TaskGroup
            hash-воркеров. К моменту выхода из TaskGroup все
            hash-воркеры завершены, новые задачи в ``_extract_queue``
            не поступают. ``_put_or_cancel`` разблокируется, так как
            extract-воркеры продолжают читать очередь (или
            завершаются по отмене).
        """
        hash_started = time.monotonic()
        await asyncio.gather(
            *(pipeline._hash_worker(scan_id) for _ in range(pipeline._max_hash_workers))
        )

        hash_progress = pipeline._tracker.get_progress()
        hash_duration = (time.monotonic() - hash_started) * 1000
        pipeline._accounting.stage_durations_ms["hashing"] = hash_duration
        pipeline._event_bus.publish(
            ScanPhaseCompleted(
                correlation_id=pipeline._correlation_id,
                source="ScanPipeline",
                scan_id=scan_id,
                phase="hashing",
                duration_ms=hash_duration,
            )
        )
        pipeline._hash_snapshot = hash_progress
        _logger.info(
            "Хеширование завершено: пропущено=%d, дубликатов=%d, ошибок=%d, за %.2f с",
            hash_progress.skipped_files,
            hash_progress.duplicate_files,
            hash_progress.error_files,
            time.monotonic() - hash_started,
        )

        # Все hash-воркеры завершены. Отправляем сентинелы в extract.
        # При отмене _put_or_cancel вернёт False, и мы выйдем.
        for _ in range(pipeline._max_extract_workers):
            if not await put_or_cancel(pipeline._extract_queue, _QUEUE_SENTINEL, pipeline._cancel_event):
                return

        pipeline._tracker.set_stage("extracting")
        pipeline._tracker.publish_throttled(scan_id, "extracting", force=True)

async def hash_worker(pipeline: ScanPipelinePorts, scan_id: int) -> None:
        """Один воркер ленивого хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Ожидание задачи через ``_wait_task_or_cancel``.     |
        +---+-----------------------------------------------------+
        | 2 | Если ``None`` — отмена, выход из цикла.             |
        +---+-----------------------------------------------------+
        | 3 | Если ``_QueueSentinel`` — завершение очереди,       |
        |   | ``task_done()`` и выход.                            |
        +---+-----------------------------------------------------+
        | 4 | Вызов ``FileHashService.hash_file`` в пуле потоков.         |
        +---+-----------------------------------------------------+
        | 5 | Обновление счётчиков через трекер.                  |
        +---+-----------------------------------------------------+
        | 6 | Отправка задачи в ``_extract_queue`` через          |
        |   | ``_put_or_cancel`` при исходе ``TO_INDEX``.         |
        +---+-----------------------------------------------------+
        | 7 | Публикация ``FileProcessingFailed`` и запись ошибки |
        |   | в отчёт (ADR-009).                                   |
        +---+-----------------------------------------------------+
        | 8 | Троттлинг публикации прогресса через трекер.        |
        +---+-----------------------------------------------------+
        | 9 | ``task_done()`` для ``_file_queue``.                |
        +---+-----------------------------------------------------+

        Примечание:
            Отправка в ``_extract_queue`` через ``_put_or_cancel``
            предотвращает deadlock: без этого при заполненной
            очереди и установленном ``_cancel_event`` воркер
            заблокировался бы на ``put`` и не увидел бы отмену.
        """
        while True:
            item = await wait_task_or_cancel(pipeline._file_queue, pipeline._cancel_event)
            if item is None:
                # Кооперативная отмена.
                break
            if isinstance(item, _QueueSentinel):
                pipeline._file_queue.task_done()
                break

            # mypy: после исключения None и _QueueSentinel item: str.
            file_path: str = item
            pipeline._tracker.set_current_file(file_path)

            # Блокирующая операция хеширования
            result: HashResult = await run_blocking_in_executor(
                pipeline._scan_executor,
                pipeline._hash_service.hash_file,
                file_path,
                pipeline._rd_directory,
            )

            # Обновление счётчиков через трекер
            pipeline._tracker.record_hash_outcome(result.outcome, file_path)
            pipeline._accounting.total_bytes += result.file_size
            if result.outcome == HashOutcome.SKIPPED_UNCHANGED:
                pipeline._accounting.hash_skipped += 1
            elif result.outcome == HashOutcome.DUPLICATE:
                pipeline._accounting.hash_duplicates += 1
                pipeline._accounting.hash_bytes_read += result.file_size
            elif result.outcome == HashOutcome.TO_INDEX:
                pipeline._accounting.hash_to_index += 1
                pipeline._accounting.hash_bytes_read += result.file_size
            elif result.outcome == HashOutcome.ERROR:
                pipeline._accounting.hash_errors += 1
                pipeline._accounting.hash_bytes_read += result.file_size
            _logger.debug(
                "Файл %s: исход хеширования %s",
                result.relative_path or file_path,
                result.outcome.value,
            )

            # Отправка в следующий этап
            put_ok = True
            if result.outcome == HashOutcome.TO_INDEX:
                task = _FileTask(
                    abs_file_path=result.abs_file_path,
                    relative_path=result.relative_path,
                    file_hash=result.file_hash,
                    file_size=result.file_size,
                    last_modified=result.last_modified,
                    doc_id=result.doc_id,
                    enqueued_at=time.monotonic(),
                    file_bytes=result.file_bytes,
                )
                put_ok = await put_or_cancel(pipeline._extract_queue, task, pipeline._cancel_event)
            elif result.outcome == HashOutcome.ERROR:
                # Публикация события об ошибке хеширования
                pipeline._event_bus.publish(
                    FileProcessingFailed(
                        correlation_id=pipeline._correlation_id,
                        source="ScanPipeline",
                        stage="hashing",
                        scan_id=scan_id,
                        file_path=result.relative_path or result.abs_file_path,
                        error_type="HashError",
                        error_message=result.error_message,
                        traceback="",
                    )
                )
                await pipeline._record_scan_error(
                    file_path=result.relative_path or result.abs_file_path,
                    stage="hashing",
                    error_code=pipeline._classify_hash_error(result.error_message),
                    message=result.error_message,
                    error_type="HashError",
                    file_size=result.file_size,
                )

            # Троттлинг публикации прогресса
            pipeline._tracker.publish_throttled(scan_id, "hashing")

            pipeline._file_queue.task_done()

            if not put_ok:
                # Отмена во время отправки в extract_queue.
                break



async def extract_worker_pool(pipeline: ScanPipelinePorts, scan_id: int) -> None:
        """Этап 3: пул асинхронных воркеров для формирования планов
        индексации и батчевой записи.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Запуск воркеров в ``TaskGroup``.                    |
        +---+-----------------------------------------------------+
        """
        extract_started = time.monotonic()
        await asyncio.gather(
            *(pipeline._extract_worker(scan_id) for _ in range(pipeline._max_extract_workers))
        )

        extract_progress = pipeline._tracker.get_progress()
        extract_duration = (time.monotonic() - extract_started) * 1000
        pipeline._accounting.stage_durations_ms["extracting"] = extract_duration
        pipeline._event_bus.publish(
            ScanPhaseCompleted(
                correlation_id=pipeline._correlation_id,
                source="ScanPipeline",
                scan_id=scan_id,
                phase="extracting",
                duration_ms=extract_duration,
            )
        )
        pipeline._extract_snapshot = extract_progress
        _logger.info(
            "Извлечение и запись завершены: indexed=%d, errors=%d, processed=%d/%d, за %.2f с",
            extract_progress.indexed_files,
            extract_progress.error_files,
            extract_progress.processed_files,
            extract_progress.total_files,
            time.monotonic() - extract_started,
        )
        pipeline._tracker.set_stage("finalizing")
        pipeline._tracker.publish_throttled(scan_id, "finalizing", force=True)

async def extract_worker(pipeline: ScanPipelinePorts, scan_id: int) -> None:
        """Один worker: делегирует ExtractWorker."""
        worker = ExtractWorker(
            queue=pipeline._extract_queue,
            cancel_event=pipeline._cancel_event,
            scan_id=scan_id,
            correlation_id=pipeline._correlation_id,
            tracker=pipeline._tracker,
            event_bus=pipeline._event_bus,
            accounting=pipeline._accounting,
            error_recorder=pipeline._error_recorder,
            plan_processor=pipeline._plan_processor,
            batch_writer=pipeline._batch_writer,
            buffer_loss=pipeline._buffer_loss,
        )
        await worker.run()
