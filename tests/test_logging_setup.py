"""Тесты настройки файлового логирования (``dds_web.lifespan``).

Проверяют:

1. ``resolve_log_level`` — имена/числа/неизвестное значение;
2. ``configure_dds_logging`` — handler на иерархии ``dds`` пишет
   записи дочерних логгеров в файл;
3. идемпотентность — повторный вызов не дублирует handler'ы.

Тест изолирован: после проверки handler удаляется, глобальный
логгер ``dds`` возвращается в исходное состояние, чтобы не влиять
на другие тесты.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from dds_web.lifespan import configure_dds_logging, resolve_log_file_path, resolve_log_level


def _cleanup_dds_handlers(logger: logging.Logger) -> None:
    """Удаляет handlers, установленные ``configure_dds_logging``."""
    for handler in list(logger.handlers):
        if getattr(handler, "_dds_file_handler", False):
            logger.removeHandler(handler)
            handler.close()
    logger.setLevel(logging.NOTSET)
    logger.propagate = True


def test_resolve_log_level() -> None:
    """Имена и числа преобразуются; неизвестное — INFO."""
    assert resolve_log_level("INFO") == logging.INFO
    assert resolve_log_level(" debug ") == logging.DEBUG
    assert resolve_log_level(logging.WARNING) == logging.WARNING
    assert resolve_log_level("unknown-level") == logging.INFO


def test_configure_dds_logging_writes_child_records(tmp_path: Path) -> None:
    """Записи дочерних логгеров попадают в файл через handler ``dds``."""
    log_file = tmp_path / "dds.log"
    logger = configure_dds_logging(str(log_file), logging.INFO)
    try:
        assert logger.level == logging.INFO
        assert logger.propagate is False
        assert sum(1 for h in logger.handlers if getattr(h, "_dds_file_handler", False)) == 1

        logging.getLogger("dds.scan_pipeline").info("stage-done")
        logging.getLogger("dds.events").warning("buffer-lost")

        content = log_file.read_text(encoding="utf-8")
        assert "stage-done" in content
        assert "buffer-lost" in content
        assert "dds.scan_pipeline" in content
        assert "dds.events" in content
        lines = [line for line in content.splitlines() if line]
        assert lines
        for line in lines:
            assert json.loads(line)["level"] in {"INFO", "WARNING", "ERROR"}
    finally:
        _cleanup_dds_handlers(logger)


def test_configure_dds_logging_is_idempotent(tmp_path: Path) -> None:
    """Повторная настройка не дублирует handler'ы."""
    log_file = tmp_path / "dds.log"
    logger = configure_dds_logging(str(log_file), logging.INFO)
    try:
        configure_dds_logging(str(log_file), logging.DEBUG)
        markers = [h for h in logger.handlers if getattr(h, "_dds_file_handler", False)]
        assert len(markers) == 1
        assert logger.level == logging.DEBUG
    finally:
        _cleanup_dds_handlers(logger)


def test_resolve_log_file_path_defaults_to_dds_logs(monkeypatch) -> None:
    monkeypatch.delenv("DDS_LOG_FILE", raising=False)
    assert resolve_log_file_path({"dds": {"log_directory": "dds_logs"}}) == "dds_logs/dds.log"
    assert resolve_log_file_path({"dds": {}}) == "dds_logs/dds.log"


def test_resolve_log_file_path_env_override(monkeypatch) -> None:
    monkeypatch.setenv("DDS_LOG_FILE", "/tmp/custom.log")
    assert resolve_log_file_path({"dds": {"log_directory": "ignored"}}) == "/tmp/custom.log"


def test_resolve_log_file_path_relative_to_config(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    assert resolve_log_file_path({"dds": {"log_directory": "logs"}}, str(config_path)) == str(
        tmp_path / "logs" / "dds.log"
    )
