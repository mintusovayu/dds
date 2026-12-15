"""Collapsible tag card UI regression tests."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page

TAG = "2790-REL-0043"


def _tag_payload() -> dict:
    return {
        "tag": TAG,
        "kind": "equipment",
        "confidence": "B",
        "service": "Насосная станция очистки сточных вод",
        "evidence": [
            {
                "doc_id": "tag-source-doc",
                "file_path": "TDM/1800-1411-215-DTL-047-0.pdf",
                "page": 0,
                "field": "value",
                "value": "Surface run`off treatment filter BTL OFL 6 43.39",
            }
        ],
    }


def _stub_search(admin_page: Page) -> None:
    def search_handler(route) -> None:
        query = parse_qs(urlparse(route.request.url).query)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "query": query.get("query", [""])[0],
                    "total": 0,
                    "sort": "relevance",
                    "latest_only": False,
                    "results": [],
                    "next_cursor": None,
                }
            ),
        )

    admin_page.route("**/api/search?**", search_handler)


def _open_tag_card(admin_page: Page) -> None:
    admin_page.fill("#search-input", TAG)
    admin_page.click("#search-form button[type=submit]")
    admin_page.wait_for_selector("#tag-card:not(.hidden)", timeout=10000)
    admin_page.wait_for_selector("#tag-card button.tag-card__header", timeout=10000)


def test_tag_card_collapses_and_remembers_state(admin_page: Page) -> None:
    admin_page.route(
        f"**/api/tags/{TAG}*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(_tag_payload())
        ),
    )
    _stub_search(admin_page)
    _open_tag_card(admin_page)

    header = admin_page.locator("#tag-card button.tag-card__header")
    assert header.count() == 1
    assert header.get_attribute("data-tag-toggle") == "1"
    assert header.get_attribute("aria-controls") == "tag-card-body"
    assert header.get_attribute("aria-expanded") == "true"
    assert admin_page.locator("#tag-card").evaluate("el => el.classList.contains('is-open')")
    assert admin_page.locator("#tag-card .tag-card__body").is_visible()
    assert admin_page.locator("#tag-card .tag-card__source").count() == 1
    assert admin_page.locator("#tag-card .tag-card__summary").is_visible() is False
    header_style = header.evaluate(
        """el => ({
            border: getComputedStyle(el).borderTopWidth,
            background: getComputedStyle(el).backgroundColor,
            eyebrow: getComputedStyle(el.querySelector('.tag-card__eyebrow')).display,
            title: getComputedStyle(el.querySelector('.tag-card__title')).display,
        })"""
    )
    assert header_style["border"] == "0px", header_style
    assert header_style["background"] != "rgba(0, 0, 0, 0)", header_style
    assert header_style["eyebrow"] == "block", header_style
    assert header_style["title"] == "block", header_style
    assert header.locator(".tag-card__collapse-icon").count() == 1
    assert header.locator(".tag-card__collapse-chev").count() == 1
    assert header.locator(".tag-card__collapse-icon").evaluate(
        "el => getComputedStyle(el).transitionDuration"
    ) in ("0.16s", "160ms")

    height_before = admin_page.locator("#tag-card").bounding_box()["height"]
    header.click()
    admin_page.wait_for_timeout(200)
    assert header.get_attribute("aria-expanded") == "false"
    assert not admin_page.locator("#tag-card").evaluate("el => el.classList.contains('is-open')")
    assert not admin_page.locator("#tag-card .tag-card__body").is_visible()
    assert admin_page.locator("#tag-card .tag-card__body").evaluate("el => el.hidden")
    assert admin_page.locator("#tag-card .tag-card__summary").is_visible()
    assert admin_page.locator("#tag-card .tag-card__summary-count").all_inner_texts() == [
        "1",
        "0",
        "0",
    ]
    height_after = admin_page.locator("#tag-card").bounding_box()["height"]
    assert height_after < height_before - 10
    stored = admin_page.evaluate(
        "() => window.localStorage.getItem('dds.tag.card.open.2790-REL-0043')"
    )
    assert stored == "0"

    header.click()
    admin_page.wait_for_timeout(150)
    assert header.get_attribute("aria-expanded") == "true"
    assert admin_page.locator("#tag-card .tag-card__body").is_visible()
    assert admin_page.locator("#tag-card .tag-card__body").evaluate("el => el.hidden") is False
    assert admin_page.locator("#tag-card .tag-card__summary").is_visible() is False

    header.click()
    admin_page.wait_for_timeout(100)
    admin_page.reload()
    _open_tag_card(admin_page)
    header = admin_page.locator("#tag-card button.tag-card__header")
    assert header.get_attribute("aria-expanded") == "false"
    assert not admin_page.locator("#tag-card .tag-card__body").is_visible()


def test_tag_card_modal_stays_uncollapsed(admin_page: Page) -> None:
    admin_page.route(
        f"**/api/tags/{TAG}*",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(_tag_payload())
        ),
    )
    _stub_search(admin_page)
    _open_tag_card(admin_page)
    admin_page.evaluate("tag => window.TagCardModule.showModal(tag)", TAG)
    admin_page.wait_for_selector("#tag-card-modal:not(.hidden)", timeout=10000)
    admin_page.wait_for_selector("#tag-card-modal-content .tag-card__body", timeout=10000)
    assert (
        admin_page.locator(
            "#tag-card-modal-content button.tag-card__header[data-tag-toggle]"
        ).count()
        == 0
    )
    assert admin_page.locator("#tag-card-modal-content .tag-card__body").is_visible()
    admin_page.keyboard.press("Escape")
    admin_page.wait_for_selector("#tag-card-modal", state="hidden")
