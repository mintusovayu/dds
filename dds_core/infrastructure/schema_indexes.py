"""Batched document index DDL for startup schema creation."""

from __future__ import annotations

from ..domain.database import IDatabase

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

_SCHEMA_DOCUMENTS_TITLE_NOCASE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_documents_title_nocase
ON documents (doc_title COLLATE NOCASE)
"""


def ensure_document_indexes(db: IDatabase, basename_index_sql: str) -> None:
    """Create the common document indexes in one transaction."""
    db.execute_write_many(
        [
            (sql, ())
            for sql in (
                _SCHEMA_DOCUMENTS_INDEX,
                _SCHEMA_DOCUMENTS_PATH_INDEX,
                _SCHEMA_DOCUMENTS_PATH_NOCASE_INDEX,
                _SCHEMA_DOCUMENTS_OBJECT_CODE_INDEX,
                _SCHEMA_DOCUMENTS_DISCIPLINE_CODE_INDEX,
                _SCHEMA_DOCUMENTS_DOCUMENT_TYPE_CODE_INDEX,
                _SCHEMA_DOCUMENTS_UNMATCHED_FLAG_INDEX,
                _SCHEMA_DOCUMENTS_TITLE_NOCASE_INDEX,
                basename_index_sql,
            )
        ]
    )
