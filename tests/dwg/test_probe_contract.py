"""Contract tests for the acadrust DWG probe (L0/L1)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from tests.dwg.helpers import probe_path

ROOT = Path(__file__).resolve().parents[2]
PROBE = probe_path()
CORPUS = Path(os.environ.get("DDS_DWG_CORPUS", ROOT / ".dwg-samples"))
SAMPLES = sorted(CORPUS.glob("*.dwg"))

pytestmark = pytest.mark.skipif(
    not PROBE.is_file() or not SAMPLES,
    reason="DWG probe/corpus is not available (real DWGs are not committed)",
)


def _run(path: Path) -> dict:
    completed = subprocess.run(
        [str(PROBE), str(path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_probe_exists() -> None:
    if not PROBE.is_file():
        pytest.skip(f"probe not built: {PROBE}")
    assert PROBE.stat().st_mode & 0o111, "probe is not executable"


def test_real_dwg_json_contract() -> None:
    assert SAMPLES, f"no DWG samples in {CORPUS}"
    for path in SAMPLES[:3]:
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        doc = _run(path)
        after = hashlib.sha256(path.read_bytes()).hexdigest()
        assert doc["format"] == 1
        assert doc["file"] == str(path)
        assert doc["sha256"] == before == after
        assert doc["size_bytes"] == path.stat().st_size
        assert doc["version"].startswith("AC10")
        assert doc["parse_ms"] >= 0
        assert doc["counts"]["entities"] == len(doc["entities"])
        assert doc["counts"]["geometry"] >= 0
        assert all("handle" in entity and "kind" in entity and "layer" in entity for entity in doc["entities"])
        # MTEXT normalizer must not expose known formatting control sequences.
        assert not any("\\P" in entity["text"] or "\\fGOST" in entity["text"] for entity in doc["entities"])


def test_negative_files_fail_without_panic(tmp_path: Path) -> None:
    cases = {
        "empty.dwg": b"",
        "random.dwg": b"not a dwg" * 100,
        "truncated.dwg": SAMPLES[0].read_bytes()[:128] if SAMPLES else b"AC1032",
    }
    for name, content in cases.items():
        path = tmp_path / name
        path.write_bytes(content)
        result = subprocess.run(
            [str(PROBE), str(path)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode != 0, name
        assert "panicked" not in result.stderr.lower(), (name, result.stderr)
