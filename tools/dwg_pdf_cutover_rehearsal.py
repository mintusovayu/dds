"""Stage 5 rehearsal: v18 → v19 и заполнение audit/native на копии БД."""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from pathlib import Path

from dds_core.application.documents.editable_file_service import EditableFileService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import SqliteDocumentRepository
from dds_core.infrastructure.sqlite_dwg_pdf_link_repository import (
    SqliteDwgPdfLinkRepository,
)
from dds_core.infrastructure.sqlite_native_file_repository import (
    SqliteNativeFileRepository,
)


class _InventoryScanner:
    """Отдаёт DWG из реестра, не обходя файловую систему."""

    def __init__(self, root: Path, relative_paths: list[str], pdf_paths: list[str]) -> None:
        self.root = root
        self.relative_paths = relative_paths
        self.pdf_paths = pdf_paths

    def scan_directory(self, directory: str) -> list[str]:
        _ = directory
        return [str(self.root / path.replace("\\", "/")) for path in self.pdf_paths]

    def get_file_info(self, file_path: str) -> dict:
        _ = file_path
        return {}

    def scan_native_files(self, directory: str) -> list[str]:
        _ = directory
        return [str(self.root / path.replace("\\", "/")) for path in self.relative_paths]

    def get_relative_path(self, path: str, directory: str) -> str:
        _ = directory
        relative = Path(path).relative_to(self.root).as_posix()
        return relative.replace("/", "\\")


def _read_dwg(inventory: Path) -> list[str]:
    with inventory.open(encoding="utf-8-sig") as stream:
        return sorted(
            row["relative_path"]
            for row in csv.DictReader(stream)
            if row["relative_path"].lower().endswith(".dwg")
        )


def _read_pdf(inventory: Path) -> list[str]:
    with inventory.open(encoding="utf-8-sig") as stream:
        return sorted(
            row["relative_path"]
            for row in csv.DictReader(stream)
            if row["relative_path"].lower().endswith(".pdf")
        )


def run(db_path: Path, inventory: Path, mode: str) -> dict[str, object]:
    if mode not in {"shadow", "v1"}:
        raise SystemExit("mode должен быть shadow или v1")
    if not db_path.is_file():
        raise SystemExit(f"Нет БД: {db_path}")
    if os.path.exists(f"{db_path}.instance.lock"):
        raise SystemExit("БД используется: есть instance.lock")

    adapter = SQLiteAdapter(str(db_path))
    try:
        manager = DatabaseManager(adapter)
        before = manager.get_schema_version()
        migration_started = time.perf_counter()
        manager.migrate()
        migration_seconds = time.perf_counter() - migration_started
        after = manager.get_schema_version()

        # Пустой RD нужен только для проверки os.path.isdir; файлы не читаются.
        rehearsal_rd = db_path.parent / f".rehearsal-rd-{mode}"
        rehearsal_rd.mkdir(exist_ok=True)
        dwg_paths = _read_dwg(inventory)
        pdf_paths = _read_pdf(inventory)
        scanner = _InventoryScanner(rehearsal_rd, dwg_paths, pdf_paths)
        document_repository = SqliteDocumentRepository(adapter)
        native_repository = SqliteNativeFileRepository(adapter)
        link_repository = SqliteDwgPdfLinkRepository(adapter)
        service = EditableFileService(
            scanner=scanner,
            document_repository=document_repository,
            native_repository=native_repository,
            rd_directory=str(rehearsal_rd),
            dwg_pdf_link_repository=link_repository,
            dwg_pdf_policy=mode,
        )
        build_started = time.perf_counter()
        result = service.rebuild()
        build_seconds = time.perf_counter() - build_started
        link_count = int(
            adapter.execute("SELECT COUNT(*) FROM document_dwg_pdf_links")[0][0]
        )
        native_count = int(
            adapter.execute("SELECT COUNT(*) FROM document_native_files")[0][0]
        )
        # Повторный запуск должен дать те же счётчики.
        repeat = service.rebuild()
        link_count_repeat = int(
            adapter.execute("SELECT COUNT(*) FROM document_dwg_pdf_links")[0][0]
        )
        native_count_repeat = int(
            adapter.execute("SELECT COUNT(*) FROM document_native_files")[0][0]
        )
        link_repository.count()
        return {
            "db": str(db_path),
            "mode": mode,
            "schema_before": before,
            "schema_after": after,
            "migration_seconds": round(migration_seconds, 3),
            "build_seconds": round(build_seconds, 3),
            "matcher": result,
            "link_rows": link_count,
            "native_rows": native_count,
            "idempotent": (
                link_count == link_count_repeat
                and native_count == native_count_repeat
            ),
            "repeat": repeat,
        }
    finally:
        adapter.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--inventory", default="reports/rd-inventory/rd_files.csv")
    parser.add_argument("--mode", choices=("shadow", "v1"), default="v1")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Используйте --confirm для writable-копии БД")
    print(json.dumps(run(Path(args.db), Path(args.inventory), args.mode), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
