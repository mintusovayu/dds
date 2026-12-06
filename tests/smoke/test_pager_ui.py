"""Extended UI contract for the document/tag pager."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page


def _documents(count: int) -> list[dict]:
    return [
        {
            "doc_id": f"doc-{index:02d}",
            "file_path": f"Document {index:02d}.pdf",
            "relevance_score": float(index),
            "last_modified": "2026-01-01",
            "standard_name": f"Document {index:02d}",
            "doc_title": f"Document {index:02d}",
            "building_object_code": "",
            "pages": [{"page_number": 0, "snippet": f"Document {index:02d}", "terms": []}],
            "pages_total": 1,
            "has_tqr": False,
            "has_as": False,
            "is_fd": False,
            "has_native": False,
            "native_file_name": None,
            "native_extension": None,
        }
        for index in range(count)
    ]


def _tags(count: int) -> list[dict]:
    return [
        {
            "tag": f"TAG-{index:02d}",
            "kind": "instrument",
            "wbs": "0000",
            "type_code": "FIT",
            "service": f"Service {index:02d}",
            "instrument_type": "Flow",
            "equipment": "",
            "panel": "",
            "location_drawing": "",
            "source_title": "P&ID",
            "confidence": "C",
        }
        for index in range(count)
    ]


def test_pager_all_controls_and_empty_query(admin_page: Page) -> None:
    page = admin_page
    documents = _documents(23)
    tags = _tags(23)
    search_requests: list[dict[str, list[str]]] = []

    def search_handler(route) -> None:
        query = parse_qs(urlparse(route.request.url).query)
        search_requests.append(query)
        offset = int(query.get("offset", ["0"])[0])
        limit = int(query.get("limit", ["10"])[0])
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "query": "",
                    "total": len(documents),
                    "sort": "relevance",
                    "latest_only": False,
                    "results": documents[offset:offset + limit],
                    "next_cursor": None,
                }
            ),
        )

    def tags_handler(route) -> None:
        query = parse_qs(urlparse(route.request.url).query)
        offset = int(query.get("offset", ["0"])[0])
        limit = int(query.get("limit", ["10"])[0])
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "query": "",
                    "total": len(tags),
                    "items": tags[offset:offset + limit],
                }
            ),
        )

    page.route("**/api/search?**", search_handler)
    page.route("**/api/tags/search?**", tags_handler)

    # Empty query: this used to send a keyset cursor and repeat page 1.
    page.click("#search-submit")
    page.wait_for_selector("#search-pagination .pager")
    page.select_option("#search-page-size", "10")
    page.wait_for_function(
        "() => document.querySelector('#search-page-jump')?.value === '1'"
    )

    pager = page.locator("#search-pagination .pager")
    assert pager.count() == 1
    assert page.locator("#search-page-jump").bounding_box()["width"] == 81
    assert page.locator("#search-page-jump").bounding_box()["height"] == 32
    assert page.locator("#search-page-size").bounding_box()["height"] == 32

    first = page.locator('[data-page-target="first"]')
    prev = page.locator('[data-page-target="prev"]')
    next_button = page.locator('[data-page-target="next"]')
    last = page.locator('[data-page-target="last"]')
    assert first.is_disabled() and prev.is_disabled()
    assert not next_button.is_disabled() and not last.is_disabled()

    next_button.click()
    page.wait_for_function(
        "() => document.querySelector('#search-page-jump')?.value === '2'"
    )
    assert "Document 10" in page.locator("#search-results-body").inner_text()
    assert not prev.is_disabled()
    assert all("cursor" not in request for request in search_requests)

    last.click()
    page.wait_for_function(
        "() => document.querySelector('#search-page-jump')?.value === '3'"
    )
    assert next_button.is_disabled() and last.is_disabled()

    page.locator("#search-page-jump").fill("2")
    page.locator("#search-page-jump").dispatch_event("change")
    page.wait_for_function(
        "() => document.querySelector('#search-results-body')?.innerText.includes('Document 10')"
    )

    first.click()
    page.wait_for_function(
        "() => document.querySelector('#search-page-jump')?.value === '1'"
    )
    page.select_option("#search-page-size", "25")
    page.wait_for_function(
        "() => document.querySelector('#search-page-jump')?.value === '1'"
    )
    assert next_button.is_disabled()
    assert last.is_disabled()

    # The same shared pager must work in tags-only mode.
    page.check("#search-tags-only")
    page.click("#search-submit")
    page.wait_for_selector("#tag-pagination .pager")
    page.select_option("#tag-page-size", "10")
    page.wait_for_function(
        "() => document.querySelector('#tag-page-jump')?.value === '1'"
    )
    tag_next = page.locator('#tag-pagination [data-page-target="next"]')
    assert not tag_next.is_disabled()
    tag_next.click()
    page.wait_for_function(
        "() => document.querySelector('#tag-page-jump')?.value === '2'"
    )
    assert "TAG-10" in page.locator("#tag-results-body").inner_text()
