"""Supervisor scan-worker."""

from __future__ import annotations

import asyncio
import threading

from dds_web.bootstrap.scan_worker_supervisor import ScanWorkerSupervisor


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


def test_supervisor_stops_child() -> None:
    class _Proc:
        pid = 123
        returncode = None

        def __init__(self) -> None:
            self.done = asyncio.Event()

        async def wait(self):
            await self.done.wait()
            self.returncode = 0
            return 0

        def terminate(self):
            self.done.set()

        def kill(self):
            self.done.set()

    async def scenario() -> None:
        supervisor = ScanWorkerSupervisor("config.json")
        proc = _Proc()

        async def spawn():
            return proc

        supervisor._spawn = spawn  # type: ignore[method-assign]
        await supervisor.start()
        await asyncio.sleep(0.01)
        await supervisor.stop()

    _run(scenario())


def test_supervisor_cancellation_terminates_child() -> None:
    class _Proc:
        pid = 321
        returncode = None

        def __init__(self) -> None:
            self.done = asyncio.Event()
            self.terminated = False

        async def wait(self):
            await self.done.wait()
            self.returncode = 0
            return 0

        def terminate(self):
            self.terminated = True
            self.done.set()

        def kill(self):
            self.terminated = True
            self.done.set()

    async def scenario() -> None:
        supervisor = ScanWorkerSupervisor("config.json")
        proc = _Proc()

        async def spawn():
            return proc

        supervisor._spawn = spawn  # type: ignore[method-assign]
        await supervisor.start()
        await asyncio.sleep(0.02)
        task = supervisor._task
        assert task is not None
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert proc.terminated is True
        assert supervisor._process is None

    _run(scenario())
