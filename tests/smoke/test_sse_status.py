"""SSE-ошибка не должна циклически переключать статус-бар."""

from __future__ import annotations

from playwright.sync_api import Page


def test_sse_error_settles_to_index_status(admin_page: Page) -> None:
    page = admin_page
    page.route("**/api/scan/progress*", lambda route: route.abort())
    page.evaluate("window.DDSApp.startScanMonitoring()")
    samples: list[str] = []
    for _ in range(12):
        page.wait_for_timeout(200)
        samples.append(
            page.locator("#statusbar-scan").inner_text() + " | " +
            page.locator("#statusbar-index").inner_text()
        )
    # После abort SSE должны быть только переход в fallback и
    # финальное состояние индекса; без ежесекундного цикла.
    transitions = [value for index, value in enumerate(samples) if index == 0 or value != samples[index - 1]]
    assert len(transitions) <= 2
    assert "нет live-обновлений" in transitions[0] or "Индекс:" in transitions[0]
    assert transitions[-1] == samples[-1]
