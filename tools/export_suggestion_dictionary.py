"""Exports the suggestion dictionary from a DDS database copy to XLSX."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.infrastructure.sqlite_suggestion_term_repository import _STOP_WORDS
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
_CYRILLIC = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя")


def _language(term: str) -> str:
    has_ru = any(ch in _CYRILLIC for ch in term.casefold())
    has_en = any("a" <= ch <= "z" for ch in term.casefold())
    if has_ru and not has_en:
        return "RU"
    if has_en and not has_ru:
        return "EN"
    return "OTHER"
TITLE_FONT = Font(bold=True, size=14, color="1F4E78")


def _header(sheet: Worksheet, values: list[str]) -> None:
    cells = []
    for value in values:
        cell = WriteOnlyCell(sheet, value=value)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center")
        cells.append(cell)
    sheet.append(cells)


def _summary(sheet: Worksheet, db_path: Path, counts: dict[str, int], schema: int) -> None:
    sheet.column_dimensions["A"].width = 34
    sheet.column_dimensions["B"].width = 70
    title = WriteOnlyCell(sheet, value="DDS — словарь терминов и понятий автодополнения")
    title.font = TITLE_FONT
    sheet.append([title])
    rows = [
        ("Источник", str(db_path)),
        ("Схема БД", schema),
        ("Документов", counts["documents"]),
        ("Терминов", counts["terms"]),
        ("Контекстных терминов", counts["context"]),
        ("Популярных запросов", counts["popular"]),
        ("Стоп-слов", counts["stop_words"]),
        ("Минимальная частота термина", 3),
        ("Дата экспорта", datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")),
        ("Отбор", "длина 3–40, без цифр и mixed-script OCR, стоп-лист, частота ≥3 страниц"),
        ("Контекст", "doc_title + basename по object/discipline/document_type"),
        ("Примечание", "Термины статистические; это не ручная онтология понятий"),
    ]
    for key, value in rows:
        sheet.append([key, value])


def _methodology(sheet: Worksheet) -> None:
    sheet.column_dimensions["A"].width = 28
    sheet.column_dimensions["B"].width = 110
    _header(sheet, ["Этап", "Описание"])
    rows = [
        ("Источник текста", "page_text.normalized_text (fallback без fts5vocab)"),
        ("Токенизация", "Unicode-токены, casefold"),
        ("Длина", "3…40 символов"),
        ("Цифры", "токены с цифрами исключены"),
        ("Смешанные алфавиты", "кириллица + латиница в одном токене исключены"),
        ("Стоп-лист", "служебные, канцелярские и OCR-шумные токены"),
        ("Частота", "число страниц, содержащих термин"),
        ("Минимум", "не менее 3 страниц"),
        ("Сортировка", "частота по убыванию, затем термин"),
        ("Контекст", "частота по документам в разрезе object/discipline/type"),
        ("Словарь", "агрегат контекстных терминов без дублей (SUM по областям)"),
        ("Языковая колонка", "RU / EN / OTHER по составу символов"),
        ("Популярность", "анонимный агрегат успешных поисковых запросов"),
        ("Ограничение", "нет лемматизации, синонимов и ручной предметной валидации"),
    ]
    for row in rows:
        sheet.append(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not args.db.is_file():
        raise SystemExit(f"База не найдена: {args.db}")

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        schema = int(con.execute("SELECT MAX(version) FROM schema_version").fetchone()[0])
        documents = int(con.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        terms = int(con.execute("SELECT COUNT(*) FROM suggestion_term").fetchone()[0])
        context = int(
            con.execute("SELECT COUNT(*) FROM suggestion_term_context").fetchone()[0]
        )
        popular = int(con.execute("SELECT COUNT(*) FROM query_popularity").fetchone()[0])

        wb = Workbook(write_only=True)
        wb.properties.title = "DDS — словарь терминов автодополнения"

        summary = wb.create_sheet("Сводка")
        _summary(
            summary,
            args.db,
            {
                "documents": documents,
                "terms": terms,
                "context": context,
                "popular": popular,
                "stop_words": len(_STOP_WORDS),
            },
            schema,
        )

        dictionary = wb.create_sheet("Словарь")
        dictionary.freeze_panes = "A2"
        _header(dictionary, ["Термин", "Частота (страниц)", "Длина", "Язык"])
        for term, frequency in con.execute(
            "SELECT term, frequency FROM suggestion_term "
            "ORDER BY frequency DESC, term COLLATE NOCASE"
        ):
            dictionary.append([term, int(frequency), len(term), _language(term)])
        dictionary.auto_filter.ref = f"A1:D{terms + 1}"
        dictionary.column_dimensions["A"].width = 46
        dictionary.column_dimensions["B"].width = 18
        dictionary.column_dimensions["C"].width = 10
        dictionary.column_dimensions["D"].width = 10

        context_term_count = int(
            con.execute(
                "SELECT COUNT(DISTINCT term) FROM suggestion_term_context"
            ).fetchone()[0]
        )
        context_summary = wb.create_sheet("Контекст (сводка)")
        context_summary.freeze_panes = "A2"
        _header(
            context_summary,
            ["Термин", "Суммарная частота", "Областей", "Язык"],
        )
        for term, total, scopes in con.execute(
            "SELECT term, SUM(frequency), COUNT(*) "
            "FROM suggestion_term_context GROUP BY term "
            "ORDER BY SUM(frequency) DESC, term COLLATE NOCASE"
        ):
            context_summary.append(
                [term, int(total), int(scopes), _language(term)]
            )
        context_summary.auto_filter.ref = f"A1:D{context_term_count + 1}"
        context_summary.column_dimensions["A"].width = 46
        context_summary.column_dimensions["B"].width = 20
        context_summary.column_dimensions["C"].width = 12
        context_summary.column_dimensions["D"].width = 10

        ctx = wb.create_sheet("Контекст (детально)")
        ctx.freeze_panes = "A2"
        _header(ctx, ["Термин", "Объект", "Дисциплина", "Тип", "Частота", "Язык"])
        for term, obj, disc, doc_type, frequency in con.execute(
            "SELECT term, object_code, discipline_code, document_type_code, frequency "
            "FROM suggestion_term_context "
            "ORDER BY frequency DESC, term COLLATE NOCASE LIMIT ?",
            (context,),
        ):
            ctx.append(
                [term, obj, disc, doc_type, int(frequency), _language(term)]
            )
        ctx.auto_filter.ref = f"A1:F{context + 1}"
        for column, width in (
            ("A", 40), ("B", 14), ("C", 14), ("D", 14), ("E", 12), ("F", 10)
        ):
            ctx.column_dimensions[column].width = width

        popular_sheet = wb.create_sheet("Популярные")
        _header(popular_sheet, ["Запрос", "Показы", "Последний раз"])
        for query, hits, last_seen in con.execute(
            "SELECT display_query, hits, last_seen FROM query_popularity "
            "ORDER BY hits DESC, display_query"
        ):
            popular_sheet.append([query, int(hits), last_seen])
        popular_sheet.column_dimensions["A"].width = 50
        popular_sheet.column_dimensions["B"].width = 12
        popular_sheet.column_dimensions["C"].width = 22

        stop_sheet = wb.create_sheet("Стоп-лист")
        _header(stop_sheet, ["Стоп-слово"])
        for word in sorted(_STOP_WORDS):
            stop_sheet.append([word])
        stop_sheet.column_dimensions["A"].width = 30

        method = wb.create_sheet("Методика")
        _methodology(method)

        args.out.parent.mkdir(parents=True, exist_ok=True)
        wb.save(args.out)
    finally:
        con.close()


if __name__ == "__main__":
    main()
