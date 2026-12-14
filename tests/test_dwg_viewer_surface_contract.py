"""Guardrails for user-visible DWG defects and the two viewer surfaces."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_known_dwg_defect_smoke_tests_exist() -> None:
    """User-reported regressions must stay covered on both surfaces."""
    smoke = _source("tests/smoke/test_dwg_viewer.py")
    required = [
        "test_paper_white_hatch_stays_visible",
        "test_dimension_text_is_drawn_after_wipeout",
        "test_embedded_paper_white_hatch_stays_visible",
        "test_embedded_dimension_text_is_drawn_after_wipeout",
        "test_dwg_layer_drag_reorders_and_cancels",
        "test_embedded_layer_drag_reorders_z_order",
        "test_native_archive_entry_uses_libreoffice_pdf",
    ]
    missing = [name for name in required if f"def {name}(" not in smoke]
    assert not missing, f"missing DWG regression smoke tests: {missing}"


def test_known_search_and_dimension_regressions_exist() -> None:
    """Earlier user-reported defects must keep their regression anchors."""
    assert "def test_search_snippet_highlights_query(" in _source(
        "tests/smoke/test_smoke_playwright.py"
    )
    assert "def test_terms_take_priority_and_preserve_original_terms(" in _source(
        "tests/test_snippet_builder.py"
    )
    dimension = _source("tests/dwg/test_scene_dimension_fallback.py")
    assert "def test_dimension_without_block_is_exploded_to_text_and_lines(" in dimension
    assert "def test_dimension_ticks_are_emitted_for_architectural_style(" in dimension


def test_archive_office_regressions_exist() -> None:
    unit = _source("tests/test_office_pdf_route.py")
    for name in (
        "test_archive_entry_uses_libreoffice_pdf",
        "test_archive_entry_page_renders_png",
    ):
        assert f"def {name}(" in unit, f"missing archive preview test: {name}"


def test_both_dwg_surfaces_keep_draw_and_layer_order_contracts() -> None:
    """A render fix must not land only in the standalone viewer."""
    standalone = _source("dds_web/static/js/dwg_viewer.js")
    embedded = _source("dds_web/static/js/dwg_preview.js")
    for source, name in ((standalone, "standalone"), (embedded, "embedded")):
        for marker in ("draw_order", "TEXT", "MTEXT", "ATTRIB", "layerOrder"):
            assert marker in source, f"{name} viewer lost {marker} contract"
    assert "_entityDrawOrder" in standalone
    assert "_buildLayerDragCache" in standalone
    assert "_initLayerOrder" in embedded
    assert "_buildLayerCache" in embedded


def test_layer_drag_handle_exists_in_both_dwg_surfaces() -> None:
    standalone = _source("dds_web/static/js/dwg_layers.js")
    rail = _source("dds_web/static/js/document_rail.js")
    standalone_css = _source("dds_web/static/css/dwg_viewer.css")
    rail_css = _source("dds_web/static/css/dwg_workspace.css")
    assert "dwg-viewer__layer-drag" in standalone
    assert "dwg-viewer__layer-drag" in standalone_css
    assert "doc-rail__layer-drag" in rail
    assert "doc-rail__layer-drag" in rail_css
    assert "dds:dwg-layer-order-preview" in rail


def test_native_office_pdf_pager_contract() -> None:
    preview = _source("dds_web/static/js/native_preview.js")
    workspace = _source("dds_web/static/js/document_workspace.js")
    css = _source("dds_web/static/css/dwg_workspace.css")
    for marker in (
        "data-office-page",
        "data-office-zoom",
        "native-office-pdf__toolbar",
        "native-office-pdf__viewport",
        "dds:native-page-count",
    ):
        assert marker in preview, f"native Office preview lost {marker}"
    assert "is-native-mode" in workspace
    assert ".tab-panel.is-native-mode .doc-nav-controls" in css
    assert "is-office-pdf" in css


def test_archive_office_preview_keeps_libreoffice_path() -> None:
    """Do not regress archive entries back to the native HTML/table renderer."""
    archive_routes = _source("dds_web/routers/document_archive_preview.py")
    assert "_prepare_office_pdf" in archive_routes
    assert "entries/preview.pdf" in archive_routes
    assert "entries/pages/" in archive_routes
    assert "_archive_office_pdf_payload" in archive_routes
