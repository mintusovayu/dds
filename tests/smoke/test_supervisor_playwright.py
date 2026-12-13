"""Browser E2E for the supervisor maintenance UI."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dds_web.bootstrap.supervisor import SupervisorState, _Handler
from playwright.sync_api import sync_playwright


class _ChildHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_args) -> None:
        return


def _free_port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_supervisor_ui_e2e(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DDS_SUPERVISOR_ACTION_TOKEN", raising=False)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache" / "ms-playwright"))
    child = ThreadingHTTPServer(("127.0.0.1", _free_port()), _ChildHandler)
    threading.Thread(target=child.serve_forever, daemon=True).start()
    state = SupervisorState(tmp_path / "status.json", child.server_address[1])
    had_supervisor = hasattr(_Handler, "supervisor")
    original_supervisor = getattr(_Handler, "supervisor", None)
    _Handler.supervisor = state
    server = ThreadingHTTPServer(("127.0.0.1", _free_port()), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        errors: list[BaseException] = []

        def _run_browser() -> None:
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch()
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_address[1]}/")
                    for element_id in (
                        "operation-card",
                        "restore",
                        "diag-rss",
                        "boot-theme",
                        "retry",
                        "backup",
                        "backup-select",
                        "action-token",
                        "operation-shell",
                        "status-phase",
                    ):
                        assert page.locator(f"#{element_id}").count() == 1, element_id
                    assert page.locator(".boot-danger").count() == 1
                    assert page.locator("#diag-rss").count() == 1
                    assert page.locator("#boot-theme option").count() == 7
                    for theme in ("dark", "coffee", "green", "nord", "ocean", "paper", "contrast"):
                        page.select_option("#boot-theme", theme)
                        assert page.get_attribute("#theme-stylesheet", "href") == (
                            f"/static/css/theme-{theme}.css"
                        )
                    page.evaluate(
                        "render({phase:'database', message:'backup', ready:false, progress:42})"
                    )
                    assert not page.locator("#operation-card").is_visible()
                    boxes = page.evaluate(
                        """(() => {
                        const box = (s) => document.querySelector(s).getBoundingClientRect();
                        return {p: box('.boot-card--progress'), a: box('.boot-card--controls'),
                                g: box('.boot-grid'), b: box('.boot-bottom-grid'),
                                h: box('.boot-hero'), badge: box('#phase-badge')};
                        })()"""
                    )
                    assert abs(boxes["p"]["height"] - boxes["a"]["height"]) <= 1
                    assert 0 <= boxes["b"]["y"] - (boxes["g"]["y"] + boxes["g"]["height"]) <= 12
                    assert boxes["h"]["height"] <= 60
                    assert (
                        abs(
                            (boxes["h"]["y"] + boxes["h"]["height"] / 2)
                            - (boxes["badge"]["y"] + boxes["badge"]["height"] / 2)
                        )
                        <= 12
                    )
                    page.evaluate(
                        """render({phase:'database', message:'backup', ready:false,
                        action:'backup', stage:'compress', progress:42,
                        bytes_done:42, bytes_total:100})"""
                    )
                    assert page.locator("#retry").is_disabled()
                    assert page.locator("#backup").is_disabled()
                    assert page.locator("#op-stage").inner_text() == "compress"
                    assert "42" in page.locator("#op-percent").inner_text()
                    assert page.locator("#operation-shell").get_attribute("aria-valuenow") == "42"
                    page.evaluate(
                        "render({phase:'database', ready:false, progress:42, age_seconds:30})"
                    )
                    assert "устарело" in page.locator("#top-freshness").inner_text().lower()
                    assert page.locator("#stale-banner").is_visible()
                    page.evaluate("render({phase:'failed', ready:false, last_crash_error:'boom'})")
                    assert "внимание" in page.locator("#hero-title").inner_text().lower()
                    page.evaluate("render({phase:'stopped', ready:false})")
                    assert page.locator("#hero-title").inner_text()
                    page.evaluate("render({phase:'ready', ready:true})")
                    assert "готов" in page.locator("#hero-title").inner_text().lower()
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.locator("#operation-card").is_visible()
                    assert page.locator("#action-token").is_visible()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= "
                        "document.documentElement.clientWidth + 1"
                    )
                    page.locator("#action-token").focus()
                    assert page.evaluate("document.activeElement.id") == "action-token"
                    page.locator('[data-admin-tab="backup"]').click()
                    assert page.locator("#admin-panel-backup").is_visible()
                    assert page.locator("#admin-panel-retry").is_hidden()
                    page.locator('[data-admin-tab="restore"]').click()
                    page.locator(".boot-danger summary").click()
                    assert page.locator(".boot-danger").evaluate("el => el.open") is True
                    browser.close()
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=_run_browser)
        thread.start()
        thread.join(timeout=30)
        assert not thread.is_alive(), "browser E2E timed out"
        if errors:
            raise errors[0]
    finally:
        server.shutdown()
        server.server_close()
        child.shutdown()
        child.server_close()
        if had_supervisor:
            _Handler.supervisor = original_supervisor
        else:
            delattr(_Handler, "supervisor")
