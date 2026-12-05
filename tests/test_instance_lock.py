"""Блокировка единственного экземпляра DDS."""

from __future__ import annotations

from dds_web.bootstrap import leader_lease
from dds_web.bootstrap.leader_lease import FileLeaderLease, InstanceLock


def test_instance_lock_allows_only_one(tmp_path) -> None:
    path = tmp_path / "db.instance.lock"
    first = InstanceLock(path)
    second = InstanceLock(path)
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_lock_does_not_fake_acquire_without_backends(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(leader_lease, "fcntl", None)
    monkeypatch.setattr(leader_lease, "msvcrt", None)
    lock = FileLeaderLease(tmp_path / "lock")
    assert lock.acquire() is False
    assert lock.acquired is False
