"""Статические проверки компактной панели фильтров."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dds_web" / "templates" / "main.html"
CSS = ROOT / "dds_web" / "static" / "css" / "base.css"
TOKENS = ROOT / "dds_web" / "static" / "css" / "tokens.css"
AUTOCOMPLETE = ROOT / "dds_web" / "static" / "js" / "autocomplete.js"
COORDINATOR = ROOT / "dds_web" / "static" / "js" / "filter_coordinator.js"


def test_filter_panel_is_compact_and_has_no_unmatched_checkbox() -> None:
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "filter-unmatched-only" not in html
    assert "filter-mode-title" not in html
    assert ">Фильтры поиска<" not in html
    assert html.count('placeholder="Код"') >= 3
    assert 'id="filter-file-name"' in html
    assert 'placeholder="имя файла"' in html
    assert 'id="filter-name-only"' not in html
    assert 'id="filter-name-note"' in html
    assert '<div class="sidebar__section-title">Имя файла</div>' in html
    css = CSS.read_text(encoding="utf-8")
    tokens = TOKENS.read_text(encoding="utf-8")
    assert "--sidebar-width: 170px" in tokens
    assert ".autocomplete-wrapper--open .autocomplete-input" in css
    assert ".filter-name-section" in css
    assert ".sidebar--filters-inactive .filter-standard-section" in css
    assert ".sidebar--content-only .filter-name-section" in css
    assert ".filter-standard-section.filter-section--applied" in css


def test_autocomplete_expands_its_sidebar_context() -> None:
    source = AUTOCOMPLETE.read_text(encoding="utf-8")
    assert "autocomplete-wrapper--open" in source
    assert "sidebar--autocomplete-open" in source
    coordinator = COORDINATOR.read_text(encoding="utf-8")
    assert "_bindNameSearch" in coordinator
    assert "isNameSearchMode" in coordinator
    assert "_setAppliedMarker" in coordinator
    assert "filter-section--applied" in coordinator
    assert "filter-unmatched-only" not in coordinator
    assert "Только несоответствующие" not in coordinator


def test_name_search_is_before_role_tiles() -> None:
    html = TEMPLATE.read_text(encoding="utf-8")
    assert html.index('id="filter-name-section"') < html.index(
        'class="filter-checkbox-group"'
    )
    assert "filter-mode-title" not in html
    assert html.count('class="filter-role-tile') == 6
    assert html.count('class="filter-role-input"') == 6
    assert html.count('class="filter-role-symbol') == 3
    assert html.count('filter-role-code') == 3
    assert ">Фильтр<" not in html
    assert ">Содержание<" not in html


def test_role_tiles_css_contract() -> None:
    html = TEMPLATE.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    assert html.count('class="filter-role-row') == 2
    assert html.index("filter-role-row--codes") < html.index("filter-role-row--modes")
    codes = html[
        html.index("filter-role-row--codes"):html.index("filter-role-row--modes")
    ]
    assert codes.index(">TQR<") < codes.index(">FD<") < codes.index(">AS<")
    assert "filter-role-row" in css
    assert ".filter-role-tile:has(input:checked)" in css
    assert ".filter-role-input" in css
    assert "opacity: 0" in css
    assert "filter-role-code" in css


def test_role_and_dot_colors_use_theme_variables() -> None:
    css = CSS.read_text(encoding="utf-8")
    role_block = css[css.index("/* Role filters:"):css.index("/* Role filters:") + 3200]
    assert "border: 1px solid var(--border-color)" in role_block
    assert "background: var(--bg-input)" in role_block
    assert "color: var(--fg-secondary)" in role_block
    assert "border-color: var(--fg-accent)" in role_block
    assert "background: var(--bg-selected)" in role_block
    assert "color: var(--fg-active)" in role_block
    assert "--filter-accent: var(--fg-accent)" in css
    assert "var(--filter-accent, var(--fg-accent))" in css
    for hardcoded in ("#46464c", "#2d2d31", "#5f8799", "#273238"):
        assert hardcoded not in role_block


def test_filter_chips_use_theme_variables() -> None:
    css = CSS.read_text(encoding="utf-8")
    chips = css[css.index(".search-filter-chip {"):css.rindex(".search-form .btn--primary")]
    assert "background: var(--bg-input)" in chips
    assert "color: var(--fg-primary)" in chips
    assert "var(--chip-accent, var(--border-color))" in chips
    assert "--chip-accent: var(--fg-accent)" in chips
    assert "background: var(--bg-hover)" in chips
    assert "color: var(--fg-secondary)" in chips
    assert "border: 1px solid var(--fg-accent)" in chips
    for hardcoded in ("#2b3438", "#303034", "#4f768b", "#5f8799", "#6f98a7",
                      "#435766", "#28333b", "#ccdae2"):
        assert hardcoded not in chips


def test_search_action_controls_use_theme_variables() -> None:
    css = CSS.read_text(encoding="utf-8")
    controls = css[css.index(".search-form .search-icon-btn,"):css.index(".search-chip-row {")]
    assert "border: 1px solid var(--border-color" in controls
    assert "background: var(--bg-input" in controls
    assert "color: var(--fg-secondary" in controls
    assert "border-color: var(--fg-accent)" in controls
    assert "color: var(--fg-accent)" in controls
    assert "background: var(--bg-selected)" in controls
    for hardcoded in ("#c9b26a", "#665d42", "#302d25", "accent-soft"):
        assert hardcoded not in controls

    assert "accent-color: var(--fg-accent)" in css
    palette = css[css.index(".command-palette__tabs {"):css.index(".command-palette__empty")]
    assert "border-bottom-color: var(--fg-accent)" in palette
    assert "background: var(--bg-input)" in palette
    assert "background: var(--bg-selected)" in palette
    assert "var(--accent-soft" not in palette

    assert "border-color: var(--fg-accent) !important" in css
    for theme in (ROOT / "dds_web" / "static" / "css").glob("theme-*.css"):
        assert ".filter-applied" not in theme.read_text(encoding="utf-8")
