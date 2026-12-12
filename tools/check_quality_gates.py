#!/usr/bin/env python3
"""Run the standard DDS local quality gates in one command."""

from __future__ import annotations

import argparse
import glob
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _which(name: str, fallback: list[str]) -> list[str]:
    local = ROOT / ".venv" / "bin" / name
    if local.is_file():
        return [str(local)]
    found = shutil.which(name)
    return [found] if found else fallback


def _commands(*, full: bool, coverage: bool) -> list[tuple[str, list[str]]]:
    python = sys.executable
    commands = [
        (
            "ruff",
            [
                *_which("ruff", [python, "-m", "ruff"]),
                "check",
                "dds_core",
                "dds_web",
                "tests",
                "tools",
                "run.py",
            ],
        ),
        ("mypy", [python, "-m", "mypy", "dds_core", "dds_web", "tools"]),
        (
            "mypy-tests",
            [python, "-m", "mypy", "--config-file", "tests/mypy.ini", "tests"],
        ),
        ("import-linter", _which("lint-imports", [python, "-m", "importlinter"])),
        ("aspects", [python, "tools/check_aspects.py", "--check"]),
        ("behavior", [python, "tools/check_behavior.py", "--check"]),
    ]
    js_tests = sorted(glob.glob(str(ROOT / "tests" / "js" / "*.test.mjs")))
    if js_tests:
        commands.append(
            (
                "javascript",
                [_which("node", [shutil.which("node") or "node"])[0], "--test", *js_tests],
            )
        )
    js_checks = sorted(glob.glob(str(ROOT / "tests" / "js" / "check_*.js")))
    if js_checks:
        commands.append(
            (
                "javascript-checks",
                [
                    _which("node", [shutil.which("node") or "node"])[0],
                    *js_checks,
                ],
            )
        )
    if full:
        commands.append(("pytest", [python, "-m", "pytest", "tests", "-v"]))
    if coverage:
        commands.append(
            (
                "coverage",
                [
                    python,
                    "-m",
                    "pytest",
                    "tests",
                    "--ignore=tests/smoke",
                    "--cov=dds_core",
                    "--cov=dds_web",
                    "--cov-report=term:skip-covered",
                ],
            )
        )
    return commands


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="include the full pytest run")
    parser.add_argument("--coverage", action="store_true", help="include coverage run")
    args = parser.parse_args(argv)
    for name, command in _commands(full=args.full, coverage=args.coverage):
        print(f"\n=== {name} ===", flush=True)
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode != 0:
            print(f"FAILED: {name} (exit {result.returncode})", file=sys.stderr)
            return result.returncode
    print("\nAll selected gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
