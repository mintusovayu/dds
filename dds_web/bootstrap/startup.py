"""Полная startup-последовательность DDS."""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dds_core.application.scan.scan_event_journal import ScanEventJournal
from dds_core.application.scan.scan_event_relay import ScanEventRelay
from dds_core.domain import config as core_config
from dds_core.domain.events import ApplicationStarted, DatabaseDegraded
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.log_context import set_log_context, update_log_context
from dds_core.infrastructure.sqlite_auth_store import SqliteAuthStore
from dds_core.infrastructure.sqlite_scan_command_store import (
    SqliteScanCommandStore,
)
from dds_core.infrastructure.sqlite_scan_event_store import SqliteScanEventStore
from dds_web.bootstrap.api_context_factory import create_api_context
from dds_web.bootstrap.app_state import StartupTasks, bind_app_state
from dds_web.bootstrap.auth_setup import create_auth_service
from dds_web.bootstrap.auto_login_setup import configure_auto_login
from dds_web.bootstrap.background import (
    native_refresh_task as native_refresh_job,
)
from dds_web.bootstrap.background import (
    relation_refresh_loop,
    scan_event_cleanup_loop,
    session_cleanup_loop,
    tag_index_refresh_task,
)
from dds_web.bootstrap.background import (
    secondary_recovery_task as secondary_recovery_job,
)
from dds_web.bootstrap.background_registry import BackgroundTaskRegistry
from dds_web.bootstrap.components_setup import create_components_with_recovery
from dds_web.bootstrap.config_contract import (
    apply_runtime_overrides,
    resolve_config_paths,
)
from dds_web.bootstrap.config_runtime import (
    configure_dds_logging,
    load_config,
    resolve_log_file_path,
    resolve_log_level,
)
from dds_web.bootstrap.leader_lease import FileLeaderLease, watch_leader
from dds_web.bootstrap.resource_stack import ResourceStack
from dds_web.bootstrap.runtime import create_runtime
from dds_web.bootstrap.scan_worker_supervisor import ScanWorkerSupervisor
from dds_web.observability import RequestLatencyStats
from dds_web.scan_admin import scan_admin
from dds_web.security import LoginRateLimiter, parse_security_settings
from dds_web.workers import ensure_single_worker


async def startup_runtime(
    app: Any,
    config_path: str,
    index_plan_worker: Callable[..., Any],
) -> None:
    """Runs startup transactionally; any failure rolls back resources."""
    try:
        await _startup_runtime_impl(app, config_path, index_plan_worker)
    except BaseException:
        stack = getattr(app.state, "startup_resource_stack", None)
        if stack is not None:
            await stack.aclose()
            app.state.startup_resource_stack = None
        raise


async def _startup_runtime_impl(
    app: Any,
    config_path: str,
    index_plan_worker: Callable[..., Any],
) -> None:
    """Инициализирует конфигурацию, runtime, components и app.state."""
    print("INFO:     Инициализация компонентов DDS...")
    startup_stack = ResourceStack()
    app.state.startup_resource_stack = startup_stack

    def _add_resource(name: str, owner: Any, method: str) -> None:
        action = getattr(owner, method, None)
        if callable(action):
            startup_stack.add(name, action)

    config_path = str(Path(config_path).expanduser().resolve())
    config = load_config(config_path)
    config = resolve_config_paths(config, config_path)
    security_settings = parse_security_settings(config)
    login_rate_limiter = LoginRateLimiter(
        security_settings.login_max_attempts,
        security_settings.login_window_seconds,
    )
    for warning in apply_runtime_overrides(config):
        print(f"WARNING:  {warning}")
    original_db_path = str(config.get("dds", {}).get("db_path", "dds_base/dds_database.db"))
    db_override = os.environ.get("DDS_DB_PATH_OVERRIDE")
    degraded_reason = os.environ.get("DDS_DB_DEGRADED_REASON", "")
    recovery_source = os.environ.get("DDS_RECOVERY_SOURCE", "")
    if db_override:
        config.setdefault("dds", {})["db_path"] = db_override
        config = resolve_config_paths(config, config_path)
        db_override = str(config["dds"]["db_path"])
        print(f"WARNING:  Активна recovery-БД: {db_override} (исходная: {original_db_path})")

    configured_level = os.environ.get(
        "DDS_LOG_LEVEL",
        str(
            config.get("dds", {}).get(
                "log_level",
                core_config.DEFAULT_LOG_LEVEL,
            )
        ),
    )
    log_level = resolve_log_level(configured_level)
    run_id = str(uuid.uuid4())
    build_hash = os.environ.get("DDS_BUILD_HASH") or core_config.APP_VERSION
    set_log_context(
        run_id=run_id,
        app_version=core_config.APP_VERSION,
        build_hash=build_hash,
        db_schema_version=0,
        db_schema_target=0,
        db_id="",
    )
    log_file_path = resolve_log_file_path(config, config_path)
    configure_dds_logging(log_file_path, log_level)
    print(f"INFO:     Файловое логирование настроено (уровень: {logging.getLevelName(log_level)})")

    ensure_single_worker()

    runtime = await create_runtime(log_level)
    _add_resource("process_runner", runtime.process_runner, "close")
    if callable(getattr(runtime.api_executor, "shutdown", None)):
        startup_stack.add(
            "api_executor",
            lambda: runtime.api_executor.shutdown(wait=True, cancel_futures=True),
        )
    if callable(getattr(runtime.scan_executor, "shutdown", None)):
        startup_stack.add(
            "scan_executor",
            lambda: runtime.scan_executor.shutdown(wait=True, cancel_futures=True),
        )
    if callable(getattr(runtime.preview_executor, "shutdown", None)):
        startup_stack.add(
            "preview_executor",
            lambda: runtime.preview_executor.shutdown(wait=True, cancel_futures=True),
        )
    event_bus = runtime.event_bus
    _add_resource("event_bus", event_bus, "stop")

    # Общий журнал scan-событий: SSE-события идут через него,
    # поэтому их видят все worker-процессы.
    sse_bus = AsyncEventBus(max_queue_size=core_config.EVENT_BUS_QUEUE_SIZE)
    sse_event_bus: AsyncEventBus | None = sse_bus
    await sse_bus.start()
    startup_stack.add("sse_event_bus", sse_bus.stop)
    scan_event_store = None
    scan_event_journal = None
    scan_event_relay = None
    db_path_for_events = str(config.get("dds", {}).get("db_path") or "dds_database.db")
    scan_events_path = (
        "dds_scan_events.sqlite"
        if db_path_for_events == ":memory:"
        else f"{db_path_for_events}.scan_events.sqlite"
    )
    try:
        scan_event_store = SqliteScanEventStore(scan_events_path)
        startup_stack.add("scan_event_store", scan_event_store.close)
        scan_event_journal = ScanEventJournal(event_bus, scan_event_store)
        await scan_event_journal.start()
        startup_stack.add("scan_event_journal", scan_event_journal.stop)
        scan_event_relay = ScanEventRelay(
            scan_event_store,
            sse_bus,
            start_from_end=True,
        )
        await scan_event_relay.start()
        startup_stack.add("scan_event_relay", scan_event_relay.stop)
        print(f"INFO:     Scan event outbox: {scan_events_path}")
    except Exception as exc:
        print(f"  ! Scan event outbox недоступен: {exc}")
        # Do not leave a live-but-empty SSE path: let the router fall
        # back to the in-process event bus.
        if sse_event_bus is not None:
            await sse_event_bus.stop()
        sse_event_bus = None
        scan_event_journal = None
        scan_event_relay = None

    scan_queue_enabled = os.environ.get("DDS_SCAN_QUEUE") == "1"
    scan_command_store = None
    if scan_queue_enabled:
        scan_commands_path = (
            "dds_scan_commands.sqlite"
            if db_path_for_events == ":memory:"
            else f"{db_path_for_events}.scan_commands.sqlite"
        )
        try:
            scan_command_store = SqliteScanCommandStore(scan_commands_path)
            startup_stack.add("scan_command_store", scan_command_store.close)
            print(f"INFO:     Scan command queue: {scan_commands_path}")
        except Exception as exc:
            print(f"  ! Scan command queue недоступна: {exc}")

    scan_worker_supervisor = None

    setup = create_components_with_recovery(
        config,
        event_bus,
        runtime.process_runner,
        index_plan_worker,
        runtime.scan_executor,
        original_db_path,
        db_override,
        degraded_reason,
    )
    components = setup.components
    if scan_event_store is not None:
        setter = getattr(scan_admin(components.scan_orchestrator), "set_scan_event_store", None)
        if callable(setter):
            setter(scan_event_store)
    _add_resource("components_db", components.db, "close")
    db_override = setup.db_override
    degraded_reason = setup.degraded_reason
    effective_db_path = str(components.db.get_db_path())

    # Recovery fallback can select a different DB after the outbox was
    # already opened. Re-open event sidecars on the effective DB path.
    if db_override and db_path_for_events != effective_db_path and sse_event_bus is not None:
        print("WARNING:  recovery-БД отличается от event/command path; переоткрываю event outbox")
        if scan_event_relay is not None:
            await scan_event_relay.stop()
        if scan_event_journal is not None:
            await scan_event_journal.stop()
        if scan_event_store is not None:
            scan_event_store.close()
        scan_events_path = f"{effective_db_path}.scan_events.sqlite"
        scan_event_store = SqliteScanEventStore(scan_events_path)
        startup_stack.add("scan_event_store_recovery", scan_event_store.close)
        scan_event_journal = ScanEventJournal(event_bus, scan_event_store)
        await scan_event_journal.start()
        startup_stack.add("scan_event_journal_recovery", scan_event_journal.stop)
        scan_event_relay = ScanEventRelay(
            scan_event_store,
            sse_bus,
            start_from_end=True,
        )
        await scan_event_relay.start()
        startup_stack.add("scan_event_relay_recovery", scan_event_relay.stop)
        app.state.scan_event_store = scan_event_store
    if (
        scan_queue_enabled
        and scan_command_store is not None
        and db_path_for_events != effective_db_path
    ):
        scan_command_store.close()
        scan_commands_path = f"{effective_db_path}.scan_commands.sqlite"
        scan_command_store = SqliteScanCommandStore(scan_commands_path)
        startup_stack.add("scan_command_store_recovery", scan_command_store.close)
        print(f"INFO:     Scan command queue recovery: {scan_commands_path}")
    secondary_lease = FileLeaderLease(f"{effective_db_path}.secondary.lock")
    set_secondary_lease = getattr(components.scan_orchestrator, "set_secondary_lease", None)
    if callable(set_secondary_lease):
        set_secondary_lease(secondary_lease)
        startup_stack.add("secondary_lease", secondary_lease.release)
    app.state.secondary_lease = secondary_lease
    if (
        scan_queue_enabled
        and scan_command_store is not None
        and not db_override
        and os.environ.get("DDS_SCAN_WORKER_AUTOSTART", "1") != "0"
    ):
        scan_worker_supervisor = ScanWorkerSupervisor(
            config_path, effective_db_path=effective_db_path
        )
        await scan_worker_supervisor.start()
        startup_stack.add("scan_worker_supervisor", scan_worker_supervisor.stop)
    elif db_override:
        print("WARNING:  recovery-БД: autostart scan-worker отключён")
    if db_override:
        event_bus.publish(
            DatabaseDegraded(
                reason=degraded_reason,
                active_path=components.db.get_db_path(),
                original_path=original_db_path,
            )
        )

    print("INFO:     Инициализация модулей...")
    from dds_web.bootstrap import initialize_modules

    initialize_modules(config, components)

    print("INFO:     Создание сервиса аутентификации...")
    auth_store = None
    db_path = effective_db_path
    auth_store_path = "dds_auth.sqlite" if db_path == ":memory:" else f"{db_path}.auth.sqlite"
    try:
        auth_store = SqliteAuthStore(auth_store_path)
        _add_resource("auth_store", auth_store, "close")
        print(f"INFO:     Auth store: {auth_store_path}")
    except Exception as exc:
        print(f"  ! Auth store недоступен, sessions в памяти: {exc}")
    auth_service = create_auth_service(config, store=auth_store)
    app.state.auth_store = auth_store
    app.state.request_stats = RequestLatencyStats()
    app.state.security_settings = security_settings
    app.state.login_rate_limiter = login_rate_limiter
    auto_login_config = configure_auto_login(config, auth_service)

    leader_path = "dds_leader.lock" if db_path == ":memory:" else f"{db_path}.leader.lock"
    leader_lease = FileLeaderLease(leader_path)
    _add_resource("leader_lease", leader_lease, "release")
    is_leader = leader_lease.acquire()
    if is_leader:
        print(f"INFO:     Фоновые задачи: leader ({leader_path})")
    else:
        print(f"INFO:     Фоновые задачи: follower ({leader_path})")

    try:
        scan_admin(components.scan_orchestrator).reset_stale_running_scans()
        print("INFO:     Зависшие записи сканирования сброшены")
    except Exception as e:
        print(f"  ✗ Ошибка сброса зависших записей: {e}")

    runtime_context = create_api_context(
        config_path=config_path,
        components=components,
        event_bus=event_bus,
        sse_event_bus=sse_event_bus,
        scan_command_store=scan_command_store,
        scan_queue_enabled=scan_queue_enabled,
        scan_event_store=scan_event_store,
        render_socket=os.environ.get("DDS_RENDER_SOCKET"),
        api_executor=runtime.api_executor,
        scan_executor=runtime.scan_executor,
        preview_executor=runtime.preview_executor,
        original_db_path=original_db_path,
        db_override=db_override,
        degraded_reason=degraded_reason,
        recovery_source=recovery_source,
    )

    bind_app_state(
        app,
        components=components,
        auth_service=auth_service,
        runtime=runtime,
        context=runtime_context,
        tasks=StartupTasks(),
        database_mode="recovery" if db_override else "normal",
        active_db_path=components.db.get_db_path(),
        original_db_path=original_db_path,
        degraded_reason=degraded_reason,
        recovery_source=recovery_source,
        auto_login_config=auto_login_config,
    )

    app.state.background_tasks = BackgroundTaskRegistry()
    app.state.scan_event_store = scan_event_store
    app.state.scan_event_journal = scan_event_journal
    app.state.scan_event_relay = scan_event_relay
    app.state.sse_event_bus = sse_event_bus
    app.state.scan_command_store = scan_command_store
    app.state.scan_queue_enabled = scan_queue_enabled
    app.state.scan_worker_supervisor = scan_worker_supervisor
    app.state.leader_lease = leader_lease
    app.state.is_background_leader = is_leader

    def start_background_tasks() -> None:
        if getattr(app.state, "session_cleanup_task", None) is not None:
            return
        app.state.session_cleanup_task = app.state.background_tasks.start(
            "session_cleanup",
            session_cleanup_loop(
                auth_service,
                core_config.SESSION_CLEANUP_INTERVAL_SECONDS,
            ),
        )
        telemetry_collector = getattr(runtime_context, "telemetry_collector", None)
        if telemetry_collector is not None:
            app.state.telemetry_task = app.state.background_tasks.start(
                "telemetry", telemetry_collector.run()
            )
            print("INFO:     Telemetry collector запущен")
        print("INFO:     Фоновая очистка сессий запущена")
        if scan_event_store is not None:
            app.state.scan_event_cleanup_task = app.state.background_tasks.start(
                "scan_event_cleanup",
                scan_event_cleanup_loop(
                    scan_event_store,
                    core_config.SCAN_EVENT_CLEANUP_INTERVAL_SECONDS,
                    core_config.SCAN_EVENT_RETENTION_SECONDS,
                ),
            )
        app.state.secondary_recovery_task = app.state.background_tasks.start(
            "secondary_recovery",
            secondary_recovery_job(
                components.scan_orchestrator,
                runtime.scan_executor,
            ),
        )
        app.state.native_refresh_task = app.state.background_tasks.start(
            "native_refresh",
            native_refresh_job(
                components.native_file_service,
                runtime.scan_executor,
            ),
        )
        app.state.relation_refresh_task = app.state.background_tasks.start(
            "relation_refresh",
            relation_refresh_loop(
                runtime_context.document_relation_service,
                runtime.scan_executor,
            ),
        )
        tag_service = getattr(components, "tag_lookup_service", None)
        if tag_service is not None:
            app.state.tag_index_refresh_task = app.state.background_tasks.start(
                "tag_index_refresh",
                tag_index_refresh_task(
                    tag_service,
                    runtime.scan_executor,
                ),
            )

    def activate_lease() -> None:
        app.state.is_background_leader = True
        print("INFO:     Фоновые задачи: lease получен, активированы")
        start_background_tasks()

    if is_leader:
        start_background_tasks()
    else:
        app.state.leader_watch_task = app.state.background_tasks.start(
            "leader_watch", watch_leader(leader_lease, activate_lease)
        )

    database_manager = getattr(components, "database_manager", None)
    if database_manager is None:
        db_schema_version = 0
        db_schema_target = 0
    else:
        db_schema_version = database_manager.get_schema_version()
        db_schema_target = database_manager.schema_status().target_version
    active_db_path = str(components.db.get_db_path() or config.get("dds", {}).get("db_path", ""))
    db_id = os.path.basename(active_db_path)
    update_log_context(
        run_id=run_id,
        app_version=core_config.APP_VERSION,
        build_hash=build_hash,
        db_schema_version=db_schema_version,
        db_schema_target=db_schema_target,
        db_id=db_id,
    )
    app.state.run_id = run_id
    app.state.build_hash = build_hash
    app.state.db_schema_version = db_schema_version
    event_bus.publish(
        ApplicationStarted(
            correlation_id=str(uuid.uuid4()),
            source="Lifespan",
            stage="startup",
            version=core_config.APP_VERSION,
            build_hash=build_hash,
            db_schema_version=db_schema_version,
            db_schema_target=db_schema_target,
            config_path=config_path,
        )
    )
    app.state.startup_resource_stack = None
    print("INFO:     DDS запущен.")
