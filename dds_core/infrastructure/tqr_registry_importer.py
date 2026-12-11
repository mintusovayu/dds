"""Импорт XLSX-реестра TQR и автопоиск файла реестра."""

from __future__ import annotations

import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from ..domain.interfaces import IDatabase

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TQR_RE = re.compile(r"1800-\d{4}-\d{3}-TQR-\d{3}-[A-Za-z0-9]+", re.IGNORECASE)
REV_RE = re.compile(r"\(\s*rev\.?\s*(\d+)\s*\)", re.IGNORECASE)


def _text(element: ET.Element) -> str:
    return "".join(item.text or "" for item in element.iter(NS + "t"))


def _load_sheets(path: Path) -> dict[str, list[dict[str, str]]]:
    with zipfile.ZipFile(path) as archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [_text(item) for item in root.findall(NS + "si")]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.attrib["Id"]: item.attrib["Target"] for item in rels}
        result: dict[str, list[dict[str, str]]] = {}
        sheets = workbook.find(NS + "sheets")
        if sheets is None:
            raise ValueError("В книге нет листов")
        for sheet in sheets:
            target = targets[sheet.attrib[RNS + "id"]]
            target = target if target.startswith("xl/") else "xl/" + target
            root = ET.fromstring(archive.read(target))
            rows: list[dict[str, str]] = []
            for row in root.iter(NS + "row"):
                values: dict[str, str] = {}
                for cell in row.findall(NS + "c"):
                    ref = re.match(r"[A-Z]+", cell.attrib.get("r", ""))
                    if ref is None:
                        continue
                    kind = cell.attrib.get("t")
                    value_el = cell.find(NS + "v")
                    inline_el = cell.find(NS + "is")
                    if kind == "s" and value_el is not None:
                        index = value_el.text
                        value = "" if index is None else shared[int(index)]
                    elif kind == "inlineStr" and inline_el is not None:
                        value = _text(inline_el)
                    else:
                        value = (value_el.text or "") if value_el is not None else ""
                    values[ref.group(0)] = value
                rows.append(values)
            result[sheet.attrib["name"]] = rows
        return result


def find_tqr_registry(
    configured_path: str | None,
    search_directories: list[Path],
) -> Path | None:
    """Находит реестр: явный путь, затем *.xlsx с TQR/реестр в имени."""
    if configured_path:
        candidate = Path(configured_path).expanduser()
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        if candidate.is_file():
            return candidate
    candidates: list[Path] = []
    for directory in search_directories:
        try:
            for item in directory.iterdir():
                if not item.is_file() or item.suffix.lower() != ".xlsx":
                    continue
                if item.name.startswith("~$"):
                    continue
                name = item.name.casefold()
                if "tqr" in name or "реестр" in name:
                    candidates.append(item)
        except OSError:
            continue
    return max(candidates, key=lambda item: item.stat().st_mtime) if candidates else None


class TqrRegistryImporter:
    """Импортирует реестр в ``tqr_registry_entries``."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def is_current(self, path: Path) -> bool:
        """Проверяет, что источник уже импортирован и не новее записи."""
        try:
            source_mtime = path.stat().st_mtime
            rows = self._db.execute(
                "SELECT MAX(imported_at) FROM tqr_registry_entries WHERE source_file = ?",
                (path.name,),
            )
            if not rows or not rows[0][0]:
                return False
            imported_at = datetime.fromisoformat(str(rows[0][0]))
            return imported_at.timestamp() >= source_mtime
        except (OSError, ValueError):
            return False

    def import_file(self, path: Path) -> int:
        sheets = _load_sheets(path)
        source = path.name
        queries: list[tuple[str, tuple]] = [
            ("DELETE FROM tqr_registry_entries WHERE source_file = ?", (source,))
        ]
        imported = 0
        now = datetime.now(UTC).isoformat()
        for sheet_name, rows in sheets.items():
            if not re.fullmatch(r"\d{3}", sheet_name):
                continue
            for index, row in enumerate(rows[1:], start=2):
                raw = row.get("A", "").strip()
                match = TQR_RE.search(raw)
                if match is None:
                    continue
                revision_match = REV_RE.search(raw)
                revision = int(revision_match.group(1)) if revision_match else None
                queries.append(
                    (
                        "INSERT OR REPLACE INTO tqr_registry_entries "
                        "(source_file, sheet_name, excel_row, tqr_code, "
                        " registry_revision, discipline_code, object_code, "
                        " references_raw, customer_resolution, as_resolution, "
                        " received_at, response_at, status, imported_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            source,
                            sheet_name,
                            index,
                            match.group(0).upper(),
                            revision,
                            row.get("B", ""),
                            row.get("D", ""),
                            row.get("H", ""),
                            row.get("L", ""),
                            row.get("K", ""),
                            row.get("E", ""),
                            row.get("F", ""),
                            row.get("P", ""),
                            now,
                        ),
                    )
                )
                imported += 1
        # Registry has priority over page_text/PDF. Reset the decision cache
        # in the same transaction as the imported rows.
        queries.append(("DELETE FROM tqr_resolutions", ()))
        self._db.execute_write_many(queries)
        return imported
