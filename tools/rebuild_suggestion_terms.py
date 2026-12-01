"""Rebuilds the materialized suggestion dictionary for one DDS database."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_suggestion_term_repository import (
    SqliteSuggestionTermRepository,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        required=True,
        type=Path,
        help="Path to the database copy (not the live database).",
    )
    args = parser.parse_args()
    if not args.db.is_file():
        raise SystemExit(f"База не найдена: {args.db}")
    adapter = SQLiteAdapter(str(args.db))
    try:
        manager = DatabaseManager(adapter)
        manager.ensure_all()
        repository = SqliteSuggestionTermRepository(adapter)
        count = repository.rebuild_terms()
        version = manager.get_schema_version()
        print(f"schema={version} suggestion_terms={count}")
    finally:
        adapter.close()


if __name__ == "__main__":
    main()
