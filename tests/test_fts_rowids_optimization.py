"""Writer v18 не обращается к старой FTS/page_map."""

from __future__ import annotations

from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


class _Db:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def execute(self, query: str, params: tuple = ()) -> list[tuple]:
        self.queries.append(query)
        return []


def test_writer_does_not_touch_legacy_fts_or_page_map() -> None:
    db = _Db()
    writer = SqliteIndexWriter(db)  # type: ignore[arg-type]
    assert not hasattr(writer, "_existing_fts_rowids")
    # Actual write path is asserted structurally in test_sqlite_index_writer.
    assert db.queries == []
