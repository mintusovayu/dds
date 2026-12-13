"""Полная перестройка индекса идентификаторов из page_text."""

from __future__ import annotations

from collections.abc import Callable

from ..domain.identifier_extraction import extract_identifiers
from ..domain.interfaces import IDatabase


class SqliteIdentifierIndexer:
    """Строит `document_identifiers`/`identifier_fts` из page_text."""

    def __init__(self, db: IDatabase, batch_size: int = 500) -> None:
        self._db = db
        self._batch_size = max(1, batch_size)

    def rebuild(self) -> int:
        """Очищает и заново строит индекс; возвращает число записей."""
        self._db.execute_write("DELETE FROM identifier_fts")
        self._db.execute_write("DELETE FROM document_identifiers")
        doc_ids = [str(row[0]) for row in self._db.execute("SELECT doc_id FROM documents")]
        return self._rebuild_docs(doc_ids)

    def rebuild_changed_since(
        self,
        since_iso: str,
        progress: Callable[[int, int], None] | None = None,
    ) -> int:
        """Обновляет identifiers только для документов, изменённых после ``since_iso``.

        Документы, которые не переиндексировались, сохраняют старые
        identifiers; удалённые документы удаляются writer'ом.
        """
        doc_ids = [
            str(row[0])
            for row in self._db.execute(
                "SELECT doc_id FROM documents WHERE indexed_at >= ?",
                (since_iso,),
            )
        ]
        return self._rebuild_docs(doc_ids, progress)

    def _rebuild_docs(
        self,
        doc_ids: list[str],
        progress: Callable[[int, int], None] | None = None,
    ) -> int:
        total = 0
        total_docs = len(doc_ids)
        for start in range(0, len(doc_ids), 100):
            chunk = doc_ids[start : start + 100]
            placeholders = ",".join("?" for _ in chunk)
            page_rows = self._db.execute(
                "SELECT doc_id, page_number, text_content FROM page_text "
                f"WHERE doc_id IN ({placeholders}) ORDER BY doc_id, page_number",
                tuple(chunk),
            )
            pages_by_doc: dict[str, list[tuple]] = {}
            for doc_id, page_number, text in page_rows:
                pages_by_doc.setdefault(str(doc_id), []).append((int(page_number), str(text)))
            placeholders = ",".join("?" for _ in chunk)
            queries: list[tuple[str, tuple]] = [
                (
                    "DELETE FROM identifier_fts WHERE rowid IN "
                    "(SELECT identifier_id FROM document_identifiers "
                    f"WHERE doc_id IN ({placeholders}))",
                    tuple(chunk),
                ),
                (
                    f"DELETE FROM document_identifiers WHERE doc_id IN ({placeholders})",
                    tuple(chunk),
                ),
            ]
            inserted = 0
            for doc_id in chunk:
                for page_number, text in pages_by_doc.get(doc_id, []):
                    seen: set[str] = set()
                    for candidate in extract_identifiers(text):
                        if candidate.skeleton in seen:
                            continue
                        seen.add(candidate.skeleton)
                        queries.append(
                            (
                                "INSERT OR IGNORE INTO document_identifiers "
                                "(doc_id, page_number, start_offset, end_offset, "
                                " original, skeleton, features) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                                (
                                    doc_id,
                                    page_number,
                                    candidate.start,
                                    candidate.end,
                                    candidate.original,
                                    candidate.skeleton,
                                    candidate.features,
                                ),
                            )
                        )
                        inserted += 1
            if inserted:
                queries.append(
                    (
                        "INSERT INTO identifier_fts "
                        "(rowid, skeleton, identifier_id, doc_id, page_number) "
                        "SELECT identifier_id, skeleton, identifier_id, doc_id, page_number "
                        "FROM document_identifiers "
                        f"WHERE doc_id IN ({placeholders})",
                        tuple(chunk),
                    )
                )
            if inserted:
                self._db.execute_write_many(queries)
                total += inserted
            if progress is not None:
                progress(min(start + len(chunk), total_docs), total_docs)
        return total
