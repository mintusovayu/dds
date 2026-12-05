"""Атомарный файл статуса запуска для супервизора."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


def write_startup_status(
    path: str | Path | None,
    *,
    phase: str,
    message: str = "",
    ready: bool = False,
    error: str = "",
    started_at: float | None = None,
) -> dict[str, Any]:
    """Записывает статус через временный файл и ``os.replace``.

    Args:
        path: путь к JSON-файлу; ``None`` — no-op.
        phase: текущая фаза запуска.
        message: человекочитаемое описание.
        ready: готов ли application worker.
        error: текст ошибки при неудаче.
        started_at: время старта (epoch); сохраняется между вызовами.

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
    }
    if path is None:
        return payload
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporary, target)
    return payload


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
