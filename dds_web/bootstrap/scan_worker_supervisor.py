"""Автозапуск и перезапуск отдельного scan-worker-процесса."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

from .process_control import process_group_kwargs, terminate_process_tree_async


class ScanWorkerSupervisor:
    """Держит scan-worker запущенным, пока жив web-процесс."""

    def __init__(self, config_path: str, effective_db_path: str = "") -> None:
        self._config_path = config_path
        self._effective_db_path = effective_db_path
        self._root = Path(__file__).resolve().parents[2]
        self._process: Any = None
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._process_group = False

    def _spawn(self) -> Any:
        env = dict(os.environ)
        env.setdefault("PYTHONPATH", str(self._root))
        if self._effective_db_path:
            env["DDS_EFFECTIVE_DB_PATH"] = self._effective_db_path
        self._process_group = True
        return asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "dds_web.bootstrap.scan_worker",
            "--config",
            self._config_path,
            cwd=str(self._root),
            env=env,
            **process_group_kwargs(),
        )

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stopping = False
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        delay = 1.0
        proc: Any = None
        try:
            while not self._stopping:
                proc = await self._spawn()
                self._process = proc
                print(f"INFO:     scan-worker запущен (pid={proc.pid})")
                code = await proc.wait()
                # Reap any descendants that outlived their group leader.
                if self._process_group:
                    await terminate_process_tree_async(
                        proc, timeout=1, kill_timeout=1, process_group=True
                    )
                self._process = None
                proc = None
                if self._stopping:
                    return
                print(
                    f"WARNING:  scan-worker завершился (code={code}); "
                    f"перезапуск через {delay:.1f} с"
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
        finally:
            if proc is not None and getattr(proc, "returncode", None) is None:
                if self._process_group:
                    await terminate_process_tree_async(
                        proc, timeout=10, kill_timeout=5, process_group=True
                    )
                else:
                    proc.terminate()
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=10)
                    except TimeoutError:
                        proc.kill()
                        await proc.wait()
            self._process = None

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        self._task = None
        proc = self._process
        self._process = None
        if proc is not None and proc.returncode is None:
            if self._process_group:
                await terminate_process_tree_async(
                    proc,
                    timeout=10,
                    kill_timeout=5,
                    process_group=True,
                )
            else:
                # Упрощённые/тестовые процессы без отдельной группы.
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=10)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
