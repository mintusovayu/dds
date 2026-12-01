"""SQLite materialized term dictionary for search autocomplete."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter

from ..domain.search import SearchSuggestion
from .sqlite_adapter import SQLiteAdapter
from .term_normalizer import TermNormalizer

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "it", "not", "of", "on", "or", "that", "the", "this",
    "to", "with", "для", "при", "или", "это", "как", "что", "его",
    "все", "она", "они", "рис", "стр", "лист", "часть",
    "rev", "project", "sheet", "page", "figure", "table", "section",
    "version", "document", "drawing", "general", "data", "раздел",
    "версия", "документ", "общие", "данные",
    "all", "any", "date", "number", "without", "other", "into", "than",
    "then", "when", "where", "which", "will", "shall", "must", "should",
    "could", "would", "may", "might", "has", "have", "had", "was", "were",
    "been", "being", "its", "their", "there", "these", "those", "such",
    "also", "only", "more", "most", "some", "one", "two", "three", "four",
    "five", "information", "description", "rights", "system", "source",
    "type", "design", "standard", "equipment", "technical",
    "engineering", "control", "use", "doc", "approved", "company", "ltd",
    "author", "checked", "title", "index", "code", "scale", "status",
    "note", "notes", "issue", "reserved", "contract", "order", "work",
    "works", "documents", "sheets", "drawings", "pages", "copyright",
    "notice", "name", "line", "revision", "area", "reference", "homep",
    "pdf", "docx", "xlsx", "dwg", "dxf",
    "дата", "номер", "без", "также", "только", "более", "если",
    "из", "на", "по", "от", "до", "не", "ни", "но", "же", "бы", "ли",
    "то", "так", "эта", "эти", "тот", "та", "те", "весь", "вся",
    "данных",
}
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_MIN_TERM_FREQUENCY = 3


class SqliteSuggestionTermRepository:
    """Builds and queries a prefix dictionary from FTS5 vocabulary."""

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db
        self._normalizer = TermNormalizer()

    def rebuild_terms(self) -> int:
        """Rebuilds the context and the global dictionary atomically.

        The global dictionary is aggregated from document titles and
        basenames (the context table), not from noisy OCR page text.
        """
        self._rebuild_context()
        self._rebuild_global_from_context()
        self._swap_all()
        return self._count_terms()

    def _rebuild_global_from_context(self) -> None:
        """Aggregates scoped title terms into the global dictionary."""
        self._db.execute_write_many(
            [
                ("DELETE FROM suggestion_term_staging", ()),
                (
                    "INSERT INTO suggestion_term_staging "
                    "(term, display_text, frequency, updated_at) "
                    "SELECT term, term, SUM(frequency), datetime('now') "
                    "FROM suggestion_term_context_staging "
                    "GROUP BY term "
                    "HAVING SUM(frequency) >= ?",
                    (_MIN_TERM_FREQUENCY,),
                ),
            ]
        )

    def _count_terms(self) -> int:
        rows = self._db.execute("SELECT COUNT(*) FROM suggestion_term")
        return int(rows[0][0]) if rows else 0

    def rebuild_context(self) -> int:
        """Rebuilds only the filter-scoped context and swaps it."""
        self._rebuild_context()
        self._swap_context()
        return self._count_context()

    def _rebuild_context(self) -> None:
        """Builds filter-scoped term frequencies from document titles."""
        self._db.execute_write("DELETE FROM suggestion_term_context_staging")
        counts: Counter[tuple[str, str, str, str]] = Counter()
        conn = sqlite3.connect(self._db.get_db_path())
        try:
            conn.execute("PRAGMA query_only = ON")
            for title, path, object_code, discipline, doc_type in conn.execute(
                "SELECT doc_title, file_path, object_code, discipline_code, "
                "document_type_code FROM documents"
            ):
                text = f"{title or ''} {self._basename(path or '')}"
                words = set()
                for word in _WORD_RE.findall(text):
                    folded = word.casefold()
                    if not 3 <= len(folded) <= 40 or any(
                        char.isdigit() for char in folded
                    ):
                        continue
                    if folded in _STOP_WORDS:
                        continue
                    has_cyrillic = bool(re.search(r"[а-яё]", folded))
                    has_latin = bool(re.search(r"[a-z]", folded))
                    if has_cyrillic and has_latin:
                        continue
                    folded = self._normalizer.normalize(folded)
                    if (
                        not 3 <= len(folded) <= 40
                        or any(char.isdigit() for char in folded)
                        or folded in _STOP_WORDS
                    ):
                        continue
                    words.add(folded)
                key = (object_code or "", discipline or "", doc_type or "")
                for word in words:
                    counts[(word, *key)] += 1
        finally:
            conn.close()
        sql = (
            "INSERT INTO suggestion_term_context_staging "
            "(term, object_code, discipline_code, document_type_code, frequency) "
            "VALUES (?, ?, ?, ?, ?)"
        )
        rows = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        for start in range(0, len(rows), 5000):
            self._db.execute_write_many(
                [
                    (sql, (*key, frequency))
                    for key, frequency in rows[start:start + 5000]
                ]
            )

    def _count_staging(self) -> int:
        rows = self._db.execute("SELECT COUNT(*) FROM suggestion_term_staging")
        return int(rows[0][0]) if rows else 0

    def _count_context(self) -> int:
        rows = self._db.execute(
            "SELECT COUNT(*) FROM suggestion_term_context"
        )
        return int(rows[0][0]) if rows else 0

    def _swap_all(self) -> None:
        """Atomically swaps both staging tables into the live dictionary."""
        self._db.execute_write_many(
            [
                ("DELETE FROM suggestion_term", ()),
                (
                    "INSERT INTO suggestion_term "
                    "SELECT term, display_text, frequency, updated_at "
                    "FROM suggestion_term_staging",
                    (),
                ),
                ("DELETE FROM suggestion_term_context", ()),
                (
                    "INSERT INTO suggestion_term_context "
                    "SELECT term, object_code, discipline_code, "
                    "document_type_code, frequency "
                    "FROM suggestion_term_context_staging",
                    (),
                ),
                ("DELETE FROM suggestion_term_staging", ()),
                ("DELETE FROM suggestion_term_context_staging", ()),
            ]
        )

    def _swap_context(self) -> None:
        self._db.execute_write_many(
            [
                ("DELETE FROM suggestion_term_context", ()),
                (
                    "INSERT INTO suggestion_term_context "
                    "SELECT term, object_code, discipline_code, "
                    "document_type_code, frequency "
                    "FROM suggestion_term_context_staging",
                    (),
                ),
                ("DELETE FROM suggestion_term_context_staging", ()),
            ]
        )

    @staticmethod
    def _basename(file_path: str) -> str:
        return file_path.replace("\\", "/").rsplit("/", 1)[-1]

    def suggest_terms(
        self,
        prefix: str,
        limit: int = 8,
        *,
        object_code: str | None = None,
        discipline_code: str | None = None,
        document_type_code: str | None = None,
    ) -> list[SearchSuggestion]:
        """Returns terms beginning with ``prefix`` ordered by frequency."""
        value = " ".join((prefix or "").split())
        if len(value) < 2:
            return []
        variants = {value.casefold(), self._normalizer.normalize(value)}
        variants = {item for item in variants if item}
        prefix_clauses = []
        prefix_params: list[object] = []
        for variant in sorted(variants):
            prefix_clauses.append(
                "term COLLATE NOCASE >= ? AND term COLLATE NOCASE < ?"
            )
            prefix_params.extend([variant, variant + "\uffff"])
        prefix_sql = "(" + " OR ".join(prefix_clauses) + ")"
        clauses = []
        params: list[object] = list(prefix_params)
        for column, selected in (
            ("object_code", object_code),
            ("discipline_code", discipline_code),
            ("document_type_code", document_type_code),
        ):
            if selected:
                clauses.append(f" AND {column} = ?")
                params.append(selected)
        if clauses:
            sql = (
                "SELECT term, frequency FROM suggestion_term_context "
                "WHERE " + prefix_sql
                + "".join(clauses)
                + " ORDER BY frequency DESC, length(term), term COLLATE NOCASE "
                "LIMIT ?"
            )
        else:
            sql = (
                "SELECT term, frequency FROM suggestion_term "
                "WHERE " + prefix_sql
                + " ORDER BY frequency DESC, length(term), term COLLATE NOCASE "
                "LIMIT ?"
            )
        params.append(max(1, min(int(limit), 20)))
        rows = self._db.execute(sql, tuple(params))
        return [
            SearchSuggestion(
                doc_id="term:" + str(term),
                text=str(term),
                hint="термин",
                score=float(frequency or 0),
                kind="term",
            )
            for term, frequency in rows
        ]
