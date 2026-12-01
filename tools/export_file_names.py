"""Offline-выгрузка file_name/file_hash без запущенного приложения."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_file_names_exporter import (
    SqliteFileNamesExporter,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Выгрузка имён файлов и SHA-256")
    parser.add_argument("--db", required=True, help="Путь к dds_database.db")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Каталог результата (по умолчанию — родительский каталог программы)",
    )
    args = parser.parse_args()
    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"ОШИБКА: БД не найдена: {db_path}", file=sys.stderr)
        return 2
    adapter = SQLiteAdapter(str(db_path), read_connections=1)
    try:
        exporter = SqliteFileNamesExporter(adapter, args.output_dir)
        path, count = exporter.export()
        print(f"{path}\t{count}")
    except Exception as e:
        print(f"ОШИБКА выгрузки: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
