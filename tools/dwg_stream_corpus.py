"""Stream every DWG from the SMB share through the acadrust probe.

One DWG is copied to a temporary file, parsed, summarized, and deleted.
Nothing from the share is stored permanently. Checkpointed JSONL allows resume.

Usage:
  python tools/dwg_stream_corpus.py \
    --manifest .dwg-research/all-dwg-manifest.json \
    --probe .dwg-research/target/release/dds-dwg-probe \
    --out .dwg-research/all-corpus \
    --workers 4
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

import smbclient

LOCK = threading.Lock()
THREAD_LOCAL = threading.local()


def _credentials() -> dict[str, str]:
    path = Path(os.environ.get("DDS_SMB_CREDENTIALS", "/home/amin/.smbcredentials"))
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _session(server: str) -> None:
    if getattr(THREAD_LOCAL, "server", None) == server:
        return
    creds = _credentials()
    smbclient.register_session(server, username=creds.get("username"), password=creds.get("password"))
    THREAD_LOCAL.server = server


def _remote(server: str, share: str, relative: str) -> str:
    return "\\\\" + server + "\\" + share + "\\" + relative.replace("/", "\\")


def process_one(row: dict, args: argparse.Namespace) -> dict:
    started = time.perf_counter()
    remote = _remote(args.server, args.share, row["path"])
    temp = args.out / "tmp" / (hashlib.sha1(row["path"].encode("utf-8")).hexdigest() + ".dwg")
    temp.parent.mkdir(parents=True, exist_ok=True)
    transfer_started = time.perf_counter()
    try:
        _session(args.server)
        with smbclient.open_file(remote, mode="rb") as source, temp.open("wb") as target:
            shutil.copyfileobj(source, target, length=1024 * 1024)
        transfer_ms = round((time.perf_counter() - transfer_started) * 1000, 1)
        source_sha = hashlib.sha256(temp.read_bytes()).hexdigest()
        result = subprocess.run(
            [
                str(args.probe),
                "--input",
                str(temp),
                "--max-file-bytes",
                str(args.max_file_bytes),
            ],
            capture_output=True,
            text=True,
            timeout=args.timeout,
            check=False,
        )
        if result.returncode != 0:
            return {
                "path": row["path"],
                "size": row["size"],
                "ok": False,
                "error": (result.stderr or result.stdout)[-2000:],
                "transfer_ms": transfer_ms,
                "total_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        doc = json.loads(result.stdout)
        counts = doc.get("stats", doc.get("counts", {}))
        file_info = doc.get("file", {})
        return {
            "path": row["path"],
            "size": row["size"],
            "ok": True,
            "sha256": source_sha,
            "probe_sha256": file_info.get("sha256"),
            "source_unchanged": source_sha == file_info.get("sha256"),
            "version": file_info.get("acad_version"),
            "entities": counts.get("entities", 0),
            "text": counts.get("text", 0),
            "mtext": counts.get("mtext", 0),
            "attributes": counts.get("attributes", 0),
            "dimensions": counts.get("dimensions", 0),
            "tables": counts.get("tables", 0),
            "inserts": counts.get("inserts", 0),
            "geometry": counts.get("geometry", 0),
            "unknown": counts.get("unknown", 0),
            "nonempty_text": sum(1 for entry in doc.get("text_units", []) if entry.get("clean_text")),
            "text_chars": sum(len(entry.get("clean_text", "")) for entry in doc.get("text_units", [])),
            "effective_text_units": counts.get("effective_text_units", 0),
            "parse_ms": doc.get("parse_ms", 0),
            "transfer_ms": transfer_ms,
            "total_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as exc:
        return {
            "path": row["path"],
            "size": row["size"],
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "transfer_ms": round((time.perf_counter() - transfer_started) * 1000, 1),
            "total_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def summarize(results_path: Path, out: Path) -> dict:
    rows = []
    for line in results_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    ok = [row for row in rows if row.get("ok")]
    failures = [row for row in rows if not row.get("ok")]
    total = len(rows)
    latencies = sorted(row.get("total_ms", 0) for row in ok)
    transfer = sorted(row.get("transfer_ms", 0) for row in ok)
    summary = {
        "files_seen": total,
        "parse_ok": len(ok),
        "parse_failed": len(failures),
        "parse_success": round(len(ok) / max(1, total), 6),
        "source_unchanged": all(row.get("source_unchanged") for row in ok) if ok else True,
        "bytes_total": sum(row.get("size", 0) for row in rows),
        "entities_total": sum(row.get("entities", 0) for row in ok),
        "text_entities_total": sum(row.get("text", 0) for row in ok),
        "mtext_entities_total": sum(row.get("mtext", 0) for row in ok),
        "attributes_total": sum(row.get("attributes", 0) for row in ok),
        "dimensions_total": sum(row.get("dimensions", 0) for row in ok),
        "tables_total": sum(row.get("tables", 0) for row in ok),
        "inserts_total": sum(row.get("inserts", 0) for row in ok),
        "unknown_total": sum(row.get("unknown", 0) for row in ok),
        "nonempty_text_total": sum(row.get("nonempty_text", 0) for row in ok),
        "versions": Counter(row.get("version", "") for row in ok).most_common(),
        "top_errors": Counter(row.get("error", "")[:300] for row in failures).most_common(20),
        "p50_total_ms": round(latencies[len(latencies) // 2], 1) if latencies else 0,
        "p95_total_ms": latencies[max(0, int(len(latencies) * 0.95) - 1)] if latencies else 0,
        "p50_transfer_ms": round(transfer[len(transfer) // 2], 1) if transfer else 0,
        "p95_transfer_ms": transfer[max(0, int(len(transfer) * 0.95) - 1)] if transfer else 0,
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        fields = sorted({key for row in rows for key in row})
        writer = __import__("csv").DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with (out / "failures.csv").open("w", encoding="utf-8", newline="") as stream:
        fields = ["path", "size", "error", "transfer_ms", "total_ms"]
        writer = __import__("csv").DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(failures)
    (out / "README.md").write_text(
        "# All-DWG corpus report\n\n```json\n"
        + json.dumps(summary, ensure_ascii=False, indent=2)
        + "\n```\n",
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--probe", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--server", default="192.168.0.151")
    parser.add_argument("--share", default="Share")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--max-file-bytes", type=int, default=512 * 1024 * 1024)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    args.probe = Path(args.probe).resolve()
    args.out = Path(args.out).resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if args.limit:
        manifest = manifest[: args.limit]
    results_path = args.out / "results.jsonl"
    done: set[str] = set()
    if results_path.exists():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["path"])
    pending = [row for row in manifest if row["path"] not in done]
    print(f"manifest={len(manifest)} done={len(done)} pending={len(pending)}", flush=True)
    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_one, row, args): row for row in pending}
        for completed, future in enumerate(concurrent.futures.as_completed(futures), 1):
            result = future.result()
            with LOCK, results_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            if completed % 25 == 0 or completed == len(pending):
                elapsed = time.perf_counter() - started
                print(
                    f"{completed}/{len(pending)} ok={result.get('ok')} "
                    f"last={result['path']} elapsed={elapsed:.0f}s",
                    flush=True,
                )
    summary = summarize(results_path, args.out)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["parse_success"] and summary["source_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
