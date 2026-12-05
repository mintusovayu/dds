"""Smoke: read-only DWG viewer UI with a mocked scene API."""

from __future__ import annotations

import json

from playwright.sync_api import Page


def _scene() -> dict:
    return {
        "scene_format_version": 3,
        "extractor_version": 41,
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2},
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
        "extractor_version": 41,
        "file_sha256": "b" * 64,
        "acad_version": "AC1032",
        "layouts": [
            {"name": "Model", "kind": "model"},
            {"name": "Лист0", "kind": "paper"},
        ],
        "layers": [
            {"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 4},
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
    changed = sum(1 for pixel in diff.getdata() if max(pixel) > 0)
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
        handle="1", kind="TEXT", layer="0", color="#ffffff", space="model",
        layout="Model", block_path=(), bbox=(10.0, 10.0, 0.0, 70.0, 25.0, 0.0),
        geometry=DwgSceneGeometry("text", text="ГОСТ", anchor=(10.0, 10.0), height=12.0),
        font=DwgSceneFont(style="GOST type A"),
    )
    artifact = DwgSceneArtifact(
        scene_format_version=3, extractor_version=41, file_sha256="d" * 64,
        acad_version="AC1032", layouts=(DwgSceneLayout("Model", "model"),),
        layers=(DwgSceneLayer("0", "#ffffff", True, True, 1),),
        entities=(text,), extents=(0.0, 0.0, 0.0, 80.0, 30.0, 0.0), stats=(),
    )
    service = ShxTextService(ShxFontReader("assets/fonts/shx"), {"GOST": "azomix.shx"})
    return service(artifact).to_payload()


def test_dwg_shx_text_visual_regression(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    payload = _shx_scene()
    meta = {
        "doc_id": "dwg-shx", "file_sha256": "d" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": payload["layers"], "extents": payload["extents"], "stats": {},
    }
    admin_page.route(
        "**/api/documents/dwg-shx/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)),
    )
    admin_page.route(
        "**/api/documents/dwg-shx/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(payload)),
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
    changed = sum(1 for pixel in diff.getdata() if max(pixel) > 0)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01, f"screenshot diff too large: {changed}/{pixels}"


def _hatch_scene() -> dict:
    loops = [
        [[10, 10], [90, 10], [90, 90], [10, 90]],
        [[35, 35], [65, 35], [65, 65], [35, 65]],
    ]
    return {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "e" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}],
        "entities": [{
            "handle": "h:1", "kind": "HATCH", "layer": "0", "color": "#ffffff",
            "space": "model", "layout": "Model", "block_path": [],
            "bbox": [10, 10, 0, 90, 90, 0],
            "geometry": {"kind": "fill", "points": loops[0]},
            "fill_loops": loops,
            "hatch_loops": loops,
            "fill_pattern": {"name": "ANSI31", "color": "#1e293b", "lines": [
                {"angle": 0.785398, "base": [0, 0], "offset": [0, 5], "dashes": []}
            ]},
        }],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 1},
    }


def test_dwg_hatch_pattern_visual(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    payload = _hatch_scene()
    meta = {
        "doc_id": "dwg-hatch", "file_sha256": "e" * 64, "acad_version": "AC1032",
        "layouts": payload["layouts"], "layers": payload["layers"],
        "extents": payload["extents"], "stats": {},
    }
    admin_page.route("**/api/documents/dwg-hatch/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-hatch/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(payload)))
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
    changed = sum(1 for pixel in diff.getdata() if max(pixel) > 0)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01


def test_dwg_ctb_plot_style_visual(admin_page: Page, tmp_path) -> None:
    import os
    from pathlib import Path

    from PIL import Image, ImageChops

    scene = {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "f" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}],
        "entities": [
            {"handle": "1", "kind": "LINE", "layer": "0", "color": "#ffffff",
             "aci": 1, "space": "model", "layout": "Model", "block_path": [],
             "bbox": [10, 10, 0, 90, 90, 0],
             "geometry": {"kind": "line", "points": [[10, 10], [90, 90]]}, "lineweight": 0.1},
            {"handle": "2", "kind": "LINE", "layer": "0", "color": "#ffffff",
             "aci": 2, "space": "model", "layout": "Model", "block_path": [],
             "bbox": [10, 10, 0, 90, 90, 0],
             "geometry": {"kind": "line", "points": [[10, 90], [90, 10]]}, "lineweight": 0.1},
        ],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 2},
    }
    meta = {"doc_id": "dwg-ctb", "file_sha256": "f" * 64, "acad_version": "AC1032",
            "layouts": scene["layouts"], "layers": scene["layers"],
            "extents": scene["extents"], "stats": {}}
    styles = {"available": True, "name": "demo.ctb", "styles": [
        {"aci": 1, "color": [255, 0, 0], "lineweight": 0.5, "grayscale": False},
        {"aci": 2, "color": [0, 0, 255], "lineweight": 0.2, "grayscale": False},
    ]}
    admin_page.route("**/api/documents/dwg-ctb/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-ctb/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(scene)))
    admin_page.route("**/api/dwg/plotstyles",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(styles)))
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
    assert any(
        red > 150 and green < 100
        for red, green, _blue in current.getdata()
    ), "CTB ACI 1 must render as red"
    diff = ImageChops.difference(expected, current)
    changed = sum(1 for pixel in diff.getdata() if max(pixel) > 0)
    pixels = current.width * current.height
    assert pixels > 0
    assert changed / pixels < 0.01


def test_dwg_draw_order_keeps_z_order(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "a" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}],
        "entities": [
            {"handle": "red", "kind": "SOLID", "layer": "0", "color": "#ff0000",
             "draw_order": 0, "visible": True, "space": "model", "layout": "Model",
             "block_path": [], "bbox": [10, 10, 0, 90, 90, 0],
             "geometry": {"kind": "fill", "points": [[10, 10], [90, 10], [90, 90], [10, 90]]}},
            {"handle": "blue", "kind": "SOLID", "layer": "0", "color": "#0000ff",
             "draw_order": 1, "visible": True, "space": "model", "layout": "Model",
             "block_path": [], "bbox": [30, 30, 0, 70, 70, 0],
             "geometry": {"kind": "fill", "points": [[30, 30], [70, 30], [70, 70], [30, 70]]}},
        ],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 2},
    }
    meta = {"doc_id": "dwg-order", "file_sha256": "a" * 64, "acad_version": "AC1032",
            "layouts": scene["layouts"], "layers": scene["layers"],
            "extents": scene["extents"], "stats": {}}
    admin_page.route("**/api/documents/dwg-order/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-order/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(scene)))
    admin_page.evaluate("window.DwgViewer.open('dwg-order', 'order.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image
    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert("RGB")
    r, g, b = image.getpixel((image.width // 2, image.height // 2))
    assert b > 180 and r < 80, f"top entity should be blue, got {(r, g, b)}"


def test_dwg_inverted_wipeout_masks_inside(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "b" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 2}],
        "entities": [
            {"handle": "bg", "kind": "SOLID", "layer": "0", "color": "#ff0000",
             "draw_order": 0, "visible": True, "space": "model", "layout": "Model",
             "block_path": [], "bbox": [0, 0, 0, 100, 100, 0],
             "geometry": {"kind": "fill", "points": [[0, 0], [100, 0], [100, 100], [0, 100]]}},
            {"handle": "mask", "kind": "WIPEOUT", "layer": "0", "color": "#ffffff",
             "draw_order": 1, "visible": True, "space": "model", "layout": "Model",
             "block_path": [], "bbox": [30, 30, 0, 70, 70, 0],
             "geometry": {"kind": "wipeout_inverted", "points": [[30, 30], [70, 30], [70, 70], [30, 70]]}},
        ],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 2},
    }
    meta = {"doc_id": "dwg-inv", "file_sha256": "b" * 64, "acad_version": "AC1032",
            "layouts": scene["layouts"], "layers": scene["layers"],
            "extents": scene["extents"], "stats": {}}
    admin_page.route("**/api/documents/dwg-inv/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-inv/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(scene)))
    admin_page.evaluate("window.DwgViewer.open('dwg-inv', 'inv.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image
    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert("RGB")
    center = image.getpixel((image.width // 2, image.height // 2))
    corner = image.getpixel((image.width // 5, image.height // 5))
    # Inverted wipeout masks outside the boundary and leaves the inside visible.
    assert center[0] > 180 and center[1] < 80, center
    assert corner[0] < 80, corner


def test_dwg_complex_fill_with_hole(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "c" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}],
        "entities": [{
            "handle": "donut", "kind": "HATCH", "layer": "0", "color": "#ff0000",
            "draw_order": 0, "visible": True, "space": "model", "layout": "Model",
            "block_path": [], "bbox": [0, 0, 0, 100, 100, 0],
            "geometry": {"kind": "fill", "points": [[0, 0], [100, 0], [100, 100], [0, 100]]},
            "fill_loops": [
                [[0, 0], [100, 0], [100, 100], [0, 100]],
                [[40, 40], [60, 40], [60, 60], [40, 60]],
            ],
        }],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 1},
    }
    meta = {"doc_id": "dwg-donut", "file_sha256": "c" * 64, "acad_version": "AC1032",
            "layouts": scene["layouts"], "layers": scene["layers"],
            "extents": scene["extents"], "stats": {}}
    admin_page.route("**/api/documents/dwg-donut/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-donut/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(scene)))
    admin_page.evaluate("window.DwgViewer.open('dwg-donut', 'donut.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    admin_page.wait_for_timeout(500)
    from io import BytesIO

    from PIL import Image
    image = Image.open(BytesIO(admin_page.locator(".dwg-viewer__canvas").screenshot())).convert("RGB")
    center = image.getpixel((image.width // 2, image.height // 2))
    ring = image.getpixel((image.width // 3, image.height // 2))
    assert center[0] < 80, center
    assert ring[0] > 150 and ring[1] < 80, ring


def test_dwg_calibration_sets_coefficient(admin_page: Page) -> None:
    scene = {
        "scene_format_version": 3, "extractor_version": 41,
        "file_sha256": "d" * 64, "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [{"name": "0", "color": "#ffffff", "visible": True, "plottable": True, "entity_count": 1}],
        "entities": [{
            "handle": "line", "kind": "LINE", "layer": "0", "color": "#ffffff",
            "draw_order": 0, "visible": True, "space": "model", "layout": "Model",
            "block_path": [], "bbox": [0, 0, 0, 100, 0, 0],
            "geometry": {"kind": "line", "points": [[0, 0], [100, 0]]},
        }],
        "extents": [0, 0, 0, 100, 100, 0], "stats": {"entities": 1},
    }
    meta = {"doc_id": "dwg-cal", "file_sha256": "d" * 64, "acad_version": "AC1032",
            "layouts": scene["layouts"], "layers": scene["layers"],
            "extents": scene["extents"], "stats": {}}
    admin_page.route("**/api/documents/dwg-cal/dwg/meta",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(meta)))
    admin_page.route("**/api/documents/dwg-cal/dwg/scene?layout=Model*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(scene)))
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
