"""Создание components с recovery-fallback."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Any

from dds_core.domain.event_bus import IEventBus
from dds_core.infrastructure.database_recovery import configure_recovery
from dds_core.infrastructure.process_task_runner import ProcessTaskRunner

from .components import ApplicationComponents, create_components


@dataclass(frozen=True)
class ComponentsSetup:
    components: ApplicationComponents
    db_override: str | None
    degraded_reason: str


def create_components_with_recovery(
    config: dict,
    event_bus: IEventBus,
    process_runner: ProcessTaskRunner,
    index_plan_worker: Callable[..., Any],
    scan_executor: Executor,
    original_db_path: str,
    db_override: str | None,
    degraded_reason: str,
) -> ComponentsSetup:
    """Создаёт components; при ошибке БД переходит на recovery-БД."""
    try:
        components = create_components(
            config,
            event_bus,
            process_runner=process_runner,
            index_plan_worker=index_plan_worker,
            scan_executor=scan_executor,
        )
    except Exception as exc:
        if db_override:
            raise
        degraded_reason = f"{type(exc).__name__}: {exc}"
        recovery_path = configure_recovery(original_db_path, degraded_reason)
        print(f"WARNING:  Не удалось инициализировать БД; включён recovery-режим: {recovery_path}")
        config.setdefault("dds", {})["db_path"] = recovery_path
        db_override = recovery_path
        components = create_components(
            config,
            event_bus,
            process_runner=process_runner,
            index_plan_worker=index_plan_worker,
            scan_executor=scan_executor,
        )
    print("INFO:     Компоненты инициализированы.")
    return ComponentsSetup(components, db_override, degraded_reason)
