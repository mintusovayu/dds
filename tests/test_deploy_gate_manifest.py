"""Deploy gate validates per-file manifest and sidecar."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from tools.deploy_gate import _check_release


def _zip(path: Path, *, sidecar: bool = True) -> tuple[str, str]:
    sidecar_bytes = b"sidecar"
    files = {"run.py": {"sha256": hashlib.sha256(b"run").hexdigest()}}
    if sidecar:
        files["tools/dwg_extract/bin/dds-dwg-extract.exe"] = {
            "sha256": hashlib.sha256(sidecar_bytes).hexdigest()
        }
    manifest = {"format": 1, "version": "1.2.46", "files": files}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("release_manifest.json", json.dumps(manifest))
        archive.writestr("run.py", b"run")
        if sidecar:
            archive.writestr("tools/dwg_extract/bin/dds-dwg-extract.exe", sidecar_bytes)
    return hashlib.sha256(sidecar_bytes).hexdigest(), hashlib.sha256(path.read_bytes()).hexdigest()


def test_manifest_and_sidecar_are_validated(tmp_path: Path) -> None:
    archive = tmp_path / "release.zip"
    sidecar_sha, archive_sha = _zip(archive)
    assert _check_release(archive, archive_sha, sidecar_sha) == []


def test_missing_sidecar_is_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "release.zip"
    _sidecar_sha, archive_sha = _zip(archive, sidecar=False)
    errors = _check_release(archive, archive_sha)
    assert "Windows sidecar missing" in errors
