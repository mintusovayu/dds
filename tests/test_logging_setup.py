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

import logging
from pathlib import Path

from dds_web.lifespan import configure_dds_logging, resolve_log_level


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
