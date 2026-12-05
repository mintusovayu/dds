"""Файловая лизинг-блокировка для единственного владельца фоновых задач."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]


class FileLeaderLease:
    """Неблокирующая блокировка одного файла на хосте.

    POSIX: ``fcntl.flock``. Windows: ``msvcrt.locking``.
    Если ни один backend недоступен, блокировка не считается полученной:
    лучше отказаться от запуска, чем молча создать второй экземпляр.
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._fd: int | None = None
        self.acquired = False

    def acquire(self) -> bool:
        if self.acquired:
            return True
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600)
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
        elif msvcrt is not None:  # pragma: no cover - Windows
            try:
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"\0")
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError:
                os.close(fd)
                return False
        else:  # pragma: no cover - неизвестная платформа
            os.close(fd)
            return False
        self._fd = fd
        self.acquired = True
        return True

    def release(self) -> None:
        fd = self._fd
        self._fd = None
        self.acquired = False
        if fd is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                elif msvcrt is not None:  # pragma: no cover - Windows
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            finally:
                os.close(fd)


class InstanceLock(FileLeaderLease):
    """Блокировка одного экземпляра DDS на одну БД."""


async def watch_leader(
    lease: FileLeaderLease,
    on_acquire: Callable[[], None],
    *,
    interval_seconds: float = 5.0,
) -> None:
    """Периодически пытается получить lease и запускает задачи."""
    while True:
        await asyncio.sleep(interval_seconds)
        if lease.acquire():
            on_acquire()
            return
