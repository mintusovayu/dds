"""SQLite-реализация хранилища TQR-решений."""

from __future__ import annotations

from typing import Any

from ..domain.interfaces import IDatabase


class SqliteTqrResolutionRepository:
    """SQL для tqr_resolutions, registry и page_text."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def load_resolution(self, doc_id: str) -> dict[str, Any] | None:
        rows = self._db.execute(
            "SELECT customer_resolution, as_resolution, source, "
            "extracted_at, confidence, pages FROM tqr_resolutions WHERE doc_id = ?",
            (doc_id,),
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "customer_resolution": row[0] or "",
            "as_resolution": row[1] or "",
            "source": row[2] or "cached",
            "extracted_at": row[3] or "",
            "confidence": float(row[4] or 0.0),
            "pages": [int(p) for p in str(row[5] or "").split(",") if p.isdigit()],
        }

    def save_resolution(
        self,
        doc_id: str,
        customer_resolution: str,
        as_resolution: str,
        source: str,
        extracted_at: str,
        confidence: float,
        pages: list[int],
    ) -> None:
        self._db.execute_write(
            "INSERT OR REPLACE INTO tqr_resolutions "
            "(doc_id, customer_resolution, as_resolution, source, "
            " extracted_at, confidence, pages) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                doc_id,
                customer_resolution,
                as_resolution,
                source,
                extracted_at,
                confidence,
                ",".join(str(page) for page in pages),
            ),
        )

    def invalidate(self, doc_id: str | None = None) -> None:
        if doc_id is None:
            self._db.execute_write("DELETE FROM tqr_resolutions")
        else:
            self._db.execute_write("DELETE FROM tqr_resolutions WHERE doc_id = ?", (doc_id,))

    def load_registry(self) -> dict[str, dict[str, Any]]:
        try:
            rows = self._db.execute(
                "SELECT tqr_code, registry_revision, references_raw, "
                "customer_resolution, as_resolution FROM tqr_registry_entries"
            )
        except Exception:
            try:
                rows = self._db.execute(
                    "SELECT tqr_code, registry_revision, references_raw FROM tqr_registry_entries"
                )
            except Exception:
                return {}
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            code, revision, references = row[0], row[1], row[2]
            customer = row[3] if len(row) > 3 else ""
            as_resolution = row[4] if len(row) > 4 else ""
            key = str(code).upper()
            current = result.get(key)
            if current is None or (revision or 0) >= (current.get("revision") or 0):
                result[key] = {
                    "revision": revision,
                    "references_raw": references or "",
                    "customer_resolution": customer or "",
                    "as_resolution": as_resolution or "",
                }
        return result

    def page_texts(self, doc_id: str) -> tuple[list[str], list[int]]:
        rows = self._db.execute(
            "SELECT page_number, text_content FROM page_text WHERE doc_id = ? ORDER BY page_number",
            (doc_id,),
        )
        return [str(row[1]) for row in rows], [int(row[0]) for row in rows]

    def tqr_document_ids(self) -> list[str]:
        """Возвращает doc_id всех TQR-документов."""
        rows = self._db.execute(
            "SELECT doc_id FROM documents WHERE upper(file_path) LIKE '%TQR%' ORDER BY doc_id"
        )
        return [str(row[0]) for row in rows]

    def document(self, doc_id: str) -> dict[str, Any] | None:
        rows = self._db.execute(
            "SELECT doc_id, file_path, file_hash, file_size, page_count, indexed_at "
            "FROM documents WHERE doc_id = ?",
            (doc_id,),
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "doc_id": row[0],
            "file_path": row[1],
            "file_hash": row[2],
            "file_size": row[3],
            "page_count": row[4],
            "indexed_at": row[5],
        }
