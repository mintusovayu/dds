"""Настройки сканирования блокируются во время refresh индекса."""

from __future__ import annotations

from playwright.sync_api import Page

_STATUS = {
    "phase": "primary",
    "status": "completed_with_errors",
    "documents": 154060,
    "total_files": 157570,
    "processed_files": 157570,
    "current_file": "",
    "progress_percent": 100.0,
    "indexed_files": 0,
    "duplicate_files": 3271,
    "skipped_files": 154253,
    "error_files": 46,
    "stage": "done",
    "elapsed_seconds": 826.0,
    "rate_files_per_second": 190.0,
    "secondary_pending": False,
    "eta_seconds": None,
    "index_refresh_running": True,
}


def test_start_scan_disabled_while_index_refresh(admin_page: Page) -> None:
    page = admin_page
    page.route(
        "**/api/scan/status",
        lambda route: route.fulfill(json=_STATUS),
    )
    page.click("#activity-settings")
    page.wait_for_selector("#settings-modal")
    page.click('[data-section="scan"]')
    page.wait_for_selector("#settings-btn-start-scan")
    button = page.locator("#settings-btn-start-scan")
    assert button.is_disabled()
    assert "обновление индекса" in button.inner_text().lower()
