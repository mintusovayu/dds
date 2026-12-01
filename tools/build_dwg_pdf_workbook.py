"""Сборка Excel-реестра ассоциаций DWG → PDF."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

SOURCE = Path("reports/dwg-pdf/dwg_pdf_associations.csv")
SUMMARY = Path("reports/dwg-pdf/summary.json")
OUTPUT = Path("reports/dwg-pdf/dwg_pdf_associations.xlsx")
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(color="FFFFFF", bold=True)
SECTION_FILL = PatternFill("solid", fgColor="D9E2F3")
ALT_FILL = PatternFill("solid", fgColor="F2F2F2")

METHOD_LABELS = {
    "variant_exact": "вариант имени",
    "exact_same_parent": "точное имя (каталог)",
    "exact_same_top": "точное имя (раздел)",
    "exact_same_parent_ambiguous": "точное имя (выбор)",
    "similar": "похожесть",
    "unmatched": "нет PDF",
}
REASON_LABELS = {
    "no PDF with same base stem": "нет PDF с той же базой",
    "similarity threshold/ambiguity": "похожесть ниже порога / неоднозначно",
    "normalized name shorter than 8": "слишком короткое имя",
    "no safe prefix bucket": "нет безопасного набора кандидатов",
}


def _basename(path: str) -> str:
    return PureWindowsPath(path).name


def _parent(path: str) -> str:
    parent = str(PureWindowsPath(path).parent)
    return "" if parent == "." else parent


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _style_header(ws: Worksheet, row: int, columns: int) -> None:
    for col in range(1, columns + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _write_sheet(ws: Worksheet, headers: list[str], rows: list[list[object]], widths: list[int]) -> None:
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    for index, values in enumerate(rows, start=2):
        ws.append(values)
        if index % 2 == 0:
            for col in range(1, len(headers) + 1):
                ws.cell(row=index, column=col).fill = ALT_FILL
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"
    ws.sheet_view.zoomScale = 90


def build(source: Path, output: Path, summary_path: Path) -> None:
    rows = _read_rows(source)
    matched = [r for r in rows if r["pdf_path"]]
    unmatched = [r for r in rows if not r["pdf_path"]]
    if len(matched) + len(unmatched) != len(rows):
        raise RuntimeError("Не все строки классифицированы")

    wb = Workbook()
    ws = wb.active
    ws.title = "Ассоциации"
    assoc_rows = []
    for number, row in enumerate(matched, start=1):
        assoc_rows.append(
            [
                number,
                row["dwg_path"],
                row["pdf_path"],
                _basename(row["dwg_path"]),
                _basename(row["pdf_path"]),
                _parent(row["dwg_path"]),
                METHOD_LABELS.get(row["method"], row["method"]),
                float(row["confidence"]) if row["confidence"] else None,
                row["variant"],
                int(row["candidates"]) if row["candidates"] else 0,
            ]
        )
    _write_sheet(
        ws,
        ["№", "DWG (путь)", "PDF (путь)", "DWG (файл)", "PDF (файл)",
         "Каталог DWG", "Метод", "Уверенность", "Вариант DWG", "Кандидатов PDF"],
        assoc_rows,
        [7, 62, 62, 42, 42, 52, 25, 12, 12, 14],
    )
    for excel_row in range(2, len(assoc_rows) + 2):
        ws.cell(row=excel_row, column=8).number_format = "0.000"
    ws.sheet_properties.tabColor = "1F4E78"

    ws2 = wb.create_sheet("Без PDF")
    unmatched_rows = []
    for number, row in enumerate(unmatched, start=1):
        unmatched_rows.append(
            [
                number,
                row["dwg_path"],
                _basename(row["dwg_path"]),
                _parent(row["dwg_path"]),
                REASON_LABELS.get(row["reason"], row["reason"]),
                row["variant"],
                int(row["candidates"]) if row["candidates"] else 0,
            ]
        )
    _write_sheet(
        ws2,
        ["№", "DWG (путь)", "DWG (файл)", "Каталог", "Причина", "Вариант DWG", "Кандидатов PDF"],
        unmatched_rows,
        [7, 68, 44, 58, 42, 12, 14],
    )
    ws2.sheet_properties.tabColor = "C00000"

    ws3 = wb.create_sheet("Сводка")
    ws3["A1"] = "DWG → PDF: ассоциация по реестру РД"
    ws3["A1"].font = Font(size=15, bold=True, color="1F4E78")
    ws3.merge_cells("A1:D1")
    ws3["A3"] = "Источник"
    ws3["B3"] = str(source)
    ws3["A4"] = "Сформировано (UTC)"
    ws3["B4"] = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    ws3["A5"] = "Правило"
    ws3["B5"] = "один DWG → не более одной PDF"
    for cell in ("A3", "A4", "A5"):
        ws3[cell].font = Font(bold=True)

    ws3["A7"] = "Показатель"
    ws3["B7"] = "Значение"
    for cell in ("A7", "B7"):
        ws3[cell].fill = HEADER_FILL
        ws3[cell].font = HEADER_FONT
        ws3[cell].alignment = Alignment(horizontal="center")
    stats = [
        ("DWG всего", len(rows)),
        ("DWG с PDF", len(matched)),
        ("DWG без PDF", len(unmatched)),
        ("PDF использовано", len({r["pdf_path"] for r in matched})),
        ("PDF с двумя DWG", sum(1 for p, c in Counter(r["pdf_path"] for r in matched).items() if c > 1)),
    ]
    for offset, (label, value) in enumerate(stats, start=8):
        ws3.cell(row=offset, column=1, value=label)
        ws3.cell(row=offset, column=2, value=value)

    ws3["A15"] = "Метод"
    ws3["B15"] = "DWG"
    ws3["C15"] = "Доля, %"
    for cell in ("A15", "B15", "C15"):
        ws3[cell].fill = HEADER_FILL
        ws3[cell].font = HEADER_FONT
        ws3[cell].alignment = Alignment(horizontal="center")
    methods = Counter(r["method"] for r in rows)
    for offset, (method, count) in enumerate(methods.most_common(), start=16):
        ws3.cell(row=offset, column=1, value=METHOD_LABELS.get(method, method))
        ws3.cell(row=offset, column=2, value=count)
        ws3.cell(row=offset, column=3, value=round(count / len(rows) * 100, 2))
        ws3.cell(row=offset, column=3).number_format = "0.00"

    start = 16 + len(methods) + 1
    ws3.cell(row=start, column=1, value="Сравнение с DDS").font = Font(bold=True, color="1F4E78")
    ws3.cell(row=start + 1, column=1, value="Показатель")
    ws3.cell(row=start + 1, column=2, value="DDS")
    ws3.cell(row=start + 1, column=3, value="Предложенный")
    for col in range(1, 4):
        cell = ws3.cell(row=start + 1, column=col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    dds_rows = [
        ("DWG с PDF", "37 598", "39 622"),
        ("DWG без PDF", "2 249", "225"),
        ("Совпало", "—", "37 593"),
        ("Отличается", "—", "2 029"),
        ("Только в предложенном", "—", "2 024"),
    ]
    for offset, values in enumerate(dds_rows, start=start + 2):
        for col, cell_value in enumerate(values, start=1):
            ws3.cell(row=offset, column=col, value=cell_value)

    note_row = start + 2 + len(dds_rows) + 1
    ws3.cell(
        row=note_row,
        column=1,
        value=(
            "Связь построена по нормализованному имени и варианту "
            "(_NATIVE, _NATIVE_EN, _TRANSLATION2 и т.п.). "
            "Содержимое DWG/PDF не проверялось; 225 DWG без пары "
            "вынесены на лист «Без PDF»."
        ),
    )
    ws3.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=4)
    ws3.cell(row=note_row, column=1).alignment = Alignment(wrap_text=True, vertical="top")
    ws3.row_dimensions[note_row].height = 52
    ws3.column_dimensions["A"].width = 30
    ws3.column_dimensions["B"].width = 35
    ws3.column_dimensions["C"].width = 20
    ws3.column_dimensions["D"].width = 20

    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    summary_path.write_text(
        (summary_path.read_text(encoding="utf-8") if summary_path.is_file() else ""),
        encoding="utf-8",
    )


if __name__ == "__main__":
    build(SOURCE, OUTPUT, SUMMARY)
    print(OUTPUT)
