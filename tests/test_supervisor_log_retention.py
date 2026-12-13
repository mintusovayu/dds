"""Supervisor log rotation keeps old backups compressed."""

from __future__ import annotations

import gzip

from dds_web.bootstrap.supervisor import _rotate_log_file


def test_oldest_worker_log_is_compressed(tmp_path) -> None:
    log_file = tmp_path / "worker.log"
    log_file.write_text("x" * 100, encoding="utf-8")
    oldest = tmp_path / "worker.log.2"
    oldest.write_text("old", encoding="utf-8")
    _rotate_log_file(log_file, max_bytes=10, backups=2)
    assert not oldest.exists()
    assert gzip.decompress((tmp_path / "worker.log.2.gz").read_bytes()) == b"old"
    assert (tmp_path / "worker.log.1").read_text(encoding="utf-8") == "x" * 100
