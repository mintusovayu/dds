"""Smoke: corpus interaction-audit helper against a mocked DWG scene."""

from __future__ import annotations

import json

from playwright.sync_api import Page
from tests.smoke.test_dwg_viewer import _scene
from tools.dwg_interaction_audit import _run_doc


def test_interaction_audit_helper_fit_zoom_pan_layers(admin_page: Page) -> None:
    scene = _scene()
    meta = {
        "doc_id": "dwg-audit-doc",
        "file_sha256": scene["file_sha256"],
        "acad_version": scene["acad_version"],
        "layouts": scene["layouts"],
        "layers": scene["layers"],
        "extents": scene["extents"],
        "stats": scene["stats"],
    }
    admin_page.route(
        "**/api/documents/dwg-audit-doc/dwg/meta",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(meta)
        ),
    )
    admin_page.route(
        "**/api/documents/dwg-audit-doc/dwg/scene?layout=Model*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(scene)
        ),
    )
    record = _run_doc(
        admin_page,
        {"doc_id": "dwg-audit-doc", "name": "audit.dwg"},
        timeout_ms=15000,
    )
    assert record["ok"], record
    assert record["canvas_ratio"] > 0
    assert record["layer_count"] >= 1
