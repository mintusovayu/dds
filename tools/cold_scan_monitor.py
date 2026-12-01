"""Запуск и мониторинг холодного первичного сканирования."""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path


def _meminfo() -> dict[str, int]:
    out: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, rest = line.split(":", 1)
        out[key] = int(rest.strip().split()[0])
    return out


def _diskstats(devices: tuple[str, ...]) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for line in Path("/proc/diskstats").read_text().splitlines():
        fields = line.split()
        if fields[2] in devices:
            out[fields[2]] = (int(fields[5]), int(fields[9]))
    return out


def _rss_kb() -> int | None:
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            cmd = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore")
        except OSError:
            continue
        if "run.py" in cmd and "cold_scan_monitor" not in cmd:
            try:
                for line in (proc / "status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1])
            except OSError:
                pass
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", default="reports/cold_scan_metrics.jsonl")
    parser.add_argument("--summary", default="reports/cold_scan_summary.json")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--max-seconds", type=float, default=2400.0)
    parser.add_argument("--wait-identifiers", type=float, default=420.0)
    parser.add_argument("--no-start", action="store_true")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    db_path = Path(cfg["dds"]["db_path"])
    if not db_path.is_absolute():
        db_path = Path.cwd() / db_path
    user = cfg["auth"]["users"][0]
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base = args.base_url.rstrip("/")

    login_data = urllib.parse.urlencode(
        {"username": user["username"], "password": user["password"], "next": "/"}
    ).encode()
    opener.open(
        urllib.request.Request(base + "/login", data=login_data, method="POST"),
        timeout=15,
    )
    if not args.no_start:
        start = opener.open(
            urllib.request.Request(base + "/api/scan/start", method="POST"), timeout=15
        )
        start_body = json.loads(start.read())
        print("scan_start", start_body.get("task_id"), flush=True)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    previous_disk = _diskstats(("nvme0n1", "nvme0n1p5"))
    previous_time = time.monotonic()
    wall_start = time.time()
    samples: list[dict] = []
    completed_at: float | None = None
    identifier_stable = 0
    last_identifier_count = -1
    identifier_wait_started = 0.0
    timeout = False

    with out_path.open("w", encoding="utf-8") as stream:
        while True:
            now = time.monotonic()
            elapsed = time.time() - wall_start
            if elapsed > args.max_seconds:
                timeout = True
                break
            try:
                status = json.loads(opener.open(base + "/api/scan/status", timeout=15).read())
            except Exception as exc:
                status = {"error": type(exc).__name__}
            mem = _meminfo()
            disk = _diskstats(("nvme0n1", "nvme0n1p5"))
            dt = max(0.001, now - previous_time)
            sample = {
                "wall": time.time(),
                "elapsed": round(elapsed, 3),
                "status": status,
                "mem_available_kb": mem.get("MemAvailable"),
                "mem_free_kb": mem.get("MemFree"),
                "cached_kb": mem.get("Cached"),
                "dirty_kb": mem.get("Dirty"),
                "rss_kb": _rss_kb(),
                "loadavg": Path("/proc/loadavg").read_text().strip(),
                "disk": {},
            }
            for device, (read_sectors, write_sectors) in disk.items():
                prev = previous_disk.get(device, (read_sectors, write_sectors))
                sample["disk"][device] = {
                    "read_mib_s": round((read_sectors - prev[0]) * 512 / 1024 / 1024 / dt, 2),
                    "write_mib_s": round((write_sectors - prev[1]) * 512 / 1024 / 1024 / dt, 2),
                }
            previous_disk = disk
            previous_time = now
            samples.append(sample)
            stream.write(json.dumps(sample, ensure_ascii=False) + "\n")
            stream.flush()
            if len(samples) % 5 == 0:
                print(
                    f"t={elapsed:.0f}s stage={status.get('stage')} "
                    f"processed={status.get('processed_files')}/{status.get('total_files')} "
                    f"indexed={status.get('indexed_files')} dup={status.get('duplicate_files')} "
                    f"errors={status.get('error_files')} "
                    f"rate={status.get('rate_files_per_second')} "
                    f"mem_avail={mem.get('MemAvailable', 0) // 1024}MiB",
                    flush=True,
                )
            if status.get("status") in (
                "completed",
                "completed_with_errors",
                "error",
                "interrupted",
            ):
                if completed_at is None:
                    completed_at = time.time()
                    identifier_wait_started = time.monotonic()
                try:
                    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                    count = int(
                        conn.execute("SELECT count(*) FROM document_identifiers").fetchone()[0]
                    )
                    conn.close()
                except Exception:
                    count = -1
                if count > 0:
                    if count == last_identifier_count:
                        identifier_stable += 1
                    else:
                        identifier_stable = 0
                    last_identifier_count = count
                    if identifier_stable >= 3:
                        break
                if time.monotonic() - identifier_wait_started > args.wait_identifiers:
                    break
            if status.get("status") in ("error", "interrupted") and completed_at is not None:
                break
            time.sleep(args.interval)

    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        metric_rows = conn.execute(
            "SELECT stage, duration_ms, files, processed_files, indexed_files, "
            "duplicate_files, errors FROM scan_metrics ORDER BY metric_id"
        ).fetchall()
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM documents), "
            "(SELECT count(*) FROM page_text), "
            "(SELECT count(*) FROM document_identifiers), "
            "(SELECT count(*) FROM identifier_fts)"
        ).fetchone()
        conn.close()
    except Exception as exc:
        metric_rows = []
        counts = None
        print("db_metrics_error", type(exc).__name__, flush=True)

    summary = {
        "started_at": wall_start,
        "finished_at": time.time(),
        "elapsed_seconds": round(time.time() - wall_start, 3),
        "timeout": timeout,
        "samples": len(samples),
        "final_status": samples[-1]["status"] if samples else None,
        "db_counts": {
            "documents": counts[0] if counts else None,
            "pages": counts[1] if counts else None,
            "identifiers": counts[2] if counts else None,
            "identifier_fts": counts[3] if counts else None,
        },
        "scan_metrics": [
            {
                "stage": row[0],
                "duration_ms": row[1],
                "files": row[2],
                "processed_files": row[3],
                "indexed_files": row[4],
                "duplicate_files": row[5],
                "errors": row[6],
            }
            for row in metric_rows
        ],
    }
    Path(args.summary).write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
