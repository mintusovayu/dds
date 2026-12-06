"""Headless interaction audit for DWG viewer documents.

Run on the target workstation after the app is reachable. The script logs in,
opens each requested document through ``window.DwgViewer`` and performs the
same interaction primitives used by a human: fit, zoom, pan, layer toggle and
canvas click. It records JS errors and a coarse non-blank canvas ratio.

No AutoCAD comparison is performed; this is an interaction/health proxy.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


def _load_docs(path: Path) -> list[dict[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    docs: list[dict[str, str]] = []
    if not isinstance(payload, list):
        raise ValueError("docs file must be a JSON list")
    for item in payload:
        if isinstance(item, str):
            docs.append({"doc_id": item, "name": item})
        elif isinstance(item, dict) and item.get("doc_id"):
            docs.append(
                {
                    "doc_id": str(item["doc_id"]),
                    "name": str(item.get("name") or item["doc_id"]),
                }
            )
        else:
            raise ValueError(f"invalid docs item: {item!r}")
    return docs


def _canvas_ratio(page: Any) -> float:
    return float(
        page.evaluate(
            """() => {
              const canvas = document.querySelector('.dwg-viewer__canvas');
              if (!canvas) return 0;
              const ctx = canvas.getContext('2d');
              if (!ctx) return 0;
              const w = canvas.width, h = canvas.height;
              const data = ctx.getImageData(0, 0, w, h).data;
              let sampled = 0, ink = 0;
              for (let y = 0; y < h; y += 16) {
                for (let x = 0; x < w; x += 16) {
                  const index = (y * w + x) * 4;
                  sampled += 1;
                  if (data[index + 3] > 0 && (data[index] + data[index + 1] + data[index + 2]) > 24) ink += 1;
                }
              }
              return sampled ? ink / sampled : 0;
            }"""
        )
    )


def _run_doc(page: Any, doc: dict[str, str], timeout_ms: float) -> dict[str, Any]:
    errors: list[str] = []

    def _on_error(exc: BaseException) -> None:
        errors.append(f"{type(exc).__name__}: {exc}")

    page.on("pageerror", _on_error)
    started = time.monotonic()
    try:
        page.evaluate(
            "(args) => window.DwgViewer.open(args[0], args[1])",
            [doc["doc_id"], doc["name"]],
        )
        page.wait_for_selector(".dwg-viewer__canvas", timeout=timeout_ms)
        page.wait_for_timeout(500)
        ratio = _canvas_ratio(page)
        canvas = page.locator(".dwg-viewer__canvas").bounding_box()
        if canvas:
            page.locator('.dwg-viewer__tool[title="Вписать чертёж"]').click()
            page.mouse.move(canvas["x"] + canvas["width"] / 2, canvas["y"] + canvas["height"] / 2)
            page.mouse.wheel(0, -240)
            page.wait_for_timeout(100)
            page.mouse.move(canvas["x"] + canvas["width"] / 2, canvas["y"] + canvas["height"] / 2)
            page.mouse.down()
            page.mouse.move(
                canvas["x"] + canvas["width"] / 2 + 80,
                canvas["y"] + canvas["height"] / 2 + 30,
                steps=5,
            )
            page.mouse.up()
            page.mouse.click(
                canvas["x"] + canvas["width"] / 2,
                canvas["y"] + canvas["height"] / 2,
            )
        layers = page.locator(".dwg-viewer__layer")
        if layers.count():
            layers.first.click()
        return {
            "doc_id": doc["doc_id"],
            "ok": not errors,
            "canvas_ratio": round(ratio, 6),
            "layer_count": layers.count(),
            "errors": errors,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
        }
    except Exception as exc:
        return {
            "doc_id": doc["doc_id"],
            "ok": False,
            "errors": [f"{type(exc).__name__}: {exc}", *errors],
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
        }
    finally:
        page.remove_listener("pageerror", _on_error)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password-env", default="DDS_AUDIT_PASSWORD")
    parser.add_argument("--docs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout-ms", type=float, default=30000.0)
    parser.add_argument("--headful", action="store_true")
    args = parser.parse_args(argv)
    password = os.environ.get(args.password_env)
    if not password:
        print(f"missing password in ${args.password_env}", file=sys.stderr)
        return 2
    docs = _load_docs(args.docs)
    if args.limit is not None:
        docs = docs[: args.limit]
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright is not installed", file=sys.stderr)
        return 2
    result: dict[str, Any] = {"base_url": args.base_url, "documents": [], "failures": 0}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headful)
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.goto(f"{args.base_url.rstrip('/')}/login", wait_until="domcontentloaded")
        page.fill("#username", args.username)
        page.fill("#password", password)
        page.click("button[type=submit]")
        page.wait_for_selector("#search-form", timeout=30000)
        for doc in docs:
            record = _run_doc(page, doc, args.timeout_ms)
            result["documents"].append(record)
            if not record["ok"]:
                result["failures"] += 1
            print(json.dumps(record, ensure_ascii=False), file=sys.stderr, flush=True)
        browser.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"documents": len(result["documents"]), "failures": result["failures"]}))
    return 0 if result["failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
