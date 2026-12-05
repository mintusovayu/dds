"""SQLite read-side repository for search suggestions."""

from __future__ import annotations

from ..domain.search import SearchSuggestion
from .sqlite_adapter import SQLiteAdapter

# SQLite cannot do a reverse search for the last separator. rtrim removes
# all trailing characters that are not separators, leaving the directory
# prefix; the expression after it is the basename. This expression is
# mirrored by idx_documents_basename_nocase in the schema migration.
_BASENAME_EXPR = (
    "substr(file_path, length(rtrim(file_path, "
    "replace(replace(file_path, '/', ''), '\\', ''))) + 1)"
)


class SqliteSearchSuggestionRepository:
    """Prefix lookup over ``documents.doc_title`` and file basenames."""

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db

    def suggest_documents(
        self,
        prefix: str,
        *,
        object_code: str | None = None,
        discipline_code: str | None = None,
        document_type_code: str | None = None,
        limit: int = 10,
    ) -> list[SearchSuggestion]:
        """Returns document suggestions ordered by prefix closeness."""
        value = " ".join((prefix or "").split())
        if not value:
            return []
        upper = value + "\uffff"
        filter_sql = ""
        filter_params: list[object] = []
        for column, selected in (
            ("object_code", object_code),
            ("discipline_code", discipline_code),
            ("document_type_code", document_type_code),
        ):
            if selected:
                filter_sql += f" AND {column} = ?"
                filter_params.append(selected)

        title_sql = (
            "SELECT doc_id, doc_title, file_path FROM documents "
            "WHERE doc_title <> '' "
            "AND doc_title COLLATE NOCASE >= ? "
            "AND doc_title COLLATE NOCASE < ?"
            + filter_sql
            + " ORDER BY length(doc_title), doc_title COLLATE NOCASE LIMIT ?"
        )
        rows = self._db.execute(
            title_sql, (value, upper, *filter_params, limit)
        )
        result: list[SearchSuggestion] = []
        seen: set[str] = set()
        for doc_id, title, file_path in rows:
            doc_id = str(doc_id)
            if doc_id in seen:
                continue
            seen.add(doc_id)
            result.append(
                SearchSuggestion(
                    doc_id=doc_id,
                    text=str(title),
                    hint=self._basename(str(file_path)),
                )
            )

        if len(result) < limit:
            file_sql = (
                f"SELECT doc_id, doc_title, file_path FROM documents "
                f"WHERE {_BASENAME_EXPR} COLLATE NOCASE >= ? "
                f"AND {_BASENAME_EXPR} COLLATE NOCASE < ?"
                + filter_sql
                + f" ORDER BY length({_BASENAME_EXPR}), "
                f"{_BASENAME_EXPR} COLLATE NOCASE LIMIT ?"
            )
            file_rows = self._db.execute(
                file_sql, (value, upper, *filter_params, limit - len(result))
            )
            for doc_id, title, file_path in file_rows:
                doc_id = str(doc_id)
                if doc_id in seen:
                    continue
                seen.add(doc_id)
                result.append(
                    SearchSuggestion(
                        doc_id=doc_id,
                        text=self._basename(str(file_path)),
                        hint=str(title) if title else "имя файла",
                    )
                )
        return result[:limit]

    @staticmethod
    def _basename(file_path: str) -> str:
        return file_path.replace("\\", "/").rsplit("/", 1)[-1]
