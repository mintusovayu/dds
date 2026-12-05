#!/usr/bin/env python3
"""Checks line and branch coverage from coverage.py JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default="coverage.json")
    parser.add_argument("--line", type=float, default=80.0)
    parser.add_argument("--branch", type=float, default=75.0)
    args = parser.parse_args()
    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    totals = data["totals"]
    line = float(totals["percent_covered"])
    branches = int(totals.get("num_branches", 0))
    covered_branches = int(totals.get("covered_branches", 0))
    branch = 100.0 * covered_branches / branches if branches else 100.0
    print(f"line coverage: {line:.2f}% (gate {args.line:.2f}%)")
    print(f"branch coverage: {branch:.2f}% (gate {args.branch:.2f}%)")
    if line < args.line or branch < args.branch:
        print("COVERAGE GATE FAILED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
