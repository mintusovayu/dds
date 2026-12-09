"""Supervisor telemetry client."""

from __future__ import annotations

import http.server
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from dds_web.supervisor_client import fetch_supervisor_telemetry


@contextmanager
def _server() -> Iterator[str]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            body = b'{"events": [{"event_type": "worker.ready"}]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_fetch_supervisor_telemetry(monkeypatch) -> None:
    with _server() as url:
        monkeypatch.setenv("DDS_SUPERVISOR_TELEMETRY_URL", url)
        payload = fetch_supervisor_telemetry()
    assert payload["available"] is True
    assert payload["events"][0]["event_type"] == "worker.ready"
