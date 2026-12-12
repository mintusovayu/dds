"""Local target bundle integrity checks (skipped when no bundle exists)."""

from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def _latest_target() -> Path:
    candidates = sorted(DIST.glob("dds-*-target-deploy.zip"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        pytest.skip("no local target bundle")
    return candidates[-1]


def test_target_bundle_has_verified_hashes() -> None:
    bundle = _latest_target()
    with zipfile.ZipFile(bundle) as outer:
        names = set(outer.namelist())
        assert {"DEPLOY.md", "SIDECAR-NOTE.md", "RELEASE-SHA256.txt"} <= names
        release_name = next(name for name in names if re.fullmatch(r"dds-[\d.]+\.zip", name))
        release = outer.read(release_name)
        expected = outer.read("RELEASE-SHA256.txt").decode().split()[0]
        assert hashlib.sha256(release).hexdigest() == expected
        sidecar = (
            next(name for name in names if name.endswith("dds-dwg-extract.exe"))
            if any(name.endswith("dds-dwg-extract.exe") for name in names)
            else None
        )
        if sidecar:
            assert (
                hashlib.sha256(outer.read(sidecar)).hexdigest()
                in outer.read("SIDECAR-NOTE.md").decode()
            )
