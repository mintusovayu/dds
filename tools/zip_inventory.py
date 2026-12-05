"""Инвентаризация ZIP-архивов в сетевой папке РД (только central directory)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

try:
    import smbclient
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Нужен пакет smbprotocol (smbclient)") from exc

ROOT_UNC = r"\\192.168.0.151\Share"
CREDENTIALS = Path("/home/amin/.smbcredentials")


def _credentials(path: Path) -> tuple[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    if not values.get("username") or not values.get("password"):
        raise SystemExit(f"В {path} нужны username и password")
    return values["username"], values["password"]


def _suffix(name: str) -> str:
    return PurePosixPath(name.replace("\\", "/")).suffix.lower()


def _info(path: str, rel: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "relative_path": rel,
        "entries": 0,
        "pdf_entries": 0,
        "office_entries": 0,
        "dwg_entries": 0,
        "dir_entries": 0,
        "sample_entries": [],
        "error": "",
    }
    try:
        with (
            smbclient.open_file(path, mode="rb") as stream,
            zipfile.ZipFile(stream) as archive,
        ):
                infos = archive.infolist()
                names = [info.filename for info in infos if not info.is_dir()]
                result["entries"] = len(infos)
                result["dir_entries"] = sum(1 for info in infos if info.is_dir())
                counts = Counter(_suffix(name) for name in names)
                result["pdf_entries"] = counts.get(".pdf", 0)
                result["office_entries"] = sum(
                    counts.get(ext, 0)
                    for ext in (".xls", ".xlsx", ".xlsm", ".doc", ".docx", ".rtf", ".odt")
                )
                result["dwg_entries"] = sum(
                    counts.get(ext, 0) for ext in (".dwg", ".dxf")
                )
                result["sample_entries"] = names[:20]
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=ROOT_UNC)
    parser.add_argument("--inventory", default="reports/rd-inventory-2026-11-28/rd_files.csv")
    parser.add_argument("--output", default="reports/rd-inventory-2026-11-28/zip_contents.json")
    args = parser.parse_args()
    username, password = _credentials(CREDENTIALS)
    smbclient.ClientConfig(username=username, password=password)
    with Path(args.inventory).open(encoding="utf-8-sig") as stream:
        rows = [
            row
            for row in csv.DictReader(stream)
            if row["relative_path"].lower().endswith(".zip")
        ]
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    for index, row in enumerate(rows, 1):
        rel = row["relative_path"]
        unc = args.root.rstrip("\\") + "\\" + rel
        results.append(_info(unc, rel))
        if index % 250 == 0:
            print(f"scanned {index}/{len(rows)}", file=sys.stderr, flush=True)
    elapsed = time.perf_counter() - started
    Path(args.output).write_text(
        json.dumps(
            {
                "root": args.root,
                "elapsed_seconds": round(elapsed, 3),
                "zips": len(results),
                "with_pdf": sum(1 for item in results if item["pdf_entries"]),
                "with_office": sum(1 for item in results if item["office_entries"]),
                "with_dwg": sum(1 for item in results if item["dwg_entries"]),
                "errors": sum(1 for item in results if item["error"]),
                "items": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"zips": len(results), "seconds": round(elapsed, 3)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
