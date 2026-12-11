"""Отдельный процесс-исполнитель scan-команд."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import uuid

from dds_core.application.scan.scan_event_journal import ScanEventJournal
from dds_core.domain.models import ScanStatus
from dds_core.infrastructure.sqlite_scan_command_store import SqliteScanCommandStore
from dds_core.infrastructure.sqlite_scan_event_store import SqliteScanEventStore
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess
from dds_web.bootstrap.components import create_components
from dds_web.bootstrap.config_contract import (
    apply_runtime_overrides,
    load_and_validate_config,
)
from dds_web.bootstrap.runtime import create_runtime


async def run_scan_worker(config_path: str) -> None:
    """Читает scan_commands и выполняет scan вне web-процесса."""
    # Install signal handlers before the relatively heavy component
    # initialization so SIGTERM during startup is not fatal.
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        signal_value = getattr(__import__("signal"), signal_name, None)
        if signal_value is None:
            continue
        try:
            loop.add_signal_handler(signal_value, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass
    check = load_and_validate_config(config_path, require_rd=True, check_paths=True)
    if not check.ok:
        raise RuntimeError("Конфигурация не прошла preflight: " + "; ".join(check.errors))
    for warning in check.warnings:
        print(f"WARNING:  {warning}")
    config = check.resolved
    effective_db_path = os.environ.get("DDS_EFFECTIVE_DB_PATH", "")
    if effective_db_path:
        config.setdefault("dds", {})["db_path"] = effective_db_path
    for warning in apply_runtime_overrides(config):
        print(f"WARNING:  {warning}")
    from dds_web.bootstrap.config_runtime import configure_dds_logging
    log_file = os.environ.get("DDS_LOG_FILE") or os.path.join(
        os.path.dirname(str(config.get("dds", {}).get("db_path") or "dds_database.db")),
        "dds-scan-worker.log",
    )
    configure_dds_logging(log_file, logging.INFO)
    db_path = str(config.get("dds", {}).get("db_path") or "dds_database.db")
    rd_directory = str(config.get("dds", {}).get("rd_directory") or "")
    if not rd_directory:
        raise RuntimeError("rd_directory не задан в config.json")
    commands_path = (
        "dds_scan_commands.sqlite" if db_path == ":memory:" else f"{db_path}.scan_commands.sqlite"
    )
    events_path = (
        "dds_scan_events.sqlite" if db_path == ":memory:" else f"{db_path}.scan_events.sqlite"
    )
    runtime = await create_runtime(20)
    event_bus = runtime.event_bus
    store = SqliteScanEventStore(events_path)
    journal = ScanEventJournal(event_bus, store)
    await journal.start()
    commands = SqliteScanCommandStore(commands_path)
    components = create_components(
        config,
        event_bus,
        runtime.process_runner,
        build_index_plan_in_subprocess,
        runtime.scan_executor,
    )
    from dds_web.bootstrap import initialize_modules

    initialize_modules(config, components)
    orchestrator = components.scan_orchestrator
    effective_db_path = str(components.db.get_db_path())
    from dds_web.bootstrap.leader_lease import FileLeaderLease

    secondary_lease = FileLeaderLease(f"{effective_db_path}.secondary.lock")
    setter = getattr(orchestrator, "set_secondary_lease", None)
    if callable(setter):
        setter(secondary_lease)
    worker_name = f"{socket.gethostname()}:{os.getpid()}"
    print(f"INFO:     scan worker {worker_name} запущен", flush=True)

    async def _run_start(command_id: int) -> None:
        try:
            progress = await orchestrator.run_primary_scan(
                rd_directory,
                correlation_id=str(uuid.uuid4()),
            )
            if progress.status in (
                ScanStatus.COMPLETED,
                ScanStatus.COMPLETED_WITH_ERRORS,
            ):
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    runtime.scan_executor,
                    orchestrator.run_secondary_scans,
                )
                if os.environ.get("DDS_TQR_PRECOMPUTE") == "1":
                    counts = await asyncio.to_thread(
                        components.document_relation_service.precompute_tqr_resolutions
                    )
                    print(f"INFO:     TQR precompute: {counts}")
            commands.complete(command_id, status="done")
        except asyncio.CancelledError:
            commands.complete(command_id, status="cancelled")
            raise
        except Exception as exc:
            commands.complete(command_id, status="failed", error=str(exc))
            print(f"ERROR:    scan command {command_id}: {exc}")

    active_task: asyncio.Task[None] | None = None
    active_command_id = 0
    try:
        while not stop_event.is_set():
            if active_task is not None and not active_task.done() and active_command_id:
                commands.extend_lease(active_command_id, worker_name, lease_seconds=90.0)
            if active_task is not None and active_task.done():
                try:
                    await active_task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
                active_task = None
                active_command_id = 0

            if stop_event.is_set():
                break
            command = commands.claim_next(worker_name, lease_seconds=90.0)
            if command is None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=0.5)
                except TimeoutError:
                    pass
                continue
            command_id = int(command["id"])
            action = str(command["action"])
            if action == "cancel":
                if active_task is not None and not active_task.done():
                    orchestrator.cancel_scan()
                    commands.complete(command_id, status="done")
                else:
                    cancel_pending = getattr(commands, "cancel_pending_start", None)
                    if callable(cancel_pending) and cancel_pending():
                        commands.complete(
                            command_id,
                            status="done",
                            error="cancelled before start",
                        )
                    else:
                        commands.complete(
                            command_id,
                            status="ignored",
                            error="no active scan",
                        )
                continue
            if action == "start":
                if active_task is not None and not active_task.done():
                    commands.complete(
                        command_id,
                        status="failed",
                        error="scan already running",
                    )
                    continue
                active_task = asyncio.create_task(_run_start(command_id))
                active_command_id = command_id
                continue
            commands.complete(
                command_id,
                status="failed",
                error=f"unknown action: {action}",
            )
    finally:
        if active_task is not None and not active_task.done():
            orchestrator.cancel_scan()
            try:
                await asyncio.wait_for(active_task, timeout=60.0)
            except TimeoutError:
                active_task.cancel()
                try:
                    await active_task
                except asyncio.CancelledError:
                    pass
            except asyncio.CancelledError:
                pass
        await journal.stop()
        store.close()
        commands.close()
        components.db.close()
        secondary_lease.release()
        await runtime.process_runner.close()
        runtime.api_executor.shutdown(wait=True, cancel_futures=True)
        runtime.scan_executor.shutdown(wait=True, cancel_futures=True)
        runtime.preview_executor.shutdown(wait=True, cancel_futures=True)
        await event_bus.stop()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    try:
        asyncio.run(run_scan_worker(args.config))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
