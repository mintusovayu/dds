"""Supervisor запуска DDS.

Внешний порт принадлежит supervisor-процессу. Он сразу отдаёт
maintenance-страницу/health, а application worker запускается отдельным
процессом и инициализирует БД/компоненты. После готовности worker
запросы проксируются на его внутренний localhost-порт.
"""

from __future__ import annotations

import collections
import gzip
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dds_core.infrastructure.maintenance_lock import inspect_lock
from dds_web.bootstrap.startup_status import read_startup_status, write_startup_status
from dds_web.bootstrap.supervisor_http import _Handler, _SupervisorHTTPServer
from dds_web.bootstrap.supervisor_progress import (
    eta_seconds as _eta_seconds,
)
from dds_web.bootstrap.supervisor_progress import (
    public_snapshot as _public_snapshot,
)
from dds_web.bootstrap.supervisor_progress import (
    update_action_progress as _update_action_progress,
)


def _free_port() -> int:
    """Возвращает свободный localhost-порт для application worker."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _restart_delay(restart_count: int) -> int:
    """Экспоненциальная задержка перезапуска worker, максимум 30 секунд."""
    return min(30, 2 ** max(0, restart_count))


class SupervisorState:
    """Общее состояние supervisor и worker."""

    def __init__(self, status_path: Path, internal_port: int) -> None:
        self.status_path = status_path
        self.internal_port = internal_port
        self.started_at = time.monotonic()
        self.supervisor_pid = os.getpid()
        self.lock = threading.Lock()
        self.child: subprocess.Popen[str] | None = None
        self.ready = False
        self.error = ""
        self.tail: collections.deque[str] = collections.deque(maxlen=80)
        self.events: collections.deque[dict] = collections.deque(maxlen=500)
        self.restart_count = 0
        self.client_ip_secret = os.environ.get(
            "DDS_SUPERVISOR_CLIENT_IP_SECRET"
        ) or secrets.token_hex(32)
        self.restart_requested = False
        self.last_crash_error = ""
        self.last_crash_exit_code: int | None = None
        self.crash_history: collections.deque[dict[str, Any]] = collections.deque(maxlen=5)
        self.next_restart_at: float | None = None
        self.action = ""
        self.action_message = ""
        self.action_result: dict[str, Any] | None = None
        self.action_started_at: float | None = None
        self.action_stage = ""
        self.action_progress: float | None = None
        self.action_done = 0
        self.action_total = 0
        self.db_path = ""
        self.backup_keep = 0
        self.stop_worker_callback: Any = None
        self.restart_worker_callback: Any = None
        self._stop = threading.Event()

    def update_action_progress(self, stage: str, done: int = 0, total: int = 0) -> None:
        _update_action_progress(self, stage, done, total)

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            status = read_startup_status(self.status_path) or {}
            child_alive = bool(self.child is not None and self.child.poll() is None)
            maintenance = inspect_lock(Path(self.db_path).parent) if self.db_path else None
            return {
                **status,
                "ready": self.ready,
                "error": self.error or status.get("error", ""),
                "supervisor_pid": os.getpid(),
                "worker_pid": self.child.pid if self.child is not None else None,
                "worker_alive": child_alive,
                "elapsed_seconds": round(time.monotonic() - self.started_at, 1),
                "restart_count": self.restart_count,
                "last_crash_error": self.last_crash_error,
                "last_crash_exit_code": self.last_crash_exit_code,
                "crash_history": list(self.crash_history),
                "next_restart_in_seconds": (
                    max(0.0, round(self.next_restart_at - time.monotonic(), 1))
                    if self.next_restart_at is not None
                    else None
                ),
                "action": self.action,
                "action_message": self.action_message,
                "action_result": self.action_result,
                "action_started_at": self.action_started_at,
                "action_elapsed_seconds": (
                    round(time.monotonic() - self.action_started_at, 1)
                    if self.action_started_at is not None
                    else None
                ),
                "action_stage": self.action_stage,
                "action_progress": self.action_progress,
                "action_done": self.action_done,
                "action_total": self.action_total,
                "action_eta_seconds": _eta_seconds(
                    self.action_progress,
                    self.action_started_at,
                ),
                "log_tail": list(self.tail),
                "rss_mb": _rss_mb(),
                "disk_free_mb": _disk_free_mb(self.db_path),
                "maintenance": maintenance.as_dict() if maintenance else None,
                "open_files": _open_files(),
                "cache_mb": _cache_mb(),
            }

    def public_snapshot(self) -> dict[str, Any]:
        """Safe subset for unauthenticated maintenance polling."""
        return _public_snapshot(self)

    def start_action(self, name: str, func: Any) -> bool:
        """Запускает обслуживающее действие в фоне; одно действие за раз."""
        with self.lock:
            if self.action:
                return False
            self.action = name
            self.action_message = "выполняется"
            self.action_result = None
            self.action_started_at = time.monotonic()
            self.action_stage = "starting"
            self.action_progress = None
            self.action_done = 0
            self.action_total = 0
            self._event("action.started", name)

        def run() -> None:
            try:
                result = func()
                with self.lock:
                    self.action_result = result if isinstance(result, dict) else {"result": result}
                    self.action_message = "готово"
                    self.action_stage = "done"
                    self.action_progress = 100.0
                    self._event("action.completed", self.action or "action")
            except Exception as exc:
                with self.lock:
                    self.action_message = f"ошибка: {exc}"
                    self.action_stage = "failed"
                    self.action_progress = 100.0
                    self._event("action.failed", str(exc))
            finally:
                with self.lock:
                    self.action = ""

        threading.Thread(target=run, daemon=True).start()
        return True

    def _event(self, event_type: str, message: str) -> None:
        self.events.append({"event_type": event_type, "message": message, "timestamp": time.time()})

    def request_restart(self) -> None:
        with self.lock:
            self.restart_requested = True

    def consume_restart_request(self) -> bool:
        with self.lock:
            requested = self.restart_requested
            self.restart_requested = False
            return requested

    def append_log(self, line: str) -> None:
        with self.lock:
            self.tail.append(line.rstrip("\n"))

    def stop(self) -> None:
        self._stop.set()

    def should_stop(self) -> bool:
        return self._stop.is_set()


def _child_command(config_path: str, internal_port: int) -> list[str]:
    return [
        sys.executable,
        str(Path(__file__).resolve().parents[2] / "run.py"),
        "--worker",
        "--config",
        config_path,
        "--internal-port",
        str(internal_port),
    ]


def _rotate_log_file(
    log_file: Path,
    *,
    max_bytes: int = 10 * 1024 * 1024,
    backups: int = 5,
) -> None:
    """Ротирует supervisor log при превышении max_bytes."""
    if not log_file.is_file() or log_file.stat().st_size < max_bytes:
        return
    oldest = Path(f"{log_file}.{backups}")
    if oldest.is_file():
        try:
            with (
                oldest.open("rb") as source_file,
                gzip.open(Path(f"{oldest}.gz"), "wb") as target_file,
            ):
                while chunk := source_file.read(1024 * 1024):
                    target_file.write(chunk)
            oldest.unlink()
        except OSError:
            pass
    for index in range(backups, 0, -1):
        source = log_file if index == 1 else Path(f"{log_file}.{index - 1}")
        target = Path(f"{log_file}.{index}")
        if source.is_file():
            source.replace(target)
    log_file.touch()


def _read_child_log(stream: Any, state: SupervisorState, log_file: Path) -> None:
    _rotate_log_file(log_file)
    json_log = log_file.with_name(log_file.name + ".jsonl")
    _rotate_log_file(json_log)
    with (
        log_file.open("a", encoding="utf-8") as out,
        json_log.open("a", encoding="utf-8") as json_out,
    ):
        for line in iter(stream.readline, ""):
            stamp = datetime.now(UTC).isoformat(timespec="milliseconds")
            state.append_log(line)
            out.write(f"{stamp} {line}")
            out.flush()
            json_out.write(
                json.dumps(
                    {"ts": stamp, "source": "worker", "line": line.rstrip("\n")},
                    ensure_ascii=False,
                )
                + "\n"
            )
            json_out.flush()
            print(f"[worker] {line.rstrip()}", flush=True)
    stream.close()


def _rss_mb() -> float | None:
    try:
        import resource
        import sys

        value = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports KiB, macOS bytes.
        divisor = 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0
        return round(value / divisor, 1)
    except Exception:
        return None


def _open_files() -> int | None:
    try:
        return len(list(Path("/proc/self/fd").iterdir()))
    except OSError:
        return None


def _disk_free_mb(db_path: str) -> float | None:
    try:
        import shutil

        free = shutil.disk_usage(Path(db_path).resolve().parent).free
        return round(free / (1024 * 1024), 0)
    except OSError:
        return None


_cache_sample: tuple[float, float] | None = None


def _cache_mb() -> float | None:
    """Size of DDS preview cache, sampled at most once per 30 seconds."""
    global _cache_sample
    import tempfile

    now = time.monotonic()
    if _cache_sample is not None and now - _cache_sample[0] < 30:
        return _cache_sample[1]
    root = Path(
        os.environ.get("DDS_DWG_ASSET_CACHE", str(Path(tempfile.gettempdir()) / "dds-dwg-assets"))
    )
    total = 0
    try:
        for path in root.rglob("*"):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                continue
    except OSError:
        total = 0
    value = round(total / (1024 * 1024), 1)
    _cache_sample = (now, value)
    return value


def _probe_ready(port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/healthz",
            timeout=0.7,
        ) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def run_supervisor(config_path: str, host: str, port: int) -> None:
    """Запускает supervisor и перезапускает worker при падении."""
    internal_port = _free_port()
    status_path = Path(os.environ.get("DDS_STARTUP_STATUS_FILE", "dds-startup-status.json"))
    state = SupervisorState(status_path, internal_port)
    try:
        from .config_contract import resolve_config_paths

        config_payload = json.loads(Path(config_path).read_text(encoding="utf-8"))
        resolved_payload = resolve_config_paths(config_payload, config_path)
        state.db_path = str(
            resolved_payload.get("dds", {}).get("db_path", "dds_base/dds_database.db")
        )
        try:
            state.backup_keep = int(resolved_payload.get("dds", {}).get("backup_keep") or 0)
        except (TypeError, ValueError):
            state.backup_keep = 0
        log_directory = str(resolved_payload.get("dds", {}).get("log_directory") or "dds_logs")
    except (OSError, ValueError, TypeError):
        state.db_path = "dds_base/dds_database.db"
        log_directory = "dds_logs"
        state.backup_keep = 0
    Path(log_directory).mkdir(parents=True, exist_ok=True)
    log_file = Path(log_directory) / "dds-supervisor-worker.log"
    max_restarts = int(os.environ.get("DDS_SUPERVISOR_MAX_RESTARTS", "5"))
    child_env = {
        **os.environ,
        "DDS_STARTUP_STATUS_FILE": str(status_path),
        "DDS_SUPERVISOR_CHILD": "1",
        "DDS_SUPERVISOR_TELEMETRY_URL": f"http://127.0.0.1:{port}",
        "DDS_SUPERVISOR_CLIENT_IP_SECRET": state.client_ip_secret,
    }
    cmd = _child_command(config_path, internal_port)
    current_child: subprocess.Popen[str] | None = None
    worker_process_group = False

    from .process_control import process_group_kwargs, terminate_process_tree

    def stop_worker() -> None:
        nonlocal current_child
        child = current_child
        current_child = None
        state.ready = False
        if child is None or child.poll() is not None:
            return
        terminate_process_tree(
            child,
            timeout=15,
            kill_timeout=5,
            process_group=worker_process_group,
        )

    def start_worker() -> subprocess.Popen[str]:
        nonlocal current_child, worker_process_group
        current_child = subprocess.Popen(
            cmd,
            **process_group_kwargs(),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        worker_process_group = True
        state.child = current_child
        state.ready = False
        state.error = ""
        if current_child.stdout is not None:
            threading.Thread(
                target=_read_child_log,
                args=(current_child.stdout, state, log_file),
                daemon=True,
            ).start()
        state._event("worker.starting", f"pid={current_child.pid}")
        write_startup_status(
            status_path,
            phase="worker_starting",
            message=f"worker pid={current_child.pid}, internal port={internal_port}",
        )
        return current_child

    state.stop_worker_callback = stop_worker
    state.restart_worker_callback = lambda: state.request_restart()

    def monitor() -> None:
        nonlocal current_child
        child = start_worker()
        while not state.should_stop():
            if state.consume_restart_request():
                print("INFO:     Перезапуск worker по запросу...", flush=True)
                stop_worker()
                state.restart_count = 0
                state.next_restart_at = None
                child = start_worker()
                continue

            if child.poll() is not None:
                return_code = child.returncode
                state.ready = False
                state.child = None
                state.error = f"Application worker завершился с кодом {return_code}"
                with state.lock:
                    restoring = state.action == "restore"
                if restoring:
                    # Restore сам остановил worker; не запускаем его
                    # параллельно с заменой файла БД.
                    time.sleep(0.3)
                    continue
                state.last_crash_error = state.error
                state.last_crash_exit_code = return_code
                with state.lock:
                    state.crash_history.append(
                        {
                            "exit_code": return_code,
                            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                            "error": state.error,
                        }
                    )
                if state.should_stop():
                    return
                if state.restart_count >= max_restarts:
                    state.error = (
                        f"Application worker падает: {return_code}; "
                        f"лимит перезапусков {max_restarts} исчерпан"
                    )
                    write_startup_status(
                        status_path,
                        phase="failed",
                        message=state.error,
                        error=state.error,
                    )
                    # Stay alive so an explicit retry can reset the
                    # restart budget and start a fresh worker.
                    while not state.should_stop():
                        if state.consume_restart_request():
                            state.restart_count = 0
                            state.next_restart_at = None
                            child = start_worker()
                            break
                        time.sleep(0.5)
                    else:
                        return
                    continue
                delay = _restart_delay(state.restart_count)
                state.restart_count += 1
                state.next_restart_at = time.monotonic() + delay
                write_startup_status(
                    status_path,
                    phase="restarting",
                    message=f"worker перезапуск через {delay} с",
                    error=state.error,
                )
                print(
                    f"WARNING:  worker упал ({return_code}); перезапуск через {delay} с",
                    flush=True,
                )
                end = time.monotonic() + delay
                while time.monotonic() < end and not state.should_stop():
                    if state.consume_restart_request():
                        break
                    time.sleep(0.2)
                state.next_restart_at = None
                if state.should_stop():
                    return
                child = start_worker()
                continue

            if not state.ready and _probe_ready(internal_port):
                state.ready = True
                state.restart_count = 0
                state._event("worker.ready", "application worker ready")
                write_startup_status(
                    status_path,
                    phase="ready",
                    message="Application worker готов",
                    ready=True,
                )
                print(f"INFO:     Application worker готов: 127.0.0.1:{internal_port}", flush=True)
            time.sleep(0.7)

    threading.Thread(target=monitor, daemon=True).start()

    server = _SupervisorHTTPServer((host, port), _Handler)
    _Handler.supervisor = state
    print(f"INFO:     Supervisor запущен: http://{host}:{port}", flush=True)
    print(f"INFO:     Application worker: 127.0.0.1:{internal_port}", flush=True)

    def _stop_from_signal(_signum: int, _frame: object) -> None:
        # shutdown() нельзя вызывать из того же потока serve_forever().
        threading.Thread(target=server.shutdown, daemon=True).start()

    for signal_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        signal_value = getattr(signal, signal_name, None)
        if signal_value is not None:
            signal.signal(signal_value, _stop_from_signal)

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nINFO:     Остановка supervisor...", flush=True)
    finally:
        state.stop()
        server.shutdown()
        server.server_close()
        stop_worker()
        write_startup_status(status_path, phase="stopped", message="Supervisor остановлен")
