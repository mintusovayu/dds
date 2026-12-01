"""Управление деревом процессов DDS."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest
from dds_web.bootstrap.process_control import (
    process_group_kwargs,
    terminate_process_tree,
)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_terminate_process_tree_kills_grandchild() -> None:
    script = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(30)\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        text=True,
        **process_group_kwargs(),
    )
    assert process.stdout is not None
    grandchild = int(process.stdout.readline().strip())
    try:
        terminate_process_tree(
            process,
            timeout=2,
            kill_timeout=2,
            process_group=True,
        )
    finally:
        process.stdout.close()
    assert process.poll() is not None
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("grandchild process is still alive")


def test_terminate_process_tree_without_group() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    terminate_process_tree(process, timeout=2, kill_timeout=2)
    assert process.poll() is not None


def test_process_group_kwargs_posix() -> None:
    if os.name == "nt":
        pytest.skip("POSIX only")
    assert process_group_kwargs() == {"start_new_session": True}
