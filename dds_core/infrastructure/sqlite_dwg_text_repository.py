# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""SQLite/FTS5 persistence for effective DWG text units and metrics."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from ..domain import config
from ..domain.dwg import DwgArtifact
from ..domain.dwg_text import DwgTextCorrelation, text_tokens
from ..domain.text_normalization import normalize_text
from .sqlite_adapter import SQLiteAdapter


class SqliteDwgTextRepository:
    """Replace one document atomically at the document level.

    Unit insertion and FTS population are separate statements because SQLite
    needs the generated unit rowid for the FTS row. A failure leaves no silent
    success: the next index attempt replaces the document again.
    """

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db

    def replace_document(
        self,
        doc_id: str,
        artifact: DwgArtifact,
        correlation: DwgTextCorrelation,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        units = [
            (
                doc_id,
                unit.handle,
                unit.source_type,
                unit.layer,
                unit.space,
                unit.layout,
                json.dumps(list(unit.block_path), ensure_ascii=False),
                unit.parent_handle,
                json.dumps(list(unit.bbox)) if unit.bbox is not None else None,
                unit.raw_text,
                unit.clean_text,
                normalize_text(unit.clean_text),
            )
            for unit in artifact.text_units
        ]
        queries: list[tuple[str, tuple]] = [
            (
                "DELETE FROM dwg_text_fts WHERE rowid IN "
                "(SELECT id FROM dwg_text_units WHERE doc_id = ?)",
                (doc_id,),
            ),
            ("DELETE FROM dwg_text_units WHERE doc_id = ?", (doc_id,)),
            (
                """
                INSERT INTO dwg_text_documents (
                    doc_id, file_sha256, extractor_version, status, pdf_pages,
                    pdf_tokens, dwg_tokens, intersection, recall, precision, f1,
                    decision, confidence, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    file_sha256=excluded.file_sha256,
                    extractor_version=excluded.extractor_version,
                    status=excluded.status,
                    pdf_pages=excluded.pdf_pages,
                    pdf_tokens=excluded.pdf_tokens,
                    dwg_tokens=excluded.dwg_tokens,
                    intersection=excluded.intersection,
                    recall=excluded.recall,
                    precision=excluded.precision,
                    f1=excluded.f1,
                    decision=excluded.decision,
                    confidence=excluded.confidence,
                    updated_at=excluded.updated_at
                """,
                (
                    doc_id,
                    artifact.file.sha256,
                    artifact.extractor_version,
                    artifact.status,
                    correlation.pdf_pages,
                    correlation.pdf_tokens,
                    correlation.dwg_tokens,
                    correlation.intersection,
                    correlation.recall,
                    correlation.precision,
                    correlation.f1,
                    correlation.decision.source,
                    correlation.decision.confidence,
                    now,
                ),
            ),
        ]
        if units:
            queries.extend(
                (
                    """
                    INSERT INTO dwg_text_units (
                        doc_id, handle, source_type, layer, space, layout,
                        block_path, parent_handle, bbox, raw_text, clean_text,
                        normalized_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    unit,
                )
                for unit in units
            )
            queries.append(
                (
                    """
                    INSERT INTO dwg_text_fts(
                        rowid, clean_text, normalized_text, doc_id, handle,
                        source_type, layout
                    )
                    SELECT id, clean_text, normalized_text, doc_id, handle,
                           source_type, layout
                    FROM dwg_text_units WHERE doc_id = ?
                    """,
                    (doc_id,),
                )
            )
        self._db.execute_write_many(queries)

    def _match(self, query: str) -> str:
        tokens = sorted(text_tokens(query))
        if not tokens:
            return ""
        return " OR ".join(f'"{token}"' for token in tokens)

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        if not self._db.table_exists("dwg_text_fts"):
            return []
        match = self._match(query)
        if not match:
            return []
        rows = self._db.execute(
            """
            SELECT u.doc_id, u.handle, u.source_type, u.layout, u.clean_text,
                   snippet(dwg_text_fts, 0, ?, ?, '…', 24) AS snippet,
                   bm25(dwg_text_fts) AS rank
            FROM dwg_text_fts
            JOIN dwg_text_units u ON u.id = dwg_text_fts.rowid
            WHERE dwg_text_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """,
            (config.SNIPPET_HIGHLIGHT_START, config.SNIPPET_HIGHLIGHT_END, match, limit),
        )
        return [
            {
                "doc_id": row[0],
                "handle": row[1],
                "source_type": row[2],
                "layout": row[3],
                "clean_text": row[4],
                "snippet": row[5],
                "rank": row[6],
            }
            for row in rows
        ]

    def search_document_ids(self, query: str) -> set[str]:
        """Return all DWG document ids matching ``query``."""
        if not self._db.table_exists("dwg_text_fts"):
            return set()
        match = self._match(query)
        if not match:
            return set()
        rows = self._db.execute(
            "SELECT DISTINCT doc_id FROM dwg_text_fts WHERE dwg_text_fts MATCH ?",
            (match,),
        )
        return {str(row[0]) for row in rows}

    def search_documents(
        self,
        query: str,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return one grouped page of documents plus the exact document total.

        FTS5 forbids ``bm25()`` in aggregate context, but its hidden ``rank``
        column can be aggregated.  The first query groups by document and
        applies the document-level offset; the second query fetches every hit
        for only those documents.
        """
        if limit <= 0 or offset < 0:
            raise ValueError("invalid search window")
        if not self._db.table_exists("dwg_text_fts"):
            return [], 0
        match = self._match(query)
        if not match:
            return [], 0
        grouped = self._db.execute(
            """
            SELECT doc_id, MIN(rank) AS best_rank, COUNT(*) AS hit_count
            FROM dwg_text_fts
            WHERE dwg_text_fts MATCH ?
            GROUP BY doc_id
            ORDER BY best_rank, doc_id
            LIMIT ? OFFSET ?
            """,
            (match, limit, offset),
        )
        total = int(
            self._db.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT doc_id FROM dwg_text_fts
                    WHERE dwg_text_fts MATCH ?
                    GROUP BY doc_id
                )
                """,
                (match,),
            )[0][0]
        )
        if not grouped:
            return [], total
        doc_ids = [str(row[0]) for row in grouped]
        placeholders = ", ".join("?" for _ in doc_ids)
        details = self._db.execute(
            f"""
            SELECT u.doc_id, u.handle, u.source_type, u.layout, u.clean_text,
                   snippet(dwg_text_fts, 0, ?, ?, '…', 24) AS snippet,
                   bm25(dwg_text_fts) AS rank
            FROM dwg_text_fts
            JOIN dwg_text_units u ON u.id = dwg_text_fts.rowid
            WHERE dwg_text_fts MATCH ?
              AND u.doc_id IN ({placeholders})
            ORDER BY rank, u.id
            """,
            (
                config.SNIPPET_HIGHLIGHT_START,
                config.SNIPPET_HIGHLIGHT_END,
                match,
                *doc_ids,
            ),
        )
        hits_by_doc: dict[str, list[dict[str, Any]]] = {doc_id: [] for doc_id in doc_ids}
        for row in details:
            doc_id = str(row[0])
            hits_by_doc.setdefault(doc_id, []).append(
                {
                    "doc_id": doc_id,
                    "handle": row[1],
                    "source_type": row[2],
                    "layout": row[3],
                    "clean_text": row[4],
                    "snippet": row[5],
                    "rank": float(row[6]),
                }
            )
        documents = [
            {
                "doc_id": str(row[0]),
                "rank": float(row[1]),
                "hits": hits_by_doc.get(str(row[0]), []),
            }
            for row in grouped
        ]
        return documents, total
