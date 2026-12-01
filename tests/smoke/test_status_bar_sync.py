"""Скрытые элементы статус-бара не должны отображаться."""

from __future__ import annotations

from playwright.sync_api import Page


def test_hidden_status_items_are_really_hidden(admin_page: Page) -> None:
    page = admin_page
    assert page.locator("#statusbar-index").is_visible()
    assert page.locator("#statusbar-job").is_hidden()
    assert page.locator("#statusbar-warnings").is_hidden()
    assert page.locator("#statusbar-operation").is_hidden()
    count = page.locator("#statusbar-results-count").inner_text()
    assert count.startswith("Документов:")
    assert "—" not in count
