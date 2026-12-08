# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""Correlate effective DWG text with paired PDF page text.

Real corpus files are not committed. This tool is the Phase B report driver.
"""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path
from typing import Any

from dds_core.application.dwg_extraction_service import DwgExtractionService
from dds_core.application.dwg_text_correlation_service import DwgTextCorrelationService
from dds_core.domain.dwg import DwgLimits
from dds_core.infrastructure.file_dwg_artifact_cache import FileDwgArtifactCache
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.pymupdf_pdf_text_source import PyMuPDFPdfTextSource
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--pdf-dir", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    corpus = Path(args.corpus).resolve()
    pdf_dir = Path(args.pdf_dir).resolve() if args.pdf_dir else corpus
    files = sorted(corpus.glob("*.dwg"))
    if args.limit:
        files = files[: args.limit]
    correlations: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="dds-dwg-corr-") as cache_dir:
        service = DwgExtractionService(
            extractor=SubprocessDwgExtractor(args.binary),
            cache=FileDwgArtifactCache(cache_dir),
            hasher=FileHasher(),
            limits=DwgLimits(timeout_seconds=300, max_entities=250_000),
        )
        correlator = DwgTextCorrelationService(PyMuPDFPdfTextSource())
        for path in files:
            pdf = pdf_dir / (path.stem.replace("_NATIVE", "") + ".pdf")
            if not pdf.is_file():
                continue
            try:
                artifact = service.extract(str(path))
                correlation = correlator.correlate(artifact, str(pdf))
            except Exception as exc:  # one bad pair must not stop the report
                correlations.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
                continue
            correlations.append(
                {
                    "file": path.name,
                    "pdf": pdf.name,
                    "entities": artifact.stats.entities,
                    "effective_units": artifact.stats.effective_text_units,
                    "pdf_pages": correlation.pdf_pages,
                    "pdf_tokens": correlation.pdf_tokens,
                    "dwg_tokens": correlation.dwg_tokens,
                    "intersection": correlation.intersection,
                    "recall": correlation.recall,
                    "precision": correlation.precision,
                    "f1": correlation.f1,
                    "dwg_only": correlation.dwg_only,
                    "pdf_only": correlation.pdf_only,
                    "unique_units": correlation.unique_units,
                    "total_units": correlation.total_units,
                    "sources": dict(correlation.sources),
                    "layout_pages": [list(item) for item in correlation.layout_pages],
                    "decision": correlation.decision.source,
                    "confidence": correlation.decision.confidence,
                    "reason": correlation.decision.reason,
                }
            )
    ok = [row for row in correlations if "error" not in row]
    summary = {
        "pairs": len(correlations),
        "ok": len(ok),
        "errors": len(correlations) - len(ok),
        "recall_mean": round(sum(row["recall"] for row in ok) / len(ok), 6) if ok else None,
        "recall_min": round(min((row["recall"] for row in ok), default=0.0), 6),
        "precision_mean": round(sum(row["precision"] for row in ok) / len(ok), 6) if ok else None,
        "decision_counts": {},
        "effective_units": sum(row["effective_units"] for row in ok),
    }
    decisions: dict[str, int] = {}
    for row in ok:
        decisions[row["decision"]] = decisions.get(row["decision"], 0) + 1
    summary["decision_counts"] = decisions
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "results.json").write_text(json.dumps(correlations, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted({key for row in correlations for key in row}))
        writer.writeheader()
        writer.writerows(correlations)
    lines = ["# DWG ↔ PDF text correlation", "", "```json", json.dumps(summary, ensure_ascii=False, indent=2), "```", "", "| file | recall | precision | decision |", "|---|---:|---:|---|"]
    for row in ok:
        lines.append(f"| `{row['file']}` | {row['recall']:.4f} | {row['precision']:.4f} | {row['decision']} |")
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
