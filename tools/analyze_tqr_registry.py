"""Разбор реестра TQR (XLSX) и сопоставление с documents в DDS."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
TQR_RE = re.compile(r"1800-\d{4}-\d{3}-TQR-\d{3}-[A-Za-z0-9]+", re.IGNORECASE)
REV_RE = re.compile(r"\(\s*rev\.?\s*(\d+)\s*\)", re.IGNORECASE)
DOC_RE = re.compile(
    r"(?:1800|A9PKS300|A9PK)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+){2,}",
    re.IGNORECASE,
)


def _text_of(element: ET.Element) -> str:
    return "".join(t.text or "" for t in element.iter(NS + "t"))


def load_xlsx(path: str) -> dict[str, list[dict[str, str]]]:
    with zipfile.ZipFile(path) as archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [_text_of(si) for si in root.findall(NS + "si")]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels_root = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        rels = {item.attrib["Id"]: item.attrib["Target"] for item in rels_root}
        result: dict[str, list[dict[str, str]]] = {}
        sheets_element = workbook.find(NS + "sheets")
        if sheets_element is None:
            raise ValueError("В workbook нет листов")
        for sheet in sheets_element:
            target = rels[sheet.attrib[RNS + "id"]]
            if not target.startswith("xl/"):
                target = "xl/" + target
            root = ET.fromstring(archive.read(target))
            rows: list[dict[str, str]] = []
            for row in root.iter(NS + "row"):
                values: dict[str, str] = {}
                for cell in row.findall(NS + "c"):
                    reference = cell.attrib.get("r", "")
                    column = re.match(r"[A-Z]+", reference)
                    if column is None:
                        continue
                    kind = cell.attrib.get("t")
                    value_el = cell.find(NS + "v")
                    inline_el = cell.find(NS + "is")
                    if kind == "s" and value_el is not None:
                        shared_index = value_el.text
                        value = "" if shared_index is None else shared[int(shared_index)]
                    elif kind == "inlineStr" and inline_el is not None:
                        value = _text_of(inline_el)
                    elif value_el is not None:
                        value = value_el.text or ""
                    else:
                        value = ""
                    values[column.group(0)] = value
                rows.append(values)
            result[sheet.attrib["name"]] = rows
    return result


def normalize_tqr(value: str) -> str:
    match = TQR_RE.search(value)
    return match.group(0).upper() if match else ""


def doc_candidates(value: str) -> list[str]:
    normalized = value.replace("\u3001", "\n").replace("，", "\n")
    normalized = normalized.replace(";", "\n")
    seen: set[str] = set()
    result: list[str] = []
    for match in DOC_RE.findall(normalized):
        code = match.rstrip(".,;:)").upper()
        if code not in seen:
            seen.add(code)
            result.append(code)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--xlsx", required=True)
    parser.add_argument("--db", default="dds_database.db")
    parser.add_argument("--csv", default="reports/tqr_registry_rows.csv")
    parser.add_argument("--json", default="reports/tqr_registry_analysis.json")
    args = parser.parse_args()

    sheets = load_xlsx(args.xlsx)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    db_rows = list(
        conn.execute(
            "SELECT doc_id, file_path, file_hash FROM documents "
            "WHERE file_path LIKE '%TQR%' COLLATE NOCASE"
        )
    )
    conn.close()

    db_by_code: dict[str, str] = {}
    for doc_id, path, _hash in db_rows:
        name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
        code = normalize_tqr(name.rsplit(".", 1)[0])
        if code:
            db_by_code[code] = doc_id

    records: list[dict[str, str]] = []
    seen_codes: Counter[str] = Counter()
    by_discipline: Counter[str] = Counter()
    no_refs = 0
    for sheet_name, rows in sheets.items():
        if not re.fullmatch(r"\d{3}", sheet_name):
            continue
        for index, row in enumerate(rows[1:], start=2):
            raw_number = row.get("A", "").strip()
            code = normalize_tqr(raw_number)
            if not code:
                continue
            seen_codes[code] += 1
            discipline = (row.get("B") or "").strip()
            by_discipline[discipline] += 1
            references = row.get("H", "")
            candidates = doc_candidates(references)
            if not candidates:
                no_refs += 1
            rev_match = REV_RE.search(raw_number)
            records.append(
                {
                    "sheet": sheet_name,
                    "row": str(index),
                    "tqr": code,
                    "registry_revision": (rev_match.group(1) if rev_match else ""),
                    "object": (row.get("D") or "").strip(),
                    "discipline": discipline,
                    "references": references.replace("\n", " | "),
                    "reference_codes": ";".join(candidates),
                    "matched_db": "yes" if code in db_by_code else "no",
                    "doc_id": db_by_code.get(code, ""),
                }
            )

    matched_rows = sum(1 for item in records if item["matched_db"] == "yes")
    unique_codes = set(seen_codes)
    db_codes = set(db_by_code)
    matched_unique = unique_codes & db_codes
    summary = {
        "registry_rows": len(records),
        "registry_unique_tqr": len(unique_codes),
        "registry_duplicate_numbers": {
            code: count for code, count in seen_codes.items() if count > 1
        },
        "registry_matched_rows": matched_rows,
        "registry_matched_unique": len(matched_unique),
        "registry_not_in_db": sorted(unique_codes - db_codes),
        "db_tqr_total": len(db_codes),
        "db_not_in_registry": len(db_codes - unique_codes),
        "coverage_percent": round(len(matched_unique) / len(db_codes) * 100, 2)
        if db_codes
        else 0.0,
        "by_discipline": dict(by_discipline.most_common()),
        "rows_without_reference_codes": no_refs,
        "reference_code_count": sum(
            len(item["reference_codes"].split(";")) if item["reference_codes"] else 0
            for item in records
        ),
        "references_not_in_db": sorted(
            code
            for item in records
            for code in item["reference_codes"].split(";")
            if code and code not in db_by_code
        )[:50],
    }

    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=[
                "sheet",
                "row",
                "tqr",
                "registry_revision",
                "object",
                "discipline",
                "references",
                "reference_codes",
                "matched_db",
                "doc_id",
            ],
        )
        writer.writeheader()
        writer.writerows(records)

    json_path = Path(args.json)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
