"""Tag prefix suggestions without a full FTS index."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_tag_suggestion_repository import (
    SqliteTagSuggestionRepository,
)


def _repo(tmp_path: Path) -> SqliteTagSuggestionRepository:
    db = SQLiteAdapter(str(tmp_path / "tags.db"))
    db.execute_write(
        "CREATE TABLE tag_entity (tag TEXT, kind TEXT, service TEXT, "
        "instrument_type TEXT, confidence TEXT)"
    )
    for row in (
        ("1A-100", "cable", "S1", None, "A"),
        ("1A-100", "cable", "S1", None, "A"),
        ("1A-101", "equipment", None, "Pump", "C"),
        ("1000-AB100", "instrument", "S2", None, "B"),
    ):
        db.execute_write(
            "INSERT INTO tag_entity VALUES (?, ?, ?, ?, ?)",
            row,
        )
    return SqliteTagSuggestionRepository(db)


def test_short_prefix_is_ignored(tmp_path: Path) -> None:
    assert _repo(tmp_path).suggest_tags("1") == []


def test_suggestions_are_deduplicated_with_hints(tmp_path: Path) -> None:
    items = _repo(tmp_path).suggest_tags("1A-10")
    assert [item.text for item in items] == ["1A-100", "1A-101"]
    assert items[0].hint == "S1"
    assert items[1].hint == "Pump"


def test_compact_prefix_variant(tmp_path: Path) -> None:
    items = _repo(tmp_path).suggest_tags("1000AB100")
    assert [item.text for item in items] == ["1000-AB100"]
