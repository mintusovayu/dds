"""Атомарный файл статуса запуска для супервизора."""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

_logger = logging.getLogger("dds.startup_status")
_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8)


def write_startup_status(
    path: str | Path | None,
    *,
    phase: str,
    message: str = "",
    ready: bool = False,
    error: str = "",
    started_at: float | None = None,
    stage: str = "",
    progress: float | None = None,
    bytes_done: int = 0,
    bytes_total: int = 0,
    db_path: str = "",
    database_mode: str = "",
) -> dict[str, Any]:
    """Записывает статус через временный файл и ``os.replace``.

    Args:
        path: путь к JSON-файлу; ``None`` — no-op.
        phase: текущая фаза запуска.
        message: человекочитаемое описание.
        ready: готов ли application worker.
        error: текст ошибки при неудаче.
        started_at: время старта (epoch); сохраняется между вызовами.
        stage: подэтап длительной операции (snapshot/compress/verify).
        progress: процент выполнения 0–100.
        bytes_done: обработано байт/страниц.
        bytes_total: всего байт/страниц.

    Returns:
        Записанный словарь.
    """

    now = time.time()
    payload = {
        "phase": phase,
        "message": message,
        "pid": os.getpid(),
        "started_at": started_at if started_at is not None else now,
        "updated_at": now,
        "ready": bool(ready),
        "error": error,
        "stage": stage,
        "progress": progress,
        "bytes_done": int(bytes_done),
        "bytes_total": int(bytes_total),
        "db_path": db_path,
        "database_mode": database_mode,
    }
    if path is None:
        return payload
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        last_error: OSError | None = None
        for delay in (0.0, *_RETRY_DELAYS):
            if delay:
                time.sleep(delay)
            try:
                os.replace(temporary, target)
                return payload
            except OSError as exc:
                last_error = exc
        _logger.warning(
            "startup status replace failed after retries: %s -> %s: %s",
            temporary,
            target,
            last_error,
        )
        payload["write_error"] = str(last_error or "replace failed")
        return payload
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def read_startup_status(path: str | Path | None) -> dict[str, Any] | None:
    """Читает статус; повреждённый/отсутствующий файл → ``None``."""

    if path is None:
        return None
    target = Path(path)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return raw if isinstance(raw, dict) else None
