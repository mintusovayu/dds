"""Smoke: read-only DWG viewer UI with a mocked scene API."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page


def _changed_rgb_pixels(diff) -> int:
    """Count non-zero RGB pixels without deprecated ``Image.getdata``."""
    raw = diff.tobytes()
    return sum(1 for i in range(0, len(raw), 3) if raw[i] or raw[i + 1] or raw[i + 2])


def _has_red_pixel(image) -> bool:
    """True if an RGB image has a red-dominant pixel."""
    raw = image.tobytes()
    return any(raw[i] > 150 and raw[i + 1] < 100 for i in range(0, len(raw), 3))


def _scene() -> dict:
    return {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {
                "name": "0",
                "color": "#ffffff",
                "visible": True,
                "plottable": True,
                "entity_count": 2,
            },
        ],
        "entities": [
            {
                "handle": "1",
                "kind": "LINE",
                "layer": "0",
                "color": "#ffffff",
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "line", "points": [[0, 0], [100, 100]]},
            },
            {
                "handle": "2",
                "kind": "TEXT",
                "layer": "0",
                "color": "#ffffff",
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [40, 40, 0, 60, 60, 0],
                "geometry": {
                    "kind": "text",
                    "text": "НАСОС",
                    "anchor": [40, 40],
                    "height": 5,
                    "rotation": 0,
                },
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }


def test_dwg_viewer_opens_layers_and_properties(admin_page: Page) -> None:
    meta = {
        "doc_id": "dwg-doc",
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": _scene()["layers"],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    scene = _scene()
    admin_page.route(
        "**/api/documents/dwg-doc/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-doc/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-doc', 'drawing.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_selector(".dwg-viewer__layer")
    assert admin_page.locator(".dwg-viewer__layer").count() == 1
    admin_page.locator(".dwg-viewer__search").fill("насос")
    admin_page.locator(".dwg-viewer__search").press("Enter")
    assert "TEXT" in admin_page.locator(".dwg-viewer__props").inner_text()
    assert "НАСОС" in admin_page.locator(".dwg-viewer__props").inner_text()


def test_fullscreen_dwg_toolbar_keeps_all_tools(admin_page: Page) -> None:
    """Standalone DWG toolbar must retain its full toolset."""
    meta = {
        "doc_id": "dwg-tools-full",
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": _scene()["layers"],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    admin_page.route(
        "**/api/documents/dwg-tools-full/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-tools-full/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(_scene())
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-tools-full', 'tools.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    titles = admin_page.locator(".dwg-viewer__tool").evaluate_all(
        "buttons => buttons.map(button => button.getAttribute('aria-label'))"
    )
    for required in (
        "Выбор объекта (V)",
        "Панорама (H)",
        "Линейка (M)",
        "Вписать чертёж",
        "Сбросить измерение",
        "Калибровать масштаб",
        "Сбросить калибровку",
    ):
        assert required in titles, (required, titles)
    assert admin_page.locator(".dwg-viewer__select").count() >= 2
    assert admin_page.locator(".dwg-viewer__search").count() == 1
    assert admin_page.locator(".dwg-viewer__layer-only").count() == 1
    assert admin_page.locator(".dwg-viewer__opacity").count() == 1
    assert admin_page.locator(".dwg-viewer__select").nth(1).locator("option").count() >= 3
    admin_page.evaluate("window.DwgViewer.close()")


def test_dwg_viewer_tool_palette_and_ruler(admin_page: Page) -> None:
    meta = {
        "doc_id": "dwg-doc",
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": _scene()["layers"],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    scene = _scene()
    admin_page.route(
        "**/api/documents/dwg-doc/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-doc/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-doc', 'drawing.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    assert admin_page.locator(".dwg-viewer__tool").count() >= 3
    ruler = admin_page.locator('.dwg-viewer__tool[data-dwg-tool="ruler"]')
    assert ruler.is_visible()
    ruler.click()
    assert "is-active" in (ruler.get_attribute("class") or "")
    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box is not None
    x = box["x"] + box["width"] * 0.3
    y = box["y"] + box["height"] * 0.3
    admin_page.mouse.click(x, y)
    admin_page.mouse.click(x + 120, y + 40)
    hint = admin_page.locator(".dwg-viewer__tool-hint").inner_text()
    assert "Линейка:" in hint
    assert "°" in hint
    admin_page.locator('.dwg-viewer__tool[title="Сбросить измерение"]').click()
    assert "укажите первую точку" in admin_page.locator(".dwg-viewer__tool-hint").inner_text()


def _paper_scene() -> dict:
    return {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист0", "kind": "paper"},
        ],
        "layers": [
            {
                "name": "0",
                "color": "#ffffff",
                "visible": True,
                "plottable": True,
                "entity_count": 4,
            },
        ],
        "entities": [
            {
                "handle": "viewport:1",
                "kind": "VIEWPORT",
                "layer": "0",
                "color": "#ffffff",
                "space": "paper",
                "layout": "Лист0",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "rect", "points": [[0, 0], [100, 100]], "closed": True},
            },
            {
                "handle": "vp1:proxy:1",
                "kind": "PROXY_POLYLINE",
                "layer": "0",
                "color": "#ffffff",
                "space": "paper",
                "layout": "Лист0",
                "block_path": [],
                "bbox": [5, 5, 0, 95, 95, 0],
                "lineweight": 0.13,
                "geometry": {
                    "kind": "polyline",
                    "points": [[5, 5], [95, 5], [95, 95], [5, 95], [5, 5]],
                },
            },
            {
                "handle": "vp1:proxy:2",
                "kind": "PROXY_POLYLINE",
                "layer": "0",
                "color": "#ffffff",
                "space": "paper",
                "layout": "Лист0",
                "block_path": [],
                "bbox": [5, 5, 0, 20, 95, 0],
                "lineweight": 0.13,
                "geometry": {
                    "kind": "polyline",
                    "points": [[20, 5], [20, 95]],
                },
            },
            {
                "handle": "vp1:text:1",
                "kind": "PROXY_TEXT",
                "layer": "0",
                "color": "#ffffff",
                "space": "paper",
                "layout": "Лист0",
                "block_path": [],
                "bbox": [35, 45, 0, 65, 55, 0],
                "geometry": {
                    "kind": "text",
                    "text": "ГОСТ",
                    "anchor": [35, 45],
                    "height": 8,
                    "rotation": 0,
                },
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "paper_unit_mm": 1.0,
        "drawing_units": "мм",
        "stats": {"entities": 4},
    }


def test_dwg_paper_frame_visual_regression(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    meta = {
        "doc_id": "dwg-paper",
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист0", "kind": "paper"},
        ],
        "layers": _paper_scene()["layers"],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 4},
    }
    scene = _paper_scene()
    admin_page.route(
        "**/api/documents/dwg-paper/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-paper/dwg/scene?layout=**",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-paper', 'title.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.locator(".dwg-viewer__select").first.select_option(label="Лист0")
    admin_page.wait_for_timeout(800)
    shot = admin_page.locator(".dwg-viewer__canvas").screenshot()
    actual = tmp_path / "paper.png"
    actual.write_bytes(shot)
    baseline = Path("tests/smoke/baselines/dwg-paper.png")
    baseline.parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get("DDS_UPDATE_BASELINES") == "1":
        baseline.write_bytes(shot)
    assert baseline.is_file(), "baseline missing; run with DDS_UPDATE_BASELINES=1"
    expected = Image.open(baseline).convert("RGB")
    current = Image.open(actual).convert("RGB")
    diff = ImageChops.difference(expected, current)
    changed = _changed_rgb_pixels(diff)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01, f"screenshot diff too large: {changed}/{pixels}"


def _shx_scene() -> dict:
    from dds_core.application.shx_text_service import ShxTextService
    from dds_core.domain.dwg_scene import (
        DwgSceneArtifact,
        DwgSceneEntity,
        DwgSceneFont,
        DwgSceneGeometry,
        DwgSceneLayer,
        DwgSceneLayout,
    )
    from dds_core.infrastructure.shx_font_reader import ShxFontReader

    text = DwgSceneEntity(
        handle="1",
        kind="TEXT",
        layer="0",
        color="#ffffff",
        space="model",
        layout="Model",
        block_path=(),
        bbox=(10.0, 10.0, 0.0, 70.0, 25.0, 0.0),
        geometry=DwgSceneGeometry("text", text="ГОСТ", anchor=(10.0, 10.0), height=12.0),
        font=DwgSceneFont(style="GOST type A"),
    )
    artifact = DwgSceneArtifact(
        scene_format_version=3,
        extractor_version=70,
        file_sha256="d" * 64,
        acad_version="AC1032",
        layouts=(DwgSceneLayout("Model", "model"),),
        layers=(DwgSceneLayer("0", "#ffffff", True, True, 1),),
        entities=(text,),
        extents=(0.0, 0.0, 0.0, 80.0, 30.0, 0.0),
        stats=(),
    )
    service = ShxTextService(ShxFontReader("assets/fonts/shx"), {"GOST": "azomix.shx"})
    return service(artifact).to_payload()


def test_dwg_shx_text_visual_regression(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    payload = _shx_scene()
    meta = {
        "doc_id": "dwg-shx",
        "file_sha256": "d" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": payload["layers"],
        "extents": payload["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-shx/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-shx/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-shx', 'shx.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(800)
    shot = admin_page.locator(".dwg-viewer__canvas").screenshot()
    actual = tmp_path / "shx.png"
    actual.write_bytes(shot)
    baseline = Path("tests/smoke/baselines/dwg-shx.png")
    if os.environ.get("DDS_UPDATE_BASELINES") == "1":
        baseline.write_bytes(shot)
    assert baseline.is_file(), "baseline missing; run with DDS_UPDATE_BASELINES=1"
    expected = Image.open(baseline).convert("RGB")
    current = Image.open(actual).convert("RGB")
    diff = ImageChops.difference(expected, current)
    changed = _changed_rgb_pixels(diff)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01, f"screenshot diff too large: {changed}/{pixels}"


def _hatch_scene() -> dict:
    loops = [
        [[10, 10], [90, 10], [90, 90], [10, 90]],
        [[35, 35], [65, 35], [65, 65], [35, 65]],
    ]
    return {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "e" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}
        ],
        "entities": [
            {
                "handle": "h:1",
                "kind": "HATCH",
                "layer": "0",
                "color": "#ffffff",
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {"kind": "fill", "points": loops[0]},
                "fill_loops": loops,
                "hatch_loops": loops,
                "fill_pattern": {
                    "name": "ANSI31",
                    "color": "#1e293b",
                    "lines": [{"angle": 0.785398, "base": [0, 0], "offset": [0, 5], "dashes": []}],
                },
            }
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 1},
    }


def test_dwg_hatch_pattern_visual(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    payload = _hatch_scene()
    meta = {
        "doc_id": "dwg-hatch",
        "file_sha256": "e" * 64,
        "acad_version": "AC1032",
        "layouts": payload["layouts"],
        "layers": payload["layers"],
        "extents": payload["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-hatch/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-hatch/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-hatch', 'hatch.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(800)
    shot = admin_page.locator(".dwg-viewer__canvas").screenshot()
    actual = tmp_path / "hatch.png"
    actual.write_bytes(shot)
    baseline = Path("tests/smoke/baselines/dwg-hatch.png")
    if os.environ.get("DDS_UPDATE_BASELINES") == "1":
        baseline.write_bytes(shot)
    assert baseline.is_file(), "baseline missing; run with DDS_UPDATE_BASELINES=1"
    expected = Image.open(baseline).convert("RGB")
    current = Image.open(actual).convert("RGB")
    diff = ImageChops.difference(expected, current)
    changed = _changed_rgb_pixels(diff)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01


def test_dwg_ctb_plot_style_visual(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "f" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}
        ],
        "entities": [
            {
                "handle": "1",
                "kind": "LINE",
                "layer": "0",
                "color": "#ffffff",
                "aci": 1,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {"kind": "line", "points": [[10, 10], [90, 90]]},
                "lineweight": 0.1,
            },
            {
                "handle": "2",
                "kind": "LINE",
                "layer": "0",
                "color": "#ffffff",
                "aci": 2,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {"kind": "line", "points": [[10, 90], [90, 10]]},
                "lineweight": 0.1,
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    meta = {
        "doc_id": "dwg-ctb",
        "file_sha256": "f" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    styles = {
        "available": True,
        "name": "demo.ctb",
        "styles": [
            {"aci": 1, "color": [255, 0, 0], "lineweight": 0.5, "grayscale": False},
            {"aci": 2, "color": [0, 0, 255], "lineweight": 0.2, "grayscale": False},
        ],
    }
    admin_page.route(
        "**/api/documents/dwg-ctb/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-ctb/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route(
        "**/api/dwg/plotstyles",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(styles)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-ctb', 'ctb.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__select option[value='ctb']", state="attached")
    admin_page.locator(".dwg-viewer__select").nth(1).select_option("ctb")
    admin_page.wait_for_timeout(800)
    shot = admin_page.locator(".dwg-viewer__canvas").screenshot()
    actual = tmp_path / "ctb.png"
    actual.write_bytes(shot)
    baseline = Path("tests/smoke/baselines/dwg-ctb.png")
    if os.environ.get("DDS_UPDATE_BASELINES") == "1":
        baseline.write_bytes(shot)
    assert baseline.is_file(), "baseline missing; run with DDS_UPDATE_BASELINES=1"
    expected = Image.open(baseline).convert("RGB")
    current = Image.open(actual).convert("RGB")
    assert _has_red_pixel(current), "CTB ACI 1 must render as red"
    diff = ImageChops.difference(expected, current)
    changed = _changed_rgb_pixels(diff)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01


def test_paper_white_hatch_stays_visible(admin_page: Page) -> None:
    """White ACI 7 fills on a paper layout must render dark, not white."""
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "f" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист1", "kind": "paper"},
        ],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}
        ],
        "entities": [
            {
                "handle": "fill:white",
                "kind": "HATCH",
                "layer": "0",
                "color": "#ffffff",
                "aci": 7,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {
                    "kind": "fill",
                    "points": [[10, 10], [90, 10], [90, 90], [10, 90]],
                },
                "fill_loops": [[[10, 10], [90, 10], [90, 90], [10, 90]]],
                "hatch_loops": [[[10, 10], [90, 10], [90, 90], [10, 90]]],
            }
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 1},
    }
    meta = {
        "doc_id": "dwg-white-fill",
        "file_sha256": "f" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-white-fill/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-white-fill/dwg/bootstrap?layout=auto",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-white-fill/dwg/scene?layout=*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-white-fill', 'fill.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.locator(".dwg-viewer__select").first.select_option("Лист1")
    admin_page.wait_for_timeout(800)
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert(
        "RGB"
    )
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert (r + g + b) / 3 < 100, f"white ACI 7 fill vanished on paper: {(r, g, b)}"


def test_dimension_text_is_drawn_after_wipeout(admin_page: Page) -> None:
    """A wipeout must not paint over dimension text even with a later raw order."""
    loop = [[30, 30], [70, 30], [70, 70], [30, 70]]
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист1", "kind": "paper"},
        ],
        "layers": [
            {
                "name": "TS_Размер",
                "color": "#ffffff",
                "visible": True,
                "plottable": True,
                "entity_count": 1,
            },
            {
                "name": "TS_Размер_Текст",
                "color": "#ffffff",
                "visible": True,
                "plottable": True,
                "entity_count": 1,
            },
        ],
        "entities": [
            {
                "handle": "text:1",
                "kind": "TEXT",
                "layer": "TS_Размер_Текст",
                "color": "#ffffff",
                "aci": 7,
                "draw_order": 0,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": [35, 35, 0, 65, 65, 0],
                "geometry": {
                    "kind": "text",
                    "text": "2000",
                    "anchor": [40, 40],
                    "height": 20,
                    "rotation": 0,
                },
            },
            {
                "handle": "wipe:1",
                "kind": "WIPEOUT",
                "layer": "TS_Размер",
                "color": "#ffffff",
                "aci": 7,
                "draw_order": 100,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": loop[0] + loop[2],
                "geometry": {"kind": "wipeout", "points": loop, "closed": True},
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    meta = {
        "doc_id": "dwg-text-wipe",
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-text-wipe/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-text-wipe/dwg/bootstrap?layout=auto",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-text-wipe/dwg/scene?layout=*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-text-wipe', 'text.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.locator(".dwg-viewer__select").first.select_option("Лист1")
    admin_page.wait_for_timeout(800)
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert(
        "RGB"
    )
    left, top = image.width // 2 - 30, image.height // 2 - 30
    dark = 0
    for y in range(top, top + 60):
        for x in range(left, left + 60):
            r, g, b = image.getpixel((x, y))
            if r + g + b < 240:
                dark += 1
    assert dark > 0, "dimension text was hidden by a later wipeout"


def test_dwg_layer_drag_reorders_and_cancels(admin_page: Page) -> None:
    """Layer rows are reorderable and leaving the panel cancels the drag."""
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "c" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {
                "name": "A",
                "color": "#ff0000",
                "visible": True,
                "plottable": True,
                "entity_count": 1,
            },
            {
                "name": "B",
                "color": "#00ff00",
                "visible": True,
                "plottable": True,
                "entity_count": 1,
            },
            {
                "name": "C",
                "color": "#0000ff",
                "visible": True,
                "plottable": True,
                "entity_count": 1,
            },
        ],
        "entities": [
            {
                "handle": "a",
                "kind": "LINE",
                "layer": "A",
                "color": "#ff0000",
                "draw_order": 0,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "line", "points": [[0, 0], [100, 100]]},
            },
            {
                "handle": "b",
                "kind": "LINE",
                "layer": "B",
                "color": "#00ff00",
                "draw_order": 10,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "line", "points": [[100, 0], [0, 100]]},
            },
            {
                "handle": "c",
                "kind": "LINE",
                "layer": "C",
                "color": "#0000ff",
                "draw_order": 20,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "line", "points": [[0, 50], [100, 50]]},
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 3},
    }
    meta = {
        "doc_id": "dwg-layers",
        "file_sha256": "c" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-layers/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-layers/dwg/bootstrap?layout=auto",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-layers', 'layers.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)

    def layer_names() -> list[str]:
        return admin_page.locator(".dwg-viewer__layer").evaluate_all(
            "els => els.map(el => el.dataset.layer)"
        )

    assert layer_names() == ["C", "B", "A"]
    handle = admin_page.locator('.dwg-viewer__layer[data-layer="A"] .dwg-viewer__layer-drag')
    hb = handle.bounding_box()
    target = admin_page.locator('.dwg-viewer__layer[data-layer="C"]').bounding_box()
    assert hb is not None and target is not None
    static_before = admin_page.evaluate("window.DDSDwgPerf && window.DDSDwgPerf.staticCount")
    admin_page.mouse.move(hb["x"] + 5, hb["y"] + hb["height"] / 2)
    admin_page.mouse.down()
    admin_page.wait_for_timeout(200)
    admin_page.mouse.move(hb["x"] + 5, target["y"] + 2, steps=8)
    admin_page.wait_for_timeout(300)
    assert admin_page.locator(".dwg-viewer__layer-drop").count() == 1
    assert (
        admin_page.evaluate("window.DDSDwgPerf && window.DDSDwgPerf.staticCount") == static_before
    )
    admin_page.mouse.up()
    admin_page.wait_for_timeout(500)
    assert layer_names() == ["A", "C", "B"]

    # A drag that leaves the panel must restore the order and cancel preview.
    handle = admin_page.locator('.dwg-viewer__layer[data-layer="A"] .dwg-viewer__layer-drag')
    hb = handle.bounding_box()
    assert hb is not None
    admin_page.mouse.move(hb["x"] + 5, hb["y"] + hb["height"] / 2)
    admin_page.mouse.down()
    admin_page.wait_for_timeout(150)
    admin_page.mouse.move(900, 500, steps=8)
    admin_page.wait_for_timeout(250)
    assert admin_page.locator(".dwg-viewer__layer-drop").count() == 0
    admin_page.mouse.up()
    admin_page.wait_for_timeout(300)
    assert layer_names() == ["A", "C", "B"]


def test_dwg_draw_order_keeps_z_order(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}
        ],
        "entities": [
            {
                "handle": "red",
                "kind": "SOLID",
                "layer": "0",
                "color": "#ff0000",
                "draw_order": 0,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {"kind": "fill", "points": [[10, 10], [90, 10], [90, 90], [10, 90]]},
            },
            {
                "handle": "blue",
                "kind": "SOLID",
                "layer": "0",
                "color": "#0000ff",
                "draw_order": 1,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [30, 30, 0, 70, 70, 0],
                "geometry": {"kind": "fill", "points": [[30, 30], [70, 30], [70, 70], [30, 70]]},
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    meta = {
        "doc_id": "dwg-order",
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-order/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-order/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-order', 'order.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert(
        "RGB"
    )
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert b > 180 and r < 80, f"top entity should be blue, got {(r, g, b)}"


def test_dwg_inverted_wipeout_masks_inside(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}
        ],
        "entities": [
            {
                "handle": "bg",
                "kind": "SOLID",
                "layer": "0",
                "color": "#ff0000",
                "draw_order": 0,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "fill", "points": [[0, 0], [100, 0], [100, 100], [0, 100]]},
            },
            {
                "handle": "mask",
                "kind": "WIPEOUT",
                "layer": "0",
                "color": "#ffffff",
                "draw_order": 1,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [30, 30, 0, 70, 70, 0],
                "geometry": {
                    "kind": "wipeout_inverted",
                    "points": [[30, 30], [70, 30], [70, 70], [30, 70]],
                },
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    meta = {
        "doc_id": "dwg-inv",
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-inv/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-inv/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-inv', 'inv.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert(
        "RGB"
    )
    center = image.getpixel((image.width // 2, image.height // 2))
    corner = image.getpixel((image.width // 5, image.height // 5))
    # Inverted wipeout masks outside the boundary and leaves the inside visible.
    assert center[0] > 180 and center[1] < 80, center
    assert corner[0] < 80, corner


def test_dwg_complex_fill_with_hole(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "c" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}
        ],
        "entities": [
            {
                "handle": "donut",
                "kind": "HATCH",
                "layer": "0",
                "color": "#ff0000",
                "draw_order": 0,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 100, 0],
                "geometry": {"kind": "fill", "points": [[0, 0], [100, 0], [100, 100], [0, 100]]},
                "fill_loops": [
                    [[0, 0], [100, 0], [100, 100], [0, 100]],
                    [[40, 40], [60, 40], [60, 60], [40, 60]],
                ],
            }
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 1},
    }
    meta = {
        "doc_id": "dwg-donut",
        "file_sha256": "c" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-donut/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-donut/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-donut', 'donut.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert(
        "RGB"
    )
    center = image.getpixel((image.width // 2, image.height // 2))
    ring = image.getpixel((image.width // 3, image.height // 2))
    assert center[0] < 80, center
    assert ring[0] > 150 and ring[1] < 80, ring


def test_dwg_calibration_sets_coefficient(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "d" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}
        ],
        "entities": [
            {
                "handle": "line",
                "kind": "LINE",
                "layer": "0",
                "color": "#ffffff",
                "draw_order": 0,
                "visible": True,
                "space": "model",
                "layout": "Model",
                "block_path": [],
                "bbox": [0, 0, 0, 100, 0, 0],
                "geometry": {"kind": "line", "points": [[0, 0], [100, 0]]},
            }
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 1},
    }
    meta = {
        "doc_id": "dwg-cal",
        "file_sha256": "d" * 64,
        "acad_version": "AC1032",
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-cal/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-cal/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-cal', 'cal.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(400)
    admin_page.locator('[data-dwg-tool="calibrate"]').click()
    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box is not None
    admin_page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + box["height"] * 0.5)
    admin_page.mouse.click(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.5)
    admin_page.locator(".dwg-viewer__calibration-input").fill("200")
    admin_page.locator(".dwg-viewer__calibration-actions button").last.click()
    admin_page.wait_for_timeout(200)
    assert admin_page.locator(".dwg-viewer__calibration").count() == 0
    assert "Калибровка: коэффициент" in admin_page.locator(".dwg-viewer__tool-hint").inner_text()
    reset = admin_page.locator('[data-dwg-action="reset-calibration"]')
    assert reset.is_enabled()
    reset.click()
    assert reset.is_disabled()
    assert "×1" in admin_page.locator(".dwg-viewer__tool-hint").inner_text()


def test_dwg_viewer_requests_tiles_for_truncated_scene(admin_page: Page) -> None:
    """A truncated initial scene must be completed through the tile API."""
    meta = {
        "doc_id": "dwg-tiles",
        "file_sha256": "c" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": _scene()["layers"],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    initial = _scene()
    initial["truncated"] = True
    tile_requests: list[str] = []

    def tile(route) -> None:
        tile_requests.append(route.request.url)
        payload = _scene()
        payload["entities"] = [payload["entities"][0]]
        payload["truncated"] = False
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

    admin_page.route(
        "**/api/documents/dwg-tiles/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-tiles/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(initial)
        ),
    )
    admin_page.route("**/api/documents/dwg-tiles/dwg/tiles/**", tile)
    admin_page.evaluate("window.DwgViewer.open('dwg-tiles', 'drawing.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(1200)
    assert tile_requests, "truncated scene must request at least one tile"
    assert all("/dwg/tiles/" in url and "layout=Model" in url for url in tile_requests)
    admin_page.evaluate("window.DwgViewer.close()")


def test_paper_layout_uses_layout_extents_for_min_span(admin_page: Page) -> None:
    scene = _paper_scene()
    meta = {
        "doc_id": "dwg-paper-span",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": [-500000, -500000, 0, 500000, 500000, 0],
        "layout_extents": {
            "Model": [-500000, -500000, 0, 500000, 500000, 0],
            "Лист0": [0, 0, 0, 100, 100, 0],
        },
        "stats": {},
    }
    seen: list[str] = []
    admin_page.route(
        "**/api/documents/dwg-paper-span/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )

    def _scene(route) -> None:
        seen.append(route.request.url)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(scene))

    admin_page.route("**/api/documents/dwg-paper-span/dwg/scene?layout=*", _scene)
    admin_page.evaluate("window.DwgViewer.open('dwg-paper-span', 'paper.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    assert seen
    query = parse_qs(urlparse(seen[0]).query)
    min_span = float(query.get("min_span", ["0"])[0])
    assert min_span < 1.0, seen[0]


def test_dwg_underlay_requests_pdf_page(admin_page: Page) -> None:
    scene = _paper_scene()
    scene["entities"].append(
        {
            "handle": "Handle(underlay-1)",
            "kind": "UNDERLAY",
            "layer": "0",
            "color": "#ffffff",
            "space": "paper",
            "layout": "Лист0",
            "block_path": [],
            "bbox": [10, 10, 0, 90, 90, 0],
            "underlay": {
                "file_path": "underlay.pdf",
                "page_name": "1",
                "insertion": [10, 10],
                "x_scale": 1,
                "y_scale": 1,
                "rotation": 0,
                "clip": [[10, 10], [90, 10], [90, 90], [10, 90]],
            },
            "geometry": {
                "kind": "text",
                "text": "UNDERLAY underlay.pdf#1",
                "anchor": [10, 10],
                "height": 1,
                "rotation": 0,
            },
        }
    )
    meta = {
        "doc_id": "dwg-underlay",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"], "Лист0": scene["extents"]},
        "stats": {},
    }
    seen: list[str] = []
    admin_page.route(
        "**/api/documents/dwg-underlay/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-underlay/dwg/scene?layout=*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )

    def _image(route) -> None:
        seen.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="image/png",
            headers={
                "X-DDS-Page-Width": "100",
                "X-DDS-Page-Height": "50",
            },
            body=b"\x89PNG\r\n\x1a\n",
        )

    admin_page.route("**/api/documents/dwg-underlay/dwg/underlay/*", _image)
    admin_page.evaluate("window.DwgViewer.open('dwg-underlay', 'underlay.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(700)
    assert seen
    assert "underlay" in seen[0]


def test_dwg_bootstrap_uses_single_layout_payload(admin_page: Page) -> None:
    scene = _scene()
    seen: list[str] = []

    def _bootstrap(route) -> None:
        seen.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(scene),
        )

    admin_page.route("**/api/documents/dwg-bootstrap/dwg/bootstrap?layout=**", _bootstrap)
    admin_page.evaluate("window.DwgViewer.open('dwg-bootstrap', 'bootstrap.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(600)
    assert seen
    assert admin_page.locator(".dwg-viewer__canvas").count() == 1
    assert admin_page.locator(".dwg-viewer__select").first.input_value() == "Model"


def test_dwg_tile_binary_points_survive_zoom(admin_page: Page) -> None:
    import base64
    import struct

    scene = _scene()
    line = scene["entities"][0]
    scene["entities"] = [line]
    scene["stats"] = {"entities": 1}
    meta = {
        "doc_id": "dwg-binary-tile",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": scene["stats"],
    }
    tile_payload = json.loads(json.dumps(scene))
    tile_entity = tile_payload["entities"][0]
    tile_entity["geometry"] = {
        "kind": "line",
        "points_ref": [0, 2],
    }
    tile_payload["point_buffer"] = base64.b64encode(
        struct.pack("<4d", 10.0, 10.0, 90.0, 90.0)
    ).decode("ascii")
    tile_payload["point_count"] = 2

    admin_page.route(
        "**/api/documents/dwg-binary-tile/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-binary-tile/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-binary-tile/dwg/tiles/**",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(tile_payload)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-binary-tile', 'binary.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)

    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.wheel(0, -120)
    admin_page.wait_for_timeout(1200)
    painted = admin_page.evaluate(
        """() => {
          const canvas = document.querySelector('.dwg-viewer__canvas');
          const ctx = canvas.getContext('2d');
          const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
          let count = 0;
          for (let index = 0; index < data.length; index += 4) {
            if (data[index] > 30 || data[index + 1] > 30 || data[index + 2] > 30) count += 1;
          }
          return count;
        }"""
    )
    assert painted > 50, painted
    admin_page.evaluate("window.DwgViewer.close()")


def _all_objects_scene() -> dict:
    base = _scene()
    base["entities"] = [
        {
            "handle": "line",
            "kind": "LINE",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [0, 0, 0, 100, 100, 0],
            "geometry": {"kind": "line", "points": [[0, 0], [100, 100]]},
        },
        {
            "handle": "poly",
            "kind": "POLYLINE",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [10, 20, 0, 90, 80, 0],
            "geometry": {
                "kind": "polyline",
                "points": [[10, 20], [30, 80], [50, 30], [70, 80], [90, 20]],
            },
        },
        {
            "handle": "circle",
            "kind": "CIRCLE",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [10, 10, 0, 30, 30, 0],
            "geometry": {"kind": "circle", "center": [20, 20], "radius": 10},
        },
        {
            "handle": "arc",
            "kind": "ARC",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [70, 10, 0, 90, 30, 0],
            "geometry": {
                "kind": "arc",
                "center": [80, 20],
                "radius": 10,
                "start_angle": 0,
                "end_angle": 3.141592653589793,
            },
        },
        {
            "handle": "point",
            "kind": "POINT",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [49, 49, 0, 51, 51, 0],
            "geometry": {"kind": "point", "points": [[50, 50]]},
        },
        {
            "handle": "text",
            "kind": "TEXT",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [35, 35, 0, 65, 45, 0],
            "geometry": {
                "kind": "text",
                "text": "ТЕКСТ",
                "anchor": [35, 35],
                "height": 5,
                "rotation": 0,
            },
        },
        {
            "handle": "solid",
            "kind": "SOLID",
            "layer": "0",
            "color": "#336699",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [5, 60, 0, 25, 80, 0],
            "geometry": {
                "kind": "fill",
                "points": [[5, 60], [25, 60], [25, 80], [5, 80]],
                "closed": True,
            },
            "fill_loops": [[[5, 60], [25, 60], [25, 80], [5, 80]]],
        },
        {
            "handle": "hatch",
            "kind": "HATCH",
            "layer": "0",
            "color": "#1e293b",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [60, 50, 0, 95, 90, 0],
            "geometry": {
                "kind": "fill",
                "points": [[60, 50], [95, 50], [95, 90], [60, 90]],
                "closed": True,
            },
            "fill_loops": [[[60, 50], [95, 50], [95, 90], [60, 90]]],
            "hatch_loops": [[[60, 50], [95, 50], [95, 90], [60, 90]]],
            "fill_pattern": {
                "name": "ANSI31",
                "color": "#1e293b",
                "lines": [{"angle": 0.785398, "base": [0, 0], "offset": [0, 5], "dashes": []}],
            },
        },
        {
            "handle": "wipeout",
            "kind": "WIPEOUT",
            "layer": "0",
            "color": "#ffffff",
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [30, 60, 0, 50, 75, 0],
            "geometry": {
                "kind": "wipeout",
                "points": [[30, 60], [50, 60], [50, 75], [30, 75]],
                "closed": True,
            },
            "fill_loops": [[[30, 60], [50, 60], [50, 75], [30, 75]]],
        },
    ]
    base["stats"] = {"entities": len(base["entities"])}
    base["layers"][0]["entity_count"] = len(base["entities"])
    return base


def test_dwg_zoom_keeps_all_supported_objects(admin_page: Page) -> None:
    import base64
    import struct

    scene = _all_objects_scene()
    meta = {
        "doc_id": "dwg-all-objects",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": scene["stats"],
    }
    tile_payload = json.loads(json.dumps(scene))
    tile_payload["truncated"] = False
    point_values = [
        0.0,
        0.0,
        100.0,
        100.0,
        10.0,
        20.0,
        30.0,
        80.0,
        50.0,
        30.0,
        70.0,
        80.0,
        90.0,
        20.0,
    ]
    line = next(item for item in tile_payload["entities"] if item["handle"] == "line")
    poly = next(item for item in tile_payload["entities"] if item["handle"] == "poly")
    line["geometry"] = {"kind": "line", "points_ref": [0, 2]}
    poly["geometry"] = {"kind": "polyline", "points_ref": [2, 5]}
    tile_payload["point_buffer"] = base64.b64encode(struct.pack("<14d", *point_values)).decode(
        "ascii"
    )
    tile_payload["point_count"] = 7
    tile_seen: list[str] = []

    def tile(route) -> None:
        tile_seen.append(route.request.url)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(tile_payload),
        )

    admin_page.route(
        "**/api/documents/dwg-all-objects/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-all-objects/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route("**/api/documents/dwg-all-objects/dwg/tiles/**", tile)

    admin_page.evaluate(
        """() => {
          window.__ddsDrawAudit = { calls: {}, bad: [] };
          const renderer = window.DDSDwgRender;
          const original = renderer.drawEntity;
          renderer.drawEntity = function (ctx, state, entity) {
            const geometry = entity && entity.geometry;
            const kind = geometry && geometry.kind;
            window.__ddsDrawAudit.calls[kind] =
              (window.__ddsDrawAudit.calls[kind] || 0) + 1;
            if ((kind === "line" || kind === "polyline") &&
                (!Array.isArray(geometry.points) || geometry.points.length < 2)) {
              window.__ddsDrawAudit.bad.push(entity.handle + ":" + kind);
            }
            if ((kind === "fill" || kind === "wipeout") &&
                (!Array.isArray(entity.fill_loops) || !entity.fill_loops.length)) {
              window.__ddsDrawAudit.bad.push(entity.handle + ":" + kind + ":loops");
            }
            return original.apply(this, arguments);
          };
        }"""
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-all-objects', 'all-objects.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(800)

    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.wheel(0, -180)
    admin_page.wait_for_timeout(1400)

    audit = admin_page.evaluate("window.__ddsDrawAudit")
    assert tile_seen, "zoom must load a tile"
    assert audit["bad"] == [], audit["bad"]
    calls = audit["calls"]
    for kind in ("line", "polyline", "circle", "arc", "point", "text", "fill", "wipeout"):
        assert calls.get(kind, 0) > 0, (kind, calls)
    admin_page.evaluate("window.DwgViewer.close()")


def _dwg_card(doc_id: str = "dwg-inline") -> dict:
    return {
        "document": {
            "doc_id": doc_id,
            "file_path": "TDM/1800-0000-270-DIA-013-2.pdf",
            "native_file_path": "TDM/1800-0000-270-DIA-013-2_NATIVE.DWG",
            "native_file_name": "1800-0000-270-DIA-013-2_NATIVE.DWG",
            "native_extension": ".DWG",
            "file_size": 1000,
            "page_count": 1,
        },
        "role": "official",
        "family": {"family_key": "DIA-013-2", "as": [], "fd": [], "tqr": []},
        "related": {},
        "diagnostics": {"status": "ok"},
        "document_set": {
            "set_key": "DIA-013",
            "active_doc_id": doc_id,
            "related_tags": ["DIA", "КЛАСТЕР №1"],
            "items": [
                {
                    "family_key": "DIA-013-2",
                    "type_code": "DIA",
                    "current": True,
                    "revisions": [
                        {
                            "doc_id": doc_id,
                            "file_path": "TDM/1800-0000-270-DIA-013-2.pdf",
                            "native_file_path": "TDM/1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "native_file_name": "1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "revision": 2,
                        }
                    ],
                },
                {
                    "family_key": "DIA-013-1",
                    "type_code": "DIA",
                    "revisions": [
                        {
                            "doc_id": "dwg-inline-1",
                            "file_path": "TDM/1800-0000-270-DIA-013-1.pdf",
                            "native_file_path": "TDM/1800-0000-270-DIA-013-1_NATIVE.DWG",
                            "native_file_name": "1800-0000-270-DIA-013-1_NATIVE.DWG",
                            "revision": 1,
                        }
                    ],
                },
            ],
        },
    }


def _open_rail_section(page: Page, section: str) -> None:
    root = page.locator(f"[data-rail-section='{section}']")
    if not root.evaluate("el => el.classList.contains('is-open')"):
        root.locator(".doc-rail__head").click()
    page.wait_for_selector(f"[data-rail-section='{section}'].is-open")


def _viewer_toolbar_geometry(admin_page: Page, doc_id: str) -> dict | None:
    """Measured geometry of the shared viewer toolbar panel."""
    return admin_page.evaluate(
        """id => {
            const controls = document.querySelector('#doc-nav-' + id)?.closest('.doc-nav-controls');
            if (!controls) return null;
            const toolbar = controls.querySelector('.viewer-toolbar');
            const pager = toolbar?.querySelector('.doc-pager');
            const zoom = toolbar?.querySelector('.doc-zoom-controls');
            const tools = toolbar?.querySelector('.doc-viewer-tools');
            const checks = controls.querySelector('.doc-nav-checks');
            const box = el => {
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return {left: r.left, right: r.right, width: r.width};
            };
            return {
                outerBorder: getComputedStyle(controls).borderTopWidth,
                toolbarBorder: toolbar ? getComputedStyle(toolbar).borderTopWidth : null,
                pager: box(pager),
                zoom: box(zoom),
                tools: box(tools),
                checks: checks && getComputedStyle(checks).display !== 'none'
                    ? box(checks) : null,
                checksInControls: !!(checks && controls.contains(checks)),
                toolsInControls: !!(tools && controls.contains(tools)),
            };
        }""",
        doc_id,
    )


def _open_embedded_scene(admin_page: Page, doc_id: str, scene: dict) -> None:
    """Open a synthetic scene in the embedded document-tab viewer."""
    meta = {
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {item["name"]: scene["extents"] for item in scene["layouts"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": len(scene["entities"])},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/files",
        lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"files": []})
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/overlay-check*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"compatible": False, "reason": "test"}),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/pages/0/render*",
        lambda r: r.fulfill(
            status=200,
            content_type="image/png",
            body=(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
                b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
                b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00"
                b"\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "embedded.dwg"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    admin_page.wait_for_function(
        "id => { const p = window.DdsDwgPreview.get(id); return !!(p && p.scene); }",
        arg=doc_id,
    )
    admin_page.wait_for_timeout(300)


def test_embedded_dwg_unified_toolbar_preserves_tools(admin_page: Page) -> None:
    """Embedded DWG tools live in the shared toolbar and remain functional."""
    doc_id = "dwg-unified"
    scene = _scene()
    scene["layouts"].append({"name": "Alt", "kind": "model"})
    _open_embedded_scene(admin_page, doc_id, scene)
    admin_page.wait_for_selector(".doc-nav .viewer-toolbar", timeout=10000)
    toolbar = admin_page.locator(".doc-nav .viewer-toolbar")
    assert toolbar.is_visible()
    assert toolbar.locator(".doc-pager").count() == 1
    assert toolbar.locator(".doc-zoom-controls").count() == 1
    layout = toolbar.locator("select[data-dwg-layout]")
    assert layout.input_value() == "Model"
    assert layout.locator("option").count() == 2
    layout.select_option("Alt")
    admin_page.wait_for_timeout(300)
    assert layout.input_value() == "Alt"
    assert admin_page.evaluate("id => window.DdsDwgPreview.get(id).layout", doc_id) == "Alt"
    assert admin_page.locator(".dwg-embed__tools").count() == 0
    assert admin_page.locator(".dwg-embed__footer").count() == 0
    assert admin_page.locator(f"#doc-page-fullscreen-{doc_id}").is_visible()

    zoom_label = toolbar.locator("[data-dwg-zoom-label]")
    assert zoom_label.inner_text() == "100%"
    toolbar.locator('[data-dwg-action="zoom-in"]').click()
    admin_page.wait_for_timeout(150)
    assert zoom_label.inner_text() != "100%"
    toolbar.locator('[data-dwg-action="reset"]').click()
    admin_page.wait_for_timeout(100)
    assert zoom_label.inner_text() == "100%"
    toolbar.locator('[data-dwg-action="fit-width"]').click()
    admin_page.wait_for_timeout(100)
    assert toolbar.locator('[data-dwg-action="fit-width"]').get_attribute("aria-pressed") == "true"
    toolbar.locator('[data-dwg-action="fit-page"]').click()
    admin_page.wait_for_timeout(100)
    assert toolbar.locator('[data-dwg-action="fit-page"]').get_attribute("aria-pressed") == "true"

    gray = toolbar.locator('[data-dwg-toolbar="gray"]')
    assert gray.inner_text().strip() == ""
    assert gray.locator("svg").count() == 1
    assert gray.get_attribute("aria-pressed") == "false"
    gray.click()
    admin_page.wait_for_timeout(100)
    assert gray.get_attribute("aria-pressed") == "true"
    gray.click()
    admin_page.wait_for_timeout(100)
    assert gray.get_attribute("aria-pressed") == "false"
    overlay = toolbar.locator('[data-dwg-toolbar="overlay"]')
    assert overlay.count() == 1
    assert overlay.inner_text().strip() == ""
    assert overlay.locator("svg").count() == 1
    assert overlay.get_attribute("aria-label") == "Наложение DWG/PDF"
    assert admin_page.locator("[data-layer='0']").count() == 1

    # Existing wheel-zoom and drag-pan behavior is preserved.
    before_view = admin_page.evaluate(
        "id => { const p = window.DdsDwgPreview.get(id); return {scale:p.view.scale, ox:p.view.ox, oy:p.view.oy}; }",
        doc_id,
    )
    box = admin_page.locator(".dwg-embed__canvas").bounding_box()
    assert box is not None
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.wheel(0, -120)
    admin_page.wait_for_timeout(200)
    zoomed = admin_page.evaluate(
        "id => { const p = window.DdsDwgPreview.get(id); return {scale:p.view.scale, ox:p.view.ox, oy:p.view.oy}; }",
        doc_id,
    )
    assert zoomed["scale"] != before_view["scale"]
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.down()
    admin_page.mouse.move(
        box["x"] + box["width"] / 2 + 35, box["y"] + box["height"] / 2 + 25, steps=4
    )
    admin_page.mouse.up()
    admin_page.wait_for_timeout(150)
    panned = admin_page.evaluate(
        "id => { const p = window.DdsDwgPreview.get(id); return {scale:p.view.scale, ox:p.view.ox, oy:p.view.oy}; }",
        doc_id,
    )
    assert panned["ox"] != zoomed["ox"] or panned["oy"] != zoomed["oy"]
    zoom_before_layout = admin_page.evaluate(
        "id => window.DdsDwgPreview.get(id).getZoomPercent()", doc_id
    )
    admin_page.locator(".doc-nav select[data-dwg-layout]").select_option("Model")
    admin_page.wait_for_timeout(350)
    layout_state = admin_page.evaluate(
        """id => {
            const p = window.DdsDwgPreview.get(id);
            return {layout: p.layout, zoom: p.getZoomPercent(), fitMode: p._fitMode,
                    ox: p.view.ox, oy: p.view.oy,
                    state: window.DdsViewerState.get(id, 'dwg', '')};
        }""",
        doc_id,
    )
    assert layout_state["layout"] == "Model", layout_state
    assert layout_state["fitMode"] == "custom", layout_state
    assert abs(layout_state["zoom"] - zoom_before_layout) < 0.01, layout_state
    assert layout_state["ox"] != panned["ox"] or layout_state["oy"] != panned["oy"], layout_state
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_embedded_paper_white_hatch_stays_visible(admin_page: Page) -> None:
    """White ACI 7 fills must be dark in the embedded viewer too."""
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "e" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист1", "kind": "paper"},
        ],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}
        ],
        "entities": [
            {
                "handle": "fill:white",
                "kind": "HATCH",
                "layer": "0",
                "color": "#ffffff",
                "aci": 7,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": [10, 10, 0, 90, 90, 0],
                "geometry": {
                    "kind": "fill",
                    "points": [[10, 10], [90, 10], [90, 90], [10, 90]],
                },
                "fill_loops": [[[10, 10], [90, 10], [90, 90], [10, 90]]],
                "hatch_loops": [[[10, 10], [90, 10], [90, 90], [10, 90]]],
            }
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 1},
    }
    _open_embedded_scene(admin_page, "dwg-embedded-white", scene)
    admin_page.wait_for_function(
        "id => { const p = window.DdsDwgPreview.get(id); return p && p.layout === 'Лист1'; }",
        arg="dwg-embedded-white",
    )
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-embed__canvas").screenshot())).convert(
        "RGB"
    )
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert (r + g + b) / 3 < 100, f"embedded white ACI 7 fill vanished: {(r, g, b)}"


def test_embedded_dimension_text_is_drawn_after_wipeout(admin_page: Page) -> None:
    """A same-layer wipeout must not cover text in the embedded viewer."""
    loop = [[30, 30], [70, 30], [70, 70], [30, 70]]
    scene = {
        "scene_format_version": 3,
        "extractor_version": 70,
        "file_sha256": "d" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист1", "kind": "paper"},
        ],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}
        ],
        "entities": [
            {
                "handle": "text:1",
                "kind": "TEXT",
                "layer": "0",
                "color": "#ffffff",
                "aci": 7,
                "draw_order": 0,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": [35, 35, 0, 65, 65, 0],
                "geometry": {
                    "kind": "text",
                    "text": "2000",
                    "anchor": [40, 40],
                    "height": 20,
                    "rotation": 0,
                },
            },
            {
                "handle": "wipe:1",
                "kind": "WIPEOUT",
                "layer": "0",
                "color": "#ffffff",
                "aci": 7,
                "draw_order": 100,
                "space": "paper",
                "layout": "Лист1",
                "block_path": [],
                "bbox": [30, 30, 0, 70, 70, 0],
                "geometry": {"kind": "wipeout", "points": loop, "closed": True},
            },
        ],
        "extents": [0, 0, 0, 100, 100, 0],
        "stats": {"entities": 2},
    }
    _open_embedded_scene(admin_page, "dwg-embedded-wipe", scene)
    admin_page.wait_for_function(
        "id => { const p = window.DdsDwgPreview.get(id); return p && p.layout === 'Лист1'; }",
        arg="dwg-embedded-wipe",
    )
    from io import BytesIO

    from PIL import Image

    image = Image.open(BytesIO(admin_page.locator(".dwg-embed__canvas").screenshot())).convert(
        "RGB"
    )
    left, top = image.width // 2 - 30, image.height // 2 - 30
    dark = 0
    for y in range(top, top + 60):
        for x in range(left, left + 60):
            r, g, b = image.getpixel((x, y))
            if r + g + b < 240:
                dark += 1
    assert dark > 0, "embedded dimension text was hidden by a wipeout"


def test_dwg_workspace_rail_solo_and_inline_mode(admin_page: Page) -> None:
    """DWG renders inline, layers live in rail, solo is reversible."""
    doc_id = "dwg-inline"
    scene = _scene()
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        "**/api/documents/dwg-inline/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/dwg-inline/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 1,
                            "doc_id": doc_id,
                            "file_path": "TDM/1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "file_name": "1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "extension": ".dwg",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-inline/dwg/meta*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        "**/api/documents/dwg-inline/dwg/scene*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.route(
        "**/api/documents/dwg-inline/dwg/overlay-check*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "compatible": True,
                    "layout": "Model",
                    "crop": scene["extents"],
                    "hit2": 1.0,
                    "reason": "",
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-inline/pages/0/render",
        lambda r: r.fulfill(
            status=200,
            content_type="image/png",
            body=(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
                b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
                b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00"
                b"\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    admin_page.wait_for_selector(".doc-rail")
    admin_page.wait_for_selector(".doc-nav .viewer-toolbar", timeout=10000)
    admin_page.wait_for_timeout(500)
    assert admin_page.evaluate(
        """() => {
          const canvas = document.querySelector('.dwg-embed__canvas');
          if (!canvas) return false;
          const ctx = canvas.getContext('2d');
          const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
          return Array.from(data).some((value) => value !== 0);
        }"""
    ), "DWG canvas must not be blank"
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='0']")
    assert admin_page.locator(".dwg-viewer").count() == 0
    assert admin_page.locator("[data-view-mode='dwg']").count() == 0
    assert admin_page.locator("[data-view-mode='native'].active").count() == 1
    assert admin_page.locator("[data-view-mode='native']").inner_text() == "DWG"
    assert admin_page.locator('[title="3D shaded view"]').count() == 0
    assert admin_page.locator("[data-reset-layers]").count() == 0
    assert admin_page.locator("[data-all-layers]").inner_text().strip() == ""
    assert admin_page.locator(".doc-rail__title").count() == 0
    assert admin_page.locator(".doc-card__set-filter").count() == 0
    assert admin_page.locator(".doc-card__set-title").inner_text() == "DIA-013"
    assert "Комплект документации" not in admin_page.locator("#doc-set-dwg-inline").inner_text()
    layer_section = admin_page.locator("[data-rail-section='layers']")
    assert layer_section.locator(".doc-rail__count").inner_text() == "1"
    assert admin_page.locator(".dwg-embed__hint").count() == 0
    font_metrics = admin_page.evaluate(
        """() => {
          const title = document.querySelector('.doc-card__set-title');
          const group = document.querySelector('.doc-card__set-group-title');
          const a = getComputedStyle(title);
          const b = getComputedStyle(group);
          return {titleSize: a.fontSize, groupSize: b.fontSize,
                  titleWeight: a.fontWeight, groupWeight: b.fontWeight};
        }"""
    )
    assert font_metrics["titleSize"] == font_metrics["groupSize"]
    assert font_metrics["titleWeight"] == font_metrics["groupWeight"]

    set_section = admin_page.locator("[data-rail-section='set']")
    set_head = set_section.locator(".doc-rail__head")
    set_lead = set_section.locator(".doc-rail__lead-icon")
    set_open_transform = set_lead.evaluate("el => getComputedStyle(el).transform")
    set_head.click()
    admin_page.wait_for_timeout(250)
    set_closed_transform = set_lead.evaluate("el => getComputedStyle(el).transform")
    assert set_open_transform != set_closed_transform
    set_head.click()
    admin_page.wait_for_timeout(250)

    section = admin_page.locator("[data-rail-section='layers']")
    head = section.locator(".doc-rail__head")
    sheet_mid = section.locator(".doc-rail__layers-sheet--mid")
    layers_open_transform = sheet_mid.evaluate("el => getComputedStyle(el).transform")
    head.click()
    admin_page.wait_for_timeout(250)
    assert section.locator(".doc-rail__body").is_visible() is False
    layers_closed_transform = sheet_mid.evaluate("el => getComputedStyle(el).transform")
    assert layers_open_transform != layers_closed_transform
    head.click()
    admin_page.wait_for_timeout(250)
    assert section.locator(".doc-rail__body").is_visible() is True

    solo = admin_page.locator("[data-layer='0'] [data-layer-solo]")
    solo.click()
    admin_page.wait_for_timeout(150)
    assert solo.get_attribute("aria-pressed") == "true"
    assert admin_page.locator("[data-layer='0'].is-solo").count() == 1
    solo.click()
    admin_page.wait_for_timeout(150)
    assert solo.get_attribute("aria-pressed") == "false"
    assert admin_page.locator("[data-layer='0'].is-solo").count() == 0

    # A rail whose accordion content is taller than its visible area must
    # expose a vertical scrollbar, not clip the accordion.
    scroll_metrics = admin_page.evaluate(
        """() => {
          const panel = document.getElementById('doc-set-dwg-inline');
          panel.style.height = '180px';
          const filler = document.createElement('div');
          filler.style.height = '1200px';
          filler.dataset.scrollTest = '1';
          panel.appendChild(filler);
          return {
            clientHeight: panel.clientHeight,
            scrollHeight: panel.scrollHeight,
            overflowY: getComputedStyle(panel).overflowY,
          };
        }"""
    )
    assert scroll_metrics["scrollHeight"] > scroll_metrics["clientHeight"]
    assert scroll_metrics["overflowY"] == "auto"

    frame_gaps = admin_page.evaluate(
        """() => ({
          body: getComputedStyle(document.querySelector('.doc-body')).gap,
          relations: getComputedStyle(
            document.querySelector('.doc-card__relations-grid')
          ).gap,
          cardTop: getComputedStyle(
            document.querySelector('.doc-card')
          ).marginTop,
        })"""
    )
    assert frame_gaps == {"body": "10px", "relations": "10px", "cardTop": "10px"}, frame_gaps

    # Fullscreen is the existing document fullscreen, not a browser modal.
    full_button = admin_page.locator(f"#doc-page-fullscreen-{doc_id}")
    assert full_button.is_visible()
    full_button.click()
    admin_page.wait_for_selector(".tab-panel.is-fullscreen")
    admin_page.wait_for_timeout(100)
    assert admin_page.locator(".doc-nav .viewer-toolbar").is_visible()
    admin_page.keyboard.press("Escape")
    admin_page.wait_for_timeout(150)
    assert admin_page.locator(".tab-panel.is-fullscreen").count() == 0
    assert admin_page.locator(".dwg-embed [data-tool='pan']").count() == 0
    assert admin_page.locator(".dwg-embed [data-tool='fit']").count() == 0
    assert admin_page.locator(".dwg-embed [data-tool='layers']").count() == 0
    assert admin_page.locator(".dwg-embed [data-tool='full']").count() == 0

    # Gray/color and overlay are stateful controls in the shared toolbar.
    gray_button = admin_page.locator('.doc-nav [data-dwg-toolbar="gray"]')
    assert gray_button.count() == 1
    assert gray_button.get_attribute("aria-pressed") == "false"
    assert gray_button.get_attribute("title") == "Серое изображение"
    gray_button.click()
    admin_page.wait_for_timeout(100)
    assert gray_button.get_attribute("aria-pressed") == "true"
    assert gray_button.get_attribute("title") == "Цветное изображение"
    assert gray_button.evaluate("el => el.classList.contains('is-active')") is True
    gray_button.click()
    admin_page.wait_for_timeout(100)
    assert gray_button.get_attribute("aria-pressed") == "false"
    assert gray_button.get_attribute("title") == "Серое изображение"
    overlay_button = admin_page.locator('.doc-nav [data-dwg-toolbar="overlay"]')
    assert overlay_button.is_enabled()
    overlay_button.click()
    admin_page.wait_for_timeout(300)
    assert admin_page.locator(".dwg-embed__overlay-slider").is_visible()
    assert overlay_button.get_attribute("aria-pressed") == "true"
    assert admin_page.locator('[data-tool="crop"]').count() == 0
    admin_page.evaluate("window.DdsWorkspace.destroy('dwg-inline')")
    assert admin_page.evaluate("() => window.DdsWorkspace.getCompatibility('dwg-inline')") is None


def test_toolbar_switches_between_pdf_and_dwg(admin_page: Page) -> None:
    """The shared host must restore PDF controls after leaving DWG mode."""
    doc_id = "dwg-toolbar-switch"
    scene = _scene()
    meta = {
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        re.compile(r".*/api/documents/" + re.escape(doc_id) + r"$"),
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "doc_id": doc_id,
                    "file_path": "TDM/doc.pdf",
                    "file_size": 1000,
                    "page_count": 2,
                    "last_modified": "",
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 21,
                            "doc_id": doc_id,
                            "file_path": "TDM/doc.dwg",
                            "file_name": "doc.dwg",
                            "extension": ".dwg",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/overlay-check*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps({"compatible": False, "reason": "test"}),
        ),
    )
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00"
        b"\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/pages/0/render*",
        lambda r: r.fulfill(status=200, content_type="image/png", body=png),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/pages/1/render*",
        lambda r: r.fulfill(status=200, content_type="image/png", body=png),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "doc.pdf"],
    )
    admin_page.wait_for_selector(f"#doc-page-input-{doc_id}", timeout=10000)
    admin_page.wait_for_selector(".page-render-container img", timeout=10000)
    assert admin_page.locator(".doc-nav-checks").is_visible()
    pdf_geometry = _viewer_toolbar_geometry(admin_page, doc_id)
    assert pdf_geometry and pdf_geometry["outerBorder"] != "0px", pdf_geometry
    assert pdf_geometry["toolbarBorder"] == "0px", pdf_geometry
    assert pdf_geometry["checks"] and pdf_geometry["checksInControls"], pdf_geometry
    assert pdf_geometry["zoom"]["left"] > pdf_geometry["pager"]["left"], pdf_geometry
    assert pdf_geometry["checks"]["left"] >= pdf_geometry["zoom"]["right"] - 1, pdf_geometry

    # Build a non-default PDF state, then verify it survives both switches.
    admin_page.locator('.doc-nav [data-doc-zoom="in"]').click()
    admin_page.wait_for_timeout(200)
    pdf_box = admin_page.locator(".page-render-container").bounding_box()
    assert pdf_box is not None
    admin_page.mouse.move(pdf_box["x"] + 160, pdf_box["y"] + 120)
    admin_page.mouse.down()
    admin_page.mouse.move(pdf_box["x"] + 120, pdf_box["y"] + 85, steps=4)
    admin_page.mouse.up()
    admin_page.wait_for_timeout(200)
    pdf_state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'pdf', '')", doc_id)
    assert pdf_state and pdf_state["fitMode"] == "custom", pdf_state
    assert pdf_state["panX"] or pdf_state["panY"], pdf_state

    admin_page.wait_for_selector("[data-view-mode='native']:not([hidden])", timeout=10000)
    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(".doc-nav select[data-dwg-layout]", timeout=10000)
    assert admin_page.locator(".doc-nav-checks").is_visible() is False
    dwg_geometry = _viewer_toolbar_geometry(admin_page, doc_id)
    assert dwg_geometry and dwg_geometry["outerBorder"] != "0px", dwg_geometry
    assert dwg_geometry["toolbarBorder"] == "0px", dwg_geometry
    assert dwg_geometry["tools"] and dwg_geometry["toolsInControls"], dwg_geometry
    assert dwg_geometry["checks"] is None, dwg_geometry
    assert dwg_geometry["tools"]["left"] >= dwg_geometry["zoom"]["right"] - 1, dwg_geometry
    admin_page.locator('.doc-nav [data-dwg-action="zoom-in"]').click()
    admin_page.wait_for_timeout(150)
    dwg_box = admin_page.locator(".dwg-embed__canvas").bounding_box()
    assert dwg_box is not None
    admin_page.mouse.move(dwg_box["x"] + 180, dwg_box["y"] + 150)
    admin_page.mouse.down()
    admin_page.mouse.move(dwg_box["x"] + 145, dwg_box["y"] + 120, steps=4)
    admin_page.mouse.up()
    admin_page.wait_for_timeout(150)
    dwg_state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'dwg', '')", doc_id)
    assert dwg_state and dwg_state["fitMode"] == "custom", dwg_state

    admin_page.locator("[data-view-mode='render']").click()
    admin_page.wait_for_selector(f"#doc-page-input-{doc_id}", timeout=10000)
    admin_page.wait_for_timeout(500)
    restored = admin_page.evaluate(
        """id => {
            const r = window.DDSApp.getDocumentRecord(id).renderer;
            return {
                state: window.DdsViewerState.get(id, 'pdf', ''),
                zoom: r ? r.getZoom() : null,
                pos: r ? [r._panX, r._panY] : null,
                fit: r ? r._fitMode : null,
            };
        }""",
        doc_id,
    )
    assert restored["state"] == pdf_state, restored
    assert restored["fit"] == "custom", restored
    assert restored["zoom"] > 1.0, restored
    assert restored["pos"] == [pdf_state["panX"], pdf_state["panY"]], restored
    assert admin_page.locator(".doc-nav-checks").is_visible()
    assert admin_page.locator(".doc-nav select[data-dwg-layout]").count() == 0

    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(".doc-nav select[data-dwg-layout]", timeout=10000)
    restored_dwg = admin_page.evaluate(
        """id => {
            const p = window.DdsDwgPreview.get(id);
            return {state: window.DdsViewerState.get(id, 'dwg', ''),
                    view: p ? {scale:p.view.scale, ox:p.view.ox, oy:p.view.oy} : null};
        }""",
        doc_id,
    )
    assert restored_dwg["state"] == dwg_state, restored_dwg
    assert restored_dwg["view"]["scale"] == dwg_state["scale"], restored_dwg
    assert restored_dwg["view"]["ox"] == dwg_state["ox"], restored_dwg
    assert restored_dwg["view"]["oy"] == dwg_state["oy"], restored_dwg

    # Returning to PDF and changing page preserves the fit/zoom but resets pan.
    admin_page.locator("[data-view-mode='render']").click()
    admin_page.wait_for_selector(".page-render-container img", timeout=10000)
    admin_page.locator(f"#doc-page-input-{doc_id}").fill("2")
    admin_page.locator(f"#doc-page-input-{doc_id}").press("Enter")
    admin_page.wait_for_timeout(400)
    page_state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'pdf', '')", doc_id)
    assert page_state["page"] == 1, page_state
    assert page_state["panX"] == 0 and page_state["panY"] == 0, page_state
    assert page_state["fitMode"] == pdf_state["fitMode"], page_state
    assert abs(page_state["zoom"] - pdf_state["zoom"]) < 0.001, page_state


def test_document_card_prefetches_layers_and_switches_from_layer(admin_page: Page) -> None:
    doc_id = "dwg-prefetch"
    scene = _scene()
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    order: list[str] = []
    admin_page.route(
        "**/api/documents/dwg-prefetch/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/dwg-prefetch",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "doc_id": doc_id,
                    "page_count": 1,
                    "file_path": "TDM/test.pdf",
                }
            ),
        ),
    )

    def dwg_meta(route) -> None:
        order.append("meta")
        route.fulfill(status=200, content_type="application/json", body=json.dumps(meta))

    def dwg_scene(route) -> None:
        order.append("scene")
        route.fulfill(status=200, content_type="application/json", body=json.dumps(scene))

    admin_page.route(
        "**/api/documents/dwg-prefetch/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 1,
                            "doc_id": doc_id,
                            "file_path": "TDM/1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "file_name": "1800-0000-270-DIA-013-2_NATIVE.DWG",
                            "extension": ".dwg",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route("**/api/documents/dwg-prefetch/dwg/meta*", dwg_meta)
    admin_page.route("**/api/documents/dwg-prefetch/dwg/scene*", dwg_scene)
    pending_overlay: dict[str, object] = {}

    def dwg_overlay(route) -> None:
        order.append("check")
        # Keep the request pending until the test checks the skeleton.
        pending_overlay["route"] = route

    admin_page.route("**/api/documents/dwg-prefetch/dwg/overlay-check*", dwg_overlay)
    admin_page.route(
        "**/api/documents/dwg-prefetch/pages/**",
        lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"text": "page"})
        ),
    )

    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-set-{doc_id} .doc-rail")
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='0']", timeout=5000)
    # Card rendering warms metadata and the full scene so DWG opens fast.
    assert order and order[0] == "meta"
    assert "scene" in order
    assert "check" in order
    assert admin_page.locator("[data-view-mode='native']").is_visible()

    # Interacting with the layer panel enters DWG without a modal.
    admin_page.locator("[data-layer='0'] [data-layer-visible]").click()
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    assert admin_page.locator(f"#doc-dwg-{doc_id} .dwg-embed__canvas").count() == 0
    assert admin_page.locator(f"#doc-dwg-{doc_id} .page-render-skeleton").count() == 1
    route = pending_overlay.get("route")
    assert route is not None
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(
            {
                "compatible": False,
                "layout": "Model",
                "crop": None,
                "hit2": 0,
                "reason": "not comparable",
            }
        ),
    )
    admin_page.wait_for_timeout(300)

    # The DWG chip also enters the inline mode.
    admin_page.locator("[data-view-mode='render']").click()
    admin_page.wait_for_timeout(200)
    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")

    # Clicking any document name in the set opens Render, not DWG.
    admin_page.evaluate(
        """() => {
          window.__opened = null;
          const original = window.DDSApp.openDocumentTab;
          window.DDSApp.openDocumentTab = function (id, name, page, options) {
            window.__opened = {id: id, options: options || {}};
          };
          window.DDSApp.__restoreOpen = original;
        }"""
    )
    _open_rail_section(admin_page, "set")
    link = admin_page.locator(".doc-rail [data-preview-mode='dwg']").first
    assert link.count() == 1
    link.click()
    opened = admin_page.evaluate("window.__opened")
    assert opened and opened["options"].get("previewMode") == "render"
    admin_page.evaluate("window.DdsWorkspace.destroy('dwg-prefetch')")


def test_rail_keeps_layers_when_card_arrives_after_preview(admin_page: Page) -> None:
    """Regression: preview meta must not be lost while the card is loading."""
    doc_id = "dwg-race"
    scene = _scene()
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)

    def delayed_card(route) -> None:
        time.sleep(0.45)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(card))

    admin_page.route("**/api/documents/dwg-race/card", delayed_card)
    admin_page.route(
        "**/api/documents/dwg-race/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        "**/api/documents/dwg-race/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='0']", timeout=10000)
    assert admin_page.locator(".doc-rail__layer").count() == 1
    assert "Загружаем имена слоёв" not in admin_page.locator("[data-layers-body]").inner_text()


def test_layer_order_stays_stable_after_visibility_toggle(admin_page: Page) -> None:
    """Toggling a layer must not resort the rail alphabetically."""
    doc_id = "dwg-layer-order"
    scene = _scene()
    scene["layers"] = [
        {"name": "Zeta", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2},
        {
            "name": "Alpha",
            "color": "#ffffff",
            "visible": True,
            "plottable": True,
            "entity_count": 1,
        },
        {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2},
    ]
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='Zeta']")
    admin_page.wait_for_function(
        "id => { const p = window.DdsDwgPreview.get(id); return !!(p && p.scene); }",
        arg=doc_id,
    )

    def names() -> list[str]:
        return admin_page.locator(".doc-rail__layer .doc-rail__layer-name").all_inner_texts()

    before = names()
    # Layers are tied on z-order (only "0" has entities, all at draw_order 0).
    # The initial list is display order, top = frontmost.
    assert before == ["0", "Alpha", "Zeta"]

    admin_page.locator("[data-layer='Alpha'] [data-layer-visible]").click()
    admin_page.wait_for_timeout(150)
    assert names() == before
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_embedded_layer_drag_reorders_z_order(admin_page: Page) -> None:
    """The document rail is the embedded viewer's authoritative layer order."""
    doc_id = "dwg-layer-drag-inline"
    scene = _scene()
    scene["layers"] = [
        {"name": "Zeta", "color": "#ff0000", "visible": True, "plottable": True, "entity_count": 1},
        {
            "name": "Alpha",
            "color": "#00ff00",
            "visible": True,
            "plottable": True,
            "entity_count": 1,
        },
        {"name": "0", "color": "#0000ff", "visible": True, "plottable": True, "entity_count": 1},
    ]
    scene["entities"] = [
        {
            "handle": "z",
            "kind": "LINE",
            "layer": "Zeta",
            "color": "#ff0000",
            "draw_order": 20,
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [0, 0, 0, 100, 100, 0],
            "geometry": {"kind": "line", "points": [[0, 0], [100, 100]]},
        },
        {
            "handle": "a",
            "kind": "LINE",
            "layer": "Alpha",
            "color": "#00ff00",
            "draw_order": 10,
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [0, 0, 0, 100, 100, 0],
            "geometry": {"kind": "line", "points": [[100, 0], [0, 100]]},
        },
        {
            "handle": "0",
            "kind": "LINE",
            "layer": "0",
            "color": "#0000ff",
            "draw_order": 0,
            "space": "model",
            "layout": "Model",
            "block_path": [],
            "bbox": [0, 0, 0, 100, 100, 0],
            "geometry": {"kind": "line", "points": [[0, 50], [100, 50]]},
        },
    ]
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 3},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='Zeta']")

    def names() -> list[str]:
        return admin_page.locator(".doc-rail__layer .doc-rail__layer-name").all_inner_texts()

    assert names() == ["Zeta", "Alpha", "0"]
    handle = admin_page.locator("[data-layer='Zeta'] .doc-rail__layer-drag")
    target = admin_page.locator("[data-layer='Alpha']")
    hb = handle.bounding_box()
    tb = target.bounding_box()
    assert hb is not None and tb is not None
    admin_page.mouse.move(hb["x"] + 5, hb["y"] + hb["height"] / 2)
    admin_page.mouse.down()
    admin_page.wait_for_timeout(200)
    admin_page.mouse.move(hb["x"] + 5, tb["y"] + tb["height"] * 0.9, steps=8)
    admin_page.wait_for_timeout(300)
    assert admin_page.locator(".doc-rail__layer-drop").count() == 1
    live = admin_page.evaluate(
        """id => {
            const p = window.DdsDwgPreview.get(id);
            return {preview: p.previewOrder, cache: !!p.dragLayerCache};
        }""",
        doc_id,
    )
    assert live["preview"] and live["cache"], live
    admin_page.mouse.up()
    admin_page.wait_for_timeout(500)
    assert names() == ["Alpha", "Zeta", "0"]

    # Leaving the rail cancels a second drag and keeps the committed order.
    handle = admin_page.locator("[data-layer='Zeta'] .doc-rail__layer-drag")
    hb = handle.bounding_box()
    assert hb is not None
    admin_page.mouse.move(hb["x"] + 5, hb["y"] + hb["height"] / 2)
    admin_page.mouse.down()
    admin_page.wait_for_timeout(150)
    admin_page.mouse.move(900, 500, steps=8)
    admin_page.wait_for_timeout(250)
    assert admin_page.locator(".doc-rail__layer-drop").count() == 0
    admin_page.mouse.up()
    admin_page.wait_for_timeout(300)
    assert names() == ["Alpha", "Zeta", "0"]
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_layer_toggle_preserves_user_view(admin_page: Page) -> None:
    """Layer visibility must not re-fit an already open DWG."""
    doc_id = "dwg-view-preserve"
    scene = _scene()
    scene["layers"] = [
        {"name": "Zeta", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2},
        {
            "name": "Alpha",
            "color": "#ffffff",
            "visible": True,
            "plottable": True,
            "entity_count": 1,
        },
        {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2},
    ]
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    _open_rail_section(admin_page, "layers")
    admin_page.wait_for_selector("[data-layer='Alpha']")
    admin_page.wait_for_function(
        "id => { const p = window.DdsDwgPreview.get(id); return p && p.scene; }",
        arg=doc_id,
    )
    before = admin_page.evaluate(
        "id => { const p = window.DdsDwgPreview.get(id); p.zoom(1.7, 120, 90); "
        "return {scale: p.view.scale, ox: p.view.ox, oy: p.view.oy}; }",
        doc_id,
    )
    admin_page.locator("[data-layer='Alpha'] [data-layer-visible]").click()
    admin_page.wait_for_timeout(200)
    after = admin_page.evaluate(
        "id => { const p = window.DdsDwgPreview.get(id); "
        "return {scale: p.view.scale, ox: p.view.ox, oy: p.view.oy}; }",
        doc_id,
    )
    assert after == before
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_paper_preview_white_sheet_and_hidden_viewport(admin_page: Page) -> None:
    """Paper mode gets a white sheet; VIEWPORT borders are not drawn."""
    doc_id = "dwg-paper-inline"
    scene = _paper_scene()
    # Put the viewport border inside the paper frame; if it is drawn it
    # produces a dark rectangle inside the white sheet.
    viewport = scene["entities"][0]
    viewport["bbox"] = [20, 20, 0, 80, 80, 0]
    viewport["geometry"] = {
        "kind": "rect",
        "points": [[20, 20], [80, 80]],
        "closed": True,
    }
    meta = {
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"], "Лист0": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 4},
    }
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/dwg/scene?layout=**",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])")
    admin_page.wait_for_function(
        """id => {
          const p = window.DdsDwgPreview.get(id);
          if (!p || !p.scene) return false;
          if (p.layout !== 'Лист0') { p.setLayout('Лист0'); return false; }
          return true;
        }""",
        arg=doc_id,
    )
    admin_page.wait_for_timeout(200)
    sample = admin_page.evaluate(
        """id => {
          const p = window.DdsDwgPreview.get(id);
          const point = p._screen([50, 20]);
          const dpr = window.devicePixelRatio || 1;
          const data = p.ctx.getImageData(
            Math.round(point[0] * dpr), Math.round(point[1] * dpr), 1, 1
          ).data;
          return {pixel: Array.from(data), layout: p.layout};
        }""",
        doc_id,
    )
    assert sample["layout"] == "Лист0"
    assert sample["pixel"][:3] == [255, 255, 255]
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_influence_panel_collapses_to_headers(admin_page: Page) -> None:
    doc_id = "dwg-influence"
    card = _dwg_card(doc_id)
    card["family"]["as"] = [
        {
            "doc_id": "as-1",
            "file_path": "TDM/AS-1.pdf",
            "family_key": "AS-1",
            "revision": 1,
        }
    ]
    card["family"]["fd"] = [
        {
            "doc_id": "fd-1",
            "file_path": "TDM/FD-1.pdf",
            "family_key": "FD-1",
            "revision": 1,
        }
    ]
    card["family"]["tqr"] = [
        {
            "doc_id": "tqr-1",
            "file_path": "TDM/TQR-1.pdf",
            "tqr_code": "TQR-1",
            "source": "registry",
        }
    ]
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.DWG"],
    )
    panel = admin_page.locator(f"#doc-card-{doc_id} .doc-card__influence")
    panel.wait_for()
    assert panel.locator(".doc-card__influence-title").inner_text() == "Влияющие документы"
    for section in ("set", "tags", "layers"):
        rail_section = admin_page.locator(f"[data-rail-section='{section}']")
        assert rail_section.evaluate("el => el.classList.contains('is-open')") is False
    head = panel.locator("[data-influence-toggle]")
    assert head.get_attribute("aria-expanded") == "false"
    assert panel.locator(".doc-card__relations-grid").is_visible() is False
    assert panel.locator(".doc-card__relations-summary").is_visible()
    summary = panel.locator(".doc-card__relations-summary").inner_text()
    assert "Авторский надзор (AS)" in summary
    assert "Полевое проектирование (FD)" in summary
    assert "TQR по документу" in summary
    assert "1" in summary
    head.click()
    admin_page.wait_for_timeout(100)
    assert head.get_attribute("aria-expanded") == "true"
    assert panel.locator(".doc-card__relations-grid").is_visible()
    head.click()
    admin_page.wait_for_timeout(100)
    assert head.get_attribute("aria-expanded") == "false"
    assert panel.locator(".doc-card__relations-grid").is_visible() is False
    admin_page.evaluate(f"window.DdsWorkspace.destroy('{doc_id}')")


def test_document_editable_rail_lists_archive_entries(admin_page: Page) -> None:
    """A native archive shows a rail section with entries and DWG marker."""
    doc_id = "dwg-archive"
    scene = _scene()
    meta = {
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "layout_extents": {"Model": scene["extents"]},
        "file_sha256": scene["file_sha256"],
        "extractor_version": 70,
        "stats": {"entities": 2},
    }
    card = _dwg_card(doc_id)
    card["document"]["native_file_path"] = "TDM/1800-0000-270-DIA-013-2_NATIVE.zip"
    card["document"]["native_file_name"] = "1800-0000-270-DIA-013-2_NATIVE.zip"
    card["document"]["native_extension"] = ".zip"
    admin_page.route(
        "**/api/documents/dwg-archive/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/dwg-archive/dwg/meta",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        "**/api/documents/dwg-archive/dwg/scene?layout=Model*",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(scene)),
    )
    admin_page.route(
        "**/api/documents/dwg-archive/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 7,
                            "doc_id": doc_id,
                            "file_path": "TDM/1800-0000-270-DIA-013-2_NATIVE.zip",
                            "file_name": "1800-0000-270-DIA-013-2_NATIVE.zip",
                            "extension": ".zip",
                            "role": "archive",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-archive/editable/archives/7/entries",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "available": True,
                    "count": 3,
                    "entries": [
                        {"path": "01.dwg", "kind": "dwg", "size": 10},
                        {"path": "02.pdf", "kind": "pdf", "size": 20},
                        {"path": "readme.txt", "kind": "file", "size": 5},
                    ],
                }
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'dwg'})",
        [doc_id, "1800-0000-270-DIA-013-2_NATIVE.zip"],
    )
    admin_page.wait_for_selector(f"#doc-dwg-{doc_id}:not([hidden])", timeout=15000)
    section = admin_page.locator("[data-rail-section='editable']")
    section.locator(".doc-rail__head").click()
    admin_page.wait_for_selector("[data-editable-archive]", timeout=10000)
    section.locator("[data-archive-toggle]").click()
    admin_page.wait_for_selector("[data-editable-key]", timeout=10000)
    assert section.locator(".doc-rail__count").inner_text() == "1"
    assert section.locator("[data-editable-key]").count() == 3


def test_native_office_tab_renders_html(admin_page: Page) -> None:
    """DOCX/XLSX native preview appears in the Native tab."""
    doc_id = "native-office"
    card = _dwg_card(doc_id)
    card["document"]["native_file_path"] = "TDM/native.docx"
    card["document"]["native_file_name"] = "native.docx"
    card["document"]["native_extension"] = ".docx"
    admin_page.route(
        "**/api/documents/native-office/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/native-office/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 5,
                            "doc_id": doc_id,
                            "file_path": "TDM/native.docx",
                            "file_name": "native.docx",
                            "extension": ".docx",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-office/editable/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_html",
                    "provider": "mammoth-docx",
                    "html": "<p>Офисный документ</p>",
                    "sheets": [],
                    "warnings": [],
                }
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "native.docx"],
    )
    admin_page.wait_for_selector("[data-view-mode='native']:not([hidden])", timeout=10000)
    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(f"#doc-native-{doc_id}:not([hidden])", timeout=10000)
    admin_page.wait_for_function(
        "id => document.getElementById('doc-native-' + id)?.innerText.includes('Офисный документ')",
        arg=doc_id,
        timeout=10000,
    )


def test_native_archive_entry_uses_libreoffice_pdf(admin_page: Page) -> None:
    """A DOCX selected inside an archive must render as the LibreOffice PDF."""
    doc_id = "native-archive"
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "doc_id": doc_id,
                    "file_path": "TDM/archive.pdf",
                    "file_size": 1000,
                    "page_count": 163,
                    "last_modified": "",
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 7,
                            "doc_id": doc_id,
                            "file_path": "TDM/set.7z",
                            "file_name": "set.7z",
                            "extension": ".7z",
                            "role": "archive",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/archives/7/entries",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "available": True,
                    "count": 1,
                    "entries": [{"path": "docs/a.docx", "size": 10, "kind": "file"}],
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/archives/7/entries/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_pdf",
                    "provider": "libreoffice",
                    "page_count": 3,
                    "pages": [
                        {
                            "page": index,
                            "url": "data:image/png;base64,"
                            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                        }
                        for index in range(3)
                    ],
                    "pdf_url": f"/api/documents/{doc_id}/editable/archives/7/entries/preview.pdf?path=docs%2Fa.docx",
                    "warnings": [],
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/pages/0/render*",
        lambda r: r.fulfill(
            status=200,
            content_type="image/png",
            body=(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
                b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
                b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00"
                b"\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "archive.pdf"],
    )
    admin_page.wait_for_selector("[data-doc-page-count]", timeout=10000)
    _open_rail_section(admin_page, "editable")
    admin_page.locator("[data-archive-toggle]").click()
    admin_page.wait_for_selector("[data-editable-key^='entry:']")
    admin_page.locator("[data-editable-key^='entry:']").first.click()
    native_button = admin_page.locator("[data-view-mode='native']")
    native_button.wait_for(state="visible", timeout=10000)
    assert native_button.inner_text().strip() == "DOCX"
    native_button.click()
    admin_page.wait_for_selector(f"#doc-native-{doc_id} .native-office-pdf__page", timeout=10000)
    viewer = admin_page.evaluate(
        """id => {
            const surface = document.getElementById('doc-native-' + id);
            return {
                pages: surface.querySelectorAll('.native-office-pdf__page').length,
                count: document.querySelector('[data-doc-page-count]')?.textContent,
        visible: [...surface.querySelectorAll('.native-office-pdf__page')]
                    .filter((page) => !!(page.offsetWidth || page.offsetHeight)).length,
                total: document.querySelector('[data-office-page-total]')?.textContent,
                navDisplay: getComputedStyle(document.querySelector('.doc-nav-controls')).display,
                checks: getComputedStyle(document.querySelector('.doc-nav-checks')).display,
                toolbar: !!document.querySelector('.doc-nav .native-office-pdf__toolbar'),
                office: surface.classList.contains('is-office-pdf'),
                background: getComputedStyle(surface).backgroundColor,
            };
        }""",
        doc_id,
    )
    assert viewer["pages"] == 3
    assert viewer["visible"] == 1, "Office pages must not be glued together"
    assert viewer["total"] == "3"
    assert viewer["navDisplay"] == "flex"
    assert viewer["checks"] == "none"
    assert viewer["toolbar"] is True
    assert viewer["count"] == "3"
    assert viewer["office"] is True
    assert viewer["background"] not in ("rgb(255, 255, 255)", "rgba(0, 0, 0, 0)")

    boundary = admin_page.evaluate(
        """id => {
            const surface = document.getElementById('doc-native-' + id);
            const viewport = surface.querySelector('.native-office-pdf__viewport');
            const page = surface.querySelector('.native-office-pdf__page:not([hidden])');
            const s = surface.getBoundingClientRect();
            const v = viewport.getBoundingClientRect();
            const p = page.getBoundingClientRect();
            return {
                surfaceW: s.width, surfaceH: s.height,
                viewportW: v.width, viewportH: v.height,
                pageW: p.width,
                overflow: getComputedStyle(surface).overflow,
                maxWidth: getComputedStyle(viewport).maxWidth,
                viewportHeight: getComputedStyle(viewport).height,
            };
        }""",
        doc_id,
    )
    assert abs(boundary["surfaceW"] - boundary["viewportW"]) <= 1, boundary
    assert abs(boundary["surfaceH"] - boundary["viewportH"]) <= 1, boundary
    assert boundary["overflow"] == "hidden", boundary
    assert boundary["maxWidth"] == "none", boundary
    assert abs(boundary["pageW"] - boundary["viewportW"]) <= 2, boundary

    admin_page.locator("[data-office-page='next']").click()
    admin_page.wait_for_timeout(200)
    assert admin_page.locator(".native-office-pdf__page-input").input_value() == "2"
    assert admin_page.locator(".native-office-pdf__page:not([hidden])").count() == 1
    office_toolbar = admin_page.locator(".doc-nav .native-office-pdf__toolbar")
    assert office_toolbar.locator("[data-office-page='first']").count() == 1
    assert office_toolbar.locator("[data-office-page='last']").count() == 1
    assert office_toolbar.locator("[data-office-zoom='reset']").count() == 1
    before_width = admin_page.locator(".native-office-pdf__page:not([hidden])").evaluate(
        "image => image.style.width"
    )
    admin_page.locator("[data-office-zoom='in']").click()
    admin_page.wait_for_timeout(200)
    after_width = admin_page.locator(".native-office-pdf__page:not([hidden])").evaluate(
        "image => image.style.width"
    )
    assert after_width != before_width

    # Wheel zoom and drag pan are part of the Office viewport contract.
    office_geometry = _viewer_toolbar_geometry(admin_page, doc_id)
    assert office_geometry and office_geometry["outerBorder"] != "0px", office_geometry
    assert office_geometry["toolbarBorder"] == "0px", office_geometry
    assert office_geometry["checks"] is None, office_geometry
    assert office_geometry["zoom"]["left"] > office_geometry["pager"]["left"], office_geometry
    assert office_geometry["tools"] is None, office_geometry
    viewport = admin_page.locator(".native-office-pdf__viewport")
    box = viewport.bounding_box()
    assert box is not None
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.wheel(0, -120)
    admin_page.wait_for_timeout(200)
    wheel_width = admin_page.locator(".native-office-pdf__page:not([hidden])").evaluate(
        "image => image.style.width"
    )
    assert wheel_width != after_width
    pan_style = admin_page.evaluate(
        """() => {
            const v = document.querySelector('.native-office-pdf__viewport');
            const s = document.querySelector('.native-office-pdf__stage');
            return {overflow: getComputedStyle(v).overflow,
                    transform: s ? s.style.transform : ''};
        }"""
    )
    assert pan_style["overflow"] == "hidden"
    before_transform = pan_style["transform"]
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin_page.mouse.down()
    admin_page.mouse.move(
        box["x"] + box["width"] / 2 - 40,
        box["y"] + box["height"] / 2 - 40,
        steps=4,
    )
    admin_page.mouse.up()
    admin_page.wait_for_timeout(150)
    after_transform = admin_page.locator(".native-office-pdf__stage").evaluate(
        "stage => stage.style.transform"
    )
    assert after_transform != before_transform
    office_state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'office')", doc_id)
    assert office_state and office_state["fitMode"] == "custom", office_state
    assert office_state["page"] == 1, office_state

    # Office state survives a round-trip through the PDF mode.
    admin_page.locator("[data-view-mode='render']").click()
    admin_page.wait_for_selector(f"#doc-page-input-{doc_id}", timeout=10000)
    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(".native-office-pdf__page:not([hidden])", timeout=10000)
    admin_page.wait_for_timeout(400)
    restored_office = admin_page.evaluate(
        """id => ({
            state: window.DdsViewerState.get(id, 'office'),
            page: document.querySelector('.native-office-pdf__page-input')?.value,
            transform: document.querySelector('.native-office-pdf__stage')?.style.transform,
        })""",
        doc_id,
    )
    assert restored_office["state"] == office_state, restored_office
    assert restored_office["page"] == "2", restored_office
    transform_values = [
        float(part)
        for part in restored_office["transform"]
        .replace("translate(", "")
        .replace(")", "")
        .replace("px", "")
        .split(",")
    ]
    assert abs(transform_values[0] - office_state["panX"]) < 0.01, restored_office
    assert abs(transform_values[1] - office_state["panY"]) < 0.01, restored_office

    # Page change keeps fit/zoom and resets pan.
    admin_page.locator("[data-office-page='next']").click()
    admin_page.wait_for_timeout(250)
    page_state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'office')", doc_id)
    assert page_state["page"] == 2, page_state
    assert page_state["panX"] == 0 and page_state["panY"] == 0, page_state
    assert abs(page_state["zoom"] - office_state["zoom"]) < 0.01, page_state
    assert page_state["fitMode"] == office_state["fitMode"], page_state


def test_native_doc_preview_has_no_download_chrome(admin_page: Page) -> None:
    """DOC opens as a page image without the old download toolbar."""
    doc_id = "native-doc"
    card = _dwg_card(doc_id)
    card["document"]["native_file_path"] = "TDM/legacy.doc"
    card["document"]["native_file_name"] = "legacy.doc"
    card["document"]["native_extension"] = ".doc"
    admin_page.route(
        "**/api/documents/native-doc/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/native-doc/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 6,
                            "doc_id": doc_id,
                            "file_path": "TDM/legacy.doc",
                            "file_name": "legacy.doc",
                            "extension": ".doc",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-doc/editable/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_pdf",
                    "provider": "libreoffice",
                    "page_count": 1,
                    "pages": [
                        {
                            "page": 0,
                            "url": "data:image/png;base64,"
                            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                        }
                    ],
                    "pdf_url": "/api/documents/native-doc/editable/preview.pdf?file_id=6",
                    "warnings": [],
                }
            ),
        ),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "legacy.doc"],
    )
    native_button = admin_page.locator("[data-view-mode='native']")
    native_button.wait_for(state="visible", timeout=10000)
    assert native_button.inner_text().strip() == "DOC"
    native_button.click()
    admin_page.wait_for_selector(
        "#doc-native-" + doc_id + " .native-office-pdf__page", timeout=10000
    )
    state = admin_page.evaluate(
        """id => {
            const surface = document.getElementById('doc-native-' + id);
            const page = surface.querySelector('.native-office-pdf__page');
            const style = window.getComputedStyle(surface);
            return {
                padding: style.padding,
                pager: !!document.querySelector('.doc-nav .native-office-pdf__toolbar'),
                download: !!surface.querySelector('a[download], .native-office-pdf__download'),
                pageBorder: window.getComputedStyle(page).borderTopWidth,
            };
        }""",
        doc_id,
    )
    assert state == {
        "padding": "0px",
        "pager": True,
        "download": False,
        "pageBorder": "0px",
    }


def test_native_office_pdf_vector_viewport(admin_page: Page) -> None:
    """Office PDF via LibreOffice uses the shared PDF.js viewport."""
    doc_id = "native-vector"
    pdf_path = (
        Path(__file__).resolve().parents[2] / "testdata/stage7-red/АР-01-2026_Тестовая записка.pdf"
    )
    pdf_bytes = pdf_path.read_bytes()
    card = _dwg_card(doc_id)
    card["document"]["native_file_path"] = "TDM/vector.docx"
    card["document"]["native_file_name"] = "vector.docx"
    card["document"]["native_extension"] = ".docx"
    admin_page.route(
        "**/api/documents/native-vector/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/native-vector/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 6,
                            "doc_id": doc_id,
                            "file_path": "TDM/vector.docx",
                            "file_name": "vector.docx",
                            "extension": ".docx",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-vector/editable/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_pdf",
                    "provider": "libreoffice",
                    "page_count": 2,
                    "pages": [],
                    "pdf_url": "/api/documents/native-vector/editable/preview.pdf?file_id=6",
                    "warnings": [],
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-vector/editable/preview.pdf*",
        lambda r: r.fulfill(status=200, content_type="application/pdf", body=pdf_bytes),
    )
    admin_page.evaluate("window.DDS_VECTOR_VIEWPORT = true")
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'native'})",
        [doc_id, "vector.docx"],
    )
    admin_page.wait_for_selector(
        "#doc-native-native-vector .native-office-pdf__viewport.page-render-container canvas",
        timeout=20000,
    )
    admin_page.wait_for_selector(
        "#doc-native-native-vector .dds-pdf-text-layer span", timeout=20000
    )
    assert "2" in admin_page.locator(".doc-nav .native-office-pdf__toolbar").inner_text()
    selected = admin_page.evaluate(
        """() => {
            const span = document.querySelector('#doc-native-native-vector .dds-pdf-text-layer span');
            if (!span) return '';
            const r = document.createRange();
            r.selectNodeContents(span);
            const s = window.getSelection();
            s.removeAllRanges();
            s.addRange(r);
            return s.toString();
        }"""
    )
    assert selected.strip(), "Office PDF text layer must be selectable"
    admin_page.locator('.doc-nav [data-office-page="next"]').click()
    admin_page.wait_for_timeout(500)
    assert admin_page.locator(".native-office-pdf__page-input").input_value() == "2"
    admin_page.locator('.doc-nav [data-office-zoom="in"]').click()
    admin_page.wait_for_timeout(400)
    state = admin_page.evaluate("id => window.DdsViewerState.get(id, 'office')", doc_id)
    assert state and state["fitMode"] == "custom", state
    assert state["page"] == 1, state
    assert admin_page.locator(".native-office-pdf__page-input").input_value() == "2"


def test_native_office_pdf_vector_falls_back_to_images(admin_page: Page) -> None:
    """A PDF.js failure in Office mode falls back to the existing page images."""
    doc_id = "native-vector-fallback"
    card = _dwg_card(doc_id)
    card["document"]["native_file_path"] = "TDM/fallback.docx"
    card["document"]["native_file_name"] = "fallback.docx"
    card["document"]["native_extension"] = ".docx"
    admin_page.route(
        "**/api/documents/native-vector-fallback/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        "**/api/documents/native-vector-fallback/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 6,
                            "doc_id": doc_id,
                            "file_path": "TDM/fallback.docx",
                            "file_name": "fallback.docx",
                            "extension": ".docx",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-vector-fallback/editable/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_pdf",
                    "provider": "libreoffice",
                    "page_count": 1,
                    "pages": [
                        {
                            "page": 0,
                            "url": "data:image/png;base64,"
                            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                        }
                    ],
                    "pdf_url": "/api/documents/native-vector-fallback/editable/preview.pdf?file_id=6",
                    "warnings": [],
                }
            ),
        ),
    )
    admin_page.route(
        "**/api/documents/native-vector-fallback/editable/preview.pdf*",
        lambda r: r.fulfill(status=500, content_type="application/json", body="{}"),
    )
    admin_page.evaluate("window.DDS_VECTOR_VIEWPORT = true")
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'native'})",
        [doc_id, "fallback.docx"],
    )
    admin_page.wait_for_selector(
        "#doc-native-native-vector-fallback img.native-office-pdf__page",
        timeout=20000,
    )


def test_native_office_pdf_requests_high_resolution_on_zoom(admin_page: Page) -> None:
    """Zooming Office pages must request sharper page images, not only CSS scale."""
    doc_id = "native-hires"
    card = _dwg_card(doc_id)
    admin_page.route(
        f"**/api/documents/{doc_id}/card",
        lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(card)),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/files",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "files": [
                        {
                            "id": 11,
                            "doc_id": doc_id,
                            "file_path": "TDM/a.docx",
                            "file_name": "a.docx",
                            "extension": ".docx",
                            "role": "primary_native",
                            "variant": "",
                            "is_primary": True,
                            "file_size": 10,
                            "match_kind": "exact",
                            "confidence": 0.99,
                            "updated_at": "",
                        }
                    ]
                }
            ),
        ),
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/editable/preview*",
        lambda r: r.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "kind": "office_pdf",
                    "provider": "libreoffice",
                    "page_count": 1,
                    "pages": [{"page": 0, "url": f"/api/documents/{doc_id}/office-page/0.png"}],
                    "pdf_url": "",
                    "warnings": [],
                }
            ),
        ),
    )
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00"
        b"\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    admin_page.route(
        f"**/api/documents/{doc_id}/office-page/0.png*",
        lambda r: r.fulfill(status=200, content_type="image/png", body=png),
    )
    admin_page.evaluate(
        "([id, name]) => window.DDSApp.openDocumentTab(id, name, 0, {previewMode: 'render'})",
        [doc_id, "hires.docx"],
    )
    admin_page.locator("[data-view-mode='native']").click()
    admin_page.wait_for_selector(".native-office-pdf__page", timeout=10000)
    image_src = admin_page.locator(".native-office-pdf__page").get_attribute("src") or ""
    assert "dpi=" not in image_src
    admin_page.locator("[data-office-zoom='in']").click()
    admin_page.wait_for_timeout(500)
    image_src = admin_page.locator(".native-office-pdf__page").get_attribute("src") or ""
    assert "dpi=200" in image_src, image_src


def test_overlay_button_is_disabled_without_pdf(admin_page: Page) -> None:
    """R-UI-10: без PDF кнопка наложения disabled."""
    state = admin_page.evaluate(
        """() => {
            const host = document.createElement('div');
            host.id = 'overlay-no-pdf-host';
            document.body.appendChild(host);
            const preview = window.DdsDwgPreview.mount(
                host, 'overlay-no-pdf', 'no-pdf.dwg', {}
            );
            preview.meta = {layouts: []};
            const nav = document.createElement('div');
            nav.className = 'doc-nav';
            host.appendChild(nav);
            preview.renderToolbar(nav);
            const button = nav.querySelector('[data-dwg-toolbar="overlay"]');
            const result = {
                exists: !!button,
                disabled: button ? button.disabled : false,
                title: button ? button.title : ''
            };
            preview.destroy();
            host.remove();
            return result;
        }"""
    )
    assert state["exists"] is True
    assert state["disabled"] is True
