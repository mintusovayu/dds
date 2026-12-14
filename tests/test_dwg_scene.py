"""DWG scene contract/cache/service tests (Phase C foundation)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.application.dwg.scene_service import DwgSceneError, DwgSceneService
from dds_core.domain.dwg import DwgLimits
from dds_core.domain.dwg_scene import (
    DWG_SCENE_EXTRACTOR_VERSION,
    DwgSceneArtifact,
    DwgSceneClip,
    DwgSceneContractError,
    DwgSceneEntity,
    DwgSceneGeometry,
    DwgSceneLayer,
    DwgSceneLayout,
    DwgSceneLineType,
    DwgSceneUnderlay,
)
from dds_core.infrastructure.dwg_scene_codec import scene_from_payload, scene_to_payload
from dds_core.infrastructure.file_dwg_scene_cache import FileDwgSceneCache
from dds_core.infrastructure.subprocess_dwg_scene_extractor import SubprocessDwgSceneExtractor


def _scene(sha: str = "a" * 64) -> DwgSceneArtifact:
    return DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256=sha,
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


def test_scene_codec_roundtrip_and_layout_filter() -> None:
    scene = _scene()
    restored = scene_from_payload(scene_to_payload(scene))
    assert restored == scene
    assert restored.for_layout("Model").entities == scene.entities
    with pytest.raises(KeyError):
        restored.for_layout("missing")


def test_scene_cache_roundtrip_and_corruption(tmp_path: Path) -> None:
    cache = FileDwgSceneCache(tmp_path)
    scene = _scene()
    cache.put(scene)
    assert cache.get(scene.file_sha256) == scene
    path = tmp_path / ("a" * 2) / ("a" * 64) / f"scene-v{scene.extractor_version}.json"
    path.write_text("{broken", encoding="utf-8")
    assert cache.get(scene.file_sha256) is None


def test_scene_extractor_command(monkeypatch, tmp_path: Path) -> None:
    binary = tmp_path / "bin"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    source = tmp_path / "x.dwg"
    source.write_bytes(b"x")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        body = json.dumps(scene_to_payload(_scene()))
        output = command[command.index("--output") + 1] if "--output" in command else None
        if output:
            Path(output).write_text(body, encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout=body, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    extractor = SubprocessDwgSceneExtractor(str(binary))
    result = extractor.extract(str(source), limits=DwgLimits(timeout_seconds=5))
    assert result == _scene()
    assert "--scene" in calls[0]
    assert calls[0][calls[0].index("--input") + 1] == str(source)
    assert "--layout" not in calls[0]


def test_scene_service_cache_hit(tmp_path: Path) -> None:
    scene = _scene()
    source = tmp_path / "x.dwg"
    source.write_bytes(b"x")

    class Hasher:
        def __init__(self) -> None:
            self.calls = 0

        def compute_hash(self, path: str) -> str:
            self.calls += 1
            return "a" * 64

    class Extractor:
        extractor_version = 69

        def __init__(self) -> None:
            self.calls = 0

        def extract(self, path, *, limits):
            self.calls += 1
            return scene

    class Cache:
        extractor_version = 69

        def __init__(self) -> None:
            self.items = {}

        def get(self, sha):
            return self.items.get(sha)

        def put(self, artifact):
            self.items[artifact.file_sha256] = artifact

    extractor = Extractor()
    hasher = Hasher()
    service = DwgSceneService(extractor, Cache(), hasher, DwgLimits(timeout_seconds=5))
    assert service.extract(str(source)) == scene
    assert service.extract(str(source)) == scene
    assert extractor.calls == 1
    assert hasher.calls == 1
    assert service.metrics.snapshot()["artifact_memory_hits"] == 1
    with pytest.raises(DwgSceneError):
        service.extract(str(tmp_path / "missing.dwg"))


def test_scene_clip_polygons_are_deduplicated_in_payload() -> None:
    clip = DwgSceneClip(((0.0, 0.0), (10.0, 0.0), (10.0, 10.0)))
    scene = _scene()
    entity = replace(scene.entities[0], clip=clip)
    scene = replace(scene, entities=(entity,))
    payload = scene.to_payload()
    assert payload["clips"] == [[[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]]
    assert "clip" not in payload["entities"][0]
    assert payload["entities"][0]["clip_ref"] == 0
    restored = scene_from_payload(payload)
    assert restored.entities[0].clip == clip


def test_scene_contract_rejects_invalid_fields() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    scene = _scene()
    replacements = {
        "scene_format_version": 99,
        "extractor_version": 99,
        "file_sha256": "bad",
    }
    for field, value in replacements.items():
        payload = {name: getattr(scene, name) for name in scene.__dataclass_fields__}
        payload[field] = value
        with pytest.raises(DwgSceneContractError):
            DwgSceneArtifact(**payload)
    bad_layout = DwgSceneEntity(
        handle="2",
        kind="LINE",
        layer="0",
        color="#fff",
        space="model",
        layout="Missing",
        block_path=(),
        bbox=None,
        geometry=DwgSceneGeometry("line"),
    )
    payload = {name: getattr(scene, name) for name in scene.__dataclass_fields__}
    payload["entities"] = (bad_layout,)
    with pytest.raises(DwgSceneContractError):
        DwgSceneArtifact(**payload)


def test_scene_codec_rejects_bad_shapes() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    with pytest.raises(DwgSceneContractError):
        scene_from_payload([])
    payload = _scene().to_payload()
    payload["entities"][0]["geometry"].pop("points_ref", None)
    payload["entities"][0]["geometry"]["points"] = [[1, 2, 3]]
    with pytest.raises(DwgSceneContractError):
        scene_from_payload(payload)
    payload = _scene().to_payload()
    payload["layers"] = [{"name": "0"}]
    with pytest.raises(DwgSceneContractError):
        scene_from_payload(payload)


def test_scene_geometry_variants_roundtrip() -> None:
    from dds_core.domain.dwg_scene import DwgSceneGeometry

    geometries = [
        DwgSceneGeometry("circle", center=(1.0, 2.0), radius=3.0),
        DwgSceneGeometry("arc", center=(1.0, 2.0), radius=3.0, start_angle=0.0, end_angle=1.0),
        DwgSceneGeometry("text", text="x", anchor=(1.0, 2.0), height=2.0, rotation=0.5),
        DwgSceneGeometry("polyline", points=((0.0, 0.0), (1.0, 1.0)), closed=True),
    ]
    for geometry in geometries:
        entity = DwgSceneEntity(
            handle="1",
            kind="X",
            layer="0",
            color="#fff",
            space="model",
            layout="Model",
            block_path=(),
            bbox=None,
            geometry=geometry,
        )
        scene = DwgSceneArtifact(
            scene_format_version=3,
            extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
            file_sha256="a" * 64,
            acad_version="AC1032",
            layouts=(DwgSceneLayout("Model", "model"),),
            layers=(DwgSceneLayer("0", "#fff", True, True, 1),),
            entities=(entity,),
            extents=None,
            stats=(),
        )
        assert scene_from_payload(scene.to_payload()) == scene


def test_scene_cache_errors(tmp_path: Path) -> None:
    cache = FileDwgSceneCache(tmp_path)
    with pytest.raises(ValueError):
        cache.get("../bad")
    assert cache.get("b" * 64) is None
    scene = _scene()
    cache.put(scene)
    assert cache.get(scene.file_sha256) == scene


def test_scene_service_errors(tmp_path: Path, monkeypatch) -> None:
    from dds_core.domain.dwg import DwgExtractorError
    from dds_core.domain.dwg_scene import DWG_SCENE_EXTRACTOR_VERSION, DwgSceneContractError

    class Hasher:
        def compute_hash(self, path: str) -> str:
            return "a" * 64

    class Extractor:
        extractor_version = DWG_SCENE_EXTRACTOR_VERSION

        def __init__(self, error=None, artifact=None):
            self.error = error
            self.artifact = artifact

        def extract(self, path, *, limits):
            if self.error:
                raise self.error
            return self.artifact or _scene()

    class Cache:
        extractor_version = DWG_SCENE_EXTRACTOR_VERSION

        def __init__(self):
            self.items = {}

        def get(self, sha):
            return self.items.get(sha)

        def put(self, artifact):
            self.items[artifact.file_sha256] = artifact

    source = tmp_path / "x.dwg"
    source.write_bytes(b"1234567890")
    with pytest.raises(ValueError):
        DwgSceneService(
            Extractor(), type("C", (), {"extractor_version": 99})(), Hasher(), DwgLimits()
        )
    service = DwgSceneService(
        Extractor(error=DwgExtractorError("boom")),
        Cache(),
        Hasher(),
        DwgLimits(max_file_bytes=1),
    )
    with pytest.raises(DwgSceneError):
        service.extract(str(source))
    service = DwgSceneService(
        Extractor(artifact=_scene(sha="b" * 64)), Cache(), Hasher(), DwgLimits()
    )
    with pytest.raises(DwgSceneError):
        service.extract(str(source))
    service = DwgSceneService(
        Extractor(error=DwgSceneContractError("bad")), Cache(), Hasher(), DwgLimits()
    )
    with pytest.raises(DwgSceneContractError):
        service.extract(str(source))


def test_scene_extractor_errors(tmp_path: Path, monkeypatch) -> None:
    from dds_core.domain.dwg import DwgExtractorError

    with pytest.raises(ValueError):
        SubprocessDwgSceneExtractor(str(tmp_path / "missing"))
    binary = tmp_path / "bin"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    extractor = SubprocessDwgSceneExtractor(str(binary))
    with pytest.raises(DwgExtractorError):
        extractor.extract(str(tmp_path / "missing.dwg"), limits=DwgLimits())
    source = tmp_path / "x.dwg"
    source.write_bytes(b"x")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(DwgExtractorError):
        extractor.extract(str(source), limits=DwgLimits(timeout_seconds=1))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(returncode=1, stdout="", stderr="bad"),
    )
    with pytest.raises(DwgExtractorError):
        extractor.extract(str(source), limits=DwgLimits())
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(returncode=0, stdout="not-json", stderr=""),
    )
    with pytest.raises(DwgExtractorError):
        extractor.extract(str(source), limits=DwgLimits())


def test_scene_cache_write_failure(tmp_path: Path, monkeypatch) -> None:
    from dds_core.infrastructure import file_dwg_scene_cache

    cache = FileDwgSceneCache(tmp_path)
    monkeypatch.setattr(
        file_dwg_scene_cache.os,
        "replace",
        lambda *_a: (_ for _ in ()).throw(OSError("rename")),
    )
    with pytest.raises(OSError):
        cache.put(_scene())
    assert not list(tmp_path.rglob(".scene-*.tmp"))


def test_scene_bbox_filter_prioritizes_text_and_caps() -> None:
    scene = _scene()
    # _scene has one line; add a text entity inside the same bbox.
    text = DwgSceneEntity(
        handle="2",
        kind="TEXT",
        layer="0",
        color="#fff",
        space="model",
        layout="Model",
        block_path=(),
        bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
        geometry=DwgSceneGeometry("text", text="x", anchor=(0.0, 0.0), height=1.0),
    )
    scene = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="a" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Model", "model"),),
        layers=(DwgSceneLayer("0", "#fff", True, True, 2),),
        entities=(scene.entities[0], text),
        extents=scene.extents,
        stats=(),
    )
    filtered, truncated = scene.filter_bbox((0.0, 0.0, 2.0, 2.0), 1)
    assert truncated is True
    assert filtered.entities[0].kind == "TEXT"
    assert filtered.extents == scene.extents
    assert dict(filtered.stats)["returned"] == 1
    assert dict(filtered.stats)["truncated"] == 1
    with pytest.raises(ValueError):
        scene.filter_bbox((2.0, 2.0, 1.0, 1.0), 1)


def test_tile_bbox_and_min_span() -> None:
    scene = _scene()
    assert scene.tile_bbox(0, 0, 0) == (0.0, 0.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        scene.tile_bbox(0, 1, 0)
    with pytest.raises(ValueError):
        scene.tile_bbox(-1, 0, 0)
    filtered, truncated = scene.filter_bbox((0.0, 0.0, 1.0, 1.0), 10, min_span=2.0)
    assert filtered.entities == ()
    assert truncated is False


def test_viewport_cache_lru() -> None:
    from dds_core.application.dwg.viewport_cache import DwgSceneViewportCache

    cache = DwgSceneViewportCache(max_entries=2)
    key1 = ("a", "Model", 0.0, 0.0, 1.0, 1.0, 1, 0.0)
    key2 = ("b", "Model", 0.0, 0.0, 1.0, 1.0, 1, 0.0)
    key3 = ("c", "Model", 0.0, 0.0, 1.0, 1.0, 1, 0.0)
    value = (_scene(), False)
    cache.put(key1, value)
    cache.put(key2, value)
    assert cache.get(key1) == value
    cache.put(key3, value)
    assert cache.get(key2) is None
    assert len(cache) == 2
    cache.clear()
    assert len(cache) == 0
    with pytest.raises(ValueError):
        DwgSceneViewportCache(0)


def test_scene_service_viewport_cache_and_errors(tmp_path: Path) -> None:
    from dds_core.application.dwg.viewport_cache import DwgSceneViewportCache
    from dds_core.domain.dwg_scene import DWG_SCENE_EXTRACTOR_VERSION

    class Hasher:
        def compute_hash(self, path: str) -> str:
            return "a" * 64

    class Extractor:
        extractor_version = DWG_SCENE_EXTRACTOR_VERSION

        def __init__(self, artifact=None):
            self.artifact = artifact or _scene()
            self.calls = 0

        def extract(self, path, *, limits):
            self.calls += 1
            return self.artifact

    class Cache:
        extractor_version = DWG_SCENE_EXTRACTOR_VERSION

        def __init__(self):
            self.items = {}

        def get(self, sha):
            return self.items.get(sha)

        def put(self, artifact):
            self.items[artifact.file_sha256] = artifact

    source = tmp_path / "x.dwg"
    source.write_bytes(b"xx")
    viewport = DwgSceneViewportCache(max_entries=1)
    service = DwgSceneService(Extractor(), Cache(), Hasher(), DwgLimits(), viewport)
    artifact = _scene()
    first = service.query(artifact, "Model", (0.0, 0.0, 1.0, 1.0), 10, 0.0)
    second = service.query(artifact, "Model", (0.0, 0.0, 1.0, 1.0), 10, 0.0)
    assert first == second
    assert viewport.get(("a" * 64, "Model", 0.0, 0.0, 1.0, 1.0, 10, 0.0)) is not None
    with pytest.raises(KeyError):
        service.query(artifact, "Missing", None, 10)
    limited = DwgSceneService(Extractor(), Cache(), Hasher(), DwgLimits(max_file_bytes=1))
    with pytest.raises(DwgSceneError):
        limited.extract(str(source))


def test_scene_v2_optional_fields_roundtrip() -> None:
    from dds_core.domain.dwg_scene import DwgSceneClip, DwgSceneFont

    scene = _scene()
    font = DwgSceneFont(
        style="ISO3098",
        family="ISO 3098",
        file="iso3098.shx",
        kind="shx",
        big_font="bigfont.shx",
    )
    payload = scene.to_payload()
    payload["entities"].append(
        {
            "handle": "2",
            "kind": "MTEXT",
            "layer": "0",
            "color": "#fff",
            "draw_order": 1,
            "visible": True,
            "space": "paper",
            "layout": "Model",
            "block_path": [],
            "bbox": [0.0, 0.0, 0.0, 1.0, 1.0, 0.0],
            "geometry": {"kind": "text", "text": "A", "anchor": [0.0, 0.0], "height": 1.0},
            "aci": 7,
            "font": {
                "style": "ISO3098",
                "family": "ISO 3098",
                "file": "iso3098.shx",
                "kind": "shx",
                "big_font": "bigfont.shx",
            },
            "hatch_loops": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]],
            "text_paths": [[[0.0, 0.0], [1.0, 0.0]]],
        }
    )
    payload["clip"] = {"points": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]}
    restored = scene_from_payload(payload)
    assert restored.entities[-1].aci == 7
    assert restored.entities[-1].font == font
    assert restored.entities[-1].hatch_loops
    assert restored.entities[-1].text_paths
    assert restored.clip == DwgSceneClip(points=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0)))


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_scene_payload_is_rejected(version: int) -> None:
    payload = _scene().to_payload()
    payload["scene_format_version"] = version
    with pytest.raises(DwgSceneContractError, match="explicit migration"):
        scene_from_payload(payload)


def test_scene_cache_invalidates_pre_v2_files(tmp_path: Path) -> None:
    cache = FileDwgSceneCache(tmp_path)
    scene = _scene()
    old = tmp_path / scene.file_sha256[:2] / scene.file_sha256 / "scene-v18.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps(scene_to_payload(scene)), encoding="utf-8")
    assert cache.get(scene.file_sha256) is None


def test_scene_for_layout_exposes_clip_and_units() -> None:
    from dds_core.domain.dwg_scene import DwgSceneClip, DwgSceneFont

    viewport = DwgSceneEntity(
        handle="vp:1",
        kind="VIEWPORT",
        layer="0",
        color="#fff",
        space="paper",
        layout="Лист0",
        block_path=(),
        bbox=(0.0, 0.0, 0.0, 10.0, 10.0, 0.0),
        geometry=DwgSceneGeometry("rect", points=((0.0, 0.0), (10.0, 10.0)), closed=True),
    )
    artifact = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="c" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Model", "model"), DwgSceneLayout("Лист0", "paper")),
        layers=(DwgSceneLayer("0", "#fff", True, True, 1, aci=7),),
        entities=(viewport,),
        extents=(0.0, 0.0, 0.0, 10.0, 10.0, 0.0),
        stats=(),
        paper_unit_mm=25.4,
        drawing_units="in",
        plot_dpi=300,
    )
    layout = artifact.for_layout("Лист0")
    assert layout.paper_unit_mm == 25.4
    assert layout.drawing_units == "in"
    assert layout.plot_dpi == 300
    assert layout.layers[0].aci == 7
    assert layout.clip == DwgSceneClip(points=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)))
    assert DwgSceneFont(style="S") is not None


def test_scene_custom_viewport_clip_polygon() -> None:
    from dds_core.domain.dwg_scene import DwgSceneClip

    viewport = DwgSceneEntity(
        handle="vp:custom",
        kind="VIEWPORT",
        layer="0",
        color="#fff",
        space="paper",
        layout="Лист0",
        block_path=(),
        bbox=(0.0, 0.0, 0.0, 10.0, 10.0, 0.0),
        geometry=DwgSceneGeometry(
            "polyline", points=((0.0, 0.0), (10.0, 0.0), (5.0, 10.0)), closed=True
        ),
    )
    artifact = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="d" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Лист0", "paper"),),
        layers=(DwgSceneLayer("0", "#fff", True, True, 1),),
        entities=(viewport,),
        extents=(0.0, 0.0, 0.0, 10.0, 10.0, 0.0),
        stats=(),
    )
    assert artifact.for_layout("Лист0").clip == DwgSceneClip(
        points=((0.0, 0.0), (10.0, 0.0), (5.0, 10.0))
    )


def test_scene_for_layout_clips_to_largest_viewport() -> None:
    from dds_core.domain.dwg_scene import DwgSceneClip

    def viewport(handle: str, bbox: tuple[float, ...]) -> DwgSceneEntity:
        return DwgSceneEntity(
            handle=handle,
            kind="VIEWPORT",
            layer="0",
            color="#fff",
            space="paper",
            layout="Лист0",
            block_path=(),
            bbox=bbox,
            geometry=DwgSceneGeometry(
                "rect", points=((bbox[0], bbox[1]), (bbox[3], bbox[4])), closed=True
            ),
        )

    big = viewport("vp:big", (0.0, 0.0, 0.0, 100.0, 100.0, 0.0))
    small = viewport("vp:small", (80.0, 80.0, 0.0, 90.0, 90.0, 0.0))
    artifact = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="e" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Лист0", "paper"),),
        layers=(DwgSceneLayer("0", "#fff", True, True, 2),),
        entities=(small, big),
        extents=(0.0, 0.0, 0.0, 100.0, 100.0, 0.0),
        stats=(),
    )
    assert artifact.for_layout("Лист0").clip == DwgSceneClip(
        points=((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0))
    )


def test_scene_v3_render_fields_roundtrip() -> None:
    from dds_core.domain.dwg_scene import DwgSceneClip

    scene = _scene()
    clip = DwgSceneClip(points=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)))
    payload = scene.to_payload()
    payload["entities"][0].update(
        {
            "draw_order": 7,
            "viewport_id": 2,
            "clip": {"points": [list(p) for p in clip.points]},
            "visible": False,
        }
    )
    restored = scene_from_payload(payload)
    restored_entity = restored.entities[0]
    assert restored_entity.draw_order == 7
    assert restored_entity.viewport_id == 2
    assert restored_entity.clip == clip
    assert restored_entity.visible is False


def test_scene_v3_rejects_bad_render_contract() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    payload = _scene().to_payload()
    payload["extractor_version"] = 99
    with pytest.raises(DwgSceneContractError, match="extractor"):
        scene_from_payload(payload)

    payload = _scene().to_payload()
    payload["entities"].append(dict(payload["entities"][0]))
    with pytest.raises(DwgSceneContractError, match="duplicate"):
        scene_from_payload(payload)

    payload = _scene().to_payload()
    payload["entities"][0]["bbox"] = [0, 0, 0, float("nan"), 1, 0]
    with pytest.raises(DwgSceneContractError, match="finite"):
        scene_from_payload(payload)


def test_scene_cache_variant_isolated(tmp_path: Path) -> None:
    from dds_core.infrastructure.file_dwg_scene_cache import FileDwgSceneCache

    scene = _scene()
    plain = FileDwgSceneCache(tmp_path)
    variant = FileDwgSceneCache(tmp_path, variant="shx-abc")
    plain.put(scene)
    assert variant.get(scene.file_sha256) is None
    variant.put(scene)
    assert variant.get(scene.file_sha256) == scene


def test_spatial_index_and_metrics() -> None:
    from dds_core.application.dwg.scene_service import DwgSceneMetrics
    from dds_core.application.dwg.spatial_index import DwgSceneSpatialIndex

    scene = _scene()
    index = DwgSceneSpatialIndex(scene)
    assert index.query((0.0, 0.0, 1.0, 1.0), layout="Model") == [scene.entities[0]]
    assert index.query((2.0, 2.0, 3.0, 3.0), layout="Model") == []
    metrics = DwgSceneMetrics()
    metrics.incr("hits")
    metrics.observe("seconds", 0.5)
    assert metrics.snapshot()["hits"] == 1
    assert metrics.snapshot()["seconds"] == 0.5


def test_scene_model_units_per_paper_roundtrip() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    payload = _scene().to_payload()
    payload["entities"][0]["model_units_per_paper"] = 50.0
    restored = scene_from_payload(payload)
    assert restored.entities[0].model_units_per_paper == 50.0

    payload["entities"][0]["model_units_per_paper"] = 0
    with pytest.raises(DwgSceneContractError, match="model_units_per_paper"):
        scene_from_payload(payload)


def test_tile_bbox_uses_layout_extents() -> None:
    viewport = DwgSceneEntity(
        handle="viewport:1",
        kind="VIEWPORT",
        layer="0",
        color="#fff",
        space="paper",
        layout="Лист",
        block_path=(),
        bbox=(10.0, 20.0, 0.0, 30.0, 40.0, 0.0),
        geometry=DwgSceneGeometry("rect", points=((10.0, 20.0), (30.0, 40.0)), closed=True),
    )
    scene = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="e" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Model", "model"), DwgSceneLayout("Лист", "paper")),
        layers=(DwgSceneLayer("0", "#fff", True, True, 1),),
        entities=(viewport,),
        extents=(0.0, 0.0, 0.0, 100.0, 100.0, 0.0),
        stats=(),
    )
    assert scene.tile_bbox(0, 0, 0) == (0.0, 0.0, 100.0, 100.0)
    assert scene.for_layout("Лист").tile_bbox(0, 0, 0) == (10.0, 20.0, 30.0, 40.0)


def test_spatial_index_bounds_pathological_ranges() -> None:
    from dds_core.application.dwg.spatial_index import DwgSceneSpatialIndex

    scene = _scene()
    entity = scene.entities[0]
    bounded = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256=scene.file_sha256,
        acad_version=scene.acad_version,
        layouts=scene.layouts,
        layers=scene.layers,
        entities=(entity,),
        extents=(0.0, 0.0, 0.0, 0.001, 0.001, 0.0),
        stats=(),
    )
    index = DwgSceneSpatialIndex(bounded)
    assert index.query((-1e9, -1e9, 1e9, 1e9)) == [entity]


def test_scene_v3_strict_codec_rejects_unknown_and_invalid_fields() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    base = _scene().to_payload()
    cases = []
    extra = dict(base)
    extra["unexpected"] = 1
    cases.append(extra)
    bad_extents = dict(base)
    bad_extents["extents"] = [0.0, 0.0, 1.0]
    cases.append(bad_extents)
    bad_stats = dict(base)
    bad_stats["stats"] = ["not", "a", "mapping"]
    cases.append(bad_stats)
    bad_entity = dict(base)
    bad_entity["entities"] = [dict(base["entities"][0], unexpected=True)]
    cases.append(bad_entity)
    missing_order = dict(base)
    missing_order["entities"] = [
        {key: value for key, value in base["entities"][0].items() if key != "draw_order"}
    ]
    cases.append(missing_order)
    bool_version = dict(base)
    bool_version["scene_format_version"] = True
    cases.append(bool_version)
    for payload in cases:
        with pytest.raises(DwgSceneContractError):
            scene_from_payload(payload)


def test_scene_domain_rejects_unknown_layer_and_bad_extents() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    scene = _scene()
    payload = {name: getattr(scene, name) for name in scene.__dataclass_fields__}
    payload["extents"] = (0.0, 0.0, 0.0)
    with pytest.raises(DwgSceneContractError, match="extents"):
        DwgSceneArtifact(**payload)

    payload = {name: getattr(scene, name) for name in scene.__dataclass_fields__}
    payload["entities"] = (
        DwgSceneEntity(
            handle="x",
            kind="LINE",
            layer="missing",
            color="#fff",
            space="model",
            layout="Model",
            block_path=(),
            bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
            geometry=DwgSceneGeometry("line", points=((0.0, 0.0), (1.0, 1.0))),
        ),
    )
    with pytest.raises(DwgSceneContractError, match="unknown layer"):
        DwgSceneArtifact(**payload)


def test_scene_pattern_gradient_and_text_layout_roundtrip() -> None:
    from dds_core.domain.dwg_scene import (
        DwgSceneFillPattern,
        DwgSceneGradient,
        DwgScenePatternLine,
        DwgSceneTextLayout,
    )

    pattern = DwgSceneFillPattern(
        name="ANSI37",
        scale=1.0,
        angle=0.2,
        lines=(DwgScenePatternLine(0.5, (1.0, 2.0), (3.0, 4.0), (1.0, -2.0)),),
    )
    gradient = DwgSceneGradient(
        name="LINEAR", angle=0.0, colors=((0.0, "#000000"), (1.0, "#ffffff"))
    )
    layout = DwgSceneTextLayout(halign="center", valign="middle", width=12.0)
    scene = _scene()
    entity = DwgSceneEntity(
        handle="styled",
        kind="HATCH",
        layer="0",
        color="#fff",
        space="model",
        layout="Model",
        block_path=(),
        bbox=(0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
        geometry=DwgSceneGeometry("fill", points=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))),
        fill_pattern=pattern,
        fill_gradient=gradient,
        text_layout=layout,
    )
    payload = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="a" * 64,
        acad_version="AC1032",
        layouts=scene.layouts,
        layers=scene.layers,
        entities=(entity,),
        extents=scene.extents,
        stats=(),
    ).to_payload()
    restored = scene_from_payload(payload).entities[0]
    assert restored.fill_pattern == pattern
    assert restored.fill_gradient == gradient
    assert restored.text_layout == layout


def test_scene_cache_prunes_old_files(tmp_path: Path) -> None:
    from dds_core.infrastructure.file_dwg_scene_cache import FileDwgSceneCache

    cache = FileDwgSceneCache(tmp_path)
    for index in range(3):
        cache.put(_scene(sha=f"{index:064x}"))
    assert cache.prune(max_files=1) == 2


def test_viewport_cache_distinguishes_none_bbox_from_zero_bbox() -> None:
    from dds_core.application.dwg.viewport_cache import DwgSceneViewportCache

    scene = _scene()

    class Cache:
        extractor_version = 69

    class Extractor:
        extractor_version = 69

    service = DwgSceneService(
        Extractor(), Cache(), object(), DwgLimits(), viewport_cache=DwgSceneViewportCache()
    )
    full, _ = service.query(scene, "Model", None, 10)
    assert len(full.entities) == 1
    empty, _ = service.query(scene, "Model", (100.0, 100.0, 100.0, 100.0), 10)
    assert empty.entities == ()


def test_scene_domain_rejects_implausible_extents_and_bbox() -> None:
    from dds_core.domain.dwg_scene import DwgSceneContractError

    scene = _scene()
    for extents in ((1.0, 0.0, 0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1e300, 1.0, 0.0)):
        payload = {name: getattr(scene, name) for name in scene.__dataclass_fields__}
        payload["extents"] = extents
        with pytest.raises(DwgSceneContractError):
            DwgSceneArtifact(**payload)


def test_bbox_none_applies_min_span_but_keeps_text() -> None:
    scene = _scene()
    small, _ = scene.filter_bbox(None, 10, min_span=2.0)
    assert small.entities == ()
    text = DwgSceneEntity(
        handle="t",
        kind="TEXT",
        layer="0",
        color="#fff",
        space="model",
        layout="Model",
        block_path=(),
        bbox=(0.0, 0.0, 0.0, 0.1, 0.1, 0.0),
        geometry=DwgSceneGeometry("text", text="A", anchor=(0.0, 0.0), height=0.1),
    )
    artifact = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
        file_sha256="a" * 64,
        acad_version="AC1032",
        layouts=scene.layouts,
        layers=scene.layers,
        entities=(text,),
        extents=scene.extents,
        stats=(),
    )
    visible, _ = artifact.filter_bbox(None, 10, min_span=2.0)
    assert visible.entities == (text,)


def test_scene_codec_roundtrips_line_type() -> None:
    scene = _scene()
    entity = scene.entities[0]
    scene = DwgSceneArtifact(
        **{
            **scene.__dict__,
            "entities": (replace(entity, line_type=DwgSceneLineType((0.5, -0.25, 0.0), 2.0)),),
        }
    )
    payload = scene_to_payload(scene)
    assert payload["entities"][0]["line_type_ref"] == 0
    assert payload["line_types"] == [{"pattern": [0.5, -0.25, 0.0], "scale": 2.0}]
    assert scene_from_payload(payload) == scene


def test_scene_codec_roundtrips_underlay() -> None:
    scene = _scene()
    entity = scene.entities[0]
    scene = DwgSceneArtifact(
        **{
            **scene.__dict__,
            "entities": (
                replace(
                    entity,
                    underlay=DwgSceneUnderlay(
                        file_path="refs/a.pdf",
                        page_name="1",
                        insertion=(10.0, 20.0),
                        x_scale=2.0,
                        y_scale=2.0,
                        rotation=0.5,
                        clip=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0)),
                    ),
                ),
            ),
        }
    )
    payload = scene_to_payload(scene)
    assert payload["entities"][0]["underlay"]["file_path"] == "refs/a.pdf"
    assert scene_from_payload(payload) == scene


def test_scene_layout_extraction_is_cached(tmp_path: Path) -> None:
    scene = _scene()
    source = tmp_path / "layout.dwg"
    source.write_bytes(b"x")

    class Extractor:
        extractor_version = 69

        def __init__(self) -> None:
            self.layouts: list[str | None] = []

        def extract(self, path, *, limits, layout=None):
            self.layouts.append(layout)
            return scene

    class Cache:
        extractor_version = 69

        def get(self, sha):
            return None

        def put(self, artifact):
            return None

    class Hasher:
        def compute_hash(self, path):
            return "a" * 64

    extractor = Extractor()
    service = DwgSceneService(extractor, Cache(), Hasher(), DwgLimits())
    first = service.extract_layout(str(source), "Model")
    second = service.extract_layout(str(source), "Model")
    assert first is second
    assert extractor.layouts == ["Model"]


def test_scene_color_gray_stays_aligned_after_filter_and_layout() -> None:
    scene = replace(_scene(), color_gray=("#112233",))

    filtered, _ = scene.filter_bbox(None, limit=10)
    assert filtered.color_gray == ("#112233",)

    layout = scene.for_layout("Model")
    assert layout.color_gray == ("#112233",)
