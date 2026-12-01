"""Привязка runtime-состояния к FastAPI app.state."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from fastapi import FastAPI

from .api_context_factory import RuntimeContext
from .components import ApplicationComponents
from .runtime import RuntimeResources


@dataclass(frozen=True)
class StartupTasks:
    session_cleanup: asyncio.Task | None = None
    secondary_recovery: asyncio.Task | None = None
    native_refresh: asyncio.Task | None = None
    relation_refresh: asyncio.Task | None = None
    scan_event_cleanup: asyncio.Task | None = None


def bind_app_state(
    app: FastAPI,
    *,
    components: ApplicationComponents,
    auth_service: object,
    runtime: RuntimeResources,
    context: RuntimeContext,
    tasks: StartupTasks,
    database_mode: str,
    active_db_path: str,
    original_db_path: str,
    degraded_reason: str,
    recovery_source: str,
    auto_login_config: object,
) -> None:
    """Сохраняет все зависимости, читаемые FastAPI dependency-функциями."""
    app.state.components = components
    app.state.auth_service = auth_service
    app.state.api_context = context.api_context
    app.state.database_mode = database_mode
    app.state.active_db_path = active_db_path
    app.state.original_db_path = original_db_path
    app.state.degraded_reason = degraded_reason
    app.state.recovery_source = recovery_source
    app.state.event_bus = runtime.event_bus
    app.state.logging_subscriber = runtime.logging_subscriber
    app.state.api_executor = runtime.api_executor
    app.state.scan_executor = runtime.scan_executor
    app.state.preview_executor = runtime.preview_executor
    app.state.document_relation_service = context.document_relation_service
    app.state.relation_refresh_task = tasks.relation_refresh
    app.state.process_runner = runtime.process_runner
    app.state.word_index_cache = context.word_index_cache
    app.state.auto_login_config = auto_login_config
    app.state.session_cleanup_task = tasks.session_cleanup
    app.state.secondary_recovery_task = tasks.secondary_recovery
    app.state.native_refresh_task = tasks.native_refresh
    app.state.scan_event_cleanup_task = tasks.scan_event_cleanup
