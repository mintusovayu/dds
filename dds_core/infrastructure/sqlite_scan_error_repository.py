"""
SQLite-реализация отчёта об ошибках сканирования (ADR-009).

Модуль предоставляет :class:`SqliteScanErrorRepository` — реализацию
доменного контракта ``IScanErrorRepository`` поверх SQLite. Это
единственная точка SQL-запросов к таблице ``scan_errors``.

Архитектурная роль:

+----------------------------------+----------------------------------+
| Слой                             | Ответственность                  |
+==================================+==================================+
| ``IScanErrorRepository`` (domain)| Контракт чтения/записи отчёта.   |
+----------------------------------+----------------------------------+
| ``SqliteScanErrorRepository``    | SQL к ``scan_errors``.           |
| (infrastructure, этот модуль)    |                                  |
+----------------------------------+----------------------------------+
| ``ScanPipeline``, ``api.py``     | Потребители контракта.           |
+----------------------------------+----------------------------------+

Используется ``IDatabase`` (не ``sqlite3.Connection`` напрямую):
сохраняется единый пул соединений и диагностика запросов
(``DatabaseQuerySlow``, ``DatabaseError``).

Принципы:

- реализует доменный Protocol (инверсия зависимостей);
- единственная точка SQL для ``scan_errors``;
- не содержит бизнес-логики классификации ошибок;
- не выполняет логирования;
- потокобезопасен: не хранит изменяемого состояния,
  потокобезопасность БД обеспечивает ``SQLiteAdapter``.

Схема таблицы — в :mod:`dds_core.infrastructure.database`
(``_SCHEMA_SCAN_ERRORS``, миграция v7).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from ..domain.interfaces import IDatabase
from ..domain.models import ScanError, ScanErrorCode

# ----------------------------------------------------------------------
# SQL-шаблоны
# ----------------------------------------------------------------------

_SQL_INSERT = (
    "INSERT INTO scan_errors "
    "(scan_id, doc_id, file_path, stage, error_code, message, occurred_at, "
    " page_number, error_type, attempt, duration_ms, file_size) "
    "VALUES (?, ?, ?, ?, ?, ?, COALESCE(NULLIF(?, ''), datetime('now')), "
    "        ?, ?, ?, ?, ?)"
)
"""Вставка одной ошибки.

``occurred_at``: пустая строка заменяется на ``datetime('now')``
(UTC, формат SQLite). Это позволяет вызывающему коду не заполнять
время для диагностических записей.
"""

_SQL_SELECT_BY_SCAN = (
    "SELECT error_id, scan_id, doc_id, file_path, stage, error_code, "
    "message, occurred_at, page_number, error_type, attempt, "
    "duration_ms, file_size "
    "FROM scan_errors WHERE scan_id = ? "
    "ORDER BY error_id LIMIT ? OFFSET ?"
)
"""Постраничная выборка ошибок сканирования."""

_SQL_COUNT_BY_SCAN = "SELECT count(*) FROM scan_errors WHERE scan_id = ?"
"""Количество ошибок сканирования."""

_SQL_DELETE_BY_SCAN = "DELETE FROM scan_errors WHERE scan_id = ?"
"""Удаление ошибок сканирования."""

_SQL_SCAN_COUNTS = (
    "SELECT scan_id, count(*) AS errors FROM scan_errors GROUP BY scan_id ORDER BY scan_id DESC"
)
"""Количество ошибок по сканированиям."""

_SQL_ROWS_TOTAL = "SELECT count(*) FROM scan_errors"
"""Общее количество строк отчёта."""

_SQL_SCANS_TOTAL = "SELECT count(DISTINCT scan_id) FROM scan_errors"
"""Количество сканирований с ошибками."""

_SQL_SIZE_BYTES = "SELECT COALESCE(SUM(pgsize), 0) FROM dbstat WHERE name = 'scan_errors'"
"""Оценка размера таблицы через ``dbstat``.

``dbstat`` — виртуальная таблица SQLite, доступная не во всех
сборках. При отсутствии выбрасывается ``sqlite3.OperationalError``;
:meth:`SqliteScanErrorRepository.get_stats` перехватывает его и
переходит к оценке по длинам текстовых колонок.
"""

_SQL_SIZE_ESTIMATE = (
    "SELECT COALESCE(SUM("
    "length(file_path) + length(stage) + length(error_code) + "
    "length(message) + length(COALESCE(doc_id, '')) + length(occurred_at)"
    "), 0) FROM scan_errors"
)
"""Грубая оценка объёма текстовых данных отчёта.

Используется как fallback, если ``dbstat`` недоступен. Не учитывает
накладные расходы страниц/индексов, но даёт представление о росте
таблицы при мониторинге.
"""


class SqliteScanErrorRepository:
    """Реализация ``IScanErrorRepository`` поверх SQLite.

    Attributes:
        _db: Абстракция базы данных.
    """

    def __init__(self, db: IDatabase) -> None:
        """Инициализирует репозиторий.

        Args:
            db: Реализация ``IDatabase`` для выполнения SQL.
        """
        self._db = db

    # ------------------------------------------------------------------
    # Запись
    # ------------------------------------------------------------------

    def record_many(self, errors: Sequence[ScanError]) -> int:
        """Записывает пакет ошибок одной транзакцией.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Если последовательность пуста — возврат ``0``.      |
        +---+-----------------------------------------------------+
        | 2 | Формирование списка ``(sql, params)`` для            |
        |   | ``execute_write_many`` (одна транзакция).           |
        +---+-----------------------------------------------------+
        | 3 | Возврат количества записей.                         |
        +---+-----------------------------------------------------+

        Args:
            errors: Записи об ошибках.

        Returns:
            Количество вставленных записей.

        Raises:
            sqlite3.IntegrityError: Если ``scan_id`` отсутствует в
                ``scan_state`` (нарушение внешнего ключа).
        """
        if not errors:
            return 0

        queries: list[tuple[str, tuple]] = []
        for error in errors:
            queries.append(
                (
                    _SQL_INSERT,
                    (
                        error.scan_id,
                        error.doc_id,
                        error.file_path,
                        error.stage,
                        error.error_code.value,
                        error.message,
                        error.occurred_at,
                        error.page_number,
                        error.error_type,
                        error.attempt,
                        error.duration_ms,
                        error.file_size,
                    ),
                )
            )

        self._db.execute_write_many(queries)
        return len(queries)

    # ------------------------------------------------------------------
    # Чтение
    # ------------------------------------------------------------------

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanError]:
        """Возвращает ошибки сканирования постранично.

        Args:
            scan_id: Идентификатор сканирования.
            limit: Максимальное число записей (1..1000).
            offset: Смещение (>= 0).

        Returns:
            Список ошибок, упорядоченный по ``error_id``.
        """
        safe_limit = max(1, min(int(limit), 1000))
        safe_offset = max(0, int(offset))
        rows = self._db.execute(
            _SQL_SELECT_BY_SCAN,
            (scan_id, safe_limit, safe_offset),
        )
        return [_row_to_error(row) for row in rows]

    def count_by_scan(self, scan_id: int) -> int:
        """Возвращает количество ошибок сканирования.

        Args:
            scan_id: Идентификатор сканирования.

        Returns:
            Количество записей (0, если ошибок нет).
        """
        rows = self._db.execute(_SQL_COUNT_BY_SCAN, (scan_id,))
        return int(rows[0][0]) if rows else 0

    def get_scan_counts(self) -> dict[int, int]:
        """Возвращает количество ошибок по сканированиям.

        Returns:
            Словарь ``{scan_id: error_count}``.
        """
        rows = self._db.execute(_SQL_SCAN_COUNTS)
        return {int(row[0]): int(row[1]) for row in rows}

    def get_stats(self) -> dict[str, int]:
        """Возвращает статистику хранения отчёта.

        Размер таблицы оценивается через ``dbstat``; если виртуальная
        таблица недоступна в сборке SQLite, ``size_bytes = 0``.

        Returns:
            Словарь с ключами ``rows_total``, ``scans_total``,
            ``size_bytes``.
        """
        rows_total = self._db.execute(_SQL_ROWS_TOTAL)
        scans_total = self._db.execute(_SQL_SCANS_TOTAL)
        try:
            size_rows = self._db.execute(_SQL_SIZE_BYTES)
            size_bytes = int(size_rows[0][0]) if size_rows else 0
        except sqlite3.Error:
            # ``dbstat`` недоступен в этой сборке SQLite — оцениваем
            # объём по длинам текстовых колонок.
            try:
                estimate_rows = self._db.execute(_SQL_SIZE_ESTIMATE)
                size_bytes = int(estimate_rows[0][0]) if estimate_rows else 0
            except sqlite3.Error:
                size_bytes = 0

        return {
            "rows_total": int(rows_total[0][0]) if rows_total else 0,
            "scans_total": int(scans_total[0][0]) if scans_total else 0,
            "size_bytes": size_bytes,
        }

    # ------------------------------------------------------------------
    # Удаление
    # ------------------------------------------------------------------

    def delete_by_scan(self, scan_id: int) -> int:
        """Удаляет ошибки одного сканирования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Подсчёт текущего количества записей.                |
        +---+-----------------------------------------------------+
        | 2 | ``DELETE FROM scan_errors WHERE scan_id = ?``.      |
        +---+-----------------------------------------------------+
        | 3 | Возврат количества удалённых записей.               |
        +---+-----------------------------------------------------+

        Args:
            scan_id: Идентификатор сканирования.

        Returns:
            Количество удалённых записей.
        """
        deleted = self.count_by_scan(scan_id)
        if deleted:
            self._db.execute_write(_SQL_DELETE_BY_SCAN, (scan_id,))
        return deleted


def _row_to_error(row: tuple) -> ScanError:
    """Преобразует строку БД в доменную модель ``ScanError``.

    Неизвестный ``error_code`` (например, запись, добавленная вручную
    или из будущей версии) маппится в ``INDEX_PLAN_ERROR``: отчёт не
    должен падать из-за одной некорректной строки, а сообщение
    сохраняется без потерь.

    Args:
        row: Кортеж ``(error_id, scan_id, doc_id, file_path, stage,
            error_code, message, occurred_at, page_number, error_type,
            attempt, duration_ms, file_size)``.

    Returns:
        Доменная модель ошибки.
    """
    raw_code = str(row[5])
    try:
        error_code = ScanErrorCode(raw_code)
    except ValueError:
        error_code = ScanErrorCode.INDEX_PLAN_ERROR

    return ScanError(
        error_id=int(row[0]),
        scan_id=int(row[1]),
        doc_id=str(row[2]) if row[2] is not None else None,
        file_path=str(row[3]),
        stage=str(row[4]),
        error_code=error_code,
        message=str(row[6]),
        occurred_at=str(row[7]),
        page_number=int(row[8]) if row[8] is not None else None,
        error_type=str(row[9]),
        attempt=int(row[10]),
        duration_ms=float(row[11]),
        file_size=int(row[12]),
    )
