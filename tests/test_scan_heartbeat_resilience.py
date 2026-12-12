"""Transient heartbeat failures must not kill an active scan."""

from __future__ import annotations

import dds_core.application.scan.scan_orchestrator as module
import pytest


class _Repo:
    def __init__(self) -> None:
        self.calls = 0

    def touch_scan(self, *_args) -> None:
        self.calls += 1
        raise OSError("transient")


@pytest.mark.asyncio
async def test_heartbeat_touch_swallows_transient_error(monkeypatch) -> None:
    repo = _Repo()

    async def run(_executor, fn, *args):
        return fn(*args)

    monkeypatch.setattr(module, "run_blocking_in_executor", run)
    orchestrator = module.ScanOrchestrator.__new__(module.ScanOrchestrator)
    orchestrator._scan_executor = None
    orchestrator._scan_state_repository = repo
    await orchestrator._heartbeat_touch(1)
    assert repo.calls == 1
