"""Тесты supervisor: maintenance, health и HTTP-proxy."""

from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dds_web.bootstrap.startup_status import read_startup_status, write_startup_status
from dds_web.bootstrap.supervisor import SupervisorState, _Handler, _restart_delay


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _ChildHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        if self.headers.get("Upgrade", "").lower() == "websocket":
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.end_headers()
            self.wfile.flush()
            try:
                while True:
                    data = self.connection.recv(4096)
                    if not data:
                        break
                    self.connection.sendall(b"echo:" + data)
            except OSError:
                pass
            return
        if self.path.endswith("/nope.css"):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps({"path": self.path, "child": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length)
        body = json.dumps({"echo": payload.decode(), "child": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        return


def _start_child() -> tuple[ThreadingHTTPServer, int]:
    port = _free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), _ChildHandler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def _start_supervisor(state: SupervisorState) -> tuple[ThreadingHTTPServer, int]:
    _Handler.supervisor = state
    port = _free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def _get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_status_file_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "status.json"
    write_startup_status(path, phase="database", message="check", started_at=123.0)
    status = read_startup_status(path)
    assert status is not None
    assert status["phase"] == "database"
    assert status["message"] == "check"
    assert status["started_at"] == 123.0


def test_health_and_maintenance_before_ready(tmp_path: Path) -> None:
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    write_startup_status(
        state.status_path,
        phase="migration",
        message="v16",
        started_at=1.0,
    )
    supervisor, port = _start_supervisor(state)
    try:
        health_status, health_body = _get(f"http://127.0.0.1:{port}/healthz")
        page_status, page_body = _get(f"http://127.0.0.1:{port}/")
        api_status, _ = _get(f"http://127.0.0.1:{port}/api/search?q=x")
        status_status, status_body = _get(f"http://127.0.0.1:{port}/api/bootstrap/status")
        assert health_status == 503
        assert json.loads(health_body)["phase"] == "migration"
        assert page_status == 503
        page_text = page_body.decode()
        assert "DDS запускается" in page_text
        assert "/static/css/base.css" in page_text
        assert 'class="app-container' in page_text
        assert "boot-sidebar" in page_text
        assert 'id="action-token"' in page_text
        css_status, css_body = _get(f"http://127.0.0.1:{port}/static/css/base.css")
        assert css_status == 200
        assert b"app-container" in css_body
        resp_status, resp_body = _get(f"http://127.0.0.1:{port}/static/css/responsive.css")
        assert resp_status == 200
        assert b"Mobile layout" in resp_body
        missing_status, _ = _get(f"http://127.0.0.1:{port}/static/css/nope.css")
        assert missing_status == 404
        assert api_status == 503
        assert status_status == 200
        assert json.loads(status_body)["worker_alive"] is False
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_proxy_get_post_after_ready(tmp_path: Path) -> None:
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.ready = True
    supervisor, port = _start_supervisor(state)
    try:
        get_status, get_body = _get(f"http://127.0.0.1:{port}/hello?x=1")
        assert get_status == 200
        assert json.loads(get_body)["path"] == "/hello?x=1"

        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/set",
            data=b"value",
            method="POST",
            headers={"Content-Type": "text/plain"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 200
            assert json.loads(response.read())["echo"] == "value"
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_retry_endpoint_without_token_is_forbidden(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DDS_SUPERVISOR_ACTION_TOKEN", raising=False)
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/retry",
            data=b"",
            method="POST",
        )
        try:
            urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("loopback must not bypass the action token")
        assert state.consume_restart_request() is False
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_retry_endpoint_requires_token_for_remote(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/retry",
            data=b"",
            method="POST",
        )
        try:
            urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("запрос без токена должен быть отклонён")

        request.add_header("X-DDS-Supervisor-Token", "secret")
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 202
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_restart_delay_backoff() -> None:
    assert [_restart_delay(i) for i in range(6)] == [1, 2, 4, 8, 16, 30]


def test_websocket_proxy_tunnel(tmp_path: Path) -> None:
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.ready = True
    supervisor, port = _start_supervisor(state)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            request = (
                "GET /ws HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
            )
            client.sendall(request.encode())
            response = b""
            while b"\r\n\r\n" not in response:
                response += client.recv(4096)
            assert b"101" in response.split(b"\r\n", 1)[0]
            client.sendall(b"hello")
            echoed = client.recv(4096)
            assert echoed == b"echo:hello"
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_migrate_endpoint_with_token(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/migrate",
            data=b"",
            method="POST",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 202
        assert state.consume_restart_request() is True
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_restore_requires_path_and_confirm(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/restore",
            data=json.dumps({}).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-DDS-Supervisor-Token": "secret",
            },
        )
        try:
            urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
        else:
            raise AssertionError("restore без параметров должен быть отклонён")
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_state_action_backup(tmp_path: Path) -> None:
    state = SupervisorState(tmp_path / "status.json", 1)
    done = threading.Event()

    def action() -> dict[str, object]:
        done.set()
        return {"ok": True}

    assert state.start_action("backup", action) is True
    assert done.wait(2)
    for _ in range(20):
        if not state.action:
            break
        threading.Event().wait(0.05)
    assert state.action_result == {"ok": True}
    assert state.action_message == "готово"


def test_backup_action_creates_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    from dds_core.infrastructure.database import DatabaseManager
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

    db_path = tmp_path / "dds.db"
    adapter = SQLiteAdapter(str(db_path))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()

    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.db_path = str(db_path)
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/backup",
            data=b"",
            method="POST",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 202
        for _ in range(100):
            if not state.action:
                break
            threading.Event().wait(0.05)
        assert state.action_result is not None
        backup = Path(str(state.action_result["backup"]))
        assert backup.is_file()
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_maintenance_exposes_all_themes_and_css(tmp_path: Path) -> None:
    themes = ["coffee", "dark", "green", "nord", "ocean", "paper", "contrast"]
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        page_status, page_body = _get(f"http://127.0.0.1:{port}/")
        assert page_status == 503
        page_text = page_body.decode()
        for theme in themes:
            assert f'value="{theme}"' in page_text
            css_status, css_body = _get(f"http://127.0.0.1:{port}/static/css/theme-{theme}.css")
            assert css_status == 200
            assert b"--bg-editor" in css_body
        for name, marker in (
            ("tokens.css", b"--bg-editor"),
            ("components.css", b".pager"),
            ("dwg_viewer.css", b".dwg-viewer"),
            ("design.css", b".login-page"),
            ("responsive.css", b"@media"),
        ):
            status, body = _get(f"http://127.0.0.1:{port}/static/css/{name}")
            assert status == 200, name
            assert marker in body, name
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_supervisor_log_rotation(tmp_path: Path) -> None:
    from dds_web.bootstrap.supervisor import _rotate_log_file

    log = tmp_path / "worker.log"
    log.write_bytes(b"x" * 100)
    _rotate_log_file(log, max_bytes=10, backups=2)
    assert log.is_file()
    assert (tmp_path / "worker.log.1").read_bytes() == b"x" * 100
    assert log.stat().st_size == 0
    log.write_bytes(b"y" * 100)
    _rotate_log_file(log, max_bytes=10, backups=2)
    assert (tmp_path / "worker.log.2").is_file()


def test_supervisor_accept_backlog_is_burst_sized() -> None:
    from dds_web.bootstrap.supervisor import _SupervisorHTTPServer

    assert _SupervisorHTTPServer.request_queue_size >= 128


def test_public_status_does_not_expose_logs_or_paths(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.db_path = str(tmp_path / "dds.db")
    state.append_log("secret-path /root/dds.db")
    supervisor, port = _start_supervisor(state)
    try:
        status_code, body = _get(f"http://127.0.0.1:{port}/api/bootstrap/status")
        assert status_code == 200
        payload = json.loads(body)
        assert "log_tail" not in payload
        assert str(tmp_path) not in body.decode()

        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/status",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            full = json.loads(response.read())
        assert "log_tail" in full
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_run_supervisor_binds_loopback_and_stops(tmp_path, monkeypatch) -> None:
    import json
    import time

    import dds_web.bootstrap.process_control as process_control
    import dds_web.bootstrap.supervisor as sup

    status_path = tmp_path / "startup-status.json"
    monkeypatch.setenv("DDS_STARTUP_STATUS_FILE", str(status_path))
    monkeypatch.setenv("DDS_SUPERVISOR_MAX_RESTARTS", "1")
    monkeypatch.setattr(sup, "_free_port", lambda: 0)
    monkeypatch.setattr(sup, "_probe_ready", lambda _port: True)
    monkeypatch.setattr(process_control, "terminate_process_tree", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(sup.signal, "signal", lambda *_args, **_kwargs: None)

    servers = []
    children = []

    class _Server:
        def __init__(self, address, handler):
            self.address = address
            self.handler = handler
            servers.append(self)

        def serve_forever(self, poll_interval=0.5):
            _ = poll_interval
            time.sleep(0.1)

        def shutdown(self):
            return None

        def server_close(self):
            return None

    class _Child:
        pid = 4242
        returncode = None
        stdout = None

        def poll(self):
            return None

    monkeypatch.setattr(sup, "_SupervisorHTTPServer", _Server)
    monkeypatch.setattr(
        sup.subprocess, "Popen", lambda *_args, **_kwargs: children.append(_Child()) or children[-1]
    )

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "dds": {
                    "db_path": str(tmp_path / "dds.db"),
                    "log_directory": str(tmp_path / "logs"),
                }
            }
        ),
        encoding="utf-8",
    )
    sup.run_supervisor(str(config), "127.0.0.1", 9999)

    assert servers[0].address == ("127.0.0.1", 9999)
    assert children
    assert status_path.exists()
    assert "stopped" in status_path.read_text(encoding="utf-8")


def test_action_token_file_rotates_without_restart(tmp_path, monkeypatch) -> None:
    from dds_web.bootstrap.supervisor_http import _Handler

    token_file = tmp_path / "supervisor-token.txt"
    token_file.write_text("first\n", encoding="utf-8")
    token_file.chmod(0o600)
    monkeypatch.delenv("DDS_SUPERVISOR_ACTION_TOKEN", raising=False)
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN_FILE", str(token_file))

    handler = object.__new__(_Handler)
    handler.headers = {"X-DDS-Supervisor-Token": "first"}
    assert handler._action_allowed() is True

    token_file.write_text("second\n", encoding="utf-8")
    assert handler._action_allowed() is False
    handler.headers["X-DDS-Supervisor-Token"] = "second"
    assert handler._action_allowed() is True


def test_maintenance_redesign_contains_all_operational_elements() -> None:
    from dds_web.bootstrap.supervisor_maintenance import _maintenance_html

    html = _maintenance_html(
        {
            "phase": "database",
            "message": "backup: сжатие 42%",
            "ready": False,
            "stage": "compress",
            "progress": 42.0,
            "bytes_done": 42,
            "bytes_total": 100,
            "action": "backup",
        }
    )
    for element in (
        'id="operation-card"',
        'id="operation-bar"',
        'id="op-stage"',
        'id="op-bytes"',
        "Опасная зона",
        'id="restore"',
        'id="diag-rss"',
        'id="diag-cache"',
        'id="diag-disk"',
        "Текущая операция",
    ):
        assert element in html
    assert "backup: сжатие 42%" in html


def test_all_theme_stylesheets_are_served(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        for theme in ("dark", "coffee", "green", "nord", "ocean", "paper", "contrast"):
            status, body = _get(f"http://127.0.0.1:{port}/static/css/theme-{theme}.css")
            assert status == 200
            assert body
        status, body = _get(f"http://127.0.0.1:{port}/static/css/supervisor.css")
        assert status == 200
        assert b"boot-sidebar" in body
        status, body = _get(f"http://127.0.0.1:{port}/static/js/supervisor.js")
        assert status == 200
        assert b"__SUPERVISOR_STATE__" in body
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/telemetry",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            status = response.status
            body = response.read()
        assert status == 200
        assert "events" in body.decode()
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_supervisor_snapshot_has_diagnostics(tmp_path: Path) -> None:
    state = SupervisorState(tmp_path / "status.json", 1)
    snapshot = state.snapshot()
    assert "rss_mb" in snapshot
    assert "disk_free_mb" in snapshot
    assert "open_files" in snapshot
    assert "cache_mb" in snapshot


def test_telemetry_requires_action_token(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    supervisor, port = _start_supervisor(state)
    try:
        status, _ = _get(f"http://127.0.0.1:{port}/api/bootstrap/telemetry")
        assert status == 403
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_backup_uses_active_db_from_startup_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    from dds_core.infrastructure.database import DatabaseManager
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
    from dds_web.bootstrap.startup_status import write_startup_status

    active = tmp_path / "active.db"
    adapter = SQLiteAdapter(str(active))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    status = tmp_path / "status.json"
    write_startup_status(
        status,
        phase="database",
        message="recovery",
        db_path=str(active),
        database_mode="recovery",
    )
    child, child_port = _start_child()
    state = SupervisorState(status, child_port)
    state.db_path = str(tmp_path / "missing-original.db")
    supervisor, port = _start_supervisor(state)
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/backup",
            data=b"",
            method="POST",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 202
        for _ in range(100):
            if not state.action:
                break
            threading.Event().wait(0.05)
        assert state.action_result is not None
        assert state.action_result["source"] == str(active)
    finally:
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_supervisor_backup_rejected_while_maintenance_busy(tmp_path: Path, monkeypatch) -> None:
    from dds_core.infrastructure.maintenance_lock import acquire, release

    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.db_path = str(tmp_path / "dds.db")
    supervisor, port = _start_supervisor(state)
    lock = acquire(tmp_path, "restore")
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/backup",
            data=b"",
            method="POST",
            headers={"X-DDS-Supervisor-Token": "secret"},
        )
        try:
            urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 409
        else:
            raise AssertionError("backup must be rejected while restore is active")
    finally:
        release(lock)
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()


def test_supervisor_restore_rejected_while_backup_busy(tmp_path: Path, monkeypatch) -> None:
    from dds_core.infrastructure.maintenance_lock import acquire, release

    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    child, child_port = _start_child()
    state = SupervisorState(tmp_path / "status.json", child_port)
    state.db_path = str(tmp_path / "dds.db")
    supervisor, port = _start_supervisor(state)
    lock = acquire(tmp_path, "backup")
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/bootstrap/restore",
            data=json.dumps({"backup_path": "x.db", "confirm": True}).encode(),
            method="POST",
            headers={
                "X-DDS-Supervisor-Token": "secret",
                "Content-Type": "application/json",
            },
        )
        try:
            urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as exc:
            assert exc.code == 409
        else:
            raise AssertionError("restore must be rejected while backup is active")
    finally:
        release(lock)
        supervisor.shutdown()
        supervisor.server_close()
        child.shutdown()
        child.server_close()
