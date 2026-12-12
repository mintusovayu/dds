"""Импорт выгрузки RB_DocCard.xlsx в метаданные documents.

Формат выгрузки: один лист с колонками DocCardName, WBScode,
Discipline, DocTitle, ObjectCode. Импорт не индексирует PDF и не
затрагивает TQR: он только синхронизирует WBS (существующее поле
``object_code``), дисциплину и новые поля ``doc_title`` /
``building_object_code``.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from ..domain.database import IDatabase
from ..domain.text_normalization import normalize_text

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REVISION_Z = re.compile(r"_(?:Z\d+|COPY\d+)$", re.IGNORECASE)
_REVISION_DASH = re.compile(r"-\d+$")
_NON_ALNUM = re.compile(r"[^A-Z0-9]+")


@dataclass(frozen=True)
class RbDocRow:
    code: str
    wbs: str
    discipline: str
    title: str
    object_code: str


@dataclass(frozen=True)
class RbDocDocument:
    doc_id: str
    file_path: str
    object_code: str
    discipline: str
    title: str
    building_object_code: str
    family_id: str = ""
    family_role: str = ""


def normalize_code(value: str) -> str:
    """Нормализует код документа, WBS или ObjectCode для сравнения."""
    return _NON_ALNUM.sub("", value.upper())


_EMPTY_OBJECT_CODES = frozenset(
    {
        "",
        "NA",
        "N/A",
        "N.A.",
        "N\\A",
        "#N/A",
        "Н/Д",
        "НЕТ",
        "НЕ ОПРЕДЕЛЕН",
        "NOT APPLICABLE",
        "NONE",
        "NULL",
        "-",
        "—",
    }
)


def normalize_object_code(value: str) -> str:
    """Очищает ObjectCode; N/A, NA и аналогичные маркеры → пусто."""
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    marker = text.upper().replace("\\", "/")
    if marker in _EMPTY_OBJECT_CODES or marker.strip(".-—") == "":
        return ""
    return text


def document_code_candidates(file_path: str) -> tuple[str, ...]:
    """Возвращает варианты кода документа без revision.

    Пример: ``...-001-0_Z1.PDF`` → ``...0010`` и ``...001``.
    """
    name = file_path.replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    without_z = _REVISION_Z.sub("", stem)
    without_revision = _REVISION_DASH.sub("", without_z)
    candidates = {
        normalize_code(stem),
        normalize_code(without_z),
        normalize_code(without_revision),
    }
    return tuple(candidate for candidate in candidates if candidate)


def _text(element: ET.Element) -> str:
    return "".join(item.text or "" for item in element.iter(NS + "t"))


def _read_rows(path: Path) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [_text(item) for item in root.findall(NS + "si")]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.attrib["Id"]: item.attrib["Target"] for item in rels}
        sheets = workbook.find(NS + "sheets")
        if sheets is None:
            raise ValueError("В книге нет листов")
        sheet = next(iter(sheets))
        target = targets[sheet.attrib[RNS + "id"]].lstrip("/")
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
                values[ref.group(0)] = value.strip()
            if values:
                rows.append(values)
        return rows


def read_rb_doc_card(path: str | Path) -> list[RbDocRow]:
    """Читает RB_DocCard.xlsx и возвращает строки документа."""
    rows = _read_rows(Path(path))
    if not rows:
        raise ValueError("Выгрузка пуста")
    header = rows[0]
    required = {"DocCardName", "WBScode", "Discipline", "DocTitle", "ObjectCode"}
    by_name = {value: column for column, value in header.items()}
    missing = required - set(by_name)
    if missing:
        raise ValueError("Нет обязательных колонок: " + ", ".join(sorted(missing)))
    result: list[RbDocRow] = []
    for row in rows[1:]:
        code = row.get(by_name["DocCardName"], "").strip()
        if not code:
            continue
        result.append(
            RbDocRow(
                code=code,
                wbs=row.get(by_name["WBScode"], "").strip(),
                discipline=row.get(by_name["Discipline"], "").strip(),
                title=row.get(by_name["DocTitle"], "").strip(),
                object_code=normalize_object_code(row.get(by_name["ObjectCode"], "")),
            )
        )
    return result


class RbDocCardImporter:
    """Preview/apply импорта RB_DocCard без TQR-изменений."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def _documents(self) -> list[RbDocDocument]:
        rows = self._db.execute(
            "SELECT d.doc_id, d.file_path, COALESCE(d.object_code, ''), "
            "COALESCE(d.discipline_code, ''), COALESCE(d.doc_title, ''), "
            "COALESCE(d.building_object_code, ''), "
            "COALESCE(m.family_id, ''), COALESCE(m.role, '') "
            "FROM documents d LEFT JOIN document_family_members m "
            "ON m.doc_id = d.doc_id"
        )
        return [
            RbDocDocument(
                doc_id=str(row[0]),
                file_path=str(row[1]),
                object_code=str(row[2]),
                discipline=str(row[3]),
                title=str(row[4]),
                building_object_code=str(row[5]),
                family_id=str(row[6]),
                family_role=str(row[7]),
            )
            for row in rows
        ]

    def _match(
        self, rows: list[RbDocRow]
    ) -> tuple[dict[str, list[RbDocDocument]], set[str], dict[str, int]]:
        code_counts: dict[str, int] = {}
        for row in rows:
            code = normalize_code(row.code)
            code_counts[code] = code_counts.get(code, 0) + 1
        docs_by_code: dict[str, list[RbDocDocument]] = {}
        for doc in self._documents():
            for candidate in document_code_candidates(doc.file_path):
                docs_by_code.setdefault(candidate, []).append(doc)
        matched: dict[str, list[RbDocDocument]] = {}
        missing: set[str] = set()
        ambiguous_rows = sum(1 for count in code_counts.values() if count > 1)
        for row in rows:
            code = normalize_code(row.code)
            if code_counts.get(code, 0) > 1:
                continue
            docs = docs_by_code.get(code, [])
            if not docs:
                missing.add(row.code)
                continue
            unique = {doc.doc_id: doc for doc in docs}
            matched[row.code] = list(unique.values())
        return matched, missing, {"ambiguous_rows": ambiguous_rows}

    def _resolved_documents(
        self, rows: list[RbDocRow], matched: dict[str, list[RbDocDocument]]
    ) -> tuple[dict[str, list[RbDocDocument]], int]:
        """Expands a matched head document to its non-TQR family revisions.

        A family may be referenced by several DocCard rows (for example,
        AS/FD/TQR codes). If those rows disagree, the family is left
        untouched: silently choosing one would corrupt metadata.
        """
        all_docs = self._documents()
        docs_by_family: dict[str, list[RbDocDocument]] = {}
        for doc in all_docs:
            if doc.family_id and doc.family_role != "tqr":
                docs_by_family.setdefault(doc.family_id, []).append(doc)

        direct: dict[str, list[RbDocDocument]] = {}
        family_rows: dict[str, list[tuple[RbDocRow, RbDocDocument]]] = {}
        for row in rows:
            for doc in matched.get(row.code, []):
                if doc.family_id and doc.family_role != "tqr":
                    family_rows.setdefault(doc.family_id, []).append((row, doc))
                else:
                    direct.setdefault(row.code, []).append(doc)

        family_choice: dict[str, RbDocRow] = {}
        ambiguous_families = 0
        for family_id, pairs in family_rows.items():
            variants = {
                (row.wbs, row.discipline, row.title, row.object_code) for row, _doc in pairs
            }
            if len(variants) != 1:
                ambiguous_families += 1
                continue
            family_choice[family_id] = pairs[0][0]

        resolved: dict[str, list[RbDocDocument]] = {
            code: list(docs) for code, docs in direct.items()
        }
        for row in rows:
            chosen = [
                family_id
                for family_id, selected in family_choice.items()
                if selected.code == row.code
            ]
            for family_id in chosen:
                resolved.setdefault(row.code, []).extend(docs_by_family.get(family_id, []))
        # Deduplicate while preserving order.
        for code, docs in list(resolved.items()):
            unique = {doc.doc_id: doc for doc in docs}
            resolved[code] = list(unique.values())
        return resolved, ambiguous_families

    def preview(self, path: str | Path) -> dict[str, object]:
        rows = read_rb_doc_card(path)
        matched, missing, extra = self._match(rows)
        resolved, ambiguous_families = self._resolved_documents(rows, matched)
        details: list[dict[str, object]] = []
        matched_documents = 0
        wbs_changes = discipline_changes = title_changes = object_changes = 0
        for row in rows:
            docs = resolved.get(row.code, [])
            if not docs:
                continue
            matched_documents += len(docs)
            row_wbs = row.wbs
            row_discipline = row.discipline
            row_title = row.title
            row_object = row.object_code
            changed_docs = 0
            for doc in docs:
                changed = (
                    doc.object_code != row_wbs
                    or doc.discipline != row_discipline
                    or doc.title != row_title
                    or doc.building_object_code != row_object
                )
                if not changed:
                    continue
                changed_docs += 1
                wbs_changes += int(doc.object_code != row_wbs)
                discipline_changes += int(doc.discipline != row_discipline)
                title_changes += int(doc.title != row_title)
                object_changes += int(doc.building_object_code != row_object)
            if len(details) < 20 and changed_docs:
                details.append(
                    {
                        "code": row.code,
                        "wbs": row_wbs,
                        "discipline": row_discipline,
                        "title": row_title,
                        "object_code": row_object,
                        "documents": changed_docs,
                    }
                )
        return {
            "rows": len(rows),
            "matched_rows": len(matched),
            "missing_rows": len(missing),
            "matched_documents": matched_documents,
            "wbs_changes": wbs_changes,
            "discipline_changes": discipline_changes,
            "title_changes": title_changes,
            "object_changes": object_changes,
            "ambiguous_rows": extra["ambiguous_rows"] + ambiguous_families,
            "missing_sample": sorted(missing)[:20],
            "changes_sample": details,
        }

    def _refresh_document_fts(self, doc_id: str) -> None:
        """Keep document-level FTS in sync after a title update."""
        rows = self._db.execute(
            "SELECT rowid, COALESCE(doc_title, ''), file_path FROM documents WHERE doc_id = ?",
            (doc_id,),
        )
        if not rows:
            return
        rowid, title, file_path = rows[0]
        page_rows = self._db.execute(
            "SELECT COALESCE(text_content, '') FROM page_text WHERE doc_id = ? "
            "ORDER BY page_number",
            (doc_id,),
        )
        pages = " ".join(str(row[0]) for row in page_rows)
        body = normalize_text(f"{title} {file_path} {pages}")
        self._db.execute_write("DELETE FROM document_search_fts WHERE rowid = ?", (rowid,))
        self._db.execute_write(
            "INSERT INTO document_search_fts(rowid, normalized_text) VALUES (?, ?)",
            (rowid, body),
        )

    def apply(self, path: str | Path) -> dict[str, object]:
        rows = read_rb_doc_card(path)
        matched, missing, extra = self._match(rows)
        resolved, ambiguous_families = self._resolved_documents(rows, matched)
        updates: list[tuple[str, tuple]] = []
        matched_documents = 0
        for row in rows:
            for doc in resolved.get(row.code, []):
                matched_documents += 1
                if (
                    doc.object_code == row.wbs
                    and doc.discipline == row.discipline
                    and doc.title == row.title
                    and doc.building_object_code == row.object_code
                ):
                    continue
                updates.append(
                    (
                        "UPDATE documents SET object_code = ?, discipline_code = ?, "
                        "doc_title = ?, building_object_code = ? WHERE doc_id = ?",
                        (row.wbs, row.discipline, row.title, row.object_code, doc.doc_id),
                    )
                )
        if updates:
            self._db.execute_write_many(updates)
            for _query, params in updates:
                self._refresh_document_fts(str(params[-1]))
        return {
            "rows": len(rows),
            "matched_rows": len(matched),
            "missing_rows": len(missing),
            "matched_documents": matched_documents,
            "updated_documents": len(updates),
            "ambiguous_rows": extra["ambiguous_rows"] + ambiguous_families,
            "missing_sample": sorted(missing)[:20],
        }
