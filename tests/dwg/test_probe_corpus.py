"""Corpus smoke tests for the acadrust DWG probe (L4/L6)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from tests.dwg.helpers import probe_path

ROOT = Path(__file__).resolve().parents[2]
PROBE = probe_path()
CORPUS = Path(os.environ.get("DDS_DWG_CORPUS", ROOT / ".dwg-samples"))
SAMPLES = sorted(CORPUS.glob("*.dwg"))


@pytest.mark.skipif(not PROBE.is_file() or not SAMPLES, reason="DWG probe/corpus not available")
def test_probe_corpus_smoke() -> None:
    assert SAMPLES, f"no DWG samples in {CORPUS}"
    durations: list[float] = []
    total_entities = 0
    total_text = 0
    for path in SAMPLES:
        started = time.perf_counter()
        result = subprocess.run(
            [str(PROBE), str(path)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        durations.append(time.perf_counter() - started)
        assert result.returncode == 0, (path, result.stderr)
        doc = json.loads(result.stdout)
        assert doc["counts"]["entities"] > 0
        total_entities += doc["counts"]["entities"]
        total_text += doc["counts"]["text"] + doc["counts"]["mtext"]
    p95 = sorted(durations)[max(0, int(len(durations) * 0.95) - 1)]
    assert p95 < 2.0, f"p95={p95:.3f}s"
    assert total_entities > 1_000
    assert total_text > 0
