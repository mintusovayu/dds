"""Supervisor worker log has wall-clock and JSONL mirror."""

from __future__ import annotations

import io
import json

from dds_web.bootstrap.supervisor import _read_child_log


class _State:
    def __init__(self) -> None:
        self.lines = []

    def append_log(self, line: str) -> None:
        self.lines.append(line)


def test_worker_log_has_timestamp_and_jsonl(tmp_path) -> None:
    log_file = tmp_path / "worker.log"
    _read_child_log(io.StringIO("hello\nworld\n"), _State(), log_file)
    text = log_file.read_text(encoding="utf-8")
    assert text.splitlines()[0].endswith(" hello")
    rows = [
        json.loads(line)
        for line in (tmp_path / "worker.log.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [row["line"] for row in rows] == ["hello", "world"]
    assert all("T" in row["ts"] for row in rows)
