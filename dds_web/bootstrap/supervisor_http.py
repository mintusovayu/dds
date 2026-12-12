"""HTTP handler and server for the DDS supervisor."""

from __future__ import annotations

import hmac
import http.client
import json
import os
import socket
import stat
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from dds_web.bootstrap.supervisor import SupervisorState
from dds_core.infrastructure.maintenance_lock import inspect_lock
from dds_web.bootstrap.supervisor_maintenance import (
    _fast_backup_candidates,
    _maintenance_html,
    maintenance_busy_payload,
)
from dds_web.bootstrap.supervisor_network import _canonical_client_ip

_MAX_PROXY_BODY_BYTES = 100 * 1024 * 1024
_MAX_ADMIN_JSON_BYTES = 64 * 1024

_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


class _SupervisorHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server with a burst-sized accept backlog."""

    daemon_threads = True
    # socketserver default is 5; monitoring/health bursts and browser
    # preconnects can overflow it and add ~1s TCP retry latency.
    request_queue_size = 128


class _Handler(BaseHTTPRequestHandler):
    """HTTP handler: maintenance, health, proxy."""

    supervisor: SupervisorState
    server_version = "DDS-Supervisor/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, _format: str, *_args: object) -> None:
        # Не засоряем консоль access-строками maintenance-сервера.
        return

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def _send_maintenance(self) -> None:
        snap = (
            self.supervisor.snapshot()
            if self._action_allowed()
            else self.supervisor.public_snapshot()
        )
        body = _maintenance_html(snap).encode("utf-8")
        self.send_response(503 if not snap.get("ready") else 200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def _serve_css(self, path: str) -> None:
        """Отдаёт base/tokens/design/components/responsive и theme-*.css."""
        name = Path(urllib.parse.unquote(path)).name
        if name not in {
            "base.css",
            "tokens.css",
            "design.css",
            "components.css",
            "dwg_viewer.css",
            "dwg_workspace.css",
            "responsive.css",
            "supervisor.css",
            "supervisor.js",
        } and not (name.startswith("theme-") and name.endswith(".css")):
            self._proxy("GET")
            return
        static_root = Path(__file__).resolve().parents[1] / "static"
        target = static_root / ("js" if name.endswith(".js") else "css") / name
        try:
            body = target.read_bytes()
        except OSError:
            self._send_json(404, {"detail": "asset not found"})
            return
        self.send_response(200)
        self.send_header(
            "Content-Type",
            ("application/javascript" if name.endswith(".js") else "text/css") + "; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > _MAX_ADMIN_JSON_BYTES:
            raise ValueError("admin JSON body too large")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw)
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    def _dispatch(self, method: str) -> None:
        state = self.supervisor
        path = self.path.split("?", 1)[0]
        if self.headers.get("Upgrade", "").lower() == "websocket":
            if not state.ready:
                self._send_json(503, {"detail": "DDS ещё запускается."})
                return
            self._proxy_websocket()
            return
        if path == "/healthz":
            snap = state.snapshot()
            self._send_json(
                200 if snap.get("ready") else 503,
                {
                    "status": "ready" if snap.get("ready") else "starting",
                    "ready": bool(snap.get("ready")),
                    "phase": snap.get("phase", "starting"),
                    "elapsed_seconds": snap.get("elapsed_seconds", 0),
                },
            )
            return
        if path == "/api/bootstrap/telemetry" and method == "GET":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token supervisor."})
                return
            self._send_json(200, {"events": list(state.events)})
            return
        if path == "/api/bootstrap/status":
            self._send_json(
                200, state.snapshot() if self._action_allowed() else state.public_snapshot()
            )
            return
        if path.startswith(("/static/css/", "/static/js/")) and method == "GET":
            self._serve_css(path)
            return
        if path == "/api/bootstrap/retry" and method == "POST":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token supervisor."})
                return
            busy = inspect_lock(Path(state.db_path).resolve().parent)
            if busy is not None:
                self._send_json(409, maintenance_busy_payload(busy))
                return
            state.request_restart()
            self._send_json(202, {"message": "Перезапуск application worker запрошен."})
            return
        if path == "/api/bootstrap/backups" and method == "GET":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token."})
                return
            try:
                self._send_json(200, {"candidates": _fast_backup_candidates(state.db_path)})
            except Exception as exc:
                self._send_json(500, {"detail": f"Ошибка списка backup: {exc}"})
            return
        if path == "/api/bootstrap/backup" and method == "POST":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token."})
                return
            from dds_core.infrastructure.database_backup import create_compressed_backup
            from dds_web.bootstrap.startup_status import read_startup_status

            status = read_startup_status(state.status_path) or {}
            active_db = str(status.get("db_path") or state.db_path)
            busy = inspect_lock(Path(active_db).resolve().parent)
            if busy is not None:
                self._send_json(409, maintenance_busy_payload(busy))
                return
            backup_dir = str(Path(active_db).resolve().parent / "backups")
            started = state.start_action(
                "backup",
                lambda: create_compressed_backup(
                    active_db,
                    backup_dir,
                    keep=int(getattr(state, "backup_keep", 0) or 0),
                    progress=lambda stage, done, total: setattr(
                        state,
                        "action_message",
                        f"{stage}: {int(done * 100 / total)}%" if total else stage,
                    ),
                ),
            )
            self._send_json(
                202 if started else 409,
                {"message": "Backup запущен." if started else "Действие уже выполняется."},
            )
            return
        if path == "/api/bootstrap/restore" and method == "POST":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token."})
                return
            payload = self._read_json_body()
            backup_path = str(payload.get("backup_path", ""))
            if not payload.get("confirm") or not backup_path:
                self._send_json(400, {"detail": "Нужны backup_path и confirm=true."})
                return
            busy = inspect_lock(Path(state.db_path).resolve().parent)
            if busy is not None:
                self._send_json(409, maintenance_busy_payload(busy))
                return

            def _restore() -> dict[str, Any]:
                from dds_core.infrastructure.database_recovery import (
                    list_backup_candidates,
                    restore_from_backup,
                )

                allowed = {str(item["path"]) for item in list_backup_candidates(state.db_path)}
                if backup_path not in allowed:
                    raise ValueError("backup не входит в список валидных кандидатов")
                if state.stop_worker_callback is not None:
                    state.stop_worker_callback()
                result = restore_from_backup(state.db_path, backup_path)
                if state.restart_worker_callback is not None:
                    state.restart_worker_callback()
                return result

            started = state.start_action("restore", _restore)
            self._send_json(
                202 if started else 409,
                {"message": "Restore запущен." if started else "Действие уже выполняется."},
            )
            return
        if path == "/api/bootstrap/migrate" and method == "POST":
            if not self._action_allowed():
                self._send_json(403, {"detail": "Требуется action token."})
                return
            busy = inspect_lock(Path(state.db_path).resolve().parent)
            if busy is not None:
                self._send_json(409, maintenance_busy_payload(busy))
                return
            state.request_restart()
            self._send_json(202, {"message": "Перезапуск/миграция запущены."})
            return
        if not state.ready:
            if path in ("/", "/index.html"):
                self._send_maintenance()
            else:
                self._send_json(
                    503,
                    {
                        "detail": "DDS ещё запускается.",
                        "phase": state.snapshot().get("phase", "starting"),
                    },
                )
            return
        self._proxy(method)

    def _action_allowed(self) -> bool:
        """Admin actions require the configured token, even from loopback.

        nginx proxies external requests from 127.0.0.1, so the TCP peer
        cannot be used as an authorization signal. If the token is not
        configured, every admin mutation is denied (fail closed).
        """
        token = os.environ.get("DDS_SUPERVISOR_ACTION_TOKEN", "")
        token_file = os.environ.get("DDS_SUPERVISOR_ACTION_TOKEN_FILE", "")
        if token_file:
            try:
                token_path = Path(token_file)
                if os.name != "nt":
                    mode = stat.S_IMODE(token_path.stat().st_mode)
                    if mode & 0o077:
                        return False
                token = token_path.read_text(encoding="utf-8").strip()
            except OSError:
                return False
        if not token:
            return False
        supplied = self.headers.get("X-DDS-Supervisor-Token", "")
        if not supplied:
            return False
        return hmac.compare_digest(supplied, token)

    def _proxy_websocket(self) -> None:
        """Туннелирует WebSocket-соединение к application worker."""
        state = self.supervisor
        try:
            upstream = socket.create_connection(("127.0.0.1", state.internal_port), timeout=10)
        except OSError as exc:
            self._send_json(502, {"detail": f"worker недоступен: {exc}"})
            return
        headers = [
            f"{self.command} {self.path} HTTP/1.1",
            f"Host: 127.0.0.1:{state.internal_port}",
        ]
        peer = self.client_address[0] if self.client_address else ""
        canonical = _canonical_client_ip(peer, self.headers)
        for key, value in self.headers.items():
            if key.lower() in {
                "host",
                "proxy-authenticate",
                "proxy-authorization",
                "te",
                "trailers",
                "x-real-ip",
                "x-forwarded-for",
                "x-dds-client-ip",
            }:
                continue
            headers.append(f"{key}: {value}")
        headers.append(f"X-DDS-Client-IP: {canonical}")
        upstream.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("latin-1"))
        response = b""
        try:
            while b"\r\n\r\n" not in response:
                chunk = upstream.recv(4096)
                if not chunk:
                    break
                response += chunk
        except OSError:
            upstream.close()
            self._send_json(502, {"detail": "worker не ответил на WebSocket handshake."})
            return
        self.connection.sendall(response)
        if not response.startswith(b"HTTP/1.1 101"):
            upstream.close()
            self.close_connection = True
            return
        client = self.connection

        def pump(source: socket.socket, target: socket.socket) -> None:
            try:
                while True:
                    data = source.recv(65536)
                    if not data:
                        break
                    target.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    target.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        first = threading.Thread(target=pump, args=(client, upstream), daemon=True)
        second = threading.Thread(target=pump, args=(upstream, client), daemon=True)
        first.start()
        second.start()
        first.join()
        second.join()
        upstream.close()
        self.close_connection = True

    def _proxy(self, method: str) -> None:
        state = self.supervisor
        body_length = 0
        length_header = self.headers.get("Content-Length")
        if length_header:
            try:
                length = int(length_header)
            except ValueError:
                self._send_json(400, {"detail": "invalid Content-Length"})
                return
            if length > _MAX_PROXY_BODY_BYTES:
                self._send_json(413, {"detail": "request body too large"})
                return
            if length > 0:
                body_length = length
        elif method in {"POST", "PUT", "PATCH"}:
            # Avoid blocking on an unbounded/chunked body: uploads must
            # declare Content-Length so the proxy can enforce the cap.
            self._send_json(411, {"detail": "Content-Length required for request body"})
            return
        peer = self.client_address[0] if self.client_address else ""
        canonical = _canonical_client_ip(peer, self.headers)
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in _HOP_BY_HOP
            and key.lower() != "host"
            and key.lower()
            not in {
                "x-real-ip",
                "x-forwarded-for",
                "x-forwarded-host",
                "x-dds-client-ip",
            }
        }
        original_host = self.headers.get("Host", "")
        headers["Host"] = f"127.0.0.1:{state.internal_port}"
        if original_host:
            headers["X-Forwarded-Host"] = original_host
        headers["X-DDS-Client-IP"] = canonical
        # /api/index/status?refresh=true сканирует 150k+ файлов.
        # Application-таймаут этой операции — 600 с, поэтому
        # supervisor не должен обрывать её на 60-й секунде.
        proxy_timeout = 60
        if "/api/index/status" in self.path and "refresh=true" in self.path:
            proxy_timeout = 620
        elif "/api/database/health" in self.path:
            # quick_check/integrity_check на 16 ГБ может идти десятки минут;
            # это фоновая операция, supervisor не должен её обрывать.
            proxy_timeout = 3000
        connection = http.client.HTTPConnection(
            "127.0.0.1",
            state.internal_port,
            timeout=proxy_timeout,
        )
        try:
            if body_length > 0:
                connection.putrequest(
                    method,
                    self.path,
                    skip_host=True,
                    skip_accept_encoding=True,
                )
                for key, value in headers.items():
                    connection.putheader(key, value)
                connection.endheaders()
                remaining = body_length
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        raise OSError("client body ended prematurely")
                    connection.send(chunk)
                    remaining -= len(chunk)
            else:
                connection.request(method, self.path, headers=headers)
            response = connection.getresponse()
        except Exception as exc:
            state.append_log(f"proxy error: {exc}")
            self._send_json(502, {"detail": "Application worker недоступен.", "error": str(exc)})
            connection.close()
            return
        self.send_response(response.status, response.reason)
        for key, value in response.getheaders():
            if key.lower() not in _HOP_BY_HOP and key.lower() != "content-length":
                self.send_header(key, value)
        if "Content-Length" in response.headers:
            self.send_header("Content-Length", response.headers["Content-Length"])
        else:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            try:
                while True:
                    chunk = response.read(8192)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        response.close()
        connection.close()
        self.close_connection = True
