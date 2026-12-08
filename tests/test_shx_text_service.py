"""SHX text enrichment (Phase 2)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from dds_core.application.shx_text_service import ShxTextService
from dds_core.domain.dwg_scene import (
    DwgSceneArtifact,
    DwgSceneEntity,
    DwgSceneFont,
    DwgSceneGeometry,
    DwgSceneLayer,
    DwgSceneLayout,
    DwgSceneTextLayout,
)
from dds_core.infrastructure.shx_font_reader import ShxFontReader

FONTS = Path("assets/fonts/shx")


def _artifact(style: str = "ISO3098") -> DwgSceneArtifact:
    text = DwgSceneEntity(
        handle="t:1",
        kind="TEXT",
        layer="0",
        color="#ffffff",
        space="paper",
        layout="Лист0",
        block_path=(),
        bbox=(10.0, 20.0, 0.0, 40.0, 30.0, 0.0),
        geometry=DwgSceneGeometry(
            "text", text="ABC", anchor=(10.0, 20.0), height=10.0, rotation=0.0
        ),
        font=DwgSceneFont(style=style),
    )
    return DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=58,
        file_sha256="a" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Лист0", "paper"),),
        layers=(DwgSceneLayer("0", "#ffffff", True, True, 1),),
        entities=(text,),
        extents=(0.0, 0.0, 0.0, 100.0, 100.0, 0.0),
        stats=(),
    )


def test_iso3098_style_injects_world_paths() -> None:
    service = ShxTextService(ShxFontReader(FONTS), {"ISO3098": "iso3098.shx"})
    scene = service(_artifact())
    paths = scene.entities[0].text_paths
    assert paths
    flat = [point for path in paths for point in path]
    assert all(point[0] >= 9.0 for point in flat)
    assert any(point[0] > 10.0 for point in flat)


def test_unknown_style_falls_back_to_ttf() -> None:
    service = ShxTextService(ShxFontReader(FONTS), {"ISO3098": "iso3098.shx"})
    scene = service(_artifact("PDF Times"))
    assert scene.entities[0].text_paths is None


def test_glyph_cache_is_reused() -> None:
    class CountingReader(ShxFontReader):
        calls = 0

        def text_path(self, name, text, height=1.0):
            type(self).calls += 1
            return super().text_path(name, text, height)

    reader = CountingReader(FONTS)
    service = ShxTextService(reader, {"ISO3098": "iso3098.shx"})
    service(_artifact())
    service(_artifact())
    assert CountingReader.calls == 1


def test_width_factor_and_oblique_are_applied() -> None:
    service = ShxTextService(ShxFontReader(FONTS), {"ISO3098": "iso3098.shx"})
    scene = _artifact()
    text = scene.entities[0]
    scene = DwgSceneArtifact(
        **{
            **scene.__dict__,
            "entities": (
                replace(text, text_layout=DwgSceneTextLayout(width_factor=2.0, oblique=0.2)),
            ),
        }
    )
    paths = service(scene).entities[0].text_paths
    assert paths
    assert max(point[0] for path in paths for point in path) > 25.0
