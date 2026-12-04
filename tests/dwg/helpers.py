"""Shared DWG contract test fixtures."""

from __future__ import annotations

import os
from pathlib import Path

from dds_core.domain.dwg import (
    DWG_EXTRACTOR_VERSION,
    DWG_FORMAT_VERSION,
    DwgArtifact,
    DwgDiagnostic,
    DwgEntity,
    DwgFileInfo,
    DwgLayer,
    DwgLayout,
    DwgStats,
    DwgTextUnit,
)


def probe_path() -> Path:
    """Resolve the optional DWG probe in local and CI layouts."""
    configured = os.environ.get("DDS_DWG_PROBE")
    if configured:
        return Path(configured)
    root = Path(__file__).resolve().parents[2]
    candidates = (
        root / ".dwg-research" / "target" / "release" / "dds-dwg-probe",
        root / "tools" / "dwg_probe" / "target" / "release" / "dds-dwg-probe",
    )
    return next((path for path in candidates if path.is_file()), candidates[1])


def make_artifact(
    *,
    sha256: str = "a" * 64,
    size_bytes: int = 10,
    path: str = "/tmp/example.dwg",
    status: str = "OK",
    text: str = "НАСОС",
) -> DwgArtifact:
    return DwgArtifact(
        format_version=DWG_FORMAT_VERSION,
        extractor_version=DWG_EXTRACTOR_VERSION,
        status=status,
        file=DwgFileInfo(
            path=path,
            name="example.dwg",
            sha256=sha256,
            size_bytes=size_bytes,
            acad_version="AC1032",
        ),
        layers=(DwgLayer(name="0", entity_count=2),),
        layouts=(DwgLayout(name="Model", kind="model"),),
        entities=(
            DwgEntity(handle="1", kind="TEXT", layer="0"),
            DwgEntity(handle="2", kind="LINE", layer="0"),
        ),
        text_units=(
            DwgTextUnit(
                handle="1",
                source_type="TEXT",
                layer="0",
                raw_text=text,
                clean_text=text,
                space="model",
                layout="Model",
                block_path=(),
                parent_handle=None,
                bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
            ),
        ),
        diagnostics=(DwgDiagnostic(code="ok", severity="info", message="ok"),),
        stats=DwgStats(
            entities=2,
            text=1,
            mtext=0,
            attributes=0,
            dimensions=0,
            tables=0,
            inserts=0,
            geometry=1,
            unknown=0,
            nonempty_text=1 if text else 0,
            text_chars=len(text),
            effective_text_units=1,
        ),
        parse_ms=12,
    )


def make_scene(sha256: str = "a" * 64):
    from dds_core.domain.dwg_scene import (
        DwgSceneArtifact,
        DwgSceneEntity,
        DwgSceneGeometry,
        DwgSceneLayer,
        DwgSceneLayout,
    )

    return DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=38,
        file_sha256=sha256,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Model", "model"),),
        layers=(DwgSceneLayer("0", "#ffffff", True, True, 1),),
        entities=(
            DwgSceneEntity(
                handle="1",
                kind="LINE",
                layer="0",
                color="#ffffff",
                space="model",
                layout="Model",
                block_path=(),
                bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
                geometry=DwgSceneGeometry("line", points=((0.0, 0.0), (1.0, 1.0))),
            ),
        ),
        extents=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
        stats=(("entities", 1),),
    )
