"""HTTP-команды scan при включённой очереди."""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest
from dds_web.routers.scan import cancel_scan, start_scan
from fastapi import HTTPException


def _run(coro):
    box: dict[str, object] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


class _Commands:
    def __init__(self) -> None:
        self.actions: list[str] = []

    def enqueue(self, action: str, idempotency_key: str = "") -> int:
        _ = idempotency_key
        self.actions.append(action)
        return len(self.actions)


def test_start_and_cancel_enqueue_commands() -> None:
    commands = _Commands()
    deps = SimpleNamespace(
        scan_queue_enabled=True,
        scan_command_store=commands,
        scan_orchestrator=SimpleNamespace(
            get_scan_status=lambda: SimpleNamespace(status=SimpleNamespace(value="idle"))
        ),
        api_executor=None,
        get_scan_task=lambda: None,
    )
    started = _run(start_scan(deps=deps, session=None))
    cancelled = _run(cancel_scan(deps=deps, session=None))
    assert started.task_id == "command-1"
    assert "поставлено" in started.message
    assert "command-2" in cancelled["message"]
    assert commands.actions == ["start", "cancel"]


def test_start_scan_rejects_active_scan_without_blocking() -> None:
    """Повторный запуск при активном скане даёт быстрый 409."""

    async def scenario() -> None:
        task = asyncio.create_task(asyncio.sleep(1))
        deps = SimpleNamespace(
            scan_queue_enabled=False,
            scan_lock=asyncio.Lock(),
            get_scan_task=lambda: task,
            scan_orchestrator=None,
        )
        try:
            with pytest.raises(HTTPException) as exc_info:
                await start_scan(deps=deps, session=None)
            assert exc_info.value.status_code == 409
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    _run(scenario())


def test_start_scan_rejects_during_index_refresh() -> None:
    """Пока идёт refresh индекса, запуск сканирования возвращает 409."""
    commands = _Commands()
    deps = SimpleNamespace(
        scan_queue_enabled=True,
        scan_command_store=commands,
        scan_orchestrator=SimpleNamespace(is_index_refreshing=lambda: True),
        scan_lock=asyncio.Lock(),
        get_scan_task=lambda: None,
    )
    with pytest.raises(HTTPException) as exc_info:
        _run(start_scan(deps=deps, session=None))
    assert exc_info.value.status_code == 409
    assert "обновление состояния индекса" in str(exc_info.value.detail).lower()
    assert commands.actions == []
