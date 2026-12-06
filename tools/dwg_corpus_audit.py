"""Run a non-visual DWG corpus audit through the sidecar.

The audit deliberately does not produce a scene. It asks the sidecar for a
compact per-file summary (entity/layout/bbox/unsupported metrics), so a
40k-file corpus does not create billions of JSON entity rows.

Usage:
  python tools/dwg_corpus_audit.py \
    --manifest .dwg-research/all-dwg-manifest.json \
    --source /run/media/amin/Shared/РД \
    --sidecar .dwg-research/target/release/dds-dwg-extract \
    --output reports/dwg-corpus-audit.jsonl

For a local sample directory:
  python tools/dwg_corpus_audit.py --input-dir .dwg-samples \
    --sidecar .dwg-research/target/release/dds-dwg-extract \
    --output .audit-tmp/sample-audit.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class AuditItem:
    relative_path: str
    path: Path
    expected_size: int | None = None


def _manifest_items(manifest: Path, source: Path) -> list[AuditItem]:
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("manifest must be a JSON list")
    items: list[AuditItem] = []
    for entry in payload:
        if not isinstance(entry, dict):
            raise ValueError("manifest entries must be objects")
        relative = str(entry.get("path") or "")
        if not relative.lower().endswith(".dwg"):
            continue
        size = entry.get("size")
        items.append(
            AuditItem(
                relative_path=relative,
                path=source / relative,
                expected_size=int(size) if size is not None else None,
            )
        )
    return items


def _directory_items(root: Path) -> list[AuditItem]:
    return [
        AuditItem(path.relative_to(root).as_posix(), path)
        for path in sorted(root.rglob("*.dwg"))
        if path.is_file()
    ]


def _stratified(items: list[AuditItem], limit: int, seed: int) -> list[AuditItem]:
    """Round-robin sample across top-level corpus folders."""
    groups: dict[str, list[AuditItem]] = {}
    for item in items:
        top = item.relative_path.split("/", 1)[0]
        groups.setdefault(top, []).append(item)
    rng = random.Random(seed)
    for group in groups.values():
        rng.shuffle(group)
    names = sorted(groups)
    selected: list[AuditItem] = []
    while len(selected) < limit and any(groups.values()):
        for name in names:
            if groups[name] and len(selected) < limit:
                selected.append(groups[name].pop())
    return selected


def _summarise(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "audit_version": 1,
        "files_total": 0,
        "files_ok": 0,
        "files_failed": 0,
        "entities": 0,
        "unsupported": 0,
        "invalid_bbox": 0,
        "duplicate_handles": 0,
        "extents_invalid": 0,
        "empty_bbox": 0,
        "text_chars": 0,
        "text_entities": 0,
        "paper_entities": 0,
        "clip_entities": 0,
        "fill_entities": 0,
        "font_entities": 0,
        "viewport_entities": 0,
        "line_type_entities": 0,
        "max_block_depth": 0,
        "xref_records": 0,
        "xref_unloaded": 0,
        "xref_external": 0,
        "xref_missing": 0,
        "xref_resolved": 0,
        "xref_failed": 0,
        "xref_files": 0,
        "layers": 0,
        "layer_entity_mismatches": 0,
        "layouts": 0,
        "spaces": {},
        "kinds": {},
        "unsupported_kinds": {},
        "errors": {},
    }
    for record in records:
        summary["files_total"] += 1
        if record.get("ok"):
            summary["files_ok"] += 1
            for key in (
                "entities",
                "unsupported",
                "invalid_bbox",
                "duplicate_handles",
                "text_chars",
                "empty_bbox",
                "text_entities",
                "paper_entities",
                "clip_entities",
                "fill_entities",
                "font_entities",
                "viewport_entities",
                "line_type_entities",
            ):
                summary[key] += int(record.get(key) or 0)
            summary["max_block_depth"] = max(
                summary["max_block_depth"], int(record.get("max_block_depth") or 0)
            )
            layers = record.get("layers") or []
            summary["layers"] += len(layers)
            summary["layer_entity_mismatches"] += sum(
                1
                for layer in layers
                if int(layer.get("declared_entities") or 0) != int(layer.get("entities") or 0)
            )
            stats = record.get("stats") or {}
            summary["xref_records"] += int(stats.get("xref_records") or 0)
            summary["xref_unloaded"] += int(stats.get("xref_unloaded") or 0)
            summary["xref_external"] += int(stats.get("xref_external") or 0)
            summary["xref_missing"] += int(stats.get("xref_missing") or 0)
            summary["xref_resolved"] += int(stats.get("xref_resolved") or 0)
            summary["xref_failed"] += int(stats.get("xref_failed") or 0)
            if int(stats.get("xref_records") or 0) > 0:
                summary["xref_files"] += 1
            for space, count in (record.get("spaces") or {}).items():
                summary["spaces"][space] = summary["spaces"].get(space, 0) + int(count)
            if not record.get("extents_valid", False):
                summary["extents_invalid"] += 1
            summary["layouts"] += int(record.get("layouts_count") or 0)
            for kind, count in (record.get("kinds") or {}).items():
                summary["kinds"][kind] = summary["kinds"].get(kind, 0) + int(count)
            for kind, count in (record.get("unsupported_kinds") or {}).items():
                summary["unsupported_kinds"][kind] = (
                    summary["unsupported_kinds"].get(kind, 0) + int(count)
                )
        else:
            summary["files_failed"] += 1
            message = str(record.get("error") or "unknown")
            summary["errors"][message[:300]] = summary["errors"].get(message[:300], 0) + 1
    return summary


def _load_seen(path: Path) -> set[str]:
    seen: set[str] = set()
    if not path.is_file():
        return seen
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        relative = payload.get("path")
        if isinstance(relative, str):
            seen.add(relative)
    return seen


def _audit_one(
    item: AuditItem,
    *,
    sidecar: Path,
    timeout: float,
    copy_to_temp: bool,
    jobs_dir: Path,
) -> dict[str, Any]:
    started = time.monotonic()
    source = item.path
    temporary: tempfile.TemporaryDirectory[str] | None = None
    try:
        if not source.is_file():
            raise FileNotFoundError(source)
        if item.expected_size is not None and source.stat().st_size != item.expected_size:
            raise ValueError(
                f"size mismatch: expected {item.expected_size}, got {source.stat().st_size}"
            )
        if copy_to_temp:
            temporary = tempfile.TemporaryDirectory(dir=jobs_dir, prefix="dwg-audit-")
            local = Path(temporary.name) / source.name
            local.write_bytes(source.read_bytes())
            source = local
        completed = subprocess.run(
            [str(sidecar), "--audit", "--input", str(source)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                (completed.stderr or completed.stdout or "audit failed").strip()[-2000:]
            )
        payload = json.loads(completed.stdout)
        payload.update(
            {
                "path": item.relative_path,
                "ok": True,
                "duration_ms": round((time.monotonic() - started) * 1000, 1),
                "file_size": source.stat().st_size,
            }
        )
        payload["layouts_count"] = len(payload.get("layouts") or [])
        return payload
    except Exception as exc:  # audit must continue after a bad file
        return {
            "path": item.relative_path,
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
        }
    finally:
        if temporary is not None:
            temporary.cleanup()


def run(
    items: list[AuditItem],
    *,
    sidecar: Path,
    output: Path,
    workers: int,
    timeout: float,
    copy_to_temp: bool,
    resume: bool,
) -> dict[str, Any]:
    output.parent.mkdir(parents=True, exist_ok=True)
    seen = _load_seen(output) if resume else set()
    pending = [item for item in items if item.relative_path not in seen]
    jobs_dir = output.parent / ".dwg-audit-jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    mode = "a" if resume and output.is_file() else "w"
    with output.open(mode, encoding="utf-8") as sink, ThreadPoolExecutor(
        max_workers=max(1, workers)
    ) as pool:
        futures = {
            pool.submit(
                _audit_one,
                item,
                sidecar=sidecar,
                timeout=timeout,
                copy_to_temp=copy_to_temp,
                jobs_dir=jobs_dir,
            ): item
            for item in pending
        }
        for index, future in enumerate(as_completed(futures), start=1):
            record = future.result()
            records.append(record)
            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
            sink.flush()
            if index % 100 == 0 or index == len(futures):
                print(f"audited {index}/{len(futures)}", file=sys.stderr, flush=True)
    all_records = records
    if resume:
        existing: list[dict[str, Any]] = []
        for line in output.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                existing.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        all_records = existing
    return _summarise(all_records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--input-dir", type=Path)
    parser.add_argument("--source", type=Path, default=Path("."))
    parser.add_argument("--sidecar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--sample", type=int, help="stratified sample size across top folders")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--copy-to-temp", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)

    if args.manifest is not None:
        items = _manifest_items(args.manifest, args.source)
    else:
        items = _directory_items(args.input_dir)
    if args.sample is not None and args.sample < len(items):
        items = _stratified(items, args.sample, args.seed)
    elif args.limit is not None:
        items = items[: args.limit]
    summary = run(
        items,
        sidecar=args.sidecar,
        output=args.output,
        workers=args.workers,
        timeout=args.timeout,
        copy_to_temp=args.copy_to_temp,
        resume=args.resume,
    )
    if args.summary is not None:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["files_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
