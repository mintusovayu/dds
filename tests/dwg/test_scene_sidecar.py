"""Real scene sidecar/cache contract (optional local corpus)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
from dds_core.application.dwg_scene_service import DwgSceneService
from dds_core.domain.dwg import DwgLimits
from dds_core.infrastructure.file_dwg_scene_cache import FileDwgSceneCache
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.subprocess_dwg_scene_extractor import SubprocessDwgSceneExtractor

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("DDS_DWG_EXTRACTOR_BIN", ROOT / ".dwg-research/target/release/dds-dwg-extract"))
SAMPLE = Path(os.environ.get("DDS_DWG_SAMPLE", ROOT / ".dwg-samples/1800-0000-210-PLN-001-0_NATIVE.dwg"))


@pytest.mark.skipif(not BINARY.is_file() or not SAMPLE.is_file(), reason="scene sidecar/sample not built")
def test_real_scene_and_cache(tmp_path: Path) -> None:
    before = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    service = DwgSceneService(
        SubprocessDwgSceneExtractor(str(BINARY)),
        FileDwgSceneCache(tmp_path / "cache"),
        FileHasher(),
        DwgLimits(timeout_seconds=120, max_entities=250_000),
    )
    first = service.extract(str(SAMPLE))
    second = service.extract(str(SAMPLE))
    assert first == second
    assert first.file_sha256 == before
    assert first.layouts
    assert first.layers
    assert first.entities
    assert all(entity.layout in {layout.name for layout in first.layouts} for entity in first.entities)
    assert hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == before
    model = first.for_layout("Model")
    assert model.entities
