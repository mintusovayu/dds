# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""Run the acadrust DWG probe over a corpus and write a metrics report.

Usage:
    python tools/dwg_corpus_report.py \
      --probe .dwg-research/target/release/dds-dwg-probe \
      --corpus .dwg-samples \
      --pdf-dir .dwg-samples/pdf \
      --out reports/dwg-cadcraft-research-2026-12-03/corpus-poc
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import time
import unicodedata
from collections import Counter
from pathlib import Path

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]{3,}")


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall(unicodedata.normalize("NFKC", text).lower()))


def _run_probe(probe: Path, path: Path) -> dict:
    started = time.perf_counter()
    result = subprocess.run(
        [str(probe), str(path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr[-1000:], "elapsed_ms": elapsed_ms}
    doc = json.loads(result.stdout)
    doc["ok"] = True
    doc["elapsed_ms"] = elapsed_ms
    return doc


def _pdf_text(pdf: Path) -> tuple[set[str], int]:
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - optional dependency
        return set(), 0
    document = pymupdf.open(pdf)
    try:
        text = "\n".join(
            document.load_page(index).get_text() for index in range(len(document))
        )
        return _tokens(text), len(document)
    finally:
        document.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--pdf-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    probe = Path(args.probe).resolve()
    corpus = Path(args.corpus).resolve()
    pdf_dir = Path(args.pdf_dir).resolve() if args.pdf_dir else None
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(corpus.glob("*.dwg"))
    if args.limit:
        files = files[: args.limit]
    rows: list[dict] = []
    for path in files:
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        doc = _run_probe(probe, path)
        after = hashlib.sha256(path.read_bytes()).hexdigest()
        row = {
            "file": path.name,
            "sha256": before,
            "source_unchanged": before == after,
            "size_bytes": path.stat().st_size,
            "ok": doc.get("ok", False),
            "elapsed_ms": doc.get("elapsed_ms", 0),
            "version": doc.get("version", ""),
            "entities": doc.get("counts", {}).get("entities", 0),
            "text_entities": doc.get("counts", {}).get("text", 0),
            "mtext_entities": doc.get("counts", {}).get("mtext", 0),
            "nonempty_text": sum(1 for entity in doc.get("entities", []) if entity.get("text")),
            "error": doc.get("error", ""),
        }
        pdf = None
        if pdf_dir and path.name.endswith("_NATIVE.dwg"):
            pdf = pdf_dir / (path.name[: -len("_NATIVE.dwg")] + ".pdf")
        if pdf and pdf.is_file():
            pdf_tokens, pages = _pdf_text(pdf)
            dwg_tokens = set()
            for entity in doc.get("entities", []):
                dwg_tokens |= _tokens(entity.get("text", ""))
            intersection = pdf_tokens & dwg_tokens
            row.update(
                {
                    "pdf": pdf.name,
                    "pdf_pages": pages,
                    "pdf_tokens": len(pdf_tokens),
                    "dwg_tokens": len(dwg_tokens),
                    "text_recall": round(len(intersection) / max(1, len(pdf_tokens)), 4),
                    "text_precision": round(len(intersection) / max(1, len(dwg_tokens)), 4),
                }
            )
        rows.append(row)

    ok_rows = [row for row in rows if row["ok"]]
    latencies = sorted(row["elapsed_ms"] for row in ok_rows)
    recall = [row["text_recall"] for row in ok_rows if "text_recall" in row]
    summary = {
        "files": len(rows),
        "parse_ok": len(ok_rows),
        "parse_success": round(len(ok_rows) / max(1, len(rows)), 4),
        "source_unchanged": all(row["source_unchanged"] for row in rows),
        "versions": Counter(row["version"] for row in ok_rows).most_common(),
        "entities_total": sum(row["entities"] for row in ok_rows),
        "text_entities_total": sum(row["text_entities"] + row["mtext_entities"] for row in ok_rows),
        "nonempty_text_total": sum(row["nonempty_text"] for row in ok_rows),
        "p50_ms": round(statistics.median(latencies), 1) if latencies else 0,
        "p95_ms": latencies[max(0, int(len(latencies) * 0.95) - 1)] if latencies else 0,
        "pdf_pairs": len(recall),
        "text_recall_mean": round(statistics.mean(recall), 4) if recall else None,
        "text_recall_min": round(min(recall), 4) if recall else None,
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = __import__("csv").DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# DWG corpus report", "", "```json", json.dumps(summary, ensure_ascii=False, indent=2), "```", "", "| file | ok | entities | text | recall |", "|---|---:|---:|---:|---:|"]
    for row in rows:
        lines.append(
            f"| `{row['file']}` | {row['ok']} | {row['entities']} | {row['nonempty_text']} | "
            f"{row.get('text_recall', '—')} |"
        )
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(out)
    return 0 if summary["parse_success"] == 1.0 and summary["source_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
