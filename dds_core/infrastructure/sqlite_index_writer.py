"""
Реализация ``IIndexWriter`` через SQLite FTS5.

Модуль предоставляет класс :class:`SqliteIndexWriter`, который
преобразует доменную модель ``DocumentIndexPlan`` в SQL-запросы
для SQLite FTS5 и выполняет их через абстракцию ``IDatabase``.

SQL-специфика, вынесенная из application-слоя:

До Фазы 5 SQL-строки для индексации формировались в
``dds_core/application/query_builder.py``, что нарушало слоистость:
application не должен знать о конкретном бэкенде БД. Фаза 5
переносит SQL-формирование в infrastructure:

+----------------------------------+----------------------------------+
| Слой                             | Ответственность                  |
+==================================+==================================+
| ``build_index_plan``             | Формирует ``DocumentIndexPlan`` —|
| (application)                    | доменную модель с метаданными    |
|                                  | и страницами.                    |
+----------------------------------+----------------------------------+
| :class:`SqliteIndexWriter`       | Преобразует ``DocumentIndexPlan``|
| (infrastructure, этот модуль)    | в SQL-запросы SQLite FTS5 и      |
|                                  | выполняет их через ``IDatabase``.|
+----------------------------------+----------------------------------+

Такое разделение позволяет заменить SQLite на другой бэкенд
(например, PostgreSQL) без изменения application-кода: достаточно
реализовать новый ``IIndexWriter``.

Схема БД, с которой работает writer:

+-----------------------+--------------------------------------------+
| Таблица               | Колонки, заполняемые writer'ом             |
+=======================+============================================+
| ``documents``         | ``doc_id``, ``file_path``, ``file_hash``,  |
|                       | ``file_size``, ``page_count``,             |
|                       | ``indexed_at``, ``last_modified``,         |
|                       | ``cached_size``, ``cached_mtime``          |
+-----------------------+--------------------------------------------+
| ``text_index_fts``    | ``doc_id``, ``page_number``,               |
|                       | ``text_content``, ``normalized_text``      |
+-----------------------+--------------------------------------------+

Поля ``object_code``, ``discipline_code``, ``document_type_code``,
``unmatched_flag`` **не заполняются** при первичной индексации —
они проставляются вторичным сканированием
(``DocumentMetadataService.update_all_documents``).

Идемпотентность:

- **``write_plan``** — перед ``INSERT OR REPLACE INTO documents``
  и ``INSERT INTO text_index_fts`` выполняется ``DELETE FROM ...``
  для соответствующих ``doc_id``. Это гарантирует чистую
  перезапись без остатка старых страниц.
- **``write_plans_batch``** — каждый план обёрнут в ``SAVEPOINT``
  (см. ``SQLiteAdapter.execute_write_batched_documents``).
  Ошибка в одном плане не влияет на остальные.
- **``remove_document``** — ``DELETE`` несуществующего ``doc_id``
  не выбрасывает исключение (no-op).

Потокобезопасность:

Класс не хранит изменяемого состояния. Потокобезопасность записи
обеспечивается ``SQLiteAdapter`` (``_write_lock`` на выделенном
write-соединении).

Принципы:
- Реализует ``IIndexWriter`` (инверсия зависимостей).
- Единственная точка формирования SQL для записи индекса.
- Не содержит бизнес-логики индексирования (это в ``build_index_plan``).
- Не выполняет логирования.

Реализуемые интерфейсы:
    ``IIndexWriter`` — абстракция записи плана индексации.
"""

from __future__ import annotations

import sqlite3

from ..domain import config
from ..domain.index_plan import DocumentIndexPlan
from ..domain.index_writer import IndexWriteError
from ..domain.interfaces import IDatabase
from ..domain.text_normalization import normalize_text

# ----------------------------------------------------------------------
# Шаблоны SQL-запросов
# ----------------------------------------------------------------------

_SQL_DELETE_PAGE_FTS = (
    "DELETE FROM text_index_fts WHERE rowid IN (SELECT rowid FROM page_text WHERE doc_id = ?)"
)
"""Удаление страниц документа из contentless page FTS."""

_SQL_DELETE_DOC_FTS = (
    "DELETE FROM document_search_fts WHERE rowid IN (SELECT rowid FROM documents WHERE doc_id = ?)"
)
"""Удаление doc-level FTS-строки документа."""

_SQL_DELETE_PAGE_TEXT = "DELETE FROM page_text WHERE doc_id = ?"
"""Удаление read-model текста страниц (ADR-010)."""

_SQL_DELETE_DOCUMENT = "DELETE FROM documents WHERE doc_id = ?"
"""Удаление записи документа из таблицы ``documents``.

Используется перед ``INSERT OR REPLACE`` для гарантированной
чистой перезаписи (на случай, если схема когда-либо изменится
и ``INSERT OR REPLACE`` не покроет все колонки).
"""

_SQL_INSERT_DOCUMENT = (
    "INSERT INTO documents "
    "(doc_id, file_path, file_hash, file_size, page_count, "
    " indexed_at, last_modified, cached_size, cached_mtime) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(doc_id) DO UPDATE SET "
    "file_path = excluded.file_path, "
    "file_hash = excluded.file_hash, "
    "file_size = excluded.file_size, "
    "page_count = excluded.page_count, "
    "indexed_at = excluded.indexed_at, "
    "last_modified = excluded.last_modified, "
    "cached_size = excluded.cached_size, "
    "cached_mtime = excluded.cached_mtime"
)
"""Вставка/обновление метаданных документа.

``cached_size`` и ``cached_mtime`` заполняются теми же значениями,
что ``file_size`` и ``last_modified`` — это инвариант ленивого
хеширования (см. ``dds_core/application/scan_pipeline.py``).
"""

_SQL_INSERT_PAGE_TEXT = (
    "INSERT OR REPLACE INTO page_text (doc_id, page_number, text_content) VALUES (?, ?, ?)"
)
"""Вставка страницы в read-model ``page_text`` (ADR-010)."""

_SQL_INSERT_PAGE_FTS = (
    "INSERT INTO text_index_fts(rowid, normalized_text) "
    "SELECT rowid, ? FROM page_text WHERE doc_id = ? AND page_number = ?"
)
"""Вставка нормализованной формы в contentless page FTS.

Строка ``page_text`` уже вставлена, поэтому ``last_insert_rowid()``
указывает на её rowid. Текст в FTS не хранится.
"""

_SQL_INSERT_DOC_FTS = (
    "INSERT INTO document_search_fts(rowid, normalized_text) "
    "SELECT rowid, ? FROM documents WHERE doc_id = ?"
)
"""Вставка doc-level FTS-строки с rowid документа."""


# ----------------------------------------------------------------------
# Реализация IIndexWriter
# ----------------------------------------------------------------------


class SqliteIndexWriter:
    """Запись плана индексации в SQLite FTS5.

    Преобразует ``DocumentIndexPlan`` в SQL-запросы и выполняет их
    через ``IDatabase``. Реализует ``IIndexWriter``.

    Пример использования::

        writer = SqliteIndexWriter(db_adapter)

        # Одиночная запись.
        writer.write_plan(plan)

        # Батчевая запись с промежуточными COMMIT.
        success, failed = writer.write_plans_batch(plans)

        # Удаление документа.
        writer.remove_document("doc_001")

    Attributes:
        _db: Абстракция базы данных для выполнения запросов.
    """

    def __init__(self, db: IDatabase) -> None:
        """Инициализирует writer.

        Args:
            db: Реализация ``IDatabase`` для выполнения SQL-запросов.
                В production — ``SQLiteAdapter``.
        """
        self._db = db

    def write_plan(self, plan: DocumentIndexPlan) -> None:
        """Записывает план индексации одного документа в БД.

        Операции:

        +----+----------------------------------------------------+
        | №  | Описание                                           |
        +====+====================================================+
        | 1  | ``_plan_to_queries(plan)`` → список SQL-запросов.  |
        +----+----------------------------------------------------+
        | 2  | ``db.execute_write_many(queries)`` → выполнение    |
        |    | всех запросов в одной транзакции.                  |
        +----+----------------------------------------------------+

        Атомарность:
            Все запросы выполняются в одной транзакции
            (``execute_write_many``). При ошибке любого запроса
            вся транзакция откатывается.

        Args:
            plan: План индексации документа.

        Raises:
            RuntimeError: Если адаптер БД закрыт.
            IndexWriteError: Доменная ошибка записи. Транзакция откатывается.
        """
        queries = self._plan_to_queries(plan)
        try:
            self._db.execute_write_many(queries)
        except (sqlite3.Error, RuntimeError) as exc:
            raise IndexWriteError("write_plan", exc) from exc

    def write_plans_batch(
        self,
        plans: list[DocumentIndexPlan],
        commit_interval: int = config.SCAN_COMMIT_INTERVAL,
    ) -> tuple[int, int]:
        """Записывает батч планов с SAVEPOINT-изоляцией.

        Операции:

        +----+----------------------------------------------------+
        | №  | Описание                                           |
        +====+====================================================+
        | 1  | ``document_batches = [_plan_to_queries(p) for p    |
        |    | in plans]`` — конвертация планов в списки запросов.|
        +----+----------------------------------------------------+
        | 2  | ``db.execute_write_batched_documents(              |
        |    | document_batches, commit_interval)`` — выполнение. |
        +----+----------------------------------------------------+
        | 3  | Возврат ``(success, failed)``.                     |
        +----+----------------------------------------------------+

        SAVEPOINT-изоляция:
            Каждый план обёрнут в ``SAVEPOINT`` (внутри
            ``execute_write_batched_documents``). Ошибка одного
            плана не откатывает успешно записанные планы.

        Args:
            plans: Список планов индексации. Пустой список →
                ``(0, 0)``.
            commit_interval: Количество планов между промежуточными
                ``COMMIT``. По умолчанию ``config.SCAN_COMMIT_INTERVAL``
                (500).

        Returns:
            Кортеж ``(успешно записанных, ошибочных)``.

        Raises:
            RuntimeError: Если адаптер БД закрыт.
            IndexWriteError: При фатальной ошибке транзакции.
        """
        if not plans:
            return 0, 0

        try:
            document_batches = [self._plan_to_queries(plan) for plan in plans]
            return self._db.execute_write_batched_documents(
                document_batches,
                commit_interval=commit_interval,
            )
        except (sqlite3.Error, RuntimeError) as exc:
            raise IndexWriteError("write_plans_batch", exc) from exc

    def remove_document(self, doc_id: str) -> None:
        """Удаляет документ из индекса.

        Удаляет страницы документа из ``text_index_fts`` и запись
        из ``documents``. Обе операции атомарны.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``DELETE FROM text_index_fts WHERE doc_id = ?``     |
        +---+-----------------------------------------------------+
        | 2 | ``DELETE FROM documents WHERE doc_id = ?``          |
        +---+-----------------------------------------------------+
        | 3 | ``db.execute_write_many([...])`` — атомарно.        |
        +---+-----------------------------------------------------+

        Идемпотентность:
            Удаление несуществующего ``doc_id`` не выбрасывает
            исключение (``DELETE`` без совпадений — no-op).

        Args:
            doc_id: Идентификатор документа.

        Raises:
            RuntimeError: Если адаптер БД закрыт.
            IndexWriteError: Любая ошибка записи.
        """
        queries = [
            (
                "DELETE FROM document_relations WHERE source_doc_id = ? OR target_doc_id = ?",
                (doc_id, doc_id),
            ),
            ("DELETE FROM document_family_members WHERE doc_id = ?", (doc_id,)),
            ("DELETE FROM tqr_resolutions WHERE doc_id = ?", (doc_id,)),
            ("DELETE FROM document_native_files WHERE doc_id = ?", (doc_id,)),
            (
                "DELETE FROM identifier_fts WHERE rowid IN "
                "(SELECT identifier_id FROM document_identifiers WHERE doc_id = ?)",
                (doc_id,),
            ),
            ("DELETE FROM document_identifiers WHERE doc_id = ?", (doc_id,)),
            ("DELETE FROM tag_evidence WHERE doc_id = ?", (doc_id,)),
            ("DELETE FROM tag_relation WHERE doc_id = ?", (doc_id,)),
            ("DELETE FROM tag_doc_state WHERE doc_id = ?", (doc_id,)),
            (_SQL_DELETE_PAGE_FTS, (doc_id,)),
            (_SQL_DELETE_PAGE_TEXT, (doc_id,)),
            (_SQL_DELETE_DOC_FTS, (doc_id,)),
            (_SQL_DELETE_DOCUMENT, (doc_id,)),
        ]
        try:
            self._db.execute_write_many(queries)
        except (sqlite3.Error, RuntimeError) as exc:
            raise IndexWriteError("remove_document", exc) from exc

    # ------------------------------------------------------------------
    # Вспомогательные методы
    # ------------------------------------------------------------------

    def _plan_to_queries(
        self,
        plan: DocumentIndexPlan,
    ) -> list[tuple[str, tuple]]:
        """Преобразует ``DocumentIndexPlan`` в список SQL-запросов.

        Порядок запросов (важен для корректной перезаписи):

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``DELETE FROM text_index_fts WHERE doc_id = ?``     |
        |   | — удаление старых страниц.                          |
        +---+-----------------------------------------------------+
        | 2 | ``DELETE FROM page_text WHERE doc_id = ?``          |
        |   | — удаление старого read-model (ADR-010).            |
        +---+-----------------------------------------------------+
        | 3 | ``DELETE FROM documents WHERE doc_id = ?``          |
        |   | — удаление старых метаданных.                       |
        +---+-----------------------------------------------------+
        | 4 | ``INSERT OR REPLACE INTO documents (...)``          |
        |   | — вставка новых метаданных.                         |
        +---+-----------------------------------------------------+
        | 5 | ``INSERT INTO text_index_fts`` и                    |
        |   | ``INSERT OR REPLACE INTO page_text`` — для каждой   |
        |   | страницы плана.                                     |
        +---+-----------------------------------------------------+

        Соответствует порядку, который ранее использовался в
        ``query_builder.build_document_queries``.

        Args:
            plan: План индексации документа.

        Returns:
            Список кортежей ``(SQL-запрос, параметры)``.
        """
        existing_title = self._db.execute(
            "SELECT COALESCE(doc_title, '') FROM documents WHERE doc_id = ?",
            (plan.doc_id,),
        )
        doc_title = str(existing_title[0][0]) if existing_title else ""
        doc_body = " ".join(
            [
                normalize_text(doc_title),
                normalize_text(plan.file_path),
                *(page.normalized_text for page in plan.pages),
            ]
        ).strip()

        queries: list[tuple[str, tuple]] = [
            (_SQL_DELETE_PAGE_FTS, (plan.doc_id,)),
            (_SQL_DELETE_PAGE_TEXT, (plan.doc_id,)),
            (_SQL_DELETE_DOC_FTS, (plan.doc_id,)),
            ("DELETE FROM tag_evidence WHERE doc_id = ?", (plan.doc_id,)),
            ("DELETE FROM tag_relation WHERE doc_id = ?", (plan.doc_id,)),
            ("DELETE FROM tag_doc_state WHERE doc_id = ?", (plan.doc_id,)),
            (
                _SQL_INSERT_DOCUMENT,
                (
                    plan.doc_id,
                    plan.file_path,
                    plan.file_hash,
                    plan.file_size,
                    plan.page_count,
                    plan.indexed_at,
                    plan.last_modified,
                    plan.file_size,  # cached_size
                    plan.last_modified,  # cached_mtime
                ),
            ),
            (_SQL_INSERT_DOC_FTS, (doc_body, plan.doc_id)),
        ]

        for page in plan.pages:
            # page_text хранит оригинал; FTS — только индекс нормализованной
            # формы. rowid берётся явным SELECT из page_text.
            queries.append(
                (
                    _SQL_INSERT_PAGE_TEXT,
                    (plan.doc_id, page.page_number, page.text),
                )
            )
            queries.append(
                (_SQL_INSERT_PAGE_FTS, (page.normalized_text, plan.doc_id, page.page_number))
            )

        return queries
