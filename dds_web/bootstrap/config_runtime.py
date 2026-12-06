"""Загрузка конфигурации и настройка файлового логирования."""

from __future__ import annotations

import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dds_core.domain import config as core_config
from dds_core.infrastructure.log_format import JsonLogFormatter


def load_config(config_path: str) -> dict:
    """Читает и валидирует JSON-конфигурацию."""
    if not os.path.isfile(config_path):
        raise FileNotFoundError(
            f"Файл конфигурации не найден: {config_path}. "
            f"Скопируйте config.json.example в config.json "
            f"и измените параметры."
        )
    with open(config_path, encoding="utf-8") as f:
        return json.load(f)


def resolve_log_file_path(config: dict, config_path: str | None = None) -> str:
    """Возвращает путь лога: env override или dds.log_directory/dds.log."""
    override = os.environ.get("DDS_LOG_FILE")
    if override:
        return override
    log_directory = (
        str(config.get("dds", {}).get("log_directory") or "dds_logs").strip() or "dds_logs"
    )
    path = Path(log_directory).expanduser()
    if config_path is not None and not path.is_absolute():
        path = Path(config_path).expanduser().resolve().parent / path
    return str(path / "dds.log")


def resolve_log_level(value: object) -> int:
    """Преобразует имя/число уровня в числовой logging-уровень."""
    if isinstance(value, int):
        return value
    name = str(value).strip().upper()
    return logging.getLevelNamesMapping().get(name, logging.INFO)


def configure_dds_logging(log_file_path: str, level: int) -> logging.Logger:
    """Настраивает ротационное файловое логирование иерархии ``dds``."""
    log_dir = os.path.dirname(os.path.abspath(log_file_path))
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger("dds")
    for existing in list(logger.handlers):
        if getattr(existing, "_dds_file_handler", False):
            logger.removeHandler(existing)
            existing.close()

    handler = RotatingFileHandler(
        log_file_path,
        maxBytes=core_config.LOG_MAX_FILE_SIZE_MB * 1024 * 1024,
        backupCount=core_config.LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(JsonLogFormatter())
    handler.setLevel(level)
    setattr(handler, "_dds_file_handler", True)  # noqa: B010

    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False

    # Infrastructure/application loggers live outside the ``dds`` namespace.
    # Attach the same file handler to the root with a namespace filter so
    # dds_core/dds_web.bootstrap records reach the operational log too.
    root = logging.getLogger()

    class _DdsNamespaceFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            return record.name.startswith(("dds", "dds_core", "dds_web"))

    for existing in list(root.handlers):
        if getattr(existing, "_dds_file_handler", False):
            root.removeHandler(existing)
    handler.addFilter(_DdsNamespaceFilter())
    root.addHandler(handler)
    root.setLevel(min(root.level or level, level))
    return logger
