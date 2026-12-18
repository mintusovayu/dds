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
        "test_embedded_dwg_unified_toolbar_preserves_tools",
        "test_fullscreen_dwg_toolbar_keeps_all_tools",
        "test_native_archive_entry_uses_libreoffice_pdf",
        "test_native_office_pdf_requests_high_resolution_on_zoom",
        "test_toolbar_switches_between_pdf_and_dwg",
        "test_native_office_pdf_vector_viewport",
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
    assert ".tab-panel.is-native-mode .doc-nav-checks" in css
    assert "is-office-pdf" in css
    assert "setFit" in preview
    assert "setZoomAt" in preview
    assert "pointerdown" in preview
    assert "wheel" in preview
    assert "scheduleHighResolution" in preview
    assert "dpi=" in preview
    assert "applyPan" in preview
    assert "overflow: hidden" in css
    assert "max-width: 1100px" not in css
    assert "100vh - 330px" not in css
    assert ".doc-native-surface.is-office-pdf" in css


def test_shared_viewer_toolbar_contract() -> None:
    """All three viewers share one toolbar host and control vocabulary."""
    pdf = _source("dds_web/static/js/document.js")
    native = _source("dds_web/static/js/native_preview.js")
    dwg = _source("dds_web/static/js/dwg_preview.js")
    workspace = _source("dds_web/static/js/document_workspace.js")
    css = _source("dds_web/static/css/dwg_workspace.css")
    for source, name in ((pdf, "pdf"), (native, "native"), (dwg, "dwg")):
        for marker in ("viewer-toolbar", "doc-pager", "doc-zoom-controls", "doc-nav-btn"):
            assert marker in source, f"{name} viewer lost shared toolbar marker {marker}"
    assert "fit-width" in pdf and "fit-page" in pdf
    assert "data-office-zoom" in native and "data-office-page" in native
    assert "data-dwg-action" in dwg and "data-dwg-toolbar" in dwg
    assert "renderDwgToolbar" in workspace
    assert "clearViewerToolbar" in workspace
    assert "renderToolbar" in dwg
    assert "data-dwg-layout" in dwg
    assert "refreshNavigation" in workspace
    assert ".tab-panel .doc-nav .viewer-toolbar" in css
    assert css.count("/* Unified viewer toolbar:") == 1
    assert css.count("/* Unified viewer toolbar host:") == 0
    assert ".tab-panel .doc-nav-controls {" in css
    assert "margin-left: auto" in css
    assert ".tab-panel .doc-nav .viewer-toolbar .doc-zoom-controls" in css


def test_tag_card_collapse_uses_influence_pattern() -> None:
    """The tag card reuses the influence panel's icon and animation."""
    tag_card = _source("dds_web/static/js/tag_card.js")
    document_card = _source("dds_web/static/js/document_card.js")
    panel_toggle = _source("dds_web/static/js/panel_toggle.js")
    css = _source("dds_web/static/css/base.css")
    for marker in (
        "data-tag-toggle",
        "tag-card__body",
        "tag-card__summary",
        "tag-card__collapse-icon",
        "tag-card__collapse-chev",
        "DdsPanelToggle.apply",
        "dds.tag.card.open.",
    ):
        assert marker in tag_card, f"tag card lost {marker}"
    assert "body.hidden" in panel_toggle
    assert "DdsPanelToggle.icon" in document_card
    assert "DdsPanelToggle.icon" in tag_card
    icon_path = "M4 6h16M7 12h10M10 18h4"
    chevron_path = "M9 18l6-6-6-6"
    assert icon_path in panel_toggle
    assert chevron_path in panel_toggle
    assert ".panel-toggle__icon" in css
    assert ".panel-toggle__chevron" in css
    assert "transition: transform 160ms ease" in css
    assert ".tag-card:not(.is-open) > .tag-card__body" in css
    assert ".tag-card__summary[hidden]" in css


def test_pdf_vector_viewport_smoke_tests_exist() -> None:
    smoke = _source("tests/smoke/test_smoke_playwright.py")
    assert "def test_pdf_vector_viewport_selects_text_and_zooms(" in smoke
    assert "def test_pdf_vector_viewport_falls_back_to_raster(" in smoke


def test_pdf_vector_viewport_contract() -> None:
    """Stage 1 vector PDF/Office viewport keeps PDF.js local and licensed."""
    viewport = _source("dds_web/static/js/pdf_viewport.js")
    workspace = _source("dds_web/static/js/document.js")
    native = _source("dds_web/static/js/native_preview.js")
    template = _source("dds_web/templates/base.html")
    build = _source("tools/build_frontend_bundle.py")
    pages = _source("dds_web/pages.py")
    for marker in (
        "DdsPdfViewport",
        "loadPdfJs",
        "pdfjs.TextLayer",
        "currentPage.render",
        "DDS_VECTOR_VIEWPORT",
        "DdsViewerState",
    ):
        assert marker in viewport, f"PDF viewport lost {marker}"
    assert "DdsPdfViewport.createRenderer" in workspace
    assert "DdsPdfViewport.isEnabled" in native
    assert "pdf_viewport.js" in build
    assert "/static/css/pdf_viewport.css" in template
    assert "DDS_VECTOR_VIEWPORT" in pages
    vendor = ROOT / "dds_web/static/js/vendor/pdfjs/6.5.438"
    assert (vendor / "pdf.min.mjs").is_file()
    assert (vendor / "pdf.worker.min.mjs").is_file()
    assert (vendor / "LICENSE").is_file()
    assert (vendor / "cmaps/LICENSE").is_file()
    assert (vendor / "standard_fonts/LICENSE_FOXIT").is_file()
    assert (vendor / "wasm/LICENSE_JBIG2").is_file()
    assert "cdn" not in viewport.lower()
    assert "DDS_VECTOR_VIEWPORT" in _source("AGENTS.md")


def test_viewer_state_roundtrip_contract() -> None:
    """PDF, DWG and Office share the tab-scoped viewer state."""
    state = _source("dds_web/static/js/viewer_state.js")
    document = _source("dds_web/static/js/document.js")
    native = _source("dds_web/static/js/native_preview.js")
    dwg = _source("dds_web/static/js/dwg_preview.js")
    workspace = _source("dds_web/static/js/document_workspace.js")
    bundle = _source("tools/build_frontend_bundle.py")
    for marker in ("DdsViewerState", "contentKey", "clearDocument"):
        assert marker in state, f"viewer state lost {marker}"
    assert "viewer_state.js" in bundle
    assert "clearDocument" in workspace
    for source, name in ((document, "pdf"), (native, "office"), (dwg, "dwg")):
        for marker in ("DdsViewerState", "fitMode", "panX", "panY"):
            assert marker in source, f"{name} viewer lost state field {marker}"
    assert "restoreViewState" in dwg
    assert "_fitMode" in document
    assert "setFit" in native
    assert "applyPan" in native


def test_dead_embedded_dwg_toolbar_code_removed() -> None:
    """The old hidden toolbar must not remain as duplicate dead UI."""
    dwg = _source("dds_web/static/js/dwg_preview.js")
    css = _source("dds_web/static/css/dwg_workspace.css")
    for marker in (
        "dwg-embed__tools",
        "dwg-embed__footer",
        "data-tool",
        "_updateFullButton",
        "_fullscreenListener",
        "onFullscreen",
    ):
        assert marker not in dwg, f"embedded DWG still contains dead {marker}"
    for marker in ("dwg-embed__tools", "dwg-embed__footer", "dwg-embed__layout-select"):
        assert marker not in css, f"workspace CSS still contains dead {marker}"


def test_pdf_viewer_keeps_wheel_pan_fit_and_page_contracts() -> None:
    pdf = _source("dds_web/static/js/document.js")
    for marker in (
        "wheel",
        "pointerdown",
        "fitWidth",
        "fitPage",
        "data-doc-zoom",
        "data-doc-page",
        "setReadingMode",
    ):
        assert marker in pdf, f"PDF viewer lost {marker}"


def test_fullscreen_dwg_toolbar_contract() -> None:
    standalone = _source("dds_web/static/js/dwg_viewer.js")
    layers = _source("dds_web/static/js/dwg_layers.js")
    for marker in (
        'addTool("select"',
        'addTool("pan"',
        'addTool("ruler"',
        'addTool("calibrate"',
        "Вписать чертёж",
        "Сбросить измерение",
        "Сбросить калибровку",
        "plotSelect",
        "dwg-viewer__search",
        "dwg-viewer__layer",
    ):
        assert marker in standalone, f"fullscreen DWG toolbar lost {marker}"
    assert "dwg-viewer__opacity" in layers


def test_archive_office_preview_keeps_libreoffice_path() -> None:
    """Do not regress archive entries back to the native HTML/table renderer."""
    archive_routes = _source("dds_web/routers/document_archive_preview.py")
    assert "_prepare_office_pdf" in archive_routes
    assert "entries/preview.pdf" in archive_routes
    assert "entries/pages/" in archive_routes
    assert "_archive_office_pdf_payload" in archive_routes
