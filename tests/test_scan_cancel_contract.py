"""Cancel contract for active and pending scans."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.infrastructure.sqlite_scan_command_store import SqliteScanCommandStore


def _bare_orchestrator() -> ScanOrchestrator:
    obj = object.__new__(ScanOrchestrator)
    obj._cancel_requested = False
    obj._cancel_pending = False
    obj._secondary = SimpleNamespace(is_active=lambda: False)
    obj._current_pipeline = None
    obj._current_scan_id = 7
    obj._current_correlation_id = "corr"
    obj._event_bus = SimpleNamespace(publish=lambda _event: None)
    return obj


def test_idle_cancel_is_pending_not_active_flag() -> None:
    obj = _bare_orchestrator()
    obj.cancel_scan()
    assert obj._cancel_pending is True
    assert obj._cancel_requested is False


def test_active_cancel_targets_pipeline() -> None:
    obj = _bare_orchestrator()
    cancelled: list[bool] = []
    obj._current_pipeline = SimpleNamespace(cancel=lambda: cancelled.append(True))
    obj.cancel_scan()
    assert cancelled == [True]
    assert obj._cancel_requested is True
    assert obj._cancel_pending is False


def test_secondary_cancel_sets_flag_without_pipeline() -> None:
    obj = _bare_orchestrator()
    obj._secondary.is_active = lambda: True
    obj.cancel_scan()
    assert obj._cancel_requested is True
    assert obj._cancel_pending is False


def test_command_store_cancels_pending_start(tmp_path: Path) -> None:
    store = SqliteScanCommandStore(tmp_path / "commands.sqlite")
    try:
        start_id = store.enqueue("start")
        assert store.has_pending_start() is True
        cancel_id = store.enqueue("cancel")
        assert store.cancel_pending_start() is True
        assert store.has_pending_start() is False
        assert start_id != cancel_id
        assert store.cancel_pending_start() is False
    finally:
        store.close()


def test_pending_cancel_is_consumed_by_next_run(monkeypatch) -> None:
    import asyncio

    from dds_core.application.scan import scan_orchestrator as module
    from dds_core.domain.models import ScanPhase, ScanStatus

    obj = _bare_orchestrator()
    published: list[str] = []
    obj._scan_executor = None
    obj._create_scan_record = lambda _phase: 42
    obj._complete_scan_record = lambda _scan_id, _progress: None
    obj._publish_scan_completed = lambda *_args: published.append("completed")
    obj._publish_scan_cancelled = lambda *_args: published.append("cancelled")
    obj._suggestion_terms_rebuild = None
    obj._tag_index_rebuild = None
    obj._last_scan_progress = None
    obj._current_pipeline = None
    obj._cancel_pending = True

    async def heartbeat(_scan_id):
        await asyncio.sleep(60)

    obj._heartbeat_loop = heartbeat
    monkeypatch.setattr(
        module,
        "run_blocking_in_executor",
        lambda _executor, fn, *args: asyncio.sleep(0, result=fn(*args)),
    )

    progress = asyncio.run(obj.run_primary_scan("/tmp/rd", "corr"))
    assert progress.phase == ScanPhase.PRIMARY
    assert progress.status == ScanStatus.INTERRUPTED
    assert published == ["completed", "cancelled"]
    assert obj._cancel_pending is False
