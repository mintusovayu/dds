"""Repeatable DOCX/XLSX/XLS preview coverage audit."""

from __future__ import annotations

import argparse
import hashlib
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


def capture_screenshots(rows: list[dict], output: Path) -> dict[str, str]:
    """Render each saved preview and return screenshot hashes."""
    from playwright.sync_api import sync_playwright

    target = output / "screenshots"
    target.mkdir(exist_ok=True)
    hashes: dict[str, str] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 900, "height": 1200})
        for index, row in enumerate(rows, 1):
            if not row.get("ok") or not row.get("html_file"):
                continue
            page.goto(Path(row["html_file"]).resolve().as_uri(), wait_until="load")
            page.add_style_tag(
                content="body{background:#fff;color:#111;font-family:sans-serif;padding:24px}"
                "table{border-collapse:collapse;max-width:100%}"
                "td,th{border:1px solid #bbb;padding:2px 5px;font-size:11px}"
                "img{max-width:100%;height:auto}"
            )
            png = target / f"{index:03d}.png"
            page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": 900, "height": 1200})
            hashes[row["file"]] = hashlib.sha256(png.read_bytes()).hexdigest()
        browser.close()
    (output / "screenshots.sha256.json").write_text(
        json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return hashes


def compare_baseline(hashes: dict[str, str], baseline_path: Path) -> list[str]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    return sorted(
        name
        for name in set(hashes) | set(baseline)
        if hashes.get(name) != baseline.get(name)
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("testdata/target-sample-300"))
    parser.add_argument("--output", type=Path, default=Path("reports/office-audit"))
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()
    rows = audit(args.root, args.output)
    result = {"total": len(rows), "ok": sum(r["ok"] for r in rows)}
    if args.screenshots:
        hashes = capture_screenshots(rows, args.output)
        baseline_path = args.baseline or (args.output / "screenshots.sha256.json")
        if args.baseline and baseline_path.is_file() and not args.update_baseline:
            changed = compare_baseline(hashes, baseline_path)
            result["changed"] = changed
            if changed:
                raise SystemExit(json.dumps(result, ensure_ascii=False))
        elif args.update_baseline:
            baseline_path.write_text(
                json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
