"""Полная остановка runtime DDS."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from dds_core.domain import config as core_config
from dds_core.domain.events import ApplicationStopped, ApplicationStopping

SHUTDOWN_SCAN_TIMEOUT_SECONDS: float = core_config.OPERATION_TIMEOUTS["scan.cancel_grace"]


async def shutdown_runtime(app: Any) -> None:
    """Останавливает задачи, модули, пулы, БД, logging и event bus."""
    print("\nINFO:     Завершение работы компонентов DDS...")
    shutdown_event = getattr(app.state, "shutdown_event", None)
    if shutdown_event is not None:
        shutdown_event.set()

    ctx = app.state.api_context
    components = app.state.components
    event_bus = app.state.event_bus
    logging_subscriber = app.state.logging_subscriber
    api_executor = app.state.api_executor
    scan_executor = app.state.scan_executor
    preview_executor = app.state.preview_executor
    process_runner = app.state.process_runner
    word_index_cache = app.state.word_index_cache

    event_bus.publish(
        ApplicationStopping(
            correlation_id=str(uuid.uuid4()),
            source="Lifespan",
            stage="shutdown",
        )
    )

    background_registry = getattr(app.state, "background_tasks", None)
    if background_registry is not None:
        try:
            await background_registry.stop(timeout=SHUTDOWN_SCAN_TIMEOUT_SECONDS)
            print("INFO:     Фоновые задачи остановлены registry")
        except TimeoutError as e:
            # Fail closed: do not close the DB while a background task
            # may still be using it. Process shutdown will reap the task.
            print(f"  ✗ КРИТИЧНО: background tasks не остановились: {e}")
            return
        except Exception as e:
            print(f"  ✗ Ошибка остановки background registry: {e}")

    relation_task = getattr(app.state, "relation_refresh_task", None)
    if relation_task is not None:
        relation_task.cancel()
        try:
            await relation_task
        except asyncio.CancelledError:
            pass

    for attr in (
        "secondary_recovery_task",
        "native_refresh_task",
        "scan_event_cleanup_task",
        "tag_index_refresh_task",
        "leader_watch_task",
    ):
        task = getattr(app.state, attr, None)
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    session_task = app.state.session_cleanup_task
    if session_task is not None:
        session_task.cancel()
        try:
            await session_task
        except asyncio.CancelledError:
            pass

    try:
        components.scan_orchestrator.cancel_scan()
        print("INFO:     Отмена сканирования запрошена")
    except Exception as e:
        print(f"  ✗ Ошибка отмены сканирования: {e}")

    scan_task = ctx.get_scan_task()
    if scan_task is not None and not scan_task.done():
        print("  INFO:     Ожидание завершения задачи сканирования...")
        try:
            await asyncio.wait_for(
                scan_task,
                timeout=SHUTDOWN_SCAN_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            print(
                f"  ! Таймаут ожидания "
                f"({SHUTDOWN_SCAN_TIMEOUT_SECONDS} с) истёк. "
                f"Принудительная отмена задачи сканирования."
            )
            scan_task.cancel()
            try:
                await scan_task
            except asyncio.CancelledError:
                pass
        except asyncio.CancelledError:
            print("  ! Задача сканирования была отменена.")
        except Exception as e:
            print(f"  ✗ Ошибка при ожидании задачи: {e}")

    try:
        await components.scan_orchestrator.drain_writers(
            timeout=SHUTDOWN_SCAN_TIMEOUT_SECONDS
        )
        print("INFO:     Writer-drain завершён")
    except TimeoutError:
        print("  ! Writer-drain не завершился за отведённое время")
    except Exception as e:
        print(f"  ✗ Ошибка writer-drain: {e}")

    supervisor = getattr(app.state, "scan_worker_supervisor", None)
    if supervisor is not None:
        try:
            await supervisor.stop()
            print("INFO:     scan-worker supervisor остановлен")
        except Exception as e:
            print(f"  ✗ Ошибка остановки scan-worker supervisor: {e}")

    try:
        components.module_lifecycle.shutdown_all()
        print("INFO:     Модули остановлены")
    except Exception as e:
        print(f"  ✗ Ошибка остановки модулей: {e}")

    if word_index_cache is not None:
        try:
            word_index_cache.clear()
            print("INFO:     Кэш индексов слов очищен")
        except Exception as e:
            print(f"  ✗ Ошибка очистки кэша индексов слов: {e}")

    try:
        await process_runner.close(
            shutdown_timeout=core_config.PROCESS_RUNNER_SHUTDOWN_TIMEOUT,
        )
        print("INFO:     ProcessTaskRunner завершён")
    except Exception as e:
        print(f"  ✗ Ошибка завершения ProcessTaskRunner: {e}")
    for executor_name, executor in (
        ("api_executor", api_executor),
        ("scan_executor", scan_executor),
        ("preview_executor", preview_executor),
    ):
        try:
            executor.shutdown(wait=True, cancel_futures=True)
        except Exception as e:
            print(f"  ✗ Ошибка завершения {executor_name}: {e}")
    print("INFO:     Пулы потоков завершены")

    auth_store = getattr(app.state, "auth_store", None)
    if auth_store is not None:
        try:
            auth_store.close()
            print("INFO:     Auth store закрыт")
        except Exception as e:
            print(f"  ✗ Ошибка закрытия auth store: {e}")

    secondary_lease = getattr(app.state, "secondary_lease", None)
    if secondary_lease is not None:
        try:
            secondary_lease.release()
        except Exception as e:
            print(f"  ✗ Ошибка освобождения secondary lease: {e}")

    leader_lease = getattr(app.state, "leader_lease", None)
    if leader_lease is not None:
        try:
            leader_lease.release()
        except Exception as e:
            print(f"  ✗ Ошибка освобождения leader lease: {e}")

    try:
        components.db.close()
        print("INFO:     Соединение с БД закрыто")
    except Exception as e:
        print(f"  ✗ Ошибка закрытия БД: {e}")

    event_bus.publish(
        ApplicationStopped(
            correlation_id=str(uuid.uuid4()),
            source="Lifespan",
            stage="shutdown",
        )
    )

    relay = getattr(app.state, "scan_event_relay", None)
    if relay is not None:
        try:
            await relay.stop()
        except Exception as e:
            print(f"  ✗ Ошибка остановки scan relay: {e}")
    journal = getattr(app.state, "scan_event_journal", None)
    if journal is not None:
        try:
            await journal.stop()
        except Exception as e:
            print(f"  ✗ Ошибка остановки scan journal: {e}")
    command_store = getattr(app.state, "scan_command_store", None)
    if command_store is not None:
        try:
            command_store.close()
        except Exception as e:
            print(f"  ✗ Ошибка закрытия scan command queue: {e}")
    scan_store = getattr(app.state, "scan_event_store", None)
    if scan_store is not None:
        try:
            scan_store.close()
        except Exception as e:
            print(f"  ✗ Ошибка закрытия scan event store: {e}")
    sse_bus = getattr(app.state, "sse_event_bus", None)
    if sse_bus is not None:
        try:
            await sse_bus.stop()
        except Exception as e:
            print(f"  ✗ Ошибка остановки sse event bus: {e}")

    try:
        await logging_subscriber.stop()
        print("INFO:     Подписчик логирования остановлен")
    except Exception as e:
        print(f"  ✗ Ошибка остановки подписчика логирования: {e}")

    try:
        await event_bus.stop()
        print("INFO:     Шина событий остановлена")
    except Exception as e:
        print(f"  ✗ Ошибка остановки шины событий: {e}")

    print("INFO:     DDS остановлен.")
