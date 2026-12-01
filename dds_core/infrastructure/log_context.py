"""Контекст выполнения, добавляемый во все записи лога.

Контекст общий для процесса: подписчик логирования работает в
отдельной asyncio-задаче, поэтому ContextVar, скопированный при её
создании, не увидел бы обновление версии БД после инициализации.
Для идентификаторов конкретного запроса используется
``correlation_id`` события.
"""

from __future__ import annotations

import threading
from typing import Any

_CONTEXT: dict[str, Any] = {}
_CONTEXT_LOCK = threading.Lock()


def set_log_context(**values: Any) -> dict[str, Any]:
    """Заменяет/дополняет контекст логирования.

    Args:
        **values: поля контекста, например ``run_id``, ``app_version``,
            ``build_hash``, ``db_schema_version``.

    Returns:
        Снимок предыдущего контекста для :func:`reset_log_context`.
    """

    with _CONTEXT_LOCK:
        previous = dict(_CONTEXT)
        _CONTEXT.update(values)
        return previous


def update_log_context(**values: Any) -> None:
    """Дополняет уже установленный контекст логирования."""

    with _CONTEXT_LOCK:
        _CONTEXT.update(values)


def get_log_context() -> dict[str, Any]:
    """Возвращает копию текущего контекста логирования."""

    with _CONTEXT_LOCK:
        return dict(_CONTEXT)


def reset_log_context(token: dict[str, Any]) -> None:
    """Восстанавливает контекст по снимку из :func:`set_log_context`."""

    with _CONTEXT_LOCK:
        _CONTEXT.clear()
        _CONTEXT.update(token)
