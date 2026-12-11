"""
Управление схемой базы данных DDS.

Этот модуль содержит класс DatabaseManager, который отвечает за
создание и миграцию схемы базы данных ядра DDS. Модуль использует
интерфейс IDatabase для взаимодействия с БД, не зная о конкретной
реализации (SQLite, PostgreSQL и т.д.).

Схема БД ядра DDS включает:

    documents               — метаданные документов.
    text_index_fts          — полнотекстовый индекс (FTS5).
    page_text               — read-model текста страниц (ADR-010).
    module_registry         — реестр модулей.
    scan_state              — состояние сканирования.
    scan_errors             — отчёт об ошибках сканирования (ADR-009).
    scan_metrics            — метрики этапов сканирования (ADR-011).
    schema_version          — версия схемы БД.
    object_reference        — справочник кодов объектов.
    object_reference_alias  — псевдонимы объектов (с языком).
    discipline_reference    — справочник кодов дисциплин.
    discipline_reference_alias — псевдонимы дисциплин (с языком).
    document_type_reference — справочник кодов типов документов.
    document_type_reference_alias — псевдонимы типов документов (с языком).

Проверка возможностей SQLite:

Перед созданием схемы выполняется проверка возможностей SQLite
методом ``_check_sqlite_capabilities``:

1. Версия SQLite должна быть не ниже 3.9 (FTS5 доступен
   начиная с этой версии, а также поддерживает базовые CTE).
2. Интеграционный пробник создаёт FTS5-таблицу в in-memory
   базе, вставляет строку и выполняет запрос с ``MATCH``,
   ``bm25()`` и ``snippet()`` в одном SELECT. Это ловит
   нестандартные сборки SQLite без поддержки FTS5.

Поиск в DDS использует двухзапросный подход (без CTE с FTS5-
функциями), поэтому требование SQLite ≥3.34 из предыдущих версий
снято.

Принципы:
- Модуль зависит от абстракции IDatabase, а не от SQLiteAdapter
  (инверсия зависимостей).
- Модуль не содержит бизнес-логики — только управление схемой.
- Все операции создания таблиц идемпотентны.
- Миграции выполняются в транзакциях.
- SQL-определения таблиц справочников вынесены в отдельный
  приватный метод, чтобы избежать дублирования кода при создании
  новых баз и при миграции существующих.
- Поведение ``ensure_core_schema`` зависит от текущей версии БД:
  если база создаётся впервые (версия 0), справочные таблицы
  создаются сразу с колонкой ``lang`` и записывается актуальная
  версия схемы. Если база уже существует (версия > 0),
  справочные таблицы не создаются, так как их создание и
  обновление выполняется миграциями.

Классы:
    DatabaseManager — управление схемой БД ядра DDS.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from ..domain import config
from ..domain.interfaces import IDatabase
from .wbs_backfill import WBS_BACKFILL

# ----------------------------------------------------------------------
# SQL-схемы таблиц ядра DDS
# ----------------------------------------------------------------------

_SCHEMA_VERSION_TABLE = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    description TEXT
)
"""

_SCHEMA_DOCUMENTS = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    file_hash TEXT NOT NULL UNIQUE,
    file_size INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 0,
    indexed_at TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    cached_size INTEGER NOT NULL DEFAULT 0,
    cached_mtime TEXT NOT NULL DEFAULT '',
    object_code TEXT,
    discipline_code TEXT,
    document_type_code TEXT,
    unmatched_flag INTEGER NOT NULL DEFAULT 0,
    doc_title TEXT NOT NULL DEFAULT '',
    building_object_code TEXT
)
"""

_SCHEMA_DOCUMENTS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_file_hash
ON documents (file_hash)
"""

_SCHEMA_DOCUMENTS_PATH_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_file_path
ON documents (file_path)
"""
_SCHEMA_DOCUMENTS_PATH_NOCASE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_path_nocase
ON documents (file_path COLLATE NOCASE)
"""

# Индексы для полей фильтрации
_SCHEMA_DOCUMENTS_OBJECT_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_object_code
ON documents (object_code)
"""

_SCHEMA_DOCUMENTS_DISCIPLINE_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_discipline_code
ON documents (discipline_code)
"""

_SCHEMA_DOCUMENTS_DOCUMENT_TYPE_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_document_type_code
ON documents (document_type_code)
"""

_SCHEMA_DOCUMENTS_UNMATCHED_FLAG_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_unmatched_flag
ON documents (unmatched_flag)
"""

_SCHEMA_DOCUMENTS_BUILDING_OBJECT_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_building_object_code
ON documents (building_object_code)
"""

_SCHEMA_DOCUMENTS_LAST_MODIFIED_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_last_modified
ON documents (last_modified, doc_id)
"""

_SCHEMA_SUGGESTION_TERM = """
CREATE TABLE IF NOT EXISTS suggestion_term (
    term TEXT PRIMARY KEY,
    display_text TEXT NOT NULL,
    frequency INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
)
"""
_SCHEMA_SUGGESTION_TERM_PREFIX_INDEX = """
CREATE INDEX IF NOT EXISTS idx_suggestion_term_prefix
ON suggestion_term (term COLLATE NOCASE)
"""

_SCHEMA_SUGGESTION_TERM_CONTEXT = """
CREATE TABLE IF NOT EXISTS suggestion_term_context (
    term TEXT NOT NULL,
    object_code TEXT NOT NULL DEFAULT '',
    discipline_code TEXT NOT NULL DEFAULT '',
    document_type_code TEXT NOT NULL DEFAULT '',
    frequency INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (term, object_code, discipline_code, document_type_code)
)
"""
_SCHEMA_SUGGESTION_TERM_CONTEXT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_suggestion_term_context_prefix
ON suggestion_term_context (term COLLATE NOCASE)
"""
_SCHEMA_QUERY_POPULARITY = """
CREATE TABLE IF NOT EXISTS query_popularity (
    query_key TEXT PRIMARY KEY,
    display_query TEXT NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT NOT NULL
)
"""
_SCHEMA_QUERY_POPULARITY_INDEX = """
CREATE INDEX IF NOT EXISTS idx_query_popularity_prefix
ON query_popularity (query_key COLLATE NOCASE)
"""

# Staging tables are swapped into the live dictionary atomically.
_SCHEMA_SUGGESTION_TERM_STAGING = """
CREATE TABLE IF NOT EXISTS suggestion_term_staging (
    term TEXT PRIMARY KEY,
    display_text TEXT NOT NULL,
    frequency INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
)
"""
_SCHEMA_SUGGESTION_TERM_CONTEXT_STAGING = """
CREATE TABLE IF NOT EXISTS suggestion_term_context_staging (
    term TEXT NOT NULL,
    object_code TEXT NOT NULL DEFAULT '',
    discipline_code TEXT NOT NULL DEFAULT '',
    document_type_code TEXT NOT NULL DEFAULT '',
    frequency INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (term, object_code, discipline_code, document_type_code)
)
"""

_DOCUMENTS_BASENAME_EXPR = (
    "substr(file_path, length(rtrim(file_path, "
    "replace(replace(file_path, '/', ''), '\\', ''))) + 1)"
)
_SCHEMA_TAG_ENTITY = """
CREATE TABLE IF NOT EXISTS tag_entity (
    tag TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'unknown',
    wbs TEXT NOT NULL DEFAULT '',
    type_code TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    instrument_type TEXT NOT NULL DEFAULT '',
    equipment TEXT NOT NULL DEFAULT '',
    panel TEXT NOT NULL DEFAULT '',
    pid TEXT NOT NULL DEFAULT '',
    location_drawing TEXT NOT NULL DEFAULT '',
    datasheet TEXT NOT NULL DEFAULT '',
    io_type TEXT NOT NULL DEFAULT '',
    line TEXT NOT NULL DEFAULT '',
    manufacturer TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    building TEXT NOT NULL DEFAULT '',
    cable_from TEXT NOT NULL DEFAULT '',
    cable_to TEXT NOT NULL DEFAULT '',
    cable_brand TEXT NOT NULL DEFAULT '',
    cable_size TEXT NOT NULL DEFAULT '',
    cable_length TEXT NOT NULL DEFAULT '',
    source_doc_id TEXT NOT NULL DEFAULT '',
    source_page INTEGER NOT NULL DEFAULT 0,
    source_title TEXT NOT NULL DEFAULT '',
    source_path TEXT NOT NULL DEFAULT '',
    confidence TEXT NOT NULL DEFAULT 'C',
    updated_at TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_TAG_EVIDENCE = """
CREATE TABLE IF NOT EXISTS tag_evidence (
    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag TEXT NOT NULL,
    kind TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    doc_id TEXT NOT NULL DEFAULT '',
    page INTEGER NOT NULL DEFAULT 0,
    doc_title TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.5,
    UNIQUE(tag, kind, field, value, doc_id, page)
)
"""

_SCHEMA_TAG_RELATION = """
CREATE TABLE IF NOT EXISTS tag_relation (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_tag TEXT NOT NULL,
    target_tag TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    doc_id TEXT NOT NULL DEFAULT '',
    page INTEGER NOT NULL DEFAULT 0,
    confidence REAL NOT NULL DEFAULT 0.5,
    UNIQUE(source_tag, target_tag, relation_type, doc_id, page)
)
"""

_SCHEMA_TAG_ALIAS = """
CREATE TABLE IF NOT EXISTS tag_alias (
    alias TEXT PRIMARY KEY,
    tag TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_TAG_DOC_STATE = """
CREATE TABLE IF NOT EXISTS tag_doc_state (
    doc_id TEXT PRIMARY KEY,
    indexed_at TEXT NOT NULL DEFAULT '',
    file_hash TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_TAG_ENTITY_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_entity_wbs_type
ON tag_entity (wbs, type_code)
"""

# v31: trigram FTS over tag_entity for substring searches without
# scanning 136k tags. External-content keeps the index authoritative.
_SCHEMA_TAG_SEARCH_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS tag_search_fts USING fts5(
    tag,
    content='tag_entity',
    content_rowid='rowid',
    tokenize='trigram'
)
"""

_SCHEMA_TAG_SEARCH_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS tag_entity_ai AFTER INSERT ON tag_entity BEGIN
      INSERT INTO tag_search_fts(rowid, tag) VALUES (new.rowid, new.tag);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS tag_entity_ad AFTER DELETE ON tag_entity BEGIN
      INSERT INTO tag_search_fts(tag_search_fts, rowid, tag)
      VALUES ('delete', old.rowid, old.tag);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS tag_entity_au AFTER UPDATE OF tag ON tag_entity BEGIN
      INSERT INTO tag_search_fts(tag_search_fts, rowid, tag)
      VALUES ('delete', old.rowid, old.tag);
      INSERT INTO tag_search_fts(rowid, tag) VALUES (new.rowid, new.tag);
    END
    """,
)

_SCHEMA_TAG_EVIDENCE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_evidence_tag
ON tag_evidence (tag, confidence DESC)
"""

_SCHEMA_TAG_EVIDENCE_DOC_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_evidence_doc
ON tag_evidence (doc_id)
"""

_SCHEMA_TAG_EVIDENCE_TAG_DOC_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_evidence_tag_doc
ON tag_evidence (tag, doc_id)
"""

_SCHEMA_TAG_RELATION_DOC_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_relation_doc
ON tag_relation (doc_id)
"""

_SCHEMA_TAG_RELATION_SOURCE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_relation_source
ON tag_relation (source_tag)
"""

_SCHEMA_TAG_RELATION_TARGET_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_relation_target
ON tag_relation (target_tag)
"""

_SCHEMA_TAG_ALIAS_TAG_INDEX = """
CREATE INDEX IF NOT EXISTS idx_tag_alias_tag
ON tag_alias (tag)
"""

_SCHEMA_DOCUMENTS_TITLE_NOCASE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_title_nocase
ON documents (doc_title COLLATE NOCASE)
"""
_SCHEMA_DOCUMENTS_BASENAME_NOCASE_INDEX = f"""
CREATE INDEX IF NOT EXISTS idx_documents_basename_nocase
ON documents ({_DOCUMENTS_BASENAME_EXPR} COLLATE NOCASE)
"""

# Legacy FTS (v6..v17) для миграций старых БД.
_SCHEMA_TEXT_INDEX_FTS_LEGACY = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS text_index_fts USING fts5(
    doc_id,
    page_number,
    text_content,
    normalized_text,
    tokenize='{config.FTS_TOKENIZER}'
)
"""

# v30: contentless FTS. Текст хранится только в page_text; FTS
# индексирует нормализованную форму и не хранит копию текста.
_SCHEMA_TEXT_INDEX_FTS_CONTENTLESS = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS text_index_fts USING fts5(
    normalized_text,
    content='',
    contentless_delete=1,
    tokenize='{config.FTS_TOKENIZER}',
    detail=full
)
"""

# v30: одна строка на документ для doc-level поиска. rowid = documents.rowid;
# содержимое (title/path/body) не хранится, только индекс.
_SCHEMA_DOCUMENT_SEARCH_FTS = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS document_search_fts USING fts5(
    normalized_text,
    content='',
    contentless_delete=1,
    tokenize='{config.FTS_TOKENIZER}',
    detail=full
)
"""

_SCHEMA_V30_CLEANUP_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS page_text_v30_ad AFTER DELETE ON page_text BEGIN
      DELETE FROM text_index_fts WHERE rowid = old.rowid;
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS documents_v30_ad AFTER DELETE ON documents BEGIN
      DELETE FROM document_search_fts WHERE rowid = old.rowid;
    END
    """,
)

# v18: external content, только normalized_text индексируется.
_SCHEMA_TEXT_INDEX_FTS = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS text_index_fts USING fts5(
    doc_id UNINDEXED,
    page_number UNINDEXED,
    text_content UNINDEXED,
    normalized_text,
    content='page_text',
    content_rowid='rowid',
    tokenize='{config.FTS_TOKENIZER}',
    detail=full
)
"""

_SCHEMA_PAGE_TEXT_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS page_text_ai AFTER INSERT ON page_text BEGIN
      INSERT INTO text_index_fts(rowid, doc_id, page_number, text_content, normalized_text)
      VALUES (new.rowid, new.doc_id, new.page_number, new.text_content, new.normalized_text);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS page_text_ad AFTER DELETE ON page_text BEGIN
      INSERT INTO text_index_fts(
        text_index_fts, rowid, doc_id, page_number, text_content, normalized_text
      ) VALUES ('delete', old.rowid, old.doc_id, old.page_number,
                old.text_content, old.normalized_text);
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS page_text_au AFTER UPDATE ON page_text BEGIN
      INSERT INTO text_index_fts(
        text_index_fts, rowid, doc_id, page_number, text_content, normalized_text
      ) VALUES ('delete', old.rowid, old.doc_id, old.page_number,
                old.text_content, old.normalized_text);
      INSERT INTO text_index_fts(rowid, doc_id, page_number, text_content, normalized_text)
      VALUES (new.rowid, new.doc_id, new.page_number, new.text_content, new.normalized_text);
    END
    """,
)

_SCHEMA_TEXT_INDEX_PAGE_MAP = """
CREATE TABLE IF NOT EXISTS text_index_page_map (
    rowid INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    UNIQUE(doc_id, page_number)
)
"""
"""Обычный индекс rowid ↔ doc_id/page_number для быстрых операций
удаления/перезаписи FTS-страниц. FTS5 не индексирует UNINDEXED
колонку doc_id, поэтому поиск rowid по doc_id через virtual table
приводил к полному сканированию и достигал сотен секунд.
"""

_SCHEMA_TEXT_INDEX_PAGE_MAP_DOC_INDEX = """
CREATE INDEX IF NOT EXISTS idx_text_index_page_map_doc
ON text_index_page_map (doc_id)
"""

_SCHEMA_PAGE_TEXT = """
CREATE TABLE IF NOT EXISTS page_text (
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    PRIMARY KEY (doc_id, page_number),
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
)
"""
"""Read-model текста страниц (ADR-010).

Дублирует `text_content` из `text_index_fts`, но с обычным
первичным ключом `(doc_id, page_number)`, что даёт чтение по
индексу вместо полного сканирования FTS-таблицы.
"""

_SCHEMA_MODULE_REGISTRY = """
CREATE TABLE IF NOT EXISTS module_registry (
    module_name TEXT PRIMARY KEY,
    version TEXT NOT NULL DEFAULT '',
    api_version TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'discovered',
    scan_phase TEXT NOT NULL DEFAULT 'secondary',
    description TEXT NOT NULL DEFAULT '',
    managed_tables TEXT NOT NULL DEFAULT '[]',
    data_version INTEGER NOT NULL DEFAULT 0,
    error_message TEXT NOT NULL DEFAULT '',
    initialized_at TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_SCAN_STATE = """
CREATE TABLE IF NOT EXISTS scan_state (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    phase TEXT NOT NULL DEFAULT 'primary',
    status TEXT NOT NULL DEFAULT 'idle',
    started_at TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL DEFAULT '',
    total_files INTEGER NOT NULL DEFAULT 0,
    processed_files INTEGER NOT NULL DEFAULT 0,
    current_file TEXT NOT NULL DEFAULT '',
    errors INTEGER NOT NULL DEFAULT 0,
    owner_id TEXT NOT NULL DEFAULT '',
    heartbeat_at TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    state_version INTEGER NOT NULL DEFAULT 0
)
"""

_SCHEMA_SCAN_STATE_HEARTBEAT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_scan_state_status_heartbeat
ON scan_state(status, heartbeat_at)
"""

_SCHEMA_SCAN_ERRORS = """
CREATE TABLE IF NOT EXISTS scan_errors (
    error_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    doc_id TEXT,
    file_path TEXT NOT NULL,
    stage TEXT NOT NULL,
    error_code TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL,
    page_number INTEGER,
    error_type TEXT NOT NULL DEFAULT '',
    attempt INTEGER NOT NULL DEFAULT 1,
    duration_ms REAL NOT NULL DEFAULT 0,
    file_size INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
)
"""

_SCHEMA_SCAN_ERRORS_V7 = """
CREATE TABLE IF NOT EXISTS scan_errors (
    error_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    doc_id TEXT,
    file_path TEXT NOT NULL,
    stage TEXT NOT NULL,
    error_code TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
)
"""

_SCHEMA_SCAN_ERRORS_SCAN_ID_INDEX = """
CREATE INDEX IF NOT EXISTS idx_scan_errors_scan_id
ON scan_errors (scan_id)
"""

_SCHEMA_SCAN_METRICS_V9 = """
CREATE TABLE IF NOT EXISTS scan_metrics (
    metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    files INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0,
    avg_file_ms REAL,
    p50_file_ms REAL,
    p95_file_ms REAL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
)
"""

_SCHEMA_SCAN_METRICS = """
CREATE TABLE IF NOT EXISTS scan_metrics (
    metric_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    files INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0,
    avg_file_ms REAL,
    p50_file_ms REAL,
    p95_file_ms REAL,
    p99_file_ms REAL,
    max_file_ms REAL,
    processed_files INTEGER NOT NULL DEFAULT 0,
    indexed_files INTEGER NOT NULL DEFAULT 0,
    skipped_files INTEGER NOT NULL DEFAULT 0,
    duplicate_files INTEGER NOT NULL DEFAULT 0,
    bytes_read INTEGER NOT NULL DEFAULT 0,
    bytes_written INTEGER NOT NULL DEFAULT 0,
    config TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE
)
"""

_SCHEMA_SCAN_METRICS_SCAN_ID_INDEX = """
CREATE INDEX IF NOT EXISTS idx_scan_metrics_scan_id
ON scan_metrics (scan_id)
"""

_SCHEMA_TQR_RESOLUTIONS = """
CREATE TABLE IF NOT EXISTS tqr_resolutions (
    doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
    customer_resolution TEXT NOT NULL DEFAULT '',
    as_resolution TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    extracted_at TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.0,
    pages TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_DOCUMENT_IDENTIFIERS = """
CREATE TABLE IF NOT EXISTS document_identifiers (
    identifier_id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    original TEXT NOT NULL,
    skeleton TEXT NOT NULL,
    features TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE,
    UNIQUE (doc_id, page_number, start_offset)
)
"""

_SCHEMA_DOCUMENT_IDENTIFIERS_SKELETON_INDEX = """
CREATE INDEX IF NOT EXISTS idx_document_identifiers_skeleton
ON document_identifiers (skeleton)
"""

_SCHEMA_DOCUMENT_IDENTIFIERS_DOC_INDEX = """
CREATE INDEX IF NOT EXISTS idx_document_identifiers_doc
ON document_identifiers (doc_id)
"""

_SCHEMA_IDENTIFIER_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS identifier_fts USING fts5(
    skeleton,
    identifier_id UNINDEXED,
    doc_id UNINDEXED,
    page_number UNINDEXED,
    tokenize='trigram'
)
"""

# ----------------------------------------------------------------------
# Схемы справочников (коды и псевдонимы с языком)
# ----------------------------------------------------------------------

_SCHEMA_DOCUMENT_NATIVE_FILES = """
CREATE TABLE IF NOT EXISTS document_native_files (
    doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
    file_path TEXT NOT NULL UNIQUE,
    extension TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    match_kind TEXT NOT NULL DEFAULT 'exact',
    confidence REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL
)
"""
"""Редактируемая копия PDF (одна лучшая на документ)."""

_SCHEMA_DOCUMENT_EDITABLE_FILES = """
CREATE TABLE IF NOT EXISTS document_editable_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    extension TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'primary_native',
    variant TEXT NOT NULL DEFAULT '',
    is_primary INTEGER NOT NULL DEFAULT 0,
    file_size INTEGER NOT NULL DEFAULT 0,
    match_kind TEXT NOT NULL DEFAULT 'exact',
    confidence REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    UNIQUE(doc_id, file_path)
)
"""
_SCHEMA_EDITABLE_FILES_PATH_UNIQUE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_editable_files_path
ON document_editable_files (file_path)
"""
_SCHEMA_EDITABLE_FILES_PRIMARY_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_editable_files_primary
ON document_editable_files (doc_id) WHERE is_primary = 1
"""

_SCHEMA_NATIVE_PATH_UNIQUE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_native_files_path
ON document_native_files (file_path)
"""

# Compatibility bridge: document_editable_files is the canonical one-to-many
# source; document_native_files remains as a one-primary read model for the
# existing card/search SQL until the native table is retired.
_SCHEMA_EDITABLE_NATIVE_SYNC = (
    """
CREATE TRIGGER IF NOT EXISTS trg_editable_native_ai
AFTER INSERT ON document_editable_files
WHEN NEW.is_primary = 1
BEGIN
    DELETE FROM document_native_files WHERE doc_id = NEW.doc_id;
    INSERT OR REPLACE INTO document_native_files
        (doc_id, file_path, extension, file_size, match_kind, confidence, updated_at)
    VALUES
        (NEW.doc_id, NEW.file_path, NEW.extension, NEW.file_size,
         NEW.match_kind, NEW.confidence, NEW.updated_at);
END
""",
    """
CREATE TRIGGER IF NOT EXISTS trg_editable_native_au_delete
AFTER UPDATE ON document_editable_files
WHEN OLD.is_primary = 1
BEGIN
    DELETE FROM document_native_files
    WHERE doc_id = OLD.doc_id AND file_path = OLD.file_path;
END
""",
    """
CREATE TRIGGER IF NOT EXISTS trg_editable_native_au_insert
AFTER UPDATE ON document_editable_files
WHEN NEW.is_primary = 1
BEGIN
    DELETE FROM document_native_files WHERE doc_id = NEW.doc_id;
    INSERT OR REPLACE INTO document_native_files
        (doc_id, file_path, extension, file_size, match_kind, confidence, updated_at)
    VALUES
        (NEW.doc_id, NEW.file_path, NEW.extension, NEW.file_size,
         NEW.match_kind, NEW.confidence, NEW.updated_at);
END
""",
    """
CREATE TRIGGER IF NOT EXISTS trg_editable_native_ad
AFTER DELETE ON document_editable_files
WHEN OLD.is_primary = 1
BEGIN
    DELETE FROM document_native_files
    WHERE doc_id = OLD.doc_id AND file_path = OLD.file_path;
END
""",
)

# v36: native is a read-only compatibility view over editable primary rows.
_SCHEMA_DOCUMENT_NATIVE_VIEW = """
CREATE VIEW IF NOT EXISTS document_native_files AS
SELECT doc_id, file_path, extension, file_size, match_kind, confidence, updated_at
FROM document_editable_files
WHERE is_primary = 1
"""

_SCHEMA_NATIVE_VIEW_TRIGGERS = (
    """
CREATE TRIGGER IF NOT EXISTS trg_native_view_ai
INSTEAD OF INSERT ON document_native_files
BEGIN
    DELETE FROM document_editable_files
    WHERE doc_id = NEW.doc_id AND is_primary = 1;
    INSERT INTO document_editable_files
        (doc_id, file_path, extension, role, variant, is_primary,
         file_size, match_kind, confidence, updated_at)
    VALUES
        (NEW.doc_id, NEW.file_path, NEW.extension, 'primary_native', '', 1,
         NEW.file_size, NEW.match_kind, NEW.confidence, NEW.updated_at);
END
""",
    """
CREATE TRIGGER IF NOT EXISTS trg_native_view_ad
INSTEAD OF DELETE ON document_native_files
BEGIN
    DELETE FROM document_editable_files
    WHERE doc_id = OLD.doc_id AND file_path = OLD.file_path AND is_primary = 1;
END
""",
    """
CREATE TRIGGER IF NOT EXISTS trg_native_view_au
INSTEAD OF UPDATE ON document_native_files
BEGIN
    DELETE FROM document_editable_files
    WHERE doc_id = OLD.doc_id AND file_path = OLD.file_path AND is_primary = 1;
    INSERT INTO document_editable_files
        (doc_id, file_path, extension, role, variant, is_primary,
         file_size, match_kind, confidence, updated_at)
    VALUES
        (NEW.doc_id, NEW.file_path, NEW.extension, 'primary_native', '', 1,
         NEW.file_size, NEW.match_kind, NEW.confidence, NEW.updated_at);
END
""",
)

_SCHEMA_DOCUMENT_DWG_PDF_LINKS = """
CREATE TABLE IF NOT EXISTS document_dwg_pdf_links (
    dwg_path TEXT PRIMARY KEY,
    pdf_path TEXT,
    method TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.0,
    variant TEXT NOT NULL DEFAULT '',
    candidates_count INTEGER NOT NULL DEFAULT 0,
    ambiguous INTEGER NOT NULL DEFAULT 0,
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""
"""Аудит полной карты DWG → PDF; не влияет на UI."""

_SCHEMA_DOCUMENT_DWG_PDF_LINKS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_document_dwg_pdf_links_pdf
ON document_dwg_pdf_links (pdf_path)
"""


_SCHEMA_DOCUMENT_FAMILIES = """
CREATE TABLE IF NOT EXISTS document_families (
    family_id TEXT PRIMARY KEY,
    family_key TEXT NOT NULL UNIQUE,
    project_code TEXT,
    object_code TEXT,
    discipline_code TEXT,
    document_type TEXT,
    sequence_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

_SCHEMA_DOCUMENT_FAMILY_MEMBERS = """
CREATE TABLE IF NOT EXISTS document_family_members (
    doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
    family_id TEXT REFERENCES document_families(family_id),
    role TEXT NOT NULL CHECK (role IN ('official','as','fd','tqr')),
    official_revision TEXT,
    construction_kind TEXT,
    construction_number TEXT,
    construction_revision TEXT,
    parse_source TEXT NOT NULL,
    parse_confidence REAL NOT NULL DEFAULT 1.0
)
"""

_SCHEMA_DOCUMENT_RELATIONS = """
CREATE TABLE IF NOT EXISTS document_relations (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    target_family_id TEXT REFERENCES document_families(family_id),
    target_doc_id TEXT REFERENCES documents(doc_id),
    relation_type TEXT NOT NULL CHECK (
        relation_type IN ('tqr_affects','tqr_reference','as_base','fd_base')
    ),
    raw_target_code TEXT,
    source TEXT NOT NULL CHECK (
        source IN ('filename','text','registry','manual')
    ),
    confidence REAL NOT NULL DEFAULT 0.0,
    evidence TEXT,
    review_status TEXT NOT NULL DEFAULT 'auto' CHECK (
        review_status IN ('auto','confirmed','rejected','unresolved')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_doc_id, target_family_id, target_doc_id,
           relation_type, raw_target_code)
)
"""

_SCHEMA_DOCUMENT_FAMILY_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_family_members_family "
    "ON document_family_members(family_id, role)",
    "CREATE INDEX IF NOT EXISTS idx_relations_source "
    "ON document_relations(source_doc_id, relation_type)",
    "CREATE INDEX IF NOT EXISTS idx_relations_target_family "
    "ON document_relations(target_family_id, relation_type)",
    "CREATE INDEX IF NOT EXISTS idx_relations_target_doc "
    "ON document_relations(target_doc_id, relation_type)",
)

_SCHEMA_TQR_REGISTRY_ENTRIES_V12 = """
CREATE TABLE IF NOT EXISTS tqr_registry_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    excel_row INTEGER NOT NULL,
    tqr_code TEXT NOT NULL,
    registry_revision INTEGER,
    discipline_code TEXT,
    object_code TEXT,
    references_raw TEXT,
    received_at TEXT,
    response_at TEXT,
    status TEXT,
    imported_at TEXT NOT NULL,
    UNIQUE(tqr_code, registry_revision, sheet_name, excel_row)
)
"""

_SCHEMA_TQR_REGISTRY_ENTRIES = """
CREATE TABLE IF NOT EXISTS tqr_registry_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    sheet_name TEXT NOT NULL,
    excel_row INTEGER NOT NULL,
    tqr_code TEXT NOT NULL,
    registry_revision INTEGER,
    discipline_code TEXT,
    object_code TEXT,
    references_raw TEXT,
    customer_resolution TEXT NOT NULL DEFAULT '',
    as_resolution TEXT NOT NULL DEFAULT '',
    received_at TEXT,
    response_at TEXT,
    status TEXT,
    imported_at TEXT NOT NULL,
    UNIQUE(tqr_code, registry_revision, sheet_name, excel_row)
)
"""

_SCHEMA_OBJECT_REFERENCE = """
CREATE TABLE IF NOT EXISTS object_reference (
    code TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_OBJECT_REFERENCE_ALIAS = """
CREATE TABLE IF NOT EXISTS object_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    lang TEXT,
    FOREIGN KEY (code) REFERENCES object_reference(code) ON DELETE CASCADE
)
"""

_SCHEMA_OBJECT_REFERENCE_ALIAS_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_object_reference_alias_code
ON object_reference_alias (code)
"""

_SCHEMA_DISCIPLINE_REFERENCE = """
CREATE TABLE IF NOT EXISTS discipline_reference (
    code TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_DISCIPLINE_REFERENCE_ALIAS = """
CREATE TABLE IF NOT EXISTS discipline_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    lang TEXT,
    FOREIGN KEY (code) REFERENCES discipline_reference(code) ON DELETE CASCADE
)
"""

_SCHEMA_DISCIPLINE_REFERENCE_ALIAS_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_discipline_reference_alias_code
ON discipline_reference_alias (code)
"""

_SCHEMA_DOCUMENT_TYPE_REFERENCE = """
CREATE TABLE IF NOT EXISTS document_type_reference (
    code TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT ''
)
"""

_SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS = """
CREATE TABLE IF NOT EXISTS document_type_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    lang TEXT,
    FOREIGN KEY (code) REFERENCES document_type_reference(code) ON DELETE CASCADE
)
"""

_SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS_CODE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_document_type_reference_alias_code
ON document_type_reference_alias (code)
"""

# ----------------------------------------------------------------------
# Схемы таблиц псевдонимов без колонки lang (для миграции версии 4)
# ----------------------------------------------------------------------

_SCHEMA_OBJECT_REFERENCE_ALIAS_NO_LANG = """
CREATE TABLE IF NOT EXISTS object_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    FOREIGN KEY (code) REFERENCES object_reference(code) ON DELETE CASCADE
)
"""

_SCHEMA_DISCIPLINE_REFERENCE_ALIAS_NO_LANG = """
CREATE TABLE IF NOT EXISTS discipline_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    FOREIGN KEY (code) REFERENCES discipline_reference(code) ON DELETE CASCADE
)
"""

_SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS_NO_LANG = """
CREATE TABLE IF NOT EXISTS document_type_reference_alias (
    alias TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    FOREIGN KEY (code) REFERENCES document_type_reference(code) ON DELETE CASCADE
)
"""

# Текущая версия схемы БД ядра DDS.
# Увеличивается при каждом изменении схемы.
#
# История версий:
#   1 — начальная схема БД ядра DDS.
#   2 — добавлены поля cached_size и cached_mtime в таблицу
#       documents для поддержки ленивого хеширования (Фаза 2).
#   3 — добавлены поля object_code, discipline_code,
#       document_type_code и unmatched_flag для фильтрации
#       по метаданным имени файла.
#   4 — добавлены таблицы справочников (коды и псевдонимы)
#       для объектов, дисциплин и типов документов.
#   5 — в таблицы псевдонимов добавлен столбец lang для
#       разделения псевдонимов по языкам (en, ru, NULL).
#   6 — в таблицу text_index_fts добавлена колонка normalized_text
#       для нечувствительного к раскладке поиска. Индекс пересоздаётся.
#   16 — добавлена таблица text_index_page_map для быстрого поиска
#       rowid FTS по doc_id (устранение полного сканирования FTS).
#   17 — NOCASE-индекс file_path для пустого списка/сортировки имён.
#   18 — external-content FTS5: normalized в page_text, индекс без копий текста.
#   19 — audit-таблица полной карты DWG → PDF.
#   20 — DocTitle и ObjectCode из RB_DocCard; WBS/discipline синхронизируются.
#   28 — индексы tag_evidence/tag_relation по doc_id для карточек,
#        связанных тегов и пакетного ремонта.
#   29 — scan_state: owner_id, heartbeat_at, cancel_requested,
#        state_version для авторитетного lifecycle скана.
#   30 — contentless page FTS без page_text.normalized_text и
#        doc-level document_search_fts.
#   31 — trigram tag_search_fts для substring-поиска тегов.
#   32 — DWG effective text units, correlation metrics и FTS.
CURRENT_SCHEMA_VERSION: int = 37
MIN_SUPPORTED_SCHEMA_VERSION: int = 1


class SchemaState(StrEnum):
    """Состояние схемы БД относительно текущей версии."""

    NEW = "new"
    CURRENT = "current"
    MIGRATABLE = "migratable"
    FUTURE = "future"
    TOO_OLD = "too_old"


@dataclass(frozen=True)
class DatabaseIndexStatus:
    """Проверка наличия данных индекса при старте."""

    documents: int
    fts_documents: int
    page_text_pages: int
    requires_reindex: bool
    message: str
    page_fts_pages: int = 0


@dataclass(frozen=True)
class DatabaseSchemaStatus:
    """Результат проверки версии схемы перед стартом."""

    current_version: int
    target_version: int
    minimum_supported_version: int
    state: SchemaState
    can_migrate: bool
    message: str

    @property
    def requires_reindex(self) -> bool:
        return self.state in {SchemaState.FUTURE, SchemaState.TOO_OLD}


# Минимальная версия SQLite. Начиная с 3.9 доступен FTS5, который
# используется для полнотекстового поиска. Двухзапросный подход в
# поисковом бэкенде (см. ``fts5_search_backend.py``) не требует
# CTE с FTS5-функциями, поэтому требование SQLite ≥3.34 (для
# предыдущей реализации через CTE) снято.
_MIN_SQLITE_VERSION: tuple[int, int, int] = (3, 43, 0)


# ----------------------------------------------------------------------
# Управление схемой БД
# ----------------------------------------------------------------------
class DatabaseManager:
    """Управление схемой базы данных ядра DDS.

    Создаёт таблицы ядра DDS, применяет миграции и обеспечивает
    целостность схемы. Все операции идемпотентны: повторный вызов
    не создаёт дубликатов и не изменяет существующие данные.

    Перед созданием схемы выполняется проверка возможностей SQLite
    (см. ``_check_sqlite_capabilities``).

    Пример использования::

        manager = DatabaseManager(db_adapter)
        manager.ensure_core_schema()
        manager.ensure_fts_schema()

    Attributes:
        _db: Интерфейс доступа к базе данных.
    """

    def __init__(self, db: IDatabase) -> None:
        """Инициализирует менеджер схемы БД.

        Args:
            db: Реализация IDatabase для взаимодействия с БД.
        """
        self._db = db

    # ------------------------------------------------------------------
    # Проверка возможностей SQLite
    # ------------------------------------------------------------------

    def _check_sqlite_capabilities(self) -> None:
        """Проверяет минимальные возможности SQLite.

        Выполняет две проверки:

        1. Версия SQLite должна быть не ниже 3.9 (FTS5 доступен
           начиная с этой версии).
        2. Интеграционный пробник создаёт FTS5-таблицу в in-memory
           базе, вставляет строку и выполняет запрос с ``MATCH``,
           ``bm25()`` и ``snippet()`` в одном SELECT. Это ловит
           нестандартные сборки SQLite без поддержки FTS5.

        Проверка FTS5+CTE из предыдущих версий удалена: поиск
        в DDS использует двухзапросный подход без CTE с FTS5-
        функциями.

        Raises:
            RuntimeError: Если хотя бы одна из проверок не пройдена.
                Сообщение содержит описание проблемы и подсказку
                по устранению.
        """
        # Шаг 1: проверка версии SQLite.
        if sqlite3.sqlite_version_info < _MIN_SQLITE_VERSION:
            raise RuntimeError(
                f"Требуется SQLite >= "
                f"{'.'.join(str(x) for x in _MIN_SQLITE_VERSION)} "
                f"(FTS5). Установлена версия {sqlite3.sqlite_version}. "
                f"Обновите SQLite или используйте сборку с поддержкой "
                f"FTS5."
            )

        # Шаг 2: интеграционный пробник FTS5 в in-memory БД.
        # Создаём временную базу, чтобы не затрагивать основную.
        # FTS5-функции bm25() и snippet() вызываются в том же
        # SELECT-блоке, где присутствует MATCH — это соответствует
        # документированному поведению SQLite.
        try:
            probe_conn = sqlite3.connect(":memory:")
            try:
                probe_conn.execute("CREATE VIRTUAL TABLE _probe_fts USING fts5(x)")
                probe_conn.execute("INSERT INTO _probe_fts(x) VALUES ('hello')")
                probe_conn.execute(
                    "SELECT x, "
                    "       bm25(_probe_fts) AS rank, "
                    "       snippet(_probe_fts, 0, '[', ']', '...', 5) AS s "
                    "FROM _probe_fts "
                    "WHERE _probe_fts MATCH 'hello'"
                ).fetchall()
            finally:
                probe_conn.close()
        except sqlite3.Error as e:
            raise RuntimeError(
                f"SQLite не поддерживает FTS5. Требуется SQLite >= "
                f"{'.'.join(str(x) for x in _MIN_SQLITE_VERSION)} "
                f"со сборкой FTS5. Ошибка: {e}"
            ) from e

    # ------------------------------------------------------------------
    # Создание схемы справочников
    # ------------------------------------------------------------------

    def _get_reference_tables_sql(self, include_lang: bool = True) -> list[str]:
        """Возвращает список SQL-запросов для создания справочников.

        Параметр ``include_lang`` определяет, будет ли таблица
        псевдонимов содержать колонку ``lang``. При ``True``
        (по умолчанию) используется для создания новой базы данных
        в :meth:`ensure_core_schema`. При ``False`` — для миграции
        версии 4, когда таблицы создаются без ``lang``, чтобы потом
        миграция версии 5 добавила его через ``ALTER TABLE``.

        Args:
            include_lang: Если ``True``, используются схемы таблиц
                псевдонимов с колонкой ``lang``. Если ``False`` —
                без неё.

        Returns:
            Список SQL-строк.
        """
        if include_lang:
            return [
                _SCHEMA_OBJECT_REFERENCE,
                _SCHEMA_OBJECT_REFERENCE_ALIAS,
                _SCHEMA_OBJECT_REFERENCE_ALIAS_CODE_INDEX,
                _SCHEMA_DISCIPLINE_REFERENCE,
                _SCHEMA_DISCIPLINE_REFERENCE_ALIAS,
                _SCHEMA_DISCIPLINE_REFERENCE_ALIAS_CODE_INDEX,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS_CODE_INDEX,
            ]
        else:
            return [
                _SCHEMA_OBJECT_REFERENCE,
                _SCHEMA_OBJECT_REFERENCE_ALIAS_NO_LANG,
                _SCHEMA_OBJECT_REFERENCE_ALIAS_CODE_INDEX,
                _SCHEMA_DISCIPLINE_REFERENCE,
                _SCHEMA_DISCIPLINE_REFERENCE_ALIAS_NO_LANG,
                _SCHEMA_DISCIPLINE_REFERENCE_ALIAS_CODE_INDEX,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS_NO_LANG,
                _SCHEMA_DOCUMENT_TYPE_REFERENCE_ALIAS_CODE_INDEX,
            ]

    # ------------------------------------------------------------------
    # Создание основной схемы
    # ------------------------------------------------------------------

    def ensure_core_schema(self) -> None:
        """Создаёт основные таблицы ядра DDS, если они не существуют.

        Создаёт базовые таблицы (documents, module_registry, scan_state,
        schema_version) и, в зависимости от текущей версии БД, справочные
        таблицы.

        Логика создания справочных таблиц:
        - Если база создаётся впервые (текущая версия схемы = 0),
          справочные таблицы создаются сразу с колонкой ``lang``,
          после чего записывается актуальная версия схемы
          (``CURRENT_SCHEMA_VERSION``).
        - Если база уже существует (версия > 0), справочные таблицы
          не создаются; их создание и обновление выполняется
          миграциями в :meth:`migrate`.

        Этот метод идемпотентен: повторный вызов не создаёт
        дубликатов таблиц и не изменяет существующие данные.
        """
        self._db.ensure_table("schema_version", _SCHEMA_VERSION_TABLE)
        self._db.ensure_table("documents", _SCHEMA_DOCUMENTS)
        self._db.execute_write(_SCHEMA_DOCUMENTS_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_PATH_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_PATH_NOCASE_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_OBJECT_CODE_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_DISCIPLINE_CODE_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_DOCUMENT_TYPE_CODE_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_UNMATCHED_FLAG_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_TITLE_NOCASE_INDEX)
        self._db.execute_write(_SCHEMA_DOCUMENTS_BASENAME_NOCASE_INDEX)
        document_columns = {str(row[1]) for row in self._db.execute("PRAGMA table_info(documents)")}
        if "building_object_code" in document_columns:
            self._db.execute_write(_SCHEMA_DOCUMENTS_BUILDING_OBJECT_CODE_INDEX)
        self._db.ensure_table("module_registry", _SCHEMA_MODULE_REGISTRY)
        self._db.ensure_table("scan_state", _SCHEMA_SCAN_STATE)
        scan_columns = {str(row[1]) for row in self._db.execute("PRAGMA table_info(scan_state)")}
        if "heartbeat_at" in scan_columns:
            self._db.execute_write(_SCHEMA_SCAN_STATE_HEARTBEAT_INDEX)

        # Определяем текущую версию схемы до создания таблиц, которые
        # появились в поздних миграциях. Иначе ensure_table создаст
        # актуальную схему, и ALTER в миграции упадёт на дубликате
        # колонки.
        existing = self._db.execute("SELECT MAX(version) FROM schema_version")
        current_version = existing[0][0] if existing and existing[0][0] else 0
        if current_version == 0 or current_version >= 37:
            self._db.execute_write(_SCHEMA_DOCUMENTS_LAST_MODIFIED_INDEX)

        if current_version == 0 or current_version >= 7:
            self._db.ensure_table("scan_errors", _SCHEMA_SCAN_ERRORS)
            self._db.execute_write(_SCHEMA_SCAN_ERRORS_SCAN_ID_INDEX)
        if current_version == 0 or current_version >= 8:
            self._db.ensure_table("page_text", _SCHEMA_PAGE_TEXT)
        if current_version == 0 or current_version >= 9:
            self._db.ensure_table("scan_metrics", _SCHEMA_SCAN_METRICS)
            self._db.execute_write(_SCHEMA_SCAN_METRICS_SCAN_ID_INDEX)
        if current_version == 0 or current_version >= 11:
            self._db.ensure_table("document_identifiers", _SCHEMA_DOCUMENT_IDENTIFIERS)
            self._db.execute_write(_SCHEMA_DOCUMENT_IDENTIFIERS_SKELETON_INDEX)
            self._db.execute_write(_SCHEMA_DOCUMENT_IDENTIFIERS_DOC_INDEX)
            self._db.ensure_table("identifier_fts", _SCHEMA_IDENTIFIER_FTS)
        if current_version == 0 or current_version >= 12:
            self._db.ensure_table("document_families", _SCHEMA_DOCUMENT_FAMILIES)
            self._db.ensure_table("document_family_members", _SCHEMA_DOCUMENT_FAMILY_MEMBERS)
            self._db.ensure_table("document_relations", _SCHEMA_DOCUMENT_RELATIONS)
            for sql in _SCHEMA_DOCUMENT_FAMILY_INDEXES:
                self._db.execute_write(sql)
            self._db.ensure_table("tqr_registry_entries", _SCHEMA_TQR_REGISTRY_ENTRIES)
        if current_version == 0 or current_version >= 13:
            self._db.ensure_table("tqr_resolutions", _SCHEMA_TQR_RESOLUTIONS)
        if current_version == 0 or current_version >= 14:
            if current_version != 0:
                self._db.ensure_table("document_native_files", _SCHEMA_DOCUMENT_NATIVE_FILES)
            self._db.ensure_table("document_editable_files", _SCHEMA_DOCUMENT_EDITABLE_FILES)
            self._db.execute_write(_SCHEMA_EDITABLE_FILES_PATH_UNIQUE_INDEX)
            self._db.execute_write(_SCHEMA_EDITABLE_FILES_PRIMARY_INDEX)
        if 15 <= current_version < 36:
            self._db.execute_write(_SCHEMA_NATIVE_PATH_UNIQUE_INDEX)
        if current_version == 0 or current_version >= 22:
            self._db.ensure_table("suggestion_term", _SCHEMA_SUGGESTION_TERM)
            self._db.execute_write(_SCHEMA_SUGGESTION_TERM_PREFIX_INDEX)
        if current_version == 0 or current_version >= 23:
            self._db.ensure_table("suggestion_term_context", _SCHEMA_SUGGESTION_TERM_CONTEXT)
            self._db.execute_write(_SCHEMA_SUGGESTION_TERM_CONTEXT_INDEX)
            self._db.ensure_table("query_popularity", _SCHEMA_QUERY_POPULARITY)
            self._db.execute_write(_SCHEMA_QUERY_POPULARITY_INDEX)
        if current_version == 0 or current_version >= 24:
            self._db.ensure_table("suggestion_term_staging", _SCHEMA_SUGGESTION_TERM_STAGING)
            self._db.ensure_table(
                "suggestion_term_context_staging",
                _SCHEMA_SUGGESTION_TERM_CONTEXT_STAGING,
            )
        if current_version == 0 or current_version >= 26:
            self._db.ensure_table("tag_entity", _SCHEMA_TAG_ENTITY)
            self._db.ensure_table("tag_evidence", _SCHEMA_TAG_EVIDENCE)
            self._db.ensure_table("tag_relation", _SCHEMA_TAG_RELATION)
            self._db.ensure_table("tag_alias", _SCHEMA_TAG_ALIAS)
            self._db.ensure_table("tag_doc_state", _SCHEMA_TAG_DOC_STATE)
            for sql in (
                _SCHEMA_TAG_ENTITY_INDEX,
                _SCHEMA_TAG_EVIDENCE_INDEX,
                _SCHEMA_TAG_EVIDENCE_DOC_INDEX,
                _SCHEMA_TAG_EVIDENCE_TAG_DOC_INDEX,
                _SCHEMA_TAG_RELATION_SOURCE_INDEX,
                _SCHEMA_TAG_RELATION_DOC_INDEX,
                _SCHEMA_TAG_RELATION_TARGET_INDEX,
                _SCHEMA_TAG_ALIAS_TAG_INDEX,
            ):
                self._db.execute_write(sql)
        if current_version == 0 or current_version >= 19:
            self._db.ensure_table("document_dwg_pdf_links", _SCHEMA_DOCUMENT_DWG_PDF_LINKS)
            self._db.execute_write(_SCHEMA_DOCUMENT_DWG_PDF_LINKS_INDEX)
        if current_version == 0:
            # Новая база: создаём справочные таблицы с lang
            for sql in self._get_reference_tables_sql(include_lang=True):
                self._db.execute_write(sql)

            self._db.execute_write(
                "INSERT INTO schema_version (version, applied_at, description) "
                "VALUES (?, datetime('now'), ?)",
                (CURRENT_SCHEMA_VERSION, "Начальная схема БД ядра DDS"),
            )
        if 35 <= current_version < 36:
            for trigger_sql in _SCHEMA_EDITABLE_NATIVE_SYNC:
                self._db.execute_write(trigger_sql)
        if current_version == 0 or current_version >= 36:
            self._db.execute_write(_SCHEMA_DOCUMENT_NATIVE_VIEW)
            for trigger_sql in _SCHEMA_NATIVE_VIEW_TRIGGERS:
                self._db.execute_write(trigger_sql)
        # else: существующая база — справочные таблицы будут созданы/обновлены миграциями

    def ensure_fts_schema(self) -> None:
        """Создаёт полнотекстовый индекс FTS5, если он не существует.

        Создаёт виртуальную таблицу ``text_index_fts`` для
        полнотекстового поиска по содержимому страниц документов.
        Используется токенизатор, заданный в ``config.FTS_TOKENIZER``
        (по умолчанию ``unicode61`` для поддержки кириллицы).

        Этот метод идемпотентен: повторный вызов не создаёт
        дубликатов таблицы и не изменяет существующие данные.
        """
        current = self.get_schema_version()
        if (current == 0 or current >= 18) and not self._db.table_exists("page_text"):
            # Синтетические/очень старые БД без read-model: external
            # FTS и триггеры создать нельзя; версия фиксируется миграцией.
            return
        if current == 0 or current >= 30:
            self._db.execute_write(_SCHEMA_TEXT_INDEX_FTS_CONTENTLESS)
            self._db.execute_write(_SCHEMA_DOCUMENT_SEARCH_FTS)
            for trigger_sql in _SCHEMA_V30_CLEANUP_TRIGGERS:
                self._db.execute_write(trigger_sql)
            if current == 0 or current >= 31:
                self._db.execute_write(_SCHEMA_TAG_SEARCH_FTS)
                for trigger_sql in _SCHEMA_TAG_SEARCH_TRIGGERS:
                    self._db.execute_write(trigger_sql)
        elif current >= 18:
            self._db.execute_write(_SCHEMA_TEXT_INDEX_FTS)
            for trigger_sql in _SCHEMA_PAGE_TEXT_TRIGGERS:
                self._db.execute_write(trigger_sql)
            # v30 создаст document_search_fts; до миграции его нет.
        else:
            self._db.execute_write(_SCHEMA_TEXT_INDEX_FTS_LEGACY)

    def get_schema_version(self) -> int:
        """Возвращает текущую версию схемы БД.

        Если таблица ``schema_version`` не существует или пуста,
        возвращается 0. Это означает, что схема БД ещё не создана.

        Returns:
            Версия схемы БД. 0, если таблица ``schema_version``
            не существует или пуста.
        """
        if not self._db.table_exists("schema_version"):
            return 0
        results = self._db.execute("SELECT MAX(version) FROM schema_version")
        if results and results[0][0] is not None:
            return int(results[0][0])
        return 0

    def index_status(self) -> DatabaseIndexStatus:
        """Проверяет FTS/page_text parity быстрыми COUNT-запросами.

        Contentless FTS5 хранит row count в docsize, поэтому COUNT(*)
        не читает текстовые колонки. Проверка ловит:
        - пустой page/doc FTS при непустых данных;
        - рассинхронизацию page_text / text_index_fts;
        - рассинхронизацию documents / document_search_fts.

        Для полностью текстового корпуса все три counts должны
        совпадать; документы без текстового слоя допускают
        page_text=page_fts=0 при doc_fts=documents.
        """
        try:
            documents = int(self._db.execute("SELECT COUNT(*) FROM documents")[0][0])
            page_text_pages = int(self._db.execute("SELECT COUNT(*) FROM page_text")[0][0])
            fts_documents = int(self._db.execute("SELECT COUNT(*) FROM document_search_fts")[0][0])
            page_fts_pages = int(self._db.execute("SELECT COUNT(*) FROM text_index_fts")[0][0])
        except Exception:
            return DatabaseIndexStatus(0, 0, 0, False, "Индекс ещё не создан.")

        doc_ok = fts_documents == documents
        page_ok = page_fts_pages == page_text_pages
        requires_reindex = documents > 0 and (not doc_ok or not page_ok)
        if requires_reindex:
            message = (
                "FTS/page_text parity нарушена: "
                f"documents={documents}, doc_fts={fts_documents}, "
                f"page_text={page_text_pages}, page_fts={page_fts_pages}. "
                "Требуется повторная индексация."
            )
        else:
            message = (
                f"Индекс: документов={documents}, "
                f"FTS-документов={fts_documents}, "
                f"страниц page_text={page_text_pages}, "
                f"FTS-страниц={page_fts_pages}."
            )
        return DatabaseIndexStatus(
            documents,
            fts_documents,
            page_text_pages,
            requires_reindex,
            message,
            page_fts_pages,
        )

    def schema_status(self) -> DatabaseSchemaStatus:
        """Проверяет совместимость версии БД с текущим кодом."""
        current = self.get_schema_version()
        if current == 0:
            # Если таблица документов уже есть и содержит данные,
            # отсутствие schema_version означает повреждённую/очень
            # старую схему. Нельзя молча создавать схему заново.
            try:
                has_documents = (
                    self._db.table_exists("documents")
                    and int(self._db.execute("SELECT COUNT(*) FROM documents")[0][0]) > 0
                )
            except Exception:
                has_documents = False
            if has_documents:
                return DatabaseSchemaStatus(
                    current,
                    CURRENT_SCHEMA_VERSION,
                    MIN_SUPPORTED_SCHEMA_VERSION,
                    SchemaState.TOO_OLD,
                    False,
                    "Версия схемы не определена при наличии документов. "
                    "Требуется повторная индексация.",
                )
            return DatabaseSchemaStatus(
                current,
                CURRENT_SCHEMA_VERSION,
                MIN_SUPPORTED_SCHEMA_VERSION,
                SchemaState.NEW,
                True,
                "База данных будет создана с актуальной схемой.",
            )
        if current == CURRENT_SCHEMA_VERSION:
            return DatabaseSchemaStatus(
                current,
                CURRENT_SCHEMA_VERSION,
                MIN_SUPPORTED_SCHEMA_VERSION,
                SchemaState.CURRENT,
                False,
                "Схема базы данных актуальна.",
            )
        if current > CURRENT_SCHEMA_VERSION:
            return DatabaseSchemaStatus(
                current,
                CURRENT_SCHEMA_VERSION,
                MIN_SUPPORTED_SCHEMA_VERSION,
                SchemaState.FUTURE,
                False,
                "База данных новее программы. Обновите DDS; "
                "либо выполните повторную индексацию в совместимой версии.",
            )
        if current < MIN_SUPPORTED_SCHEMA_VERSION:
            return DatabaseSchemaStatus(
                current,
                CURRENT_SCHEMA_VERSION,
                MIN_SUPPORTED_SCHEMA_VERSION,
                SchemaState.TOO_OLD,
                False,
                "База данных слишком старая для миграции. Требуется повторная индексация.",
            )
        return DatabaseSchemaStatus(
            current,
            CURRENT_SCHEMA_VERSION,
            MIN_SUPPORTED_SCHEMA_VERSION,
            SchemaState.MIGRATABLE,
            True,
            f"Доступна миграция схемы: v{current} → v{CURRENT_SCHEMA_VERSION}.",
        )

    def migrate(self, progress: Callable[[int, str], None] | None = None) -> None:
        """Применяет миграции схемы БД ядра DDS.

        Сравнивает текущую версию схемы в БД с ``CURRENT_SCHEMA_VERSION``
        и применяет необходимые миграции. Каждая версия миграции
        выполняется одной транзакцией вместе с записью ``schema_version``.

        Если миграция не удалась, транзакция откатывается,
        и метод выбрасывает исключение.

        Миграции:

        Версия 2 (Фаза 2 — ленивое хеширование):
            Добавляет поля ``cached_size`` и ``cached_mtime``
            в таблицу ``documents``.

        Версия 3 (Фаза 3 — фильтрация по метаданным имени файла):
            Добавляет поля ``object_code``, ``discipline_code``,
            ``document_type_code`` и ``unmatched_flag`` в таблицу
            ``documents``, а также создаёт индексы для этих полей.

        Версия 4 (Справочники для фильтрации):
            Создаёт таблицы справочников и их псевдонимов
            для объектов, дисциплин и типов документов. Таблицы
            псевдонимов создаются БЕЗ колонки ``lang``.

        Версия 5 (Языковая поддержка псевдонимов):
            Добавляет столбец ``lang`` в таблицы псевдонимов
            ``object_reference_alias``, ``discipline_reference_alias``,
            ``document_type_reference_alias``. Значение ``NULL``
            остаётся у существующих записей, чтобы не терять данные.

        Версия 6 (Нормализация текста для поиска):
            Пересоздаёт таблицу ``text_index_fts`` с добавленной
            колонкой ``normalized_text``. Старый индекс удаляется,
            новый создаётся с обновлённой схемой.

        Версия 7 (ADR-009 — отчёт об ошибках сканирования):
            Создаёт таблицу ``scan_errors`` и индекс по ``scan_id``.
            Таблица хранит классифицированные ошибки обработки
            файлов; удаление записей — по ``scan_id``.

        Версия 8 (ADR-010 — page text table):
            Создаёт таблицу ``page_text`` и заполняет её из
            ``text_index_fts``. Таблица используется для быстрого
            чтения текста страницы при предпросмотре.

        Версия 9 (ADR-011 — диагностика и метрики):
            Расширяет ``scan_errors`` (page_number, error_type,
            attempt, duration_ms, file_size) и создаёт
            ``scan_metrics`` для длительностей этапов и перцентилей
            обработки файлов.

        Версия 10 (ADR-012 — metrics v2):
            Добавляет в ``scan_metrics`` processed/indexed/skipped/
            duplicate, p99/max, bytes_read/bytes_written, config.

        Версия 11 (поиск по идентификаторам):
            Создаёт ``document_identifiers`` и trigram-FTS
            ``identifier_fts``; заполнение выполняется отдельным
            инструментом из ``page_text``.

        Args:
            progress: Необязательный callback ``(target_version, description)``,
                вызываемый перед каждой миграцией. Используется стартовым
                репортёром для отображения активности в консоли.

        Raises:
            Exception: Если миграция не удалась. Транзакция откатывается.
        """
        current = self.get_schema_version()
        if current >= CURRENT_SCHEMA_VERSION:
            return

        migrations: list[tuple[int, list[str]]] = [
            # Версия 1: начальная схема (создаётся в ensure_core_schema).
            # Явная миграция не требуется.
            #
            # Версия 2 (Фаза 2): ленивое хеширование.
            (
                2,
                [
                    "ALTER TABLE documents ADD COLUMN cached_size INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE documents ADD COLUMN cached_mtime TEXT NOT NULL DEFAULT ''",
                ],
            ),
            # Версия 3 (Фаза 3): фильтрация по метаданным имени файла.
            (
                3,
                [
                    "ALTER TABLE documents ADD COLUMN object_code TEXT",
                    "ALTER TABLE documents ADD COLUMN discipline_code TEXT",
                    "ALTER TABLE documents ADD COLUMN document_type_code TEXT",
                    "ALTER TABLE documents ADD COLUMN unmatched_flag INTEGER NOT NULL DEFAULT 0",
                    (
                        "CREATE INDEX IF NOT EXISTS idx_documents_object_code "
                        "ON documents (object_code)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_documents_discipline_code "
                        "ON documents (discipline_code)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_documents_document_type_code "
                        "ON documents (document_type_code)"
                    ),
                    (
                        "CREATE INDEX IF NOT EXISTS idx_documents_unmatched_flag "
                        "ON documents (unmatched_flag)"
                    ),
                ],
            ),
            # Версия 4: справочники для фильтрации.
            # Таблицы псевдонимов создаются без колонки lang.
            (4, self._get_reference_tables_sql(include_lang=False)),
            # Версия 5: добавляем столбец lang в таблицы псевдонимов.
            (
                5,
                [
                    "ALTER TABLE object_reference_alias ADD COLUMN lang TEXT",
                    "ALTER TABLE discipline_reference_alias ADD COLUMN lang TEXT",
                    "ALTER TABLE document_type_reference_alias ADD COLUMN lang TEXT",
                ],
            ),
            # Версия 6: нормализованная колонка в FTS.
            # Выполняется атомарно: DROP и CREATE в одной транзакции.
            (
                6,
                [
                    "DROP TABLE IF EXISTS text_index_fts",
                    _SCHEMA_TEXT_INDEX_FTS_LEGACY.strip(),
                ],
            ),
            # Версия 7 (ADR-009): отчёт об ошибках сканирования.
            (
                7,
                [
                    _SCHEMA_SCAN_ERRORS_V7.strip(),
                    _SCHEMA_SCAN_ERRORS_SCAN_ID_INDEX.strip(),
                ],
            ),
            # Версия 8 (ADR-010): read-model текста страниц.
            # Заполняется из FTS; для новой БД таблица пуста.
            (
                8,
                [
                    _SCHEMA_PAGE_TEXT.strip(),
                    (
                        "INSERT OR REPLACE INTO page_text "
                        "(doc_id, page_number, text_content) "
                        "SELECT doc_id, page_number, text_content "
                        "FROM text_index_fts"
                    ),
                ],
            ),
            # Версия 9 (ADR-011): расширенная диагностика + метрики.
            (
                9,
                [
                    "ALTER TABLE scan_errors ADD COLUMN page_number INTEGER",
                    "ALTER TABLE scan_errors ADD COLUMN error_type TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE scan_errors ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1",
                    "ALTER TABLE scan_errors ADD COLUMN duration_ms REAL NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_errors ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0",
                    _SCHEMA_SCAN_METRICS_V9.strip(),
                    _SCHEMA_SCAN_METRICS_SCAN_ID_INDEX.strip(),
                ],
            ),
            # Версия 10 (ADR-012): stage-метрики v2.
            (
                10,
                [
                    "ALTER TABLE scan_metrics ADD COLUMN p99_file_ms REAL",
                    "ALTER TABLE scan_metrics ADD COLUMN max_file_ms REAL",
                    "ALTER TABLE scan_metrics ADD COLUMN processed_files INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN indexed_files INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN skipped_files INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN duplicate_files INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN bytes_read INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN bytes_written INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_metrics ADD COLUMN config TEXT NOT NULL DEFAULT ''",
                ],
            ),
            # Версия 11: идентификаторы/теги (trigram-FTS).
            (
                11,
                [
                    _SCHEMA_DOCUMENT_IDENTIFIERS.strip(),
                    _SCHEMA_DOCUMENT_IDENTIFIERS_SKELETON_INDEX.strip(),
                    _SCHEMA_DOCUMENT_IDENTIFIERS_DOC_INDEX.strip(),
                    _SCHEMA_IDENTIFIER_FTS.strip(),
                ],
            ),
            # Версия 12: семейства документов, AS/FD/TQR-связи.
            (
                12,
                [
                    _SCHEMA_DOCUMENT_FAMILIES.strip(),
                    _SCHEMA_DOCUMENT_FAMILY_MEMBERS.strip(),
                    _SCHEMA_DOCUMENT_RELATIONS.strip(),
                    *(_SCHEMA_DOCUMENT_FAMILY_INDEXES),
                    _SCHEMA_TQR_REGISTRY_ENTRIES_V12.strip(),
                ],
            ),
            # Версия 13: решения Заказчика и АН по TQR.
            (
                13,
                [
                    _SCHEMA_TQR_RESOLUTIONS.strip(),
                    "ALTER TABLE tqr_registry_entries ADD COLUMN "
                    "customer_resolution TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE tqr_registry_entries ADD COLUMN "
                    "as_resolution TEXT NOT NULL DEFAULT ''",
                ],
            ),
            # Версия 14: редактируемые копии PDF.
            (
                14,
                [_SCHEMA_DOCUMENT_NATIVE_FILES.strip()],
            ),
            # Версия 15: native-файл принадлежит только одному PDF.
            (
                15,
                [
                    "DELETE FROM document_native_files WHERE rowid NOT IN "
                    "(SELECT MIN(rowid) FROM document_native_files "
                    "GROUP BY file_path)",
                    _SCHEMA_NATIVE_PATH_UNIQUE_INDEX.strip(),
                ],
            ),
            # Версия 16: обычный rowid-маппинг для FTS-страниц.
            (
                16,
                [
                    _SCHEMA_TEXT_INDEX_PAGE_MAP.strip(),
                    _SCHEMA_TEXT_INDEX_PAGE_MAP_DOC_INDEX.strip(),
                    "INSERT OR REPLACE INTO text_index_page_map "
                    "(rowid, doc_id, page_number) "
                    "SELECT rowid, doc_id, page_number FROM text_index_fts",
                ],
            ),
            # Версия 17: индекс для пустого списка и сортировки имён.
            (
                17,
                [_SCHEMA_DOCUMENTS_PATH_NOCASE_INDEX.strip()],
            ),
            # Версия 18: external-content FTS5.
            (
                18,
                [
                    "ALTER TABLE page_text ADD COLUMN normalized_text TEXT NOT NULL DEFAULT ''",
                    "UPDATE page_text SET normalized_text = COALESCE(("
                    "SELECT f.normalized_text FROM text_index_fts f "
                    "WHERE f.doc_id = page_text.doc_id "
                    "AND f.page_number = page_text.page_number"
                    "), '')",
                    "DROP TABLE IF EXISTS text_index_fts",
                    "DROP TABLE IF EXISTS text_index_page_map",
                    _SCHEMA_TEXT_INDEX_FTS.strip(),
                    *(_SCHEMA_PAGE_TEXT_TRIGGERS),
                    "INSERT INTO text_index_fts(text_index_fts) VALUES('rebuild')",
                ],
            ),
            # Версия 19: audit-таблица полной карты DWG → PDF.
            (
                19,
                [
                    _SCHEMA_DOCUMENT_DWG_PDF_LINKS.strip(),
                    _SCHEMA_DOCUMENT_DWG_PDF_LINKS_INDEX.strip(),
                ],
            ),
            # Версия 20: DocTitle/ObjectCode из RB_DocCard.
            (
                20,
                [
                    "ALTER TABLE documents ADD COLUMN doc_title TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE documents ADD COLUMN building_object_code TEXT",
                    _SCHEMA_DOCUMENTS_BUILDING_OBJECT_CODE_INDEX.strip(),
                ],
            ),
            # Версия 21: prefix indexes for search suggestions.
            (
                21,
                [
                    _SCHEMA_DOCUMENTS_TITLE_NOCASE_INDEX.strip(),
                    _SCHEMA_DOCUMENTS_BASENAME_NOCASE_INDEX.strip(),
                ],
            ),
            # Версия 22: materialized term dictionary.
            (
                22,
                [
                    _SCHEMA_SUGGESTION_TERM.strip(),
                    _SCHEMA_SUGGESTION_TERM_PREFIX_INDEX.strip(),
                ],
            ),
            # Версия 23: context terms, popularity, feedback metrics.
            (
                23,
                [
                    _SCHEMA_SUGGESTION_TERM_CONTEXT.strip(),
                    _SCHEMA_SUGGESTION_TERM_CONTEXT_INDEX.strip(),
                    _SCHEMA_QUERY_POPULARITY.strip(),
                    _SCHEMA_QUERY_POPULARITY_INDEX.strip(),
                ],
            ),
            # Версия 24: staging tables for atomic dictionary swap.
            (
                24,
                [
                    _SCHEMA_SUGGESTION_TERM_STAGING.strip(),
                    _SCHEMA_SUGGESTION_TERM_CONTEXT_STAGING.strip(),
                ],
            ),
            # Версия 25: curated WBS backfill from RB_DocCard.
            (
                25,
                [
                    "INSERT OR IGNORE INTO object_reference (code, description) "
                    f"VALUES ('{code}', '{description.replace(chr(39), chr(39) * 2)}')"
                    for code, description in WBS_BACKFILL.items()
                ]
                + [
                    "INSERT OR IGNORE INTO object_reference_alias "
                    f"(alias, code, lang) VALUES ('{description.replace(chr(39), chr(39) * 2)}', "
                    f"'{code}', 'en')"
                    for code, description in WBS_BACKFILL.items()
                ],
            ),
            # Версия 26: tag cards and evidence graph.
            (
                26,
                [
                    _SCHEMA_TAG_ENTITY.strip(),
                    _SCHEMA_TAG_EVIDENCE.strip(),
                    _SCHEMA_TAG_RELATION.strip(),
                    _SCHEMA_TAG_ALIAS.strip(),
                    _SCHEMA_TAG_ENTITY_INDEX.strip(),
                    _SCHEMA_TAG_EVIDENCE_INDEX.strip(),
                    _SCHEMA_TAG_RELATION_SOURCE_INDEX.strip(),
                    _SCHEMA_TAG_RELATION_TARGET_INDEX.strip(),
                    _SCHEMA_TAG_ALIAS_TAG_INDEX.strip(),
                ],
            ),
            # Версия 27: incremental tag index state.
            (
                27,
                [
                    _SCHEMA_TAG_DOC_STATE.strip(),
                ],
            ),
            # Версия 28: doc_id indexes for tag evidence and relations.
            (
                28,
                [
                    _SCHEMA_TAG_EVIDENCE_DOC_INDEX.strip(),
                    _SCHEMA_TAG_RELATION_DOC_INDEX.strip(),
                ],
            ),
            # Версия 29: authoritative scan ownership and heartbeat.
            (
                29,
                [
                    "ALTER TABLE scan_state ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE scan_state ADD COLUMN heartbeat_at TEXT NOT NULL DEFAULT ''",
                    "ALTER TABLE scan_state ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0",
                    "ALTER TABLE scan_state ADD COLUMN state_version INTEGER NOT NULL DEFAULT 0",
                    "UPDATE scan_state SET heartbeat_at = started_at WHERE heartbeat_at = ''",
                    "CREATE INDEX IF NOT EXISTS idx_scan_state_status_heartbeat "
                    "ON scan_state(status, heartbeat_at)",
                ],
            ),
            # Версия 30: contentless page FTS + doc-level FTS.
            # page_text.normalized_text удаляется; нормализованная форма
            # передаётся только в FTS и не хранится второй копией.
            (
                30,
                [
                    "DROP TRIGGER IF EXISTS page_text_ai",
                    "DROP TRIGGER IF EXISTS page_text_ad",
                    "DROP TRIGGER IF EXISTS page_text_au",
                    "DROP TABLE IF EXISTS text_index_page_map",
                    "DROP TABLE IF EXISTS text_index_fts",
                    _SCHEMA_TEXT_INDEX_FTS_CONTENTLESS.strip(),
                    (
                        "INSERT INTO text_index_fts(rowid, normalized_text) "
                        "SELECT rowid, normalized_text FROM page_text"
                    ),
                    _SCHEMA_DOCUMENT_SEARCH_FTS.strip(),
                    (
                        "INSERT INTO document_search_fts(rowid, normalized_text) "
                        "SELECT d.rowid, "
                        "trim(COALESCE(d.doc_title, '') || ' ' || d.file_path || ' ' || "
                        "COALESCE(group_concat(p.normalized_text, ' '), '')) "
                        "FROM documents d "
                        "LEFT JOIN page_text p ON p.doc_id = d.doc_id "
                        "GROUP BY d.rowid"
                    ),
                    (
                        "CREATE TABLE page_text_v30 ("
                        "doc_id TEXT NOT NULL, "
                        "page_number INTEGER NOT NULL, "
                        "text_content TEXT NOT NULL, "
                        "PRIMARY KEY (doc_id, page_number), "
                        "FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE)"
                    ),
                    (
                        "INSERT INTO page_text_v30(rowid, doc_id, page_number, text_content) "
                        "SELECT rowid, doc_id, page_number, text_content FROM page_text"
                    ),
                    "DROP TABLE page_text",
                    "ALTER TABLE page_text_v30 RENAME TO page_text",
                    *(_SCHEMA_V30_CLEANUP_TRIGGERS),
                ],
            ),
            # Версия 31: trigram FTS для substring-поиска тегов.
            (
                31,
                [
                    _SCHEMA_TAG_SEARCH_FTS.strip(),
                    *(_SCHEMA_TAG_SEARCH_TRIGGERS),
                    "INSERT INTO tag_search_fts(tag_search_fts) VALUES('rebuild')",
                ],
            ),
            # Версия 33: one-to-many editable file links.
            (
                33,
                [
                    _SCHEMA_DOCUMENT_EDITABLE_FILES.strip(),
                    _SCHEMA_EDITABLE_FILES_PATH_UNIQUE_INDEX.strip(),
                    _SCHEMA_EDITABLE_FILES_PRIMARY_INDEX.strip(),
                ],
            ),
            # Версия 34: remove inactive dwg_text_* subsystem.
            (
                34,
                [
                    "DROP TRIGGER IF EXISTS dwg_text_units_delete_fts",
                    "DROP TRIGGER IF EXISTS documents_delete_dwg_text_fts",
                    "DROP TABLE IF EXISTS dwg_text_fts",
                    "DROP TABLE IF EXISTS dwg_text_units",
                    "DROP TABLE IF EXISTS dwg_text_documents",
                ],
            ),
            # Версия 35: one primary source-of-truth bridge.
            # Backfill/clean legacy native rows and keep the read model
            # synchronized from editable primary rows.
            (
                35,
                [
                    "DELETE FROM document_native_files",
                    (
                        "INSERT OR REPLACE INTO document_native_files "
                        "(doc_id, file_path, extension, file_size, match_kind, "
                        "confidence, updated_at) "
                        "SELECT doc_id, file_path, extension, file_size, match_kind, "
                        "confidence, updated_at FROM document_editable_files "
                        "WHERE is_primary = 1"
                    ),
                    *_SCHEMA_EDITABLE_NATIVE_SYNC,
                ],
            ),
            # Версия 36: native table is replaced by an updatable view over
            # editable primary rows. Backfill any legacy native-only row first.
            (
                36,
                [
                    "DROP TRIGGER IF EXISTS trg_editable_native_ai",
                    "DROP TRIGGER IF EXISTS trg_editable_native_au_delete",
                    "DROP TRIGGER IF EXISTS trg_editable_native_au_insert",
                    "DROP TRIGGER IF EXISTS trg_editable_native_ad",
                    (
                        "INSERT OR IGNORE INTO document_editable_files "
                        "(doc_id, file_path, extension, role, variant, is_primary, "
                        "file_size, match_kind, confidence, updated_at) "
                        "SELECT doc_id, file_path, extension, 'primary_native', '', 1, "
                        "file_size, match_kind, confidence, updated_at "
                        "FROM document_native_files"
                    ),
                    "DROP INDEX IF EXISTS uq_document_native_files_path",
                    "DROP VIEW IF EXISTS document_native_files",
                    "DROP TABLE IF EXISTS document_native_files",
                    _SCHEMA_DOCUMENT_NATIVE_VIEW,
                    *_SCHEMA_NATIVE_VIEW_TRIGGERS,
                ],
            ),
            # Версия 37: покрывающий индекс для date_desc/date_asc.
            (
                37,
                [_SCHEMA_DOCUMENTS_LAST_MODIFIED_INDEX.strip()],
            ),
        ]

        page_columns = {str(row[1]) for row in self._db.execute("PRAGMA table_info(page_text)")}
        fts_sql_rows = self._db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='text_index_fts'"
        )
        fts_sql = str(fts_sql_rows[0][0]) if fts_sql_rows else ""
        fts_is_contentless = "contentless_delete" in fts_sql

        native_object_rows = self._db.execute(
            "SELECT type FROM sqlite_master WHERE name = 'document_native_files'"
        )
        native_is_view = bool(native_object_rows) and str(native_object_rows[0][0]) == "view"

        for target_version, sql_statements in migrations:
            if target_version <= current:
                continue

            # Synthetic/downgraded databases may already carry the v36 view.
            # Legacy v15 assumes a rowid table, so its dedupe/index steps must
            # be skipped when the compatibility object is a view.
            if target_version == 15 and native_is_view:
                sql_statements = [
                    statement
                    for statement in sql_statements
                    if "document_native_files" not in statement
                ]
            if target_version == 36:
                drop_kind = "VIEW" if native_is_view else "TABLE"
                sql_statements = [
                    statement
                    for statement in sql_statements
                    if not (
                        statement.startswith("DROP VIEW IF EXISTS document_native_files")
                        and drop_kind != "VIEW"
                    )
                    and not (
                        statement.startswith("DROP TABLE IF EXISTS document_native_files")
                        and drop_kind != "TABLE"
                    )
                ]

            # Синтетические тесты и уже-v30-подобные БД могут не иметь
            # колонок старого external-content FTS. Пропускаем только
            # несовместимые старые шаги, не затрагивая реальные v29-базы.
            if target_version == 16 and fts_is_contentless:
                sql_statements = [
                    sql
                    for sql in sql_statements
                    if "INSERT OR REPLACE INTO text_index_page_map" not in sql
                ]
            if target_version == 18 and fts_is_contentless:
                sql_statements = [
                    sql
                    for sql in sql_statements
                    if (
                        "UPDATE page_text SET normalized_text" not in sql
                        and "DROP TABLE IF EXISTS text_index_fts" not in sql
                        and "CREATE VIRTUAL TABLE" not in sql
                        and "page_text_ai" not in sql
                        and "page_text_ad" not in sql
                        and "page_text_au" not in sql
                        and "INSERT INTO text_index_fts(text_index_fts)" not in sql
                    )
                ]

            # Миграция v16 заполняет маппинг из text_index_fts.
            # В тестах/старых БД FTS-таблица могла ещё не создаваться.
            if progress is not None:
                progress(target_version, f"миграция схемы до v{target_version}")
            if target_version >= 16:
                self.ensure_fts_schema()

            if target_version >= 18:
                table_names = {
                    str(row[0])
                    for row in self._db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if "page_text" not in table_names:
                    # Синтетические/очень старые БД без read-model:
                    # фиксируем версию, но не создаём external FTS.
                    sql_statements = []
            if target_version == 30:
                if not self._db.table_exists("page_text"):
                    # Синтетическая/очень старая схема без read-model:
                    # фиксируем версию, не создавая FTS из несуществующих
                    # таблиц.
                    sql_statements = []
                else:
                    page_columns = {
                        str(row[1]) for row in self._db.execute("PRAGMA table_info(page_text)")
                    }
                if sql_statements and "normalized_text" not in page_columns:
                    # Уже v30-подобная схема: doc FTS можно заполнить
                    # только из оригинального текста; page FTS не
                    # пересобираем.
                    sql_statements = [
                        "DROP TRIGGER IF EXISTS page_text_ai",
                        "DROP TRIGGER IF EXISTS page_text_ad",
                        "DROP TRIGGER IF EXISTS page_text_au",
                        "DROP TABLE IF EXISTS text_index_page_map",
                        "CREATE VIRTUAL TABLE IF NOT EXISTS document_search_fts USING fts5("
                        "normalized_text, content='', contentless_delete=1, "
                        f"tokenize='{config.FTS_TOKENIZER}', detail=full)",
                        (
                            "INSERT INTO document_search_fts(rowid, normalized_text) "
                            "SELECT d.rowid, trim(COALESCE(d.doc_title, '') || ' ' || "
                            "d.file_path || ' ' || COALESCE(group_concat(p.text_content, ' '), '')) "
                            "FROM documents d LEFT JOIN page_text p ON p.doc_id = d.doc_id "
                            "GROUP BY d.rowid"
                        ),
                        *(_SCHEMA_V30_CLEANUP_TRIGGERS),
                    ]

            pending: list[tuple[str, tuple]] = []
            for sql in sql_statements:
                # Повторный запуск после аварийного завершения может
                # встретить уже добавленную колонку. Пропускаем её,
                # чтобы миграция была идемпотентной.
                if "idx_documents_path_nocase" in sql:
                    document_columns = {
                        str(row[1]) for row in self._db.execute("PRAGMA table_info(documents)")
                    }
                    if "file_path" not in document_columns:
                        # Синтетические/очень старые БД без file_path
                        # не могут создать индекс; схема v17 всё равно
                        # фиксируется.
                        continue
                if "ADD COLUMN" in sql:
                    before, after = sql.split("ADD COLUMN", 1)
                    table = before.split("ALTER TABLE", 1)[1].strip().split()[0]
                    table = table.strip('"`')
                    column = after.strip().split()[0].strip('"`')
                    existing_columns = {
                        str(row[1]) for row in self._db.execute(f"PRAGMA table_info({table})")
                    }
                    if column in existing_columns:
                        continue
                pending.append((sql, ()))

            # Версия схемы и все DDL/DML одной транзакции: при
            # SIGKILL/ошибке не остаётся частично применённой миграции.
            pending.append(
                (
                    "INSERT INTO schema_version (version, applied_at, description) "
                    "VALUES (?, datetime('now'), ?)",
                    (target_version, f"Миграция схемы до версии {target_version}"),
                )
            )
            self._db.execute_write_many(pending)

    def ensure_all(self) -> None:
        """Создаёт полную схему БД ядра DDS.

        Порядок операций:

        1. Проверка возможностей SQLite
           (``_check_sqlite_capabilities``) — до создания схемы,
           чтобы не начинать работу в несовместимом окружении.
        2. Создание основной схемы (``ensure_core_schema``).
        3. Создание полнотекстового индекса (``ensure_fts_schema``).
        4. Применение миграций (``migrate``).

        Этот метод идемпотентен: повторный вызов не создаёт
        дубликатов и не изменяет существующие данные.

        Raises:
            RuntimeError: Если возможности SQLite не удовлетворяют
                минимальным требованиям (см.
                ``_check_sqlite_capabilities``).
        """
        status = self.schema_status()
        if status.state in {SchemaState.FUTURE, SchemaState.TOO_OLD}:
            raise RuntimeError(status.message)
        self._check_sqlite_capabilities()
        self.ensure_core_schema()
        self.ensure_fts_schema()
        self.migrate()
