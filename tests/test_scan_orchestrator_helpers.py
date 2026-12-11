"""Тесты выделенных helper-методов ScanOrchestrator."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from types import SimpleNamespace

from dds_core.application.scan import scan_orchestrator as orchestrator_module
from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.domain.models import ScanPhase, ScanProgress, ScanStatus


def _run(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def sync_async(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        return _run(func(*args, **kwargs))

    return wrapper


def _orchestrator(**attrs):
    obj = object.__new__(ScanOrchestrator)
    defaults = {
        "_event_bus": _Bus(),
        "_identifier_indexer": None,
        "_indexer": None,
        "_scan_executor": None,
        "_suggestion_terms_rebuild": None,
        "_tag_index_rebuild": None,
    }
    for name, value in {**defaults, **attrs}.items():
        setattr(obj, name, value)
    return obj


def _progress(status: ScanStatus = ScanStatus.COMPLETED) -> ScanProgress:
    return ScanProgress(
        phase=ScanPhase.PRIMARY,
        status=status,
        total_files=3,
        processed_files=3,
    )


class _Indexer:
    def __init__(self, result=(0, 0), fail: bool = False) -> None:
        self.result = result
        self.fail = fail
        self.calls: list[set[str]] = []

    def remove_missing_documents(self, paths):
        self.calls.append(set(paths))
        if self.fail:
            raise RuntimeError("boom")
        return self.result


class _IdentifierIndexer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def rebuild_changed_since(self, started_at: str) -> None:
        self.calls.append(started_at)


class _Bus:
    def __init__(self) -> None:
        self.events: list[object] = []

    def publish(self, event) -> None:
        self.events.append(event)


@sync_async
async def test_remove_missing_documents_skips_non_completed() -> None:
    indexer = _Indexer()
    obj = _orchestrator(_scan_executor=None, _indexer=indexer)
    await obj._remove_missing_documents(
        SimpleNamespace(scanned_paths={"a"}),
        _progress(ScanStatus.ERROR),
    )
    assert indexer.calls == []


@sync_async
async def test_remove_missing_documents_calls_indexer(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_module.config, "SCAN_REMOVE_MISSING_DOCUMENTS", True)
    indexer = _Indexer((2, 0))
    obj = _orchestrator(_scan_executor=None, _indexer=indexer)
    await obj._remove_missing_documents(
        SimpleNamespace(scanned_paths={"a", "b"}),
        _progress(),
    )
    assert indexer.calls == [{"a", "b"}]


@sync_async
async def test_remove_missing_documents_logs_and_continues(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_module.config, "SCAN_REMOVE_MISSING_DOCUMENTS", True)
    obj = _orchestrator(_scan_executor=None, _indexer=_Indexer(fail=True))
    await obj._remove_missing_documents(
        SimpleNamespace(scanned_paths={"a"}),
        _progress(),
    )


@sync_async
async def test_rebuild_identifier_index_skips_without_indexer() -> None:
    bus = _Bus()
    obj = _orchestrator(
        _scan_executor=None,
        _identifier_indexer=None,
        _event_bus=bus,
        _last_scan_progress=None,
    )
    await obj._rebuild_identifier_index(
        _progress(),
        scan_started_at="t0",
        correlation_id="c",
        scan_id=1,
    )
    assert bus.events == []


@sync_async
async def test_rebuild_identifier_index_restores_final_status() -> None:
    bus = _Bus()
    indexer = _IdentifierIndexer()
    obj = _orchestrator(
        _scan_executor=None,
        _identifier_indexer=indexer,
        _event_bus=bus,
        _last_scan_progress=None,
    )
    progress = _progress()
    await obj._rebuild_identifier_index(
        progress,
        scan_started_at="t0",
        correlation_id="c",
        scan_id=1,
    )
    assert indexer.calls == ["t0"]
    assert progress.status == ScanStatus.COMPLETED
    assert progress.stage == "done"
    assert bus.events


@sync_async
async def test_rebuild_identifier_index_swallows_rebuild_error() -> None:
    class _Broken:
        def rebuild_changed_since(self, started_at: str) -> None:
            raise RuntimeError("boom")

    obj = _orchestrator(
        _scan_executor=None,
        _identifier_indexer=_Broken(),
        _event_bus=_Bus(),
        _last_scan_progress=None,
    )
    progress = _progress()
    await obj._rebuild_identifier_index(
        progress,
        scan_started_at="t0",
        correlation_id="c",
        scan_id=1,
    )
    assert progress.stage == "done"
