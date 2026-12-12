"""Windows liveness must not use os.kill (which terminates the owner)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import dds_core.infrastructure.maintenance_lock as lock


def _kernel(handle: int, exit_code: int) -> tuple[MagicMock, MagicMock]:
    kernel = MagicMock()
    kernel.OpenProcess.return_value = handle

    def get_exit_code(_handle, code_ref):
        code_ref._obj.value = exit_code
        return 1

    kernel.GetExitCodeProcess.side_effect = get_exit_code
    return kernel, kernel.CloseHandle


def test_windows_liveness_uses_open_process(monkeypatch) -> None:
    kernel, close = _kernel(handle=7, exit_code=259)
    monkeypatch.setattr(
        lock.ctypes,
        "windll",
        SimpleNamespace(kernel32=kernel),
        raising=False,
    )
    assert lock._windows_pid_alive(1234) is True
    close.assert_called_once_with(7)


def test_windows_liveness_reports_dead(monkeypatch) -> None:
    kernel, _close = _kernel(handle=7, exit_code=1)
    monkeypatch.setattr(
        lock.ctypes,
        "windll",
        SimpleNamespace(kernel32=kernel),
        raising=False,
    )
    assert lock._windows_pid_alive(1234) is False
