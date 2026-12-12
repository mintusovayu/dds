"""Clean-install gate for the runtime release archive."""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

from dds_core.domain.config import APP_VERSION
from dds_web.bootstrap.release_manager import build_release

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_archive_is_clean_installable(tmp_path: Path) -> None:
    result = build_release(ROOT, tmp_path / "dist", APP_VERSION)
    install = tmp_path / "install"
    with zipfile.ZipFile(result["archive"]) as archive:
        names = set(archive.namelist())
        assert not any(name.startswith(("testdata/", "tests/", "reports/")) for name in names)
        archive.extractall(install)

    # install.ps1 moves the release container to the runtime dds_tools.
    (install / "tools").rename(install / "dds_tools")
    for directory in ("dds_base", "dds_logs", "dds_assets", "dds_modules", "docs"):
        (install / directory).mkdir(exist_ok=True)
    (install / "dds_assets" / "fonts" / "shx").mkdir(parents=True, exist_ok=True)
    (tmp_path / "rd").mkdir()

    config = json.loads((install / "config.json.example").read_text(encoding="utf-8"))
    config["dds"]["rd_directory"] = str(tmp_path / "rd")
    config["dds"]["db_path"] = str(install / "dds_base" / "dds_database.db")
    config["dds"]["modules_directory"] = str(install / "dds_modules")
    config["dds"]["log_directory"] = str(install / "dds_logs")
    config["auth"]["users"][0]["password"] = "CleanInstallTest123!"
    (install / "config.json").write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [sys.executable, "run.py", "--validate-config", "--config", "config.json"],
        cwd=install,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "OK: config.json" in completed.stdout
