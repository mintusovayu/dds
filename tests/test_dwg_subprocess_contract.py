"""Subprocess meta/mesh adapters enforce versioned contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dds_core.domain.dwg import DwgExtractorError, DwgLimits
from dds_core.infrastructure.subprocess_dwg_mesh_extractor import SubprocessDwgMeshExtractor
from dds_core.infrastructure.subprocess_dwg_meta_extractor import SubprocessDwgMetaExtractor


def _fake_binary(tmp_path: Path) -> Path:
    script = tmp_path / "sidecar.py"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "out = sys.argv[sys.argv.index('--output') + 1]\n"
        "json.dump(json.loads(os.environ['FAKE_PAYLOAD']), open(out, 'w'))\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script


def _limits() -> DwgLimits:
    return DwgLimits(
        timeout_seconds=5,
        max_file_bytes=1024,
        max_entities=100,
    )


def test_meta_adapter_validates_and_caches(tmp_path: Path, monkeypatch) -> None:
    binary = _fake_binary(tmp_path)
    dwg = tmp_path / "x.dwg"
    dwg.write_bytes(b"x")
    monkeypatch.setenv(
        "FAKE_PAYLOAD",
        json.dumps({"meta_version": 1, "layouts": [], "layers": []}),
    )
    adapter = SubprocessDwgMetaExtractor(str(binary))
    first = adapter.extract(str(dwg), limits=_limits())
    assert first["meta_version"] == 1
    monkeypatch.setenv("FAKE_PAYLOAD", "{}")
    assert adapter.extract(str(dwg), limits=_limits()) is first


def test_meta_adapter_rejects_wrong_version(tmp_path: Path, monkeypatch) -> None:
    binary = _fake_binary(tmp_path)
    dwg = tmp_path / "x.dwg"
    dwg.write_bytes(b"x")
    monkeypatch.setenv("FAKE_PAYLOAD", json.dumps({"meta_version": 2}))
    with pytest.raises(DwgExtractorError):
        SubprocessDwgMetaExtractor(str(binary)).extract(str(dwg), limits=_limits())


def test_mesh_adapter_validates(tmp_path: Path, monkeypatch) -> None:
    binary = _fake_binary(tmp_path)
    dwg = tmp_path / "x.dwg"
    dwg.write_bytes(b"x")
    monkeypatch.setenv(
        "FAKE_PAYLOAD",
        json.dumps({"mesh_version": 1, "triangles": [], "stats": {}}),
    )
    payload = SubprocessDwgMeshExtractor(str(binary)).extract(
        str(dwg), limits=_limits(), max_triangles=100
    )
    assert payload["mesh_version"] == 1
