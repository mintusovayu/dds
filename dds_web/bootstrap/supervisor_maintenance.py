"""Maintenance HTML and backup candidate discovery for supervisor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _fast_backup_candidates(db_path: str) -> list[dict[str, Any]]:
    """Быстрый список файлов backup без тяжёлого quick_check.

    Полная валидация выполняется при restore; для maintenance UI
    достаточно метаданных.
    """
    original = Path(db_path)
    root = original.resolve().parent
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for directory in (root / "backups", root):
        if not directory.is_dir():
            continue
        for pattern in ("*.db", "*.db.xz", "*.db.zst", "*.db.zstd", "*.db.gz"):
            for path in directory.glob(pattern):
                if (
                    path.name.startswith(".")
                    or path.name == original.name
                    or not path.name.startswith("dds_backup_")
                ):
                    continue
                key = str(path.resolve())
                if key in seen:
                    continue
                seen.add(key)
                try:
                    stat = path.stat()
                except OSError:
                    continue
                result.append(
                    {
                        "path": str(path),
                        "compressed": path.suffix.lower() in {".xz", ".zst", ".zstd", ".gz"},
                        "size_bytes": stat.st_size,
                        "mtime": stat.st_mtime,
                    }
                )
    result.sort(key=lambda item: float(item.get("mtime", 0)), reverse=True)
    return result[:100]


_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "supervisor_maintenance.html"


def _maintenance_html(snapshot: dict[str, Any]) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE_PATH.read_text(encoding="utf-8").replace("__STATE__", payload)


def maintenance_busy_payload(busy: Any) -> dict[str, Any]:
    """Stable 409 payload for an already-running maintenance command."""
    return {
        "detail": f"Maintenance command already running: {busy.command}.",
        "command": busy.command,
        "age_seconds": round(float(busy.age_seconds), 1),
    }
