"""P0: панель операций и разделённый статус-бар."""

from __future__ import annotations

from playwright.sync_api import Page


def test_operations_panel_opens_from_index(admin_page: Page) -> None:
    page = admin_page
    assert page.locator("#statusbar-index").is_visible()
    assert page.locator("#statusbar-job").is_hidden()
    page.click("#statusbar-index")
    panel = page.locator("#operations-panel")
    assert panel.is_visible()
    assert "Операции" in panel.inner_text()
    index_btn = page.locator("#operations-index").bounding_box()
    db_btn = page.locator("#operations-db").bounding_box()
    settings_btn = page.locator("#operations-settings").bounding_box()
    assert index_btn is not None and db_btn is not None and settings_btn is not None
    assert abs(index_btn["width"] - db_btn["width"]) <= 6
    assert settings_btn["width"] >= db_btn["width"] * 1.8
    page.click("#operations-close")
    assert panel.is_hidden()



def test_search_loading_supports_cancel(admin_page: Page) -> None:
    page = admin_page
    assert page.locator("#search-loading").count() == 1
    assert page.locator("#search-cancel").count() == 1
    assert page.locator(".search-loading__orb").count() == 1
    assert page.locator(".search-loading__mark").count() == 1


def test_active_filter_chips_render(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("""() => {
        FilterCoordinator.applySaved({object_code: "2840", only_as: true});
        document.getElementById("search-latest-only").checked = true;
        SearchPanel.render();
    }""")
    chips = page.locator("#active-filters-list .active-filter-chip")
    # latest_only больше не чип; O и AS — да.
    assert chips.count() == 2
    assert page.locator("#active-filters").is_visible()
    labels = chips.all_inner_texts()
    assert "2840" in labels[0]
    assert "AS" in labels[1]
