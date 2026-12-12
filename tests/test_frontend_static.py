"""Базовые статические проверки frontend-ассетов."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

JS_DIR = Path(__file__).resolve().parents[1] / "dds_web" / "static" / "js"
ROOT = JS_DIR.parents[2]


@pytest.mark.parametrize(
    "path",
    sorted(JS_DIR.glob("*.js")),
    ids=lambda path: path.name,
)
def test_javascript_syntax(path: Path) -> None:
    """Каждый JS-файл должен проходить ``node --check``."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    result = subprocess.run(
        [node, "--check", str(path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_document_utils_behavior() -> None:
    """Чистые функции DocumentUtils проверяются в Node."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    script = Path(__file__).resolve().parent / "js" / "check_document_utils.js"
    result = subprocess.run(
        [node, str(script)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_document_card_behavior() -> None:
    """Карточка: fallback комплекта и file actions активной ревизии."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    script = Path(__file__).resolve().parent / "js" / "check_document_card.js"
    result = subprocess.run(
        [node, str(script)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_document_viewer_uses_interactive_dpi() -> None:
    """Интерактивный просмотр использует 150 dpi, а не 300."""
    source = (JS_DIR / "document.js").read_text(encoding="utf-8")
    assert "DEFAULT_RENDER_DPI = 150" in source
    assert '/render?dpi=" + DEFAULT_RENDER_DPI' in source
    assert 'render_rev=2' in source


def test_search_child_rows_are_lazy() -> None:
    """Дочерние строки страниц строятся только при раскрытии."""
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    assert "pendingChildren" in source
    assert "buildChildRows" in source
    assert 'childContainer.dataset.built = "false"' in source


def test_render_thumbnail_fallback() -> None:
    """При перегрузке render используется thumbnail."""
    source = (JS_DIR / "document.js").read_text(encoding="utf-8")
    assert "_fallbackToThumbnail" in source
    assert "/thumbnail" in source


def test_main_uses_split_js_bundles() -> None:
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
    for name in ("dds-core", "dds-settings", "dds-app"):
        assert f"/static/js/{name}.bundle.js" in template
    assert "/static/js/app.js?v=" not in template
    for name, header in (
        ("dds-core", "DDS core bundle"),
        ("dds-settings", "DDS settings bundle"),
        ("dds-app", "DDS app bundle"),
    ):
        bundle = ROOT / "dds_web" / "static" / "js" / f"{name}.bundle.js"
        assert bundle.is_file()
        assert header in bundle.read_text(encoding="utf-8")


def test_frontend_bundle_is_up_to_date() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "tools/build_frontend_bundle.py",
            "--check",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_p2_modules_are_present_in_core_bundle() -> None:
    bundle = (JS_DIR / "dds-core.bundle.js").read_text(encoding="utf-8")
    for marker in (
        "command_palette.js",
        "density.js",
        "notifications.js",
        "DDSOperations",
        "DDSDensity",
        "DDSCommandPalette",
    ):
        assert marker in bundle


def test_command_palette_uses_layout_independent_shortcut() -> None:
    source = (JS_DIR / "command_palette.js").read_text(encoding="utf-8")
    assert "event.altKey" in source
    assert "event.shiftKey" in source
    assert 'event.code === "KeyK"' in source
    assert "Ctrl+Alt+Shift+K" in source
    assert "F2" in source
    assert "Control+K" not in source


def test_saved_searches_are_scoped_by_user() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    assert "dds_saved_searches" in source
    assert "_storageSuffix" in source
    assert "username" in source
    assert "_removeSavedSearch" in source


def test_filter_name_is_moved_up_and_reset_button_removed() -> None:
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
    assert 'id="btn-reset-filters"' not in template
    assert 'id="filter-file-name"' in template
    assert template.index('id="filter-file-name"') < template.index('</aside>') if '</aside>' in template else True


def test_p0_p1_status_and_filter_markup() -> None:
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
    for element in (
        'id="statusbar-index"',
        'id="statusbar-job"',
        'id="operations-panel"',
        'id="active-filters"',
        'id="save-search"',
        'id="search-cancel"',
    ):
        assert element in template


def test_search_results_use_viewport_page_size() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    assert "computeResultsPageSize" in source
    assert "window.DDSResultsLayout" in source
    assert "SearchState.resultsPerPage = effectiveResultsPageSize()" in source
    assert "PAGE_SIZE = 24" not in source
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
    wrapper = template.index('id="search-results-wrapper"')
    pagination = template.index('id="search-pagination"')
    assert pagination > wrapper
    assert "</div>" in template[wrapper:pagination]




def test_search_panel_frame_and_chips_markup() -> None:
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(
        encoding="utf-8"
    )
    card = template.index('id="search-panel-card"')
    row = template.index('id="active-filters"')
    results = template.index('id="search-results-container"')
    assert card < row < results
    assert 'id="save-search-inline"' not in template
    assert 'id="reset-filters-inline"' in template
    assert template.count('id="save-search"') == 1
    assert 'id="active-filters-clear"' in template
    assert 'id="save-search-status"' not in template
    assert 'M4 19L20 5' in template
    assert 'class="saved-searches-inline search-chip-row__saved"' in template
    assert template.index('id="search-submit"') < template.index(
        'id="save-search"'
    ) < template.index('id="search-input"')


def test_search_panel_styles_contract() -> None:
    css = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(
        encoding="utf-8"
    )
    for marker in (
        ".search-chip-row",
        "flex-wrap: nowrap",
        ".search-filter-chip--object",
        ".search-filter-chip--role",
        ".search-saved-chip__remove",
        "display: inline-flex",
        ".search-icon-btn.is-saved svg",
    ):
        assert marker in css
    assert "var(--fg-accent)" in css
    assert "--chip-accent: var(--fg-accent)" in css
    assert "background: var(--bg-input)" in css
    assert "#d3a9e8" not in css
    assert "#8ed8c9" not in css
    assert "#e8c27a" not in css


def test_search_panel_module_and_palette_saved_tab() -> None:
    panel = (JS_DIR / "search_panel.js").read_text(encoding="utf-8")
    assert "fitSaved" in panel
    assert "ResizeObserver" in panel
    assert "search-saved-chip__remove" in panel
    assert "hasResetableInlineState" in panel
    bundle = (JS_DIR / "dds-core.bundle.js").read_text(encoding="utf-8")
    assert "search_panel.js" in bundle
    palette = (JS_DIR / "command_palette.js").read_text(encoding="utf-8")
    assert "savedCommands" in palette
    assert 'data-palette-tab="saved"' in palette
    assert "История запросов" in palette
    assert "openSaved" in palette
    assert "search-form--filter-only" in (
        JS_DIR / "filter_coordinator.js"
    ).read_text(encoding="utf-8")


def test_filter_only_fetch_headroom_is_fixed() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    assert "function autoFetchLimit()" in source
    assert "SearchRequestState.pageSize" in source
    assert "SearchRequestState.pageSize" in source
    assert "Math.ceil(height / 20)" not in source


def test_save_star_state_machine_contract() -> None:
    search = (JS_DIR / "search.js").read_text(encoding="utf-8")
    panel = (JS_DIR / "search_panel.js").read_text(encoding="utf-8")
    css = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(
        encoding="utf-8"
    )
    assert "getSaveState" in search
    assert "hasCurrentSearchState" in search
    assert '"empty"' in search and '"unsaved"' in search and '"saved"' in search
    assert "dataset.saveState" in panel
    assert "updateSaveButton()" in panel
    assert ".search-icon-btn:disabled" in css


def test_dead_legacy_search_code_is_removed() -> None:
    search = (JS_DIR / "search.js").read_text(encoding="utf-8")
    connection = (JS_DIR / "connection_monitor.js").read_text(encoding="utf-8")
    css = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(
        encoding="utf-8"
    )
    for marker in (
        "fetchPagesBatch",
        "_loadFirstPagesBatch",
        "_applyBatchResult",
        "renderSavedInline",
        "_clearSavedSearches",
    ):
        assert marker not in search
    assert "function average(" not in connection
    for selector in (
        ".search-save-btn",
        ".search-save-status",
        ".active-filters__list",
        ".saved-searches-inline__clear",
    ):
        assert selector not in css


def test_unused_legacy_css_helpers_are_removed() -> None:
    css = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(
        encoding="utf-8"
    )
    for marker in (
        ".text-muted",
        ".text-center",
        ".mt-1",
        ".mb-1",
        ".doc-action-btn",
        ".doc-header-actions",
        ".doc-fullscreen-open",
        "li.is-highlighted",
    ):
        assert marker not in css


def test_stage1_search_autocomplete_contract() -> None:
    bundle = (ROOT / "tools" / "build_frontend_bundle.py").read_text(
        encoding="utf-8"
    )
    template = (ROOT / "dds_web" / "templates" / "main.html").read_text(
        encoding="utf-8"
    )
    search = (JS_DIR / "search.js").read_text(encoding="utf-8")
    history = (JS_DIR / "search_history.js").read_text(encoding="utf-8")
    autocomplete = (JS_DIR / "search_autocomplete.js").read_text(
        encoding="utf-8"
    )
    coordinator = (JS_DIR / "filter_coordinator.js").read_text(
        encoding="utf-8"
    )
    palette = (JS_DIR / "command_palette.js").read_text(encoding="utf-8")

    assert '"search_history.js"' in bundle
    assert '"search_autocomplete.js"' in bundle
    assert 'id="search-suggestions"' in template
    assert 'role="combobox"' in template
    assert 'aria-controls="search-suggestions"' in template
    assert "DDSQueryHistory.record" in search
    assert "dds_query_history" in history
    assert "LIMIT = 20" in history
    assert "dds:query-history-changed" in history
    assert "getReferences" in coordinator
    assert "setFilterValue" in coordinator
    assert "dds:references-loaded" in coordinator
    assert "historyItems" in autocomplete
    assert "savedItems" in autocomplete
    assert "referenceItems" in autocomplete
    assert "aria-activedescendant" in autocomplete
    assert "stopImmediatePropagation" in autocomplete
    assert "Очистить историю запросов" in palette


def test_stage2_search_suggestions_contract() -> None:
    root = ROOT
    router = (root / "dds_web" / "routers" / "search.py").read_text(
        encoding="utf-8"
    )
    autocomplete = (JS_DIR / "search_autocomplete.js").read_text(
        encoding="utf-8"
    )
    schema = (root / "dds_web" / "schemas" / "search.py").read_text(
        encoding="utf-8"
    )
    adr = (root / "docs" / "architecture-decisions" / "ADR-019-search-suggestions.md")
    assert adr.is_file()
    assert '@router.get("/search/suggest"' in router
    assert "search_suggestion_service" in router
    assert "SearchSuggestionsResponse" in schema
    assert "SearchSuggestionItem" in schema
    assert '"/api/search/suggest?"' in autocomplete
    assert "DdsApi.getJson" in autocomplete
    assert "AbortController" in autocomplete
    assert "180" in autocomplete
    assert "scheduleRemote" in autocomplete
    assert 'addGroup("Документы"' in autocomplete
    assert "remoteQueryKey" in autocomplete


def test_stage3_term_dictionary_contract() -> None:
    root = ROOT
    autocomplete = (JS_DIR / "search_autocomplete.js").read_text(
        encoding="utf-8"
    )
    database = (root / "dds_core" / "infrastructure" / "database.py").read_text(
        encoding="utf-8"
    )
    term_repo = (
        root / "dds_core" / "infrastructure" / "sqlite_suggestion_term_repository.py"
    ).read_text(encoding="utf-8")
    service = (
        root / "dds_core" / "application" / "search" / "suggestion_service.py"
    ).read_text(encoding="utf-8")
    orchestrator = (
        root / "dds_core" / "application" / "scan" / "scan_orchestrator.py"
    ).read_text(encoding="utf-8")
    assert (root / "docs" / "architecture-decisions" / "ADR-020-suggestion-terms.md").is_file()
    assert "suggestion_term" in database
    assert "idx_suggestion_term_prefix" in database
    assert "_rebuild_global_from_context" in term_repo
    assert "suggestion_term_context_staging" in term_repo
    assert "rebuild_terms" in service
    assert "suggestion_terms_rebuild" in orchestrator
    assert 'addGroup("Термины"' in autocomplete
    assert 'item.kind === "term"' in autocomplete


def test_stage4_quality_contract() -> None:
    root = ROOT
    database = (root / "dds_core" / "infrastructure" / "database.py").read_text(
        encoding="utf-8"
    )
    service = (
        root / "dds_core" / "application" / "search" / "suggestion_service.py"
    ).read_text(encoding="utf-8")
    router = (root / "dds_web" / "routers" / "search.py").read_text(
        encoding="utf-8"
    )
    autocomplete = (JS_DIR / "search_autocomplete.js").read_text(
        encoding="utf-8"
    )
    assert (root / "docs" / "architecture-decisions" / "ADR-021-suggestion-quality.md").is_file()
    assert "query_popularity" in database
    assert "suggestion_term_context" in database
    assert "record_query" in service
    assert "profile" in service
    assert "stats" in service
    assert '@router.get("/search/suggest/stats"' in router
    assert "profile: str" in router
    assert 'addGroup("Популярные"' in autocomplete


def test_tag_card_contract() -> None:
    root = ROOT
    js = (JS_DIR / "tag_card.js").read_text(encoding="utf-8")
    template = (root / "dds_web" / "templates" / "main.html").read_text(
        encoding="utf-8"
    )
    router = (root / "dds_web" / "routers" / "tags.py").read_text(encoding="utf-8")
    database = (root / "dds_core" / "infrastructure" / "database.py").read_text(
        encoding="utf-8"
    )
    orchestrator = (
        root / "dds_core" / "application" / "scan" / "scan_orchestrator.py"
    ).read_text(encoding="utf-8")
    assert (root / "docs" / "architecture-decisions" / "ADR-024-tag-cards.md").is_file()
    assert 'id="tag-card"' in template
    assert "/api/tags/" in js
    assert "tag-card__source" in js
    assert "seenRelations" in js
    assert "snippet-tag" in js
    tag_results = (JS_DIR / "tag_results.js").read_text(encoding="utf-8")
    assert "TagSearchModule" in tag_results
    assert 'id="tag-results-wrapper"' in template
    assert "/api/tags/search?" in tag_results
    assert "openTag" in tag_results
    assert "TagCardModule.showModal(tag)" in tag_results
    assert "input.value = tag" not in tag_results
    assert "observeResults" in js
    autocomplete = (JS_DIR / "search_autocomplete.js").read_text(encoding="utf-8")
    assert 'addGroup("Теги"' in autocomplete
    assert "remoteTags" in autocomplete
    assert "tag-card__context" in js
    assert "max-height" in (
        root / "dds_web" / "static" / "css" / "base.css"
    ).read_text(encoding="utf-8")
    assert "@router.get(\"/tags/{tag}\"" in router
    assert "tag_entity" in database
    assert "tag_index_rebuild" in orchestrator


def test_tags_only_mode_contract() -> None:
    root = ROOT
    template = (root / "dds_web" / "templates" / "main.html").read_text(
        encoding="utf-8"
    )
    coordinator = (JS_DIR / "filter_coordinator.js").read_text(encoding="utf-8")
    search = (JS_DIR / "search.js").read_text(encoding="utf-8")
    css = (root / "dds_web" / "static" / "css" / "base.css").read_text(
        encoding="utf-8"
    )
    assert 'id="search-tags-only"' in template
    assert 'filter-role-symbol--tags' in template
    assert 'M9 3L7 21' in template
    assert "isTagsOnlyMode" in coordinator
    assert "searchTagsOnly" in coordinator
    assert 'params.append("tags_only", "true")' in search
    assert "stroke: currentColor" in css


def test_first_search_reveals_loading_container() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    show_loading = source[source.index("showLoading: function"):source.index("hideLoading: function")]
    assert "search-results-container" in show_loading
    assert 'resultsContainer.classList.remove("hidden")' in show_loading


def test_tag_results_do_not_hide_global_loading() -> None:
    source = (JS_DIR / "tag_results.js").read_text(encoding="utf-8")
    start = source.index("function hide()")
    end = source.index("function openTag", start)
    assert 'getElementById("search-loading")' not in source[start:end]


def test_search_loading_is_visible_on_first_query() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    show = source[source.index("showLoading: function"):source.index("hideLoading: function")]
    assert "search-results-container" in show
    assert 'resultsContainer.classList.remove("hidden")' in show
    assert "MIN_LOADING_VISIBLE_MS" in source


def test_tag_mode_empty_query_and_pagination_restore() -> None:
    tag_source = (JS_DIR / "tag_results.js").read_text(encoding="utf-8")
    assert "query.length < 2" not in tag_source
    search_source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    start = search_source.index("renderPagination: function")
    pagination = search_source[start:search_source.index("showLoading: function", start)]
    assert 'container.classList.remove("hidden")' in pagination
    assert "container.classList.add(\"hidden\")" in pagination


def test_phase_e_single_search_request_state() -> None:
    source = (JS_DIR / "search.js").read_text(encoding="utf-8")
    assert "var SearchRequestState" in source
    assert "pageSize: PAGE_SIZE" in source
    assert "requestId: 0" in source
    assert "SearchRequestState.requestId" in source
    assert "computeResultsPageSize" in source
    assert "PAGE_SIZE = 24" not in source


def test_phase_e_chip_removal_starts_new_search() -> None:
    panel = (JS_DIR / "search_panel.js").read_text(encoding="utf-8")
    marker = panel.index("FilterCoordinator.clearFilter")
    following = panel[marker:marker + 700]
    assert "performSearch" in following


def test_phase_e_polling_is_hidden_aware() -> None:
    source = (JS_DIR / "scan_monitor.js").read_text(encoding="utf-8")
    assert "function _pageHidden()" in source
    assert "if (_pageHidden())" in source


def test_phase_e_document_metadata_cache() -> None:
    source = (JS_DIR / "document_loader.js").read_text(encoding="utf-8")
    assert "_metadataCache" in source
    assert "DocumentLoader._metadataCache.get" in source


def test_tag_results_use_shared_viewport_layout_and_pagination() -> None:
    source = (JS_DIR / "tag_results.js").read_text(encoding="utf-8")
    assert "window.DDSResultsLayout.pageSize" in source
    assert 'id="tag-pagination"' not in source
    assert 'class="pagination"' not in source
    assert "pagerMarkup" in source
    assert "window.TagTypeLabels" in source
    assert "tag-type-code" in source
    labels = (JS_DIR / "tag_type_labels.js").read_text(encoding="utf-8")
    assert 'FIT: "Расходомер"' in labels
    assert "byDescription" in labels
    design = (ROOT / "dds_web" / "static" / "css" / "design.css").read_text(
        encoding="utf-8"
    )
    assert ".tag-result-what" in design
    assert "display: table-cell" in design


def test_object_code_column_is_readable() -> None:
    css = (ROOT / "dds_web" / "static" / "css" / "responsive.css").read_text(
        encoding="utf-8"
    )
    assert "width: 52px" in css
    assert "font-size: var(--font-size-2xs)" in css
    assert "font-family: var(--font-mono)" in css


def test_page_size_control_is_wired_for_documents_and_tags() -> None:
    search_js = (ROOT / "dds_web" / "static" / "js" / "search.js").read_text(
        encoding="utf-8"
    )
    tag_js = (ROOT / "dds_web" / "static" / "js" / "tag_results.js").read_text(
        encoding="utf-8"
    )
    components_css = (ROOT / "dds_web" / "static" / "css" / "components.css").read_text(
        encoding="utf-8"
    )
    assert "pageSizeOverride" in search_js
    assert "page-size-input" in search_js
    assert "search-page-size" in search_js
    assert "tag-page-size" in tag_js
    assert "pagerMarkup" in tag_js
    assert ".page-size-input.filter-applied" in components_css


def test_pagination_uses_only_canonical_pager_controls() -> None:
    search_js = (JS_DIR / "search.js").read_text(encoding="utf-8")
    tag_js = (JS_DIR / "tag_results.js").read_text(encoding="utf-8")
    assert "pagerMarkup" in search_js
    assert "pagerMarkup" in tag_js
    assert "data-page-target" in search_js
    for obsolete in (
        "page-size-label",
        "page-size-suffix",
        "pagination-jump",
        "data-search-page",
        "data-tag-page",
        "pageItems",
    ):
        assert obsolete not in search_js
        assert obsolete not in tag_js
    assert '>на странице<' not in search_js
    for size in ("10", "25", "50", "100", "200", "500"):
        assert f'["{size}", "{size}"]' in search_js


def test_equipment_type_labels_include_verified_codes() -> None:
    source = (JS_DIR / "tag_type_labels.js").read_text(encoding="utf-8")
    assert 'DRI: "Горный электробур"' in source
    assert 'CON: "Контейнер / ящик"' in source
    assert 'MCC: "Центр управления двигателями"' in source
    assert 'EQUIPMENT_LABELS[normalized]' in source


def test_state_control_helpers_are_single_source() -> None:
    """Stateful checkbox title sync and pointer cleanup have one source."""
    utils = (JS_DIR / "document_utils.js").read_text(encoding="utf-8")
    app = (JS_DIR / "app.js").read_text(encoding="utf-8")
    document = (JS_DIR / "document.js").read_text(encoding="utf-8")
    assert "syncToggleTitle: function" in utils
    assert "function _syncToggleTitle" not in app
    assert "function _syncToggleTitle" not in document
    assert "DdsControlState.setChecked" in app
    assert "DdsControlState.setChecked" in document
    assert 'window.removeEventListener(\n                    "pointermove"' in document
    assert "dds:reading-mode-change" in document
    assert "dds:reading-mode-change" in app
    assert "DdsControlState.setPressed" in app
    assert "DdsControlState.setChecked" in app
    assert "DdsControlState.setChecked" in document
    assert "DdsControlState.setExpanded" in (JS_DIR / "document_rail.js").read_text(encoding="utf-8")
    assert "DdsControlState.setPressed" in (JS_DIR / "dwg_preview.js").read_text(encoding="utf-8")
    assert ".checked =" not in app
    assert ".checked =" not in document


def test_dds_api_contract() -> None:
    """Shared API facade normalizes URL/credentials/errors."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    script = Path(__file__).resolve().parent / "js" / "check_dds_api.js"
    result = subprocess.run(
        [node, str(script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_dds_control_state_contract() -> None:
    """Shared control-state facade projects pressed/expanded/checked."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    script = Path(__file__).resolve().parent / "js" / "check_dds_control_state.js"
    result = subprocess.run(
        [node, str(script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_shared_escape_html_in_document_modules() -> None:
    """Document modules use the DocumentUtils escape helper."""
    for name in ("document_rail.js", "editable_format.js", "dwg_preview.js"):
        source = (JS_DIR / name).read_text(encoding="utf-8")
        assert "window.DocumentUtils.escapeHtml" in source, name
        assert "function escapeHtml" not in source, name


def test_migrated_api_modules_have_no_direct_fetch() -> None:
    """Modules migrated to DdsApi must not bypass it with raw fetch."""
    for name in (
        "document_loader.js",
        "tag_card.js",
        "tag_results.js",
        "settings_api.js",
        "search_autocomplete.js",
        "filter_coordinator.js",
        "scan_monitor.js",
        "app_ui.js",
    ):
        source = (JS_DIR / name).read_text(encoding="utf-8")
        assert "fetch(" not in source, name


def test_dds_byte_lru_contract() -> None:
    """Frontend caches evict by bytes, not only by entry count."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node не установлен")
    assert node is not None
    script = Path(__file__).resolve().parent / "js" / "check_dds_byte_lru.js"
    result = subprocess.run(
        [node, str(script)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    source = (JS_DIR / "dwg_client.js").read_text(encoding="utf-8")
    assert "DdsByteLru" in source
    assert "96 * 1024 * 1024" in source
    assert "8 * 1024 * 1024" in source
    assert "getCacheStats" in source
