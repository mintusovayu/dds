"""P2: командная палитра, уведомления, плотность."""

from __future__ import annotations

from playwright.sync_api import Page


def test_command_palette_opens_filters_and_executes(admin_page: Page) -> None:
    page = admin_page
    page.keyboard.press("Control+Alt+Shift+K")
    palette = page.locator(".command-palette")
    assert palette.is_visible()
    assert page.locator(".command-palette__item").count() >= 8
    assert page.evaluate("document.activeElement.id") == "command-palette-input"

    page.fill("#command-palette-input", "плот")
    assert page.locator(".command-palette__item").count() == 1
    page.keyboard.press("Enter")
    assert palette.is_hidden()
    assert page.evaluate(
        "document.documentElement.getAttribute('data-density')"
    ) == "compact"
    assert page.evaluate("localStorage.getItem('dds_density')") == "compact"


def test_command_palette_escape_and_focus_search(admin_page: Page) -> None:
    page = admin_page
    page.keyboard.press("Control+K")
    assert page.locator(".command-palette").is_hidden()
    page.keyboard.press("Control+Alt+K")
    assert page.locator(".command-palette").is_hidden()
    page.keyboard.press("Control+Alt+Shift+K")
    page.keyboard.press("Escape")
    assert page.locator(".command-palette").is_hidden()

    page.keyboard.press("Control+Alt+Shift+K")
    page.fill("#command-palette-input", "фокус")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "search-input"


def test_notifications_success_error_and_close(admin_page: Page) -> None:
    page = admin_page
    page.evaluate(
        "window.dispatchEvent(new CustomEvent('dds:operation-complete', "
        "{detail: {type: 'index-refresh', label: 'Проверка индекса', ok: true}}))"
    )
    toast = page.locator(".dds-toast").first
    assert toast.is_visible()
    assert "завершено" in toast.inner_text()
    page.locator(".dds-toast__close").first.click()
    assert page.locator(".dds-toast").count() == 0

    page.evaluate(
        "window.dispatchEvent(new CustomEvent('dds:operation-complete', "
        "{detail: {type: 'database-health', label: 'Проверка БД', "
        "ok: false, error: 'timeout'}}))"
    )
    error_toast = page.locator(".dds-toast").first
    assert "timeout" in error_toast.inner_text()
    assert "dds-toast--error" in error_toast.get_attribute("class")


def test_density_persists_after_reload(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("window.DDSDensity.set('compact')")
    assert page.evaluate(
        "document.documentElement.getAttribute('data-density')"
    ) == "compact"
    page.reload()
    page.wait_for_selector("#search-form")
    assert page.evaluate(
        "document.documentElement.getAttribute('data-density')"
    ) == "compact"
    page.evaluate("window.DDSDensity.set('comfortable')")


def test_settings_density_control(admin_page: Page) -> None:
    page = admin_page
    page.evaluate("window.DDSDensity.set('comfortable')")
    page.click("#activity-settings")
    page.wait_for_selector("#settings-modal")
    page.click('[data-section="interface"]')
    page.wait_for_selector("#settings-density")
    select = page.locator("#settings-density")
    assert select.input_value() == "comfortable"
    select.select_option("compact")
    assert page.evaluate(
        "document.documentElement.getAttribute('data-density')"
    ) == "compact"
    assert page.evaluate("localStorage.getItem('dds_density')") == "compact"
    page.evaluate("window.DDSDensity.set('comfortable')")
    normal_padding = page.locator(".table th").first.evaluate(
        "(el) => getComputedStyle(el).paddingTop"
    )
    page.evaluate("window.DDSDensity.set('compact')")
    compact_padding = page.locator(".table th").first.evaluate(
        "(el) => getComputedStyle(el).paddingTop"
    )
    assert compact_padding != normal_padding
    page.evaluate("window.DDSDensity.set('comfortable')")


def test_saved_search_user_scope_and_delete(admin_page: Page) -> None:
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate("(k) => localStorage.removeItem(k)", key)
    page.fill("#search-input", "test-save-delete")
    page.click("#save-search")
    assert page.locator("#save-search-status").count() == 0
    assert page.locator("#saved-searches-inline").is_visible()
    assert page.locator("#save-search").evaluate(
        "e => e.classList.contains('is-saved')"
    )
    keys = page.evaluate(
        "Object.keys(localStorage).filter(k => k.startsWith('dds_saved_searches'))"
    )
    assert key in keys
    page.click(".saved-searches-inline__remove")
    assert page.locator("#saved-searches-inline").is_hidden()
    assert page.evaluate("(k) => localStorage.getItem(k)", key) == "[]"


def test_saved_search_restores_filter(admin_page: Page) -> None:
    page = admin_page
    username = page.locator("#main-init-data").get_attribute("data-username")
    key = "dds_saved_searches:" + username
    page.evaluate("(k) => localStorage.removeItem(k)", key)
    page.fill("#filter-object", "7350")
    page.wait_for_timeout(500)
    suggestions = page.locator("#filter-object-dropdown .autocomplete-row")
    if suggestions.count() == 0:
        return
    suggestions.first.click()
    page.fill("#search-input", "saved-filter")
    page.click("#save-search")
    assert page.locator("#saved-searches-inline").is_visible()
    page.click(".saved-searches-inline__item")
    page.wait_for_timeout(300)
    assert page.input_value("#filter-object") == "7350"
    assert page.locator("#active-filters-list .active-filter-chip").count() >= 1


def test_command_palette_f2_fallback(admin_page: Page) -> None:
    page = admin_page
    page.keyboard.press("F2")
    assert page.locator(".command-palette").is_visible()
    page.keyboard.press("Escape")


def test_command_palette_shortcut_is_layout_independent(admin_page: Page) -> None:
    page = admin_page
    page.evaluate(
        "document.dispatchEvent(new KeyboardEvent('keydown', {"
        "key: 'л', code: 'KeyK', ctrlKey: true, altKey: true, "
        "shiftKey: true, bubbles: true, cancelable: true}))"
    )
    assert page.locator(".command-palette").is_visible()
    page.keyboard.press("Escape")
