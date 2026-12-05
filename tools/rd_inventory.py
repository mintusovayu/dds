"""Полный реестр файлов в сетевой папке РД.

Сканирование только на чтение. Метаданные берутся из SMB directory
listing (``DirEntry.smb_info``), без отдельного stat на каждый файл.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

try:
    import smbclient
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Нужен пакет smbprotocol (smbclient)") from exc

ROOT_UNC = r"\\192.168.0.151\Share"
CREDENTIALS = Path("/home/amin/.smbcredentials")


def _read_credentials(path: Path) -> tuple[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    if not values.get("username") or not values.get("password"):
        raise SystemExit(f"В {path} нужны username и password")
    return values["username"], values["password"]


def _iso(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "tzinfo") and value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _rel(path: str) -> str:
    text = str(path).replace("/", "\\")
    prefix = ROOT_UNC + "\\"
    if text.lower().startswith(prefix.lower()):
        return text[len(prefix) :]
    # entry.path может быть уже относительным — не ломаем его.
    return text.lstrip("\\")


def _attributes(value: int) -> dict[str, bool]:
    return {
        "is_hidden": bool(value & 0x2),
        "is_system": bool(value & 0x4),
        "is_readonly": bool(value & 0x1),
        "is_reparse": bool(value & 0x400),
    }


def _entry_row(entry: Any, top_level: str, depth: int) -> dict[str, Any]:
    info = entry.smb_info
    rel = _rel(entry.path)
    name = str(entry.name)
    suffix = PurePosixPath(name).suffix.lower()
    attrs = _attributes(int(info.file_attributes))
    is_link = bool(attrs["is_reparse"])
    is_dir = bool(entry.is_dir(follow_symlinks=False))
    kind = "symlink" if is_link else ("dir" if is_dir else "file")
    parent = str(PureWindowsPath(rel).parent)
    if parent == ".":
        parent = ""
    return {
        "relative_path": rel,
        "full_path": ROOT_UNC + "\\" + rel if rel else ROOT_UNC,
        "name": name,
        "parent": parent,
        "kind": kind,
        "top_level": top_level,
        "extension": suffix,
        "size_bytes": int(info.end_of_file),
        "mtime_utc": _iso(info.last_write_time),
        "depth": depth,
        **attrs,
    }


def _scan_dir(
    directory: str,
    top_level: str,
    depth: int,
    rows: list[dict[str, Any]],
    errors: list[dict[str, str]],
    counters: Counter[str],
) -> list[tuple[str, str, int]]:
    pending: list[tuple[str, str, int]] = []
    try:
        with smbclient.scandir(directory) as entries:
            for entry in entries:
                try:
                    row = _entry_row(entry, top_level, depth)
                except Exception as exc:  # metadata/race/inaccessible
                    errors.append({"path": _rel(entry.path), "error": repr(exc)})
                    counters["errors"] += 1
                    continue
                rows.append(row)
                counters[row["kind"]] += 1
                if row["kind"] == "dir":
                    pending.append((entry.path, top_level, depth + 1))
    except Exception as exc:
        errors.append({"path": _rel(directory), "error": repr(exc)})
        counters["errors"] += 1
    return pending


def scan(root: str, username: str, password: str) -> tuple[list[dict[str, Any]], list[dict[str, str]], Counter[str]]:
    smbclient.ClientConfig(username=username, password=password)
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    counters: Counter[str] = Counter()

    # Корневые файлы и верхнеуровневые каталоги.
    stack: list[tuple[str, str, int]] = []
    with smbclient.scandir(root) as entries:
        for entry in entries:
            row = _entry_row(entry, "(root)" if not entry.is_dir(follow_symlinks=False) else entry.name, 0)
            rows.append(row)
            counters[row["kind"]] += 1
            if row["kind"] == "dir":
                stack.append((entry.path, entry.name, 1))

    while stack:
        directory, top_level, depth = stack.pop()
        stack.extend(_scan_dir(directory, top_level, depth, rows, errors, counters))
        if len(rows) % 10000 < 20:
            print(f"scanned {len(rows)} entries; queue={len(stack)}", file=sys.stderr, flush=True)
    return rows, errors, counters


def write_outputs(
    rows: list[dict[str, Any]],
    errors: list[dict[str, str]],
    counters: Counter[str],
    root: str,
    output: Path,
    elapsed: float,
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    fields = [
        "relative_path", "full_path", "name", "parent", "kind", "top_level", "extension",
        "size_bytes", "mtime_utc", "depth", "is_hidden", "is_system",
        "is_readonly", "is_reparse",
    ]

    def write_csv(path: Path, items: list[dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)

    write_csv(output / "rd_entries.csv", rows)
    write_csv(output / "rd_files.csv", [r for r in rows if r["kind"] == "file"])
    write_csv(output / "rd_dirs.csv", [r for r in rows if r["kind"] == "dir"])
    with (output / "rd_inventory.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (output / "errors.jsonl").open("w", encoding="utf-8") as stream:
        for error in errors:
            stream.write(json.dumps(error, ensure_ascii=False) + "\n")

    files = [r for r in rows if r["kind"] == "file"]
    dirs = [r for r in rows if r["kind"] == "dir"]
    by_top: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "dirs": 0, "bytes": 0})
    ext: Counter[str] = Counter()
    ext_bytes: Counter[str] = Counter()
    for row in files:
        key = row["top_level"]
        by_top[key]["files"] += 1
        by_top[key]["bytes"] += row["size_bytes"]
        ext[row["extension"] or "(none)"] += 1
        ext_bytes[row["extension"] or "(none)"] += row["size_bytes"]
    for row in dirs:
        by_top[row["top_level"]]["dirs"] += 1

    summary = {
        "root": root,
        "generated_at": time.time(),
        "elapsed_seconds": round(elapsed, 3),
        "entries": len(rows),
        "files": len(files),
        "dirs": len(dirs),
        "symlinks": counters.get("symlink", 0),
        "other": counters.get("other", 0),
        "bytes": sum(r["size_bytes"] for r in files),
        "errors": len(errors),
        "max_depth": max((r["depth"] for r in rows), default=0),
        "by_top_level": dict(sorted(by_top.items())),
        "extensions": [
            {"extension": key, "files": count, "bytes": ext_bytes[key]}
            for key, count in ext.most_common()
        ],
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=ROOT_UNC)
    parser.add_argument("--output", default="reports/rd-inventory")
    parser.add_argument("--credentials", default=str(CREDENTIALS))
    args = parser.parse_args()
    username, password = _read_credentials(Path(args.credentials))
    started = time.perf_counter()
    rows, errors, counters = scan(args.root, username, password)
    elapsed = time.perf_counter() - started
    write_outputs(rows, errors, counters, args.root, Path(args.output), elapsed)
    print(json.dumps({"entries": len(rows), "errors": len(errors), "seconds": round(elapsed, 3)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
