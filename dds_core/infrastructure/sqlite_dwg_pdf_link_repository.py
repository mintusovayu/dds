"""SQLite-репозиторий audit-карты DWG → PDF."""

from __future__ import annotations

from ..domain.interfaces import IDatabase


class SqliteDwgPdfLinkRepository:
    """Хранит по одной строке на каждый DWG, включая unmatched."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def replace_all(self, rows: list[tuple]) -> None:
        queries: list[tuple[str, tuple]] = [("DELETE FROM document_dwg_pdf_links", ())]
        queries.extend(
            (
                "INSERT INTO document_dwg_pdf_links "
                "(dwg_path, pdf_path, method, confidence, variant, "
                " candidates_count, ambiguous, policy_version, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )
            for row in rows
        )
        self._db.execute_write_many(queries)

    def for_dwg(self, dwg_path: str) -> tuple | None:
        rows = self._db.execute(
            "SELECT dwg_path, pdf_path, method, confidence, variant, "
            "candidates_count, ambiguous, policy_version, created_at "
            "FROM document_dwg_pdf_links WHERE dwg_path = ?",
            (dwg_path,),
        )
        return tuple(rows[0]) if rows else None

    def for_pdf(self, pdf_path: str) -> list[tuple]:
        return [
            tuple(row)
            for row in self._db.execute(
                "SELECT dwg_path, pdf_path, method, confidence, variant, "
                "candidates_count, ambiguous, policy_version, created_at "
                "FROM document_dwg_pdf_links WHERE pdf_path = ? "
                "ORDER BY dwg_path",
                (pdf_path,),
            )
        ]

    def count(self) -> dict[str, int]:
        row = self._db.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN pdf_path IS NULL THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN ambiguous = 1 THEN 1 ELSE 0 END) "
            "FROM document_dwg_pdf_links"
        )[0]
        return {
            "total": int(row[0] or 0),
            "unmatched": int(row[1] or 0),
            "ambiguous": int(row[2] or 0),
        }
