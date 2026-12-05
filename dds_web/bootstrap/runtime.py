"""Создание runtime-инфраструктуры startup."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from dds_core.domain import config as core_config
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.logging_subscriber import LoggingSubscriber
from dds_core.infrastructure.process_task_runner import ProcessTaskRunner


@dataclass(frozen=True)
class RuntimeResources:
    event_bus: AsyncEventBus
    logging_subscriber: LoggingSubscriber
    api_executor: ThreadPoolExecutor
    scan_executor: ThreadPoolExecutor
    preview_executor: ThreadPoolExecutor
    process_runner: ProcessTaskRunner


async def create_runtime(log_level: int) -> RuntimeResources:
    """Поднимает event bus, logging subscriber, пулы и process runner."""
    event_bus = AsyncEventBus(
        max_queue_size=core_config.EVENT_BUS_QUEUE_SIZE,
    )
    await event_bus.start()
    print("INFO:     Шина событий запущена")

    logging_subscriber = LoggingSubscriber(level=log_level)
    await logging_subscriber.start(event_bus)
    print("INFO:     Подписчик логирования запущен")

    api_executor = ThreadPoolExecutor(
        max_workers=core_config.API_EXECUTOR_MAX_WORKERS,
        thread_name_prefix="dds-api",
    )
    scan_executor = ThreadPoolExecutor(
        max_workers=core_config.SCAN_EXECUTOR_MAX_WORKERS,
        thread_name_prefix="dds-scan",
    )
    preview_executor = ThreadPoolExecutor(
        max_workers=core_config.PREVIEW_EXECUTOR_MAX_WORKERS,
        thread_name_prefix="dds-preview",
    )
    process_runner = ProcessTaskRunner(
        max_concurrent=core_config.SCAN_EXTRACT_WORKERS,
    )
    print("INFO:     Пулы потоков и ProcessTaskRunner созданы")
    return RuntimeResources(
        event_bus=event_bus,
        logging_subscriber=logging_subscriber,
        api_executor=api_executor,
        scan_executor=scan_executor,
        preview_executor=preview_executor,
        process_runner=process_runner,
    )
