"""Repeatable DOCX/XLSX/XLS preview coverage audit."""

from __future__ import annotations

import argparse
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path

from dds_core.application.documents.office_preview_service import OfficePreviewService

EXTENSIONS = {".docx", ".xlsx", ".xls"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def audit(root: Path, output: Path) -> list[dict]:
    output.mkdir(parents=True, exist_ok=True)
    html_dir = output / "html"
    html_dir.mkdir(exist_ok=True)
    rows: list[dict] = []
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSIONS)
    for index, path in enumerate(files, 1):
        started = time.perf_counter()
        record = {
            "file": str(path.relative_to(root)),
            "size": path.stat().st_size,
            "ext": path.suffix.lower(),
        }
        try:
            preview = OfficePreviewService().read(path)
            html = (
                preview.html
                if preview.kind == "office_html"
                else "\n".join(sheet.get("html", "") for sheet in preview.sheets)
            )
            parser = _Text()
            parser.feed(html)
            record.update(
                {
                    "ok": True,
                    "elapsed": round(time.perf_counter() - started, 3),
                    "kind": preview.kind,
                    "provider": preview.provider,
                    "html_bytes": len(html.encode("utf-8")),
                    "text_chars": len("".join(parser.parts).strip()),
                    "tables": html.count("<table"),
                    "images": html.count("<img"),
                    "warnings": [str(w) for w in preview.warnings],
                    "sheets": len(preview.sheets),
                }
            )
            name = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{index:03d}_{path.stem}")[:120]
            (html_dir / f"{name}.html").write_text(html, encoding="utf-8")
            record["html_file"] = str(html_dir / f"{name}.html")
        except Exception as exc:
            record.update(
                {
                    "ok": False,
                    "elapsed": round(time.perf_counter() - started, 3),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        rows.append(record)
    (output / "metrics.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("testdata/target-sample-300"))
    parser.add_argument("--output", type=Path, default=Path("reports/office-audit"))
    args = parser.parse_args()
    rows = audit(args.root, args.output)
    print(json.dumps({"total": len(rows), "ok": sum(r["ok"] for r in rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
