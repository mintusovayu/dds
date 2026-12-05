"""Файловая лизинг-блокировка фоновых задач."""

from __future__ import annotations

import threading

from dds_web.bootstrap.leader_lease import FileLeaderLease


def _run(coro):
    box: dict[str, object] = {}

    def runner() -> None:
        try:
            box["value"] = __import__("asyncio").run(coro)
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def test_only_one_lease_owner(tmp_path) -> None:
    path = tmp_path / "leader.lock"
    first = FileLeaderLease(path)
    second = FileLeaderLease(path)
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_watch_leader_acquires_after_release(tmp_path) -> None:
    import asyncio

    from dds_web.bootstrap.leader_lease import FileLeaderLease, watch_leader

    async def scenario() -> None:
        first = FileLeaderLease(tmp_path / "leader.lock")
        second = FileLeaderLease(tmp_path / "leader.lock")
        assert first.acquire()
        activated = []
        task = asyncio.create_task(
            watch_leader(second, lambda: activated.append(True), interval_seconds=0.01)
        )
        await asyncio.sleep(0.03)
        assert not activated
        first.release()
        await asyncio.wait_for(task, timeout=1)
        assert activated == [True]
        second.release()

    _run(scenario())
