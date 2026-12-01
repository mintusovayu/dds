"""JSONL-форматтер для логов DDS."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from .log_context import get_log_context


class JsonLogFormatter(logging.Formatter):
    """Форматирует каждую запись как одну JSON-строку.

    Сообщение может быть:

    - JSON-объектом события (``LoggingSubscriber``);
    - обычной текстовой строкой (например, ``dds.scan_pipeline``).

    В обоих случаях в запись добавляется контекст запуска: ``run_id``,
    версия приложения, build hash и версия схемы БД.
    """

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        try:
            parsed = json.loads(message)
        except (TypeError, ValueError):
            parsed = None

        if isinstance(parsed, dict):
            payload: dict[str, Any] = dict(parsed)
        else:
            payload = {"message": message}

        # В событии хранится epoch timestamp; в JSONL оставляем один
        # читаемый ISO-8601 timestamp с локальным offset.
        payload.pop("timestamp", None)
        payload["ts"] = (
            datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds")
        )
        payload["level"] = record.levelname
        payload["logger"] = record.name

        # Полный SQL нужен только в DEBUG; в WARNING/ERROR оставляем
        # ограниченный preview, чтобы не раздувать лог.
        if payload.get("event_type") == "db.query_slow" and record.levelno >= logging.WARNING:
            preview = payload.get("query_preview")
            if isinstance(preview, str) and preview:
                payload["query"] = preview

        # Пустые служебные поля только засоряют лог.
        for empty_key in ("source", "stage", "traceback"):
            if payload.get(empty_key) in ("", None):
                payload.pop(empty_key, None)

        for key, value in get_log_context().items():
            payload.setdefault(key, value)

        return json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            default=str,
        )
