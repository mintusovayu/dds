"""Target sidecar SHA must match the shipped Windows binary."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_target_sidecar_hash_matches_binary() -> None:
    binary = ROOT / "tools" / "dwg_extract" / "bin" / "dds-dwg-extract.exe"
    script = (ROOT / "tools" / "target_prepare_windows.ps1").read_text(encoding="utf-8")
    match = re.search(r"ExpectedSidecarSha256\s*=\s*'([0-9a-f]{64})'", script)
    assert match is not None
    assert hashlib.sha256(binary.read_bytes()).hexdigest() == match.group(1)
