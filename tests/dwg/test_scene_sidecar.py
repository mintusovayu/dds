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
    assert first.extents is not None
    assert all(abs(value) < 1e30 for value in first.extents)
    assert first.extents[0] <= first.extents[3]
    assert first.extents[1] <= first.extents[4]
    assert all(
        entity.bbox is None
        or (
            all(abs(value) < 1e30 for value in entity.bbox)
            and entity.bbox[0] <= entity.bbox[3]
            and entity.bbox[1] <= entity.bbox[4]
        )
        for entity in first.entities
    )
    model = first.for_layout("Model")
    assert model.entities
    auto = service.extract_layout(str(SAMPLE), "auto")
    assert auto.entities
    assert auto.layouts
