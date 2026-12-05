"""Integration contract for the real Rust sidecar (optional corpus test)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
from dds_core.application.dwg_extraction_service import DwgExtractionService
from dds_core.domain.dwg import DwgLimits
from dds_core.infrastructure.file_dwg_artifact_cache import FileDwgArtifactCache
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("DDS_DWG_EXTRACTOR_BIN", ROOT / ".dwg-research/target/release/dds-dwg-extract"))
SAMPLE = Path(os.environ.get("DDS_DWG_SAMPLE", ROOT / ".dwg-samples/1800-0000-220-LST-002-0_NATIVE.dwg"))


@pytest.mark.skipif(not BINARY.is_file() or not SAMPLE.is_file(), reason="Rust sidecar/sample not built")
def test_real_sidecar_and_cache(tmp_path: Path) -> None:
    before = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    extractor = SubprocessDwgExtractor(str(BINARY))
    cache = FileDwgArtifactCache(tmp_path / "cache")
    service = DwgExtractionService(
        extractor=extractor,
        cache=cache,
        hasher=FileHasher(),
        limits=DwgLimits(timeout_seconds=120, max_entities=250_000),
    )
    first = service.extract(str(SAMPLE))
    second = service.extract(str(SAMPLE))
    assert first == second
    assert first.format_version == 2
    assert first.extractor_version == 4
    assert first.status in {"OK", "PARTIAL"}
    assert first.file.sha256 == before
    assert hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == before
    assert first.stats.entities > 0
    assert len(first.entities) == first.stats.entities
    assert sum(layer.entity_count for layer in first.layers) == len(first.entities)
    assert first.text_units
    assert not any("\\P" in unit.clean_text or "\\fGOST" in unit.clean_text for unit in first.text_units)
    assert cache.get(before) == first


@pytest.mark.skipif(not BINARY.is_file() or not SAMPLE.is_file(), reason="Rust sidecar/sample not built")
def test_cli_refuses_to_overwrite_source(tmp_path: Path) -> None:
    import subprocess

    copy = tmp_path / "guard.dwg"
    copy.write_bytes(SAMPLE.read_bytes())
    before = hashlib.sha256(copy.read_bytes()).hexdigest()
    result = subprocess.run(
        [str(BINARY), "--input", str(copy), "--output", str(copy)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 2
    assert "refusing" in result.stderr
    assert hashlib.sha256(copy.read_bytes()).hexdigest() == before
