"""Effective traversal/provenance contract with a real attribute-rich DWG."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
from dds_core.domain.dwg import DwgLimits
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get("DDS_DWG_EXTRACTOR_BIN", ROOT / ".dwg-research/target/release/dds-dwg-extract"))
SAMPLE = Path(
    os.environ.get(
        "DDS_DWG_BLOCK_SAMPLE",
        ROOT / ".dwg-samples/1800-0000-250-SDD-002-0_NATIVE.DWG",
    )
)


@pytest.mark.skipif(not BINARY.is_file() or not SAMPLE.is_file(), reason="DWGC sidecar/sample not built")
def test_effective_units_have_layout_block_and_attribute_provenance() -> None:
    before = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    artifact = SubprocessDwgExtractor(str(BINARY)).extract(
        str(SAMPLE), limits=DwgLimits(timeout_seconds=120, max_entities=250_000)
    )
    assert artifact.format_version == 2
    assert artifact.extractor_version == 3
    assert hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == before
    assert artifact.layouts
    assert artifact.text_units
    for unit in artifact.text_units:
        assert unit.space in {"model", "paper"}
        assert unit.layout
        assert unit.bbox is None or len(unit.bbox) == 6
    assert any(unit.block_path for unit in artifact.text_units)
    assert any(unit.source_type == "ATTRIB" for unit in artifact.text_units)
    assert not any(unit.source_type == "ATTDEF" for unit in artifact.text_units)
