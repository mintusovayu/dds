"""Импорт XLSX-реестра TQR в tqr_registry_entries."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.tqr_registry_importer import TqrRegistryImporter


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--xlsx", required=True)
    parser.add_argument("--db", required=True)
    args = parser.parse_args()

    adapter = SQLiteAdapter(args.db)
    try:
        DatabaseManager(adapter).ensure_all()
        imported = TqrRegistryImporter(adapter).import_file(Path(args.xlsx))
        print(f"Импортировано строк реестра: {imported}")
    finally:
        adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
