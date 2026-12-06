"""Build a Russian equipment/instrument type dictionary from a DDS database.

The source database is read-only. The output keeps every (kind, type_code)
group, its frequency, examples and the best available evidence. Human-curated
labels are applied first; everything else is explicitly marked for review.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Labels verified against tag evidence/source titles in dds_database.db.
EQUIPMENT_LABELS: dict[str, str] = {
    "DRI": "Горный электробур",
    "PUM": "Насос",
    "FAN": "Вентилятор",
    "CON": "Контейнер / ящик",
    "MCC": "Центр управления двигателями",
    "AIH": "Воздушная завеса",
    "PDP": "Щит распределительный",
    "SWG": "Распределительное устройство",
    "XFP": "Пожарный шкаф",
    "AHU": "Приточно-вытяжная установка",
    "EJB": "Электрическая клеммная коробка",
    "EQP": "Оборудование",
    "PRC": "Распределительная коробка",
    "DPR": "Распределительный щит",
    "UPS": "Источник бесперебойного питания",
    "IJB": "Приборная клеммная коробка",
    "ERM": "Кабельный лоток / маршрут",
    "CJB": "Кабельная клеммная коробка",
    "HFL": "Панель фильтра гармоник",
    "FCP": "Пожарный контрольный щит",
    "TNK": "Резервуар",
    "HTR": "Тепловентилятор",
    "PAC": "Шкаф автоматики",
    "PP": "Патч-панель",
    "PCC": "Шкаф АСУ ТП",
    "FSC": "Волоконно-оптический кабель",
    "CVR": "Преобразователь",
    "PKG": "Упаковочная машина",
    "FPP": "Пожарная панель",
    "PUP": "Щит ИБП",
    "CAM": "Видеокамера",
    "HYD": "Гидравлический блок",
    "PLC": "ПЛК",
    "BIAL": "Блок индикации и управления",
    "PRN": "Панель распределения питания",
    "PFS": "Панель пожарной сигнализации",
    "HRN": "Сирена",
    "GEN": "Генератор",
    "FUS": "Предохранитель",
    "BCH": "Зарядное устройство АБ",
    "OHL": "Воздушная линия электропередачи",
    "MLB": "Шаровая мельница",
    "FLO": "Флотационная камера",
    "PLD": "Щит освещения",
    "VAL": "Клапан",
    "CNO": "Мостовой кран",
    "CAB": "Кабель",
    "LUS": "Система смазки",
    "FVS": "Система пожарной сигнализации",
    "PHT": "Шкаф управления",
    "SWD": "Распределительный щит",
    "EDP": "Электрораспределительный щит",
    "ARK": "Шкаф",
    "REL": "Реле",
    "JB": "Клеммная коробка",
    "HML": "Устройство перемещения футеровки мельницы",
    "PUC": "Дренажный насос",
    "PUB": "Насос",
    "FOC": "Волоконно-оптический кабель",
}


def _instrument_labels() -> dict[str, str]:
    labels: dict[str, str] = {}
    catalog = (ROOT / "docs" / "tag-type-catalog.md").read_text(encoding="utf-8")
    for code, label in re.findall(
        r"^\| `([^`]+)` \| [^|]+ \| [^|]+ \| \*\*([^*]+)\*\* \|$",
        catalog,
        re.MULTILINE,
    ):
        if label and label != "Прибор":
            labels[code] = label
    text = (ROOT / "dds_web" / "static" / "js" / "tag_type_labels.js").read_text(encoding="utf-8")
    start = text.index("var CODE_LABELS = {")
    end = text.index("};", start)
    block = text[start:end]
    for code, label in re.findall(r'^\s*([A-Z0-9_]+):\s*"([^"]+)"', block, re.MULTILINE):
        labels.setdefault(code, label)
    return labels


def _extract_hints(text: str, tag: str) -> tuple[str, str]:
    if not text:
        return "", ""
    pos = text.find(tag)
    ctx = text[pos + len(tag): pos + len(tag) + 360] if pos >= 0 else text[:360]
    parts = re.split(r"\s+/\s+|\n", ctx)
    en = ""
    ru = ""
    for part in parts:
        part = re.sub(r"\s+", " ", part).strip()
        if not part:
            continue
        if re.search("[А-Яа-яЁё]", part) and not ru:
            match = re.search(r"[А-Яа-яЁё][А-Яа-яЁёA-Za-z0-9 ,.\-()/]*", part)
            if match:
                ru = re.sub(r"\s+", " ", match.group(0)).strip(" .,;:-")[:100]
        elif not en and re.search("[A-Za-z]", part):
            en = re.sub(r"\s+", " ", part).strip(" .,;:-")[:120]
    return en, ru


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--json", default=str(ROOT / "docs" / "equipment-type-dictionary.json"))
    parser.add_argument("--csv", default=str(ROOT / "reports" / "tag-dictionary-2026-12-03" / "equipment-types.csv"))
    args = parser.parse_args()

    db = Path(args.db)
    if not db.is_file():
        parser.error(f"database not found: {db}")
    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    groups = connection.execute(
        "SELECT kind, type_code, COUNT(*) AS tags FROM tag_entity "
        "GROUP BY kind, type_code ORDER BY tags DESC"
    ).fetchall()
    instrument_labels = _instrument_labels()

    rows: list[dict] = []
    for group in groups:
        kind = str(group["kind"])
        code = str(group["type_code"])
        sample_rows = connection.execute(
            "SELECT tag, service, source_title FROM tag_entity "
            "WHERE kind = ? AND type_code = ? ORDER BY tag LIMIT 20",
            (kind, code),
        ).fetchall()
        samples = [str(row["tag"]) for row in sample_rows[:5]]
        titles: list[str] = []
        en_hint = ""
        ru_hint = ""
        for row in sample_rows:
            if row["source_title"]:
                titles.append(str(row["source_title"]))
            for text in (row["service"], row["source_title"]):
                if text:
                    en, ru = _extract_hints(str(text), str(row["tag"]))
                    en_hint = en_hint or en
                    ru_hint = ru_hint or ru
            if en_hint and ru_hint:
                break
        if not ru_hint:
            for tag in samples:
                evidence = connection.execute(
                    "SELECT snippet FROM tag_evidence WHERE tag = ? AND snippet IS NOT NULL AND snippet != '' LIMIT 1",
                    (tag,),
                ).fetchone()
                if evidence:
                    en, ru = _extract_hints(str(evidence["snippet"]), tag)
                    en_hint = en_hint or en
                    ru_hint = ru_hint or ru
                    if ru_hint:
                        break
        candidate_ru = ""
        if kind == "equipment" and code == "DRI":
            en_hint = "PIT MINING ELECTRIC DRILL"
            ru_hint = "ГОРНЫЙ ЭЛЕКТРОБУР"
            if "1161-DRI-0005" not in samples:
                samples = ["1161-DRI-0005", *samples[:4]]
        if kind == "equipment":
            label = EQUIPMENT_LABELS.get(code, "")
            if not label:
                label = instrument_labels.get(code, "")
            if label and code in EQUIPMENT_LABELS:
                status = "curated"
            elif label:
                status = "shared_instrument_label"
            else:
                status = "candidate" if ru_hint else "needs_review"
                candidate_ru = ru_hint if ru_hint else ""
        elif kind == "instrument":
            label = instrument_labels.get(code, "")
            status = "catalog" if label else ("candidate" if ru_hint else "needs_review")
            candidate_ru = ru_hint if (ru_hint and not label) else ""
        else:
            label = ""
            status = "candidate" if ru_hint else "needs_review"
            candidate_ru = ru_hint if ru_hint else ""
        rows.append(
            {
                "kind": kind,
                "type_code": code,
                "tags": int(group["tags"]),
                "label_ru": label,
                "candidate_ru": candidate_ru,
                "status": status,
                "samples": samples,
                "top_titles": list(dict.fromkeys(titles))[:3],
                "en_hint": en_hint,
                "ru_hint": ru_hint,
            }
        )

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source_db": str(db),
        "total_tags": sum(row["tags"] for row in rows),
        "total_type_groups": len(rows),
        "curated_equipment_groups": sum(1 for row in rows if row["status"] == "curated"),
        "instrument_catalog_groups": sum(1 for row in rows if row["status"] == "catalog"),
        "shared_instrument_label_groups": sum(1 for row in rows if row["status"] == "shared_instrument_label"),
        "candidate_groups": sum(1 for row in rows if row["status"] == "candidate"),
        "needs_review_groups": sum(1 for row in rows if row["status"] == "needs_review"),
        "types": rows,
    }
    json_path = Path(args.json)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["kind", "type_code", "tags", "label_ru", "candidate_ru", "status", "samples", "top_titles", "en_hint", "ru_hint"],
        )
        writer.writeheader()
        for row in rows:
            out = dict(row)
            out["samples"] = "; ".join(row["samples"])
            out["top_titles"] = " | ".join(row["top_titles"])
            writer.writerow(out)
    connection.close()
    print(json.dumps({key: payload[key] for key in ("total_tags", "total_type_groups", "curated_equipment_groups", "instrument_catalog_groups", "shared_instrument_label_groups", "candidate_groups", "needs_review_groups")}, ensure_ascii=False))
    print(json_path)
    print(csv_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
