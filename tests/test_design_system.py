"""Design-system contract: one token layer, no hardcoded UI colours."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "dds_web" / "static" / "css"
BASE = (CSS / "base.css").read_text(encoding="utf-8")
DESIGN = (CSS / "design.css").read_text(encoding="utf-8")
RESPONSIVE = (CSS / "responsive.css").read_text(encoding="utf-8")
COMPONENTS = (CSS / "components.css").read_text(encoding="utf-8")
TOKENS = (CSS / "tokens.css").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
SUPERVISOR = (ROOT / "dds_web" / "templates" / "supervisor_maintenance.html").read_text(encoding="utf-8")
SUPERVISOR_HTTP = (ROOT / "dds_web" / "bootstrap" / "supervisor_http.py").read_text(encoding="utf-8")
BASE_TEMPLATE = (ROOT / "dds_web" / "templates" / "base.html").read_text(encoding="utf-8")
LOGIN = (ROOT / "dds_web" / "templates" / "login.html").read_text(encoding="utf-8")

UI_CSS = BASE + DESIGN + RESPONSIVE + COMPONENTS


def test_tokens_are_loaded_between_base_and_design() -> None:
    assert "tokens.css" in BASE_TEMPLATE
    assert BASE_TEMPLATE.index("base.css") < BASE_TEMPLATE.index("tokens.css")
    assert BASE_TEMPLATE.index("tokens.css") < BASE_TEMPLATE.index("design.css")
    assert BASE_TEMPLATE.index("components.css") < BASE_TEMPLATE.index('id="theme-stylesheet"')


def test_single_token_layer_and_required_aliases() -> None:
    assert not re.search(r"(?m)^:root\s*\{", BASE)
    assert not re.search(r"(?m)^:root\s*\{", DESIGN)
    for name in (
        "--radius-sm",
        "--radius",
        "--radius-lg",
        "--control-md",
        "--control-lg",
        "--space-2",
        "--font-size-2xs",
        "--font-size-md",
        "--shadow-raised",
        "--overlay-strong",
    ):
        assert name + ":" in TOKENS


def test_ui_css_has_no_hardcoded_colours() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
    ):
        literals = re.findall(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)", css)
        assert not literals, f"{path}: hardcoded colours {literals[:5]}"


def test_ui_css_uses_type_tokens() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
    ):
        bad = [
            match.group(1)
            for match in re.finditer(r"font-size:\s*([^;]+);", css)
            if "var(--font-size" not in match.group(1)
        ]
        assert not bad, f"{path}: literal font sizes {bad[:5]}"


def test_ui_css_uses_shadow_tokens() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
    ):
        for match in re.finditer(r"box-shadow:\s*([^;]+);", css, re.S):
            value = " ".join(match.group(1).split())
            assert value == "none" or value.startswith("var(--shadow"), (
                f"{path}: literal shadow {value}"
            )


def test_ui_css_uses_gap_tokens() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
    ):
        bad = [
            match.group(1)
            for match in re.finditer(r"gap:\s*([^;]+);", css)
            if "var(--space" not in match.group(1)
        ]
        assert not bad, f"{path}: literal gaps {bad[:5]}"


def test_controls_and_motion_contract() -> None:
    assert "--control-sm:" in TOKENS
    assert "--control-md:" in TOKENS
    assert "--control-lg:" in TOKENS
    assert "--control-touch:" in TOKENS
    assert "min-height: var(--control-md)" in COMPONENTS
    assert "prefers-reduced-motion: reduce" in COMPONENTS
    assert "outline: 2px solid var(--border-focus)" in COMPONENTS


def test_supervisor_uses_same_tokens() -> None:
    assert "tokens.css" in SUPERVISOR
    assert not re.findall(r"#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)", SUPERVISOR)
    assert not [
        match.group(1)
        for match in re.finditer(r"gap:\s*([^;]+);", SUPERVISOR)
        if "var(--space" not in match.group(1)
    ]


def test_themes_include_paper_and_contrast() -> None:
    for name in ("paper", "contrast"):
        text = (CSS / f"theme-{name}.css").read_text(encoding="utf-8")
        assert "--bg-editor" in text
        assert "--fg-primary" in text
    assert '"paper"' in BASE_TEMPLATE
    assert '"contrast"' in BASE_TEMPLATE


def test_role_legend_and_accessible_table_headers() -> None:
    assert "search-role-legend" not in TEMPLATE
    assert "search-welcome" in TEMPLATE
    assert TEMPLATE.count("<abbr") >= 4
    assert 'scope="col"' in TEMPLATE


def test_phase_p1_p2_controls_are_present() -> None:
    search_js = (ROOT / "dds_web" / "static" / "js" / "search.js").read_text(encoding="utf-8")
    settings_js = (ROOT / "dds_web" / "static" / "js" / "settings.js").read_text(encoding="utf-8")
    renderer_js = (ROOT / "dds_web" / "static" / "js" / "settings_renderer.js").read_text(encoding="utf-8")
    assert "search-page-jump" in search_js
    assert "pagerMarkup" in search_js
    assert "theme-preview-grid" in renderer_js
    assert "_renderThemePreviews" in settings_js
    assert "skip-link" in BASE_TEMPLATE


def test_login_uses_runtime_schema_and_version() -> None:
    assert "schema 29" not in LOGIN
    assert "schema_version" in LOGIN
    assert "app_version" in LOGIN
    assert "secure_transport" in LOGIN


def _declared_values(css: str, property_name: str) -> list[str]:
    return [
        " ".join(match.group(1).split())
        for match in re.finditer(
            rf"(?<![-\w]){re.escape(property_name)}\s*:\s*([^;]+);", css
        )
    ]


def test_ui_font_families_use_tokens() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
        ("supervisor_maintenance.py", SUPERVISOR),
    ):
        for value in _declared_values(css, "font-family"):
            assert value.startswith("var(--font"), f"{path}: literal font family {value}"
        for value in _declared_values(css, "font"):
            if value == "inherit":
                continue
            assert "var(--font-size" in value, f"{path}: font shorthand without type token"
            assert "var(--font-family" in value or "var(--font-mono" in value, (
                f"{path}: font shorthand without family token"
            )


def test_ui_radii_use_tokens_or_circles() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
        ("supervisor_maintenance.py", SUPERVISOR),
    ):
        for value in _declared_values(css, "border-radius"):
            parts = value.replace("/", " ").split()
            for part in parts:
                assert (
                    part.startswith("var(--radius")
                    or part in {"0", "50%", "inherit"}
                ), f"{path}: literal radius {value}"


def test_components_spacing_uses_tokens() -> None:
    for property_name in ("margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
                          "padding", "padding-top", "padding-right", "padding-bottom", "padding-left"):
        for value in _declared_values(COMPONENTS, property_name):
            assert "var(--space" in value or value == "0", (
                f"components.css: literal spacing {property_name}: {value}"
            )


def test_legacy_spacing_literals_do_not_grow() -> None:
    # Canonical components have zero literal spacing. Legacy layers keep a
    # ratchet so new hardcoded values cannot be added while old ones are
    # migrated gradually.
    limits = {
        "base.css": 206,
        "design.css": 17,
        "responsive.css": 39,
        "supervisor_maintenance.py": 25,
    }
    sources = {
        "base.css": BASE,
        "design.css": DESIGN,
        "responsive.css": RESPONSIVE,
        "supervisor_maintenance.py": SUPERVISOR,
    }
    spacing = ("margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
               "padding", "padding-top", "padding-right", "padding-bottom", "padding-left")
    for name, css in sources.items():
        count = 0
        for property_name in spacing:
            for value in _declared_values(css, property_name):
                if value in {"0", "auto", "inherit"}:
                    continue
                if all(part in {"0", "auto"} or part.startswith("var(--space") for part in value.split()):
                    continue
                count += 1
        assert count <= limits[name], f"{name}: spacing literals grew to {count}"


def test_themes_define_colours_not_geometry() -> None:
    for path in sorted(CSS.glob("theme-*.css")):
        css = path.read_text(encoding="utf-8")
        for property_name in (
            "font-size", "font-family", "line-height", "gap",
            "margin", "padding", "border-radius",
        ):
            assert not _declared_values(css, property_name), f"{path.name}: {property_name}"
        for match in re.finditer(r"^\s*--(font|space|radius|control)[a-z0-9-]*\s*:", css, re.MULTILINE):
            raise AssertionError(f"{path.name}: geometry token {match.group(0)}")


def test_core_tokens_are_not_redefined_outside_tokens() -> None:
    for path, css in (
        ("base.css", BASE),
        ("design.css", DESIGN),
        ("responsive.css", RESPONSIVE),
        ("components.css", COMPONENTS),
    ):
        for match in re.finditer(
            r"^\s*--(font|space|radius|control|shadow)[a-z0-9-]*\s*:", css, re.MULTILINE
        ):
            raise AssertionError(f"{path}: duplicate token {match.group(0)}")


def test_templates_do_not_contain_visual_inline_styles() -> None:
    for path in (TEMPLATE, BASE_TEMPLATE, LOGIN):
        for value in re.findall(r'style="([^"]*)"', path):
            assert value.strip() in {"display: none;", "display:none"}, (
                f"visual inline style: {value}"
            )
    assert "style=" not in SUPERVISOR


def test_supervisor_serves_canonical_css() -> None:
    assert "tokens.css" in SUPERVISOR
    for name in ("base.css", "tokens.css", "design.css", "components.css", "responsive.css"):
        assert f'"{name}"' in SUPERVISOR_HTTP
