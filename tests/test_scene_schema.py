"""Scene JSON Schema generation/freshness."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("DDS_DWG_EXTRACTOR_BIN", ROOT / ".dwg-research/target/release/dds-dwg-extract"))
SCHEMA = ROOT / "schemas" / "dwg_scene.schema.json"


@pytest.mark.skipif(not BINARY.is_file(), reason="scene sidecar not built")
def test_committed_scene_schema_is_fresh() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "generate_scene_contract.py"), "--check"],
        check=False,
    )
    assert result.returncode == 0


def test_schema_contains_render_contract_fields() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    entity = schema["definitions"]["SceneEntity"]["properties"]
    for field in ("draw_order", "viewport_id", "clip", "visible", "geometry"):
        assert field in entity
    assert "SceneClip" in schema["definitions"]
    assert "SceneGeometry" in schema["definitions"]
    assert schema.get("additionalProperties") is False
    assert schema["definitions"]["SceneGeometry"]["properties"]["kind"].get("enum")
    assert schema["definitions"]["SceneEntity"].get("additionalProperties") is False
