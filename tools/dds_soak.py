"""Короткий/длительный soak DDS по health/ready/metrics/search."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.dds_hypercare import check_once  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS soak")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--username", default=os.environ.get("DDS_HYPERCARE_USER", ""))
    parser.add_argument("--password-env", default="DDS_HYPERCARE_PASSWORD")
    parser.add_argument("--query", default="гидро")
    parser.add_argument("--min-results", type=int, default=1)
    parser.add_argument("--max-backup-age-hours", type=float, default=36.0)
    parser.add_argument("--duration-seconds", type=float, default=60.0)
    parser.add_argument("--interval-seconds", type=float, default=5.0)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args(argv)
    password = os.environ.get(args.password_env, "")
    started = time.monotonic()
    samples: list[dict] = []
    failures = 0
    while time.monotonic() - started < args.duration_seconds:
        sample = check_once(
            base_url=args.base_url,
            username=args.username,
            password=password,
            query=args.query,
            min_results=args.min_results,
            max_backup_age_hours=args.max_backup_age_hours,
            timeout=args.timeout,
        )
        sample["elapsed_seconds"] = round(time.monotonic() - started, 3)
        samples.append(sample)
        if not sample.get("ok"):
            failures += 1
        print(
            json.dumps(
                {"elapsed": sample["elapsed_seconds"], "ok": sample.get("ok")},
                ensure_ascii=False,
            ),
            flush=True,
        )
        time.sleep(max(0.0, args.interval_seconds))
    summary = {
        "ok": failures == 0,
        "samples": len(samples),
        "failures": failures,
        "duration_seconds": round(time.monotonic() - started, 3),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
