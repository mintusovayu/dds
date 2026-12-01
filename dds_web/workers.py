"""Проверка режима запуска worker-процессов."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping

_LOGGER = logging.getLogger(__name__)
_WORKER_ENV_KEYS = ("WEB_CONCURRENCY", "UVICORN_WORKERS", "GUNICORN_WORKERS")
_GUNICORN_WORKERS_RE = re.compile(r"--workers(?:=|\s+)(\d+)")


class MultiWorkerUnsupportedError(RuntimeError):
    """DDS не поддерживает несколько worker-процессов с in-memory auth."""


def _parse_workers(value: str | None) -> int:
    if not value:
        return 1
    try:
        return max(1, int(value.strip()))
    except ValueError:
        return 1


def requested_worker_count(environ: Mapping[str, str] | None = None) -> int:
    """Возвращает запрошенное число worker-процессов из окружения."""
    env = os.environ if environ is None else environ
    counts = [_parse_workers(env.get(key)) for key in _WORKER_ENV_KEYS]
    match = _GUNICORN_WORKERS_RE.search(env.get("GUNICORN_CMD_ARGS", ""))
    if match:
        counts.append(max(1, int(match.group(1))))
    return max(counts, default=1)


def ensure_single_worker(environ: Mapping[str, str] | None = None) -> None:
    """Запрещает multi-worker, если явно не разрешено оператором."""
    env = os.environ if environ is None else environ
    workers = requested_worker_count(env)
    if workers <= 1:
        return
    if env.get("DDS_ALLOW_MULTI_WORKER") == "1":
        _LOGGER.warning(
            "DDS запущен с %d worker-процессами; auth store должен быть "
            "доступен всем процессам, иначе сессии и пользователи не будут "
            "общими.",
            workers,
        )
        return
    raise MultiWorkerUnsupportedError(
        f"Обнаружено {workers} worker-процессов. Для multi-worker нужен "
        "общий auth store; текущая конфигурация его не гарантирует. "
        "Запустите один worker или явно установите DDS_ALLOW_MULTI_WORKER=1, "
        "понимая, что сессии не будут общими."
    )
