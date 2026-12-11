"""Release gate: generated frontend bundle must match HEAD."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_frontend_bundle_is_committed() -> None:
    result = subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", "dds_web/static/js/dds-core.bundle.js"],
        cwd=ROOT,
        check=False,
    )
    assert result.returncode == 0, "frontend bundle is not committed"


def test_frontend_bundle_generation_is_current() -> None:
    result = subprocess.run(
        [sys.executable, "tools/build_frontend_bundle.py", "--check"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
