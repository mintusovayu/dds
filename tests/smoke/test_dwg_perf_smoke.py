"""Opt-in microbenchmarks for the DWG renderer (DDS_PERF=1)."""

from __future__ import annotations

import os

import pytest
from playwright.sync_api import Page


def _scene(count: int) -> dict:
    entities = []
    for index in range(count):
        x = float((index * 37) % 900)
        y = float((index * 53) % 600)
        entities.append(
            {
                "handle": f"h{index}",
                "kind": "LINE",
                "layer": "0",
                "color": "#ffffff",
                "space": "model",
                "layout": "Model",
                "bbox": [x, y, 0, x + 5, y + 5, 0],
                "geometry": {
                    "kind": "line",
                    "points": [[x, y], [x + 5, y + 5]],
                },
            }
        )
    return {
        "scene_format_version": 3,
        "extractor_version": 56,
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "layouts": [{"name": "Model", "kind": "model"}],
        "layers": [
            {
                "name": "0",
                "color": "#ffffff",
                "visible": True,
                "plottable": True,
                "entity_count": count,
            }
        ],
        "entities": entities,
        "extents": [0, 0, 0, 1000, 700, 0],
        "stats": {"entities": count},
    }


@pytest.mark.skipif(os.environ.get("DDS_PERF") != "1", reason="set DDS_PERF=1")
def test_hatch_cache_repeated_draw(admin_page: Page) -> None:
    elapsed = admin_page.evaluate(
        """() => {
          const canvas = document.createElement('canvas');
          canvas.width = 800;
          canvas.height = 600;
          const ctx = canvas.getContext('2d');
          const loops = [[[10, 10], [90, 10], [90, 90], [10, 90]]];
          const pattern = {
            name: 'ANSI31', scale: 1, color: '#ffffff',
            lines: [{angle: Math.PI / 4, base: [0, 0], offset: [0, 5], dashes: []}]
          };
          const bbox = [10, 10, 0, 90, 90, 0];
          const screen = (point) => [point[0] * 8, point[1] * 8];
          const started = performance.now();
          for (let index = 0; index < 100; index += 1) {
            window.DDSDwgHatch.draw(ctx, loops, pattern, '#ffffff', bbox, 8, screen);
          }
          return performance.now() - started;
        }"""
    )
    print(f"hatch_100_ms={elapsed:.2f}")
    assert elapsed < 1500, elapsed


@pytest.mark.skipif(os.environ.get("DDS_PERF") != "1", reason="set DDS_PERF=1")
def test_scene_20k_static_and_pan(admin_page: Page) -> None:
    import json

    scene = _scene(20_000)
    meta = {
        "doc_id": "dwg-perf-20k",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {"entities": 20_000},
    }
    admin_page.route(
        "**/api/documents/dwg-perf-20k/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-perf-20k/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.evaluate("window.DwgViewer.open('dwg-perf-20k', 'perf.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    for _ in range(100):
        if admin_page.evaluate("Boolean(window.DDSDwgPerf && window.DDSDwgPerf.staticCount > 0)"):
            break
        admin_page.wait_for_timeout(50)
    else:
        raise AssertionError("scene did not render")
    initial = admin_page.evaluate("window.DDSDwgPerf")
    print(f"static_20k_ms={initial['staticMs']:.2f} draw_ms={initial['drawMs']:.2f}")
    before = initial["staticCount"]
    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box
    admin_page.mouse.move(box["x"] + 400, box["y"] + 300)
    admin_page.mouse.down()
    admin_page.mouse.move(box["x"] + 520, box["y"] + 360)
    admin_page.mouse.up()
    admin_page.wait_for_timeout(120)
    after = admin_page.evaluate("window.DDSDwgPerf")
    print(f"pan_static_delta={after['staticCount'] - before} draw_ms={after['drawMs']:.2f}")
    assert after["staticCount"] == before
    assert after["drawMs"] < 2500


@pytest.mark.skipif(os.environ.get("DDS_PERF") != "1", reason="set DDS_PERF=1")
def test_zoom_frame_smoothness_20k(admin_page: Page) -> None:
    import json

    scene = _scene(20_000)
    meta = {
        "doc_id": "dwg-zoom-perf",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": {"entities": 20_000},
    }
    admin_page.route(
        "**/api/documents/dwg-zoom-perf/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-zoom-perf/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-zoom-perf/dwg/tiles/**",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )

    admin_page.evaluate("window.DwgViewer.open('dwg-zoom-perf', 'zoom-perf.dwg')")
    admin_page.wait_for_selector(".dwg-viewer__canvas")
    for _ in range(100):
        if admin_page.evaluate("Boolean(window.DDSDwgPerf && window.DDSDwgPerf.staticCount > 0)"):
            break
        admin_page.wait_for_timeout(50)
    else:
        raise AssertionError("scene did not render")

    admin_page.evaluate(
        """() => {
          window.__zoomFrames = [];
          window.__zoomStop = false;
          let last = performance.now();
          function tick(now) {
            if (window.__zoomStop) return;
            window.__zoomFrames.push(now - last);
            last = now;
            window.requestAnimationFrame(tick);
          }
          window.requestAnimationFrame(tick);
        }"""
    )
    box = admin_page.locator(".dwg-viewer__canvas").bounding_box()
    assert box
    admin_page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(8):
        admin_page.mouse.wheel(0, -60)
        admin_page.wait_for_timeout(60)
    admin_page.wait_for_timeout(900)
    frames = admin_page.evaluate(
        """() => {
          window.__zoomStop = true;
          const values = window.__zoomFrames.slice().sort(function (a, b) { return a - b; });
          return {
            count: values.length,
            p95: values.length ? values[Math.floor(values.length * 0.95)] : 0,
            max: values.length ? values[values.length - 1] : 0,
            drawMs: window.DDSDwgPerf ? window.DDSDwgPerf.drawMs : 0,
            staticMs: window.DDSDwgPerf ? window.DDSDwgPerf.staticMs : 0
          };
        }"""
    )
    print(
        "zoom_frames={count} p95={p95:.2f} max={max:.2f} draw_ms={drawMs:.2f} static_ms={staticMs:.2f}".format(
            **frames
        )
    )
    assert frames["count"] > 5
    assert frames["max"] < 2000
    assert frames["drawMs"] < 3000
