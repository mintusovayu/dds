"""Кроссплатформенное управление деревом процессов DDS."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
from typing import Any


def process_group_kwargs() -> dict[str, Any]:
    """Аргументы Popen/create_subprocess для отдельной группы процессов."""
    if os.name == "nt":
        return {"creationflags": int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))}
    return {"start_new_session": True}


def _is_alive(process: Any) -> bool:
    returncode = getattr(process, "returncode", None)
    if returncode is not None:
        return False
    poll = getattr(process, "poll", None)
    if callable(poll):
        try:
            return poll() is None
        except OSError:
            return False
    return True


def _wait(process: Any, timeout: float) -> bool:
    wait = getattr(process, "wait", None)
    if not callable(wait):
        return not _is_alive(process)
    try:
        wait(timeout=timeout)
        return True
    except TypeError:
        # Тестовый/упрощённый процесс без timeout-аргумента.
        try:
            wait()
            return True
        except (TimeoutError, OSError):
            return False
    except (subprocess.TimeoutExpired, TimeoutError, OSError):
        return False


def terminate_process_tree(
    process: Any,
    *,
    timeout: float = 15.0,
    kill_timeout: float = 5.0,
    process_group: bool = False,
) -> None:
    """Останавливает процесс и, при необходимости, его группу.

    Сначала отправляется мягкий сигнал, затем — принудительный.
    ``process_group=True`` допустим только для процесса, запущенного
    с ``process_group_kwargs()``; иначе можно затронуть родительскую
    группу.
    """
    pid = getattr(process, "pid", None)
    if not _is_alive(process) and not process_group:
        return

    if process_group and isinstance(pid, int) and pid > 0:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=timeout,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        else:
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except OSError:
                # Группа могла уже завершиться; ниже останется обычный terminate.
                pass

    terminate = getattr(process, "terminate", None)
    if callable(terminate):
        try:
            terminate()
        except (ProcessLookupError, OSError):
            pass

    if _wait(process, timeout):
        # Группа могла остаться с потомками; добиваем только если она наша.
        if process_group and isinstance(pid, int) and pid > 0 and os.name != "nt":
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass
        return

    if process_group and isinstance(pid, int) and pid > 0 and os.name != "nt":
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
    kill = getattr(process, "kill", None)
    if callable(kill):
        try:
            kill()
        except (ProcessLookupError, OSError):
            pass
    _wait(process, kill_timeout)


async def terminate_process_tree_async(
    process: Any,
    *,
    timeout: float = 15.0,
    kill_timeout: float = 5.0,
    process_group: bool = False,
) -> None:
    """Асинхронная обёртка над :func:`terminate_process_tree`."""
    await asyncio.to_thread(
        terminate_process_tree,
        process,
        timeout=timeout,
        kill_timeout=kill_timeout,
        process_group=process_group,
    )
