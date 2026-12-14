"""Dimension entities without an anonymous block must still render.

This is a real Rust scene test: dimensions are exploded by the sidecar
when their block handle is missing, otherwise the viewer loses the
measurement line and its text.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    shutil.which("cargo") is None or not (ROOT / ".cargo-home").is_dir(),
    reason="Rust cargo workspace/toolchain is not available",
)
def _run_rust_test(name: str) -> None:
    env = {
        **os.environ,
        "CARGO_HOME": str(ROOT / ".cargo-home"),
        "CARGO_TARGET_DIR": str(ROOT / ".cargo-target"),
        "RUSTUP_HOME": str(ROOT / ".rustup"),
    }
    result = subprocess.run(
        [
            "cargo",
            "test",
            "--locked",
            "--lib",
            name,
            "--manifest-path",
            "tools/dwg_extract/Cargo.toml",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_dimension_without_block_is_exploded_to_text_and_lines() -> None:
    _run_rust_test("dimension_without_block_is_exploded_to_text_and_lines")


def test_dimension_ticks_are_emitted_for_architectural_style() -> None:
    _run_rust_test("dimension_ticks_are_emitted_for_architectural_style")
