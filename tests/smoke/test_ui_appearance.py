"""Appearance architecture contracts for the authenticated DDS UI."""

from __future__ import annotations

from playwright.sync_api import Page


def test_canonical_css_loaded_and_tokens_resolve(admin_page: Page) -> None:
    page = admin_page
    responses: list[tuple[int, str]] = []
    page.on(
        "response",
        lambda response: responses.append((response.status, response.url))
        if "/static/css/" in response.url
        else None,
    )
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("#search-form")
    page.wait_for_timeout(300)

    css = [(status, url) for status, url in responses if url.split("?")[0].endswith(".css")]
    assert css, "no CSS requests observed"
    for status, url in css:
        assert status in {200, 304}, f"{url} -> {status}"
    names = {url.split("?")[0].rsplit("/", 1)[-1] for _, url in css}
    for required in ("base.css", "tokens.css", "design.css", "components.css", "responsive.css"):
        assert required in names, f"stylesheet missing: {required}"

    values = page.evaluate(
        """() => {
            const root = getComputedStyle(document.documentElement);
            const card = document.querySelector('#search-panel-card');
            const input = document.querySelector('#search-input');
            const button = document.querySelector('#search-submit');
            const body = getComputedStyle(document.body);
            return {
              fontMd: root.getPropertyValue('--font-size-md').trim(),
              space2: root.getPropertyValue('--space-2').trim(),
              radiusCard: root.getPropertyValue('--radius-card').trim(),
              controlLg: root.getPropertyValue('--control-lg').trim(),
              shadowRaised: root.getPropertyValue('--shadow-raised').trim(),
              bodyFont: body.fontFamily,
              cardRadius: getComputedStyle(card).borderRadius,
              inputHeight: input.getBoundingClientRect().height,
              buttonHeight: button.getBoundingClientRect().height,
              cardWidth: card.getBoundingClientRect().width,
              editorWidth: document.querySelector('.editor-content').getBoundingClientRect().width,
              pageOverflow: document.documentElement.scrollWidth > window.innerWidth + 1
            };
        }"""
    )
    assert values["fontMd"] == "15px"
    assert values["space2"] == "8px"
    assert values["radiusCard"] == "10px"
    assert values["controlLg"] == "40px"
    assert values["shadowRaised"]
    assert "Segoe UI" in values["bodyFont"] or "Roboto" in values["bodyFont"]
    assert values["cardRadius"] == "10px"
    assert values["inputHeight"] == 40
    assert values["buttonHeight"] == 40
    assert values["cardWidth"] >= values["editorWidth"] * 0.8
    assert not values["pageOverflow"]


def test_themes_change_colours_without_changing_geometry(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("window.ThemeManager.applyTheme('paper')")
    page.wait_for_timeout(200)
    light = page.evaluate(
        """() => ({
            bg: getComputedStyle(document.body).backgroundColor,
            cardRadius: getComputedStyle(document.querySelector('#search-panel-card')).borderRadius,
            inputHeight: document.querySelector('#search-input').getBoundingClientRect().height
        })"""
    )
    page.evaluate("window.ThemeManager.applyTheme('contrast')")
    page.wait_for_timeout(200)
    contrast = page.evaluate(
        """() => ({
            bg: getComputedStyle(document.body).backgroundColor,
            cardRadius: getComputedStyle(document.querySelector('#search-panel-card')).borderRadius,
            inputHeight: document.querySelector('#search-input').getBoundingClientRect().height
        })"""
    )
    assert light["bg"] != contrast["bg"]
    assert light["cardRadius"] == contrast["cardRadius"] == "10px"
    assert light["inputHeight"] == contrast["inputHeight"] == 40
    page.evaluate("window.ThemeManager.applyTheme('dark')")


def test_mobile_has_no_page_overflow(admin_page: Page) -> None:
    page = admin_page
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(250)
    values = page.evaluate(
        """() => ({
            overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
            cardWidth: document.querySelector('#search-panel-card').getBoundingClientRect().width,
            inputHeight: document.querySelector('#search-input').getBoundingClientRect().height,
            buttonHeight: document.querySelector('#search-submit').getBoundingClientRect().height
        })"""
    )
    assert not values["overflow"]
    assert values["cardWidth"] >= 340
    assert values["inputHeight"] >= 44
    assert values["buttonHeight"] >= 44
