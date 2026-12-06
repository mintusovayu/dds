"""Ежедневный backup DDS без HTTP/авторизации (cron/Task Scheduler)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.infrastructure.database_backup import create_compressed_backup  # noqa: E402
from dds_web.bootstrap.config_contract import load_and_validate_config  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DDS scheduled backup")
    parser.add_argument("--config", default=str(ROOT / "config.json"))
    parser.add_argument(
        "--backup-dir",
        default=os.environ.get("DDS_BACKUP_DIR", ""),
        help="off-host backup directory; DDS_BACKUP_DIR is the safe default",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        check = load_and_validate_config(
            args.config,
            require_rd=False,
            check_paths=False,
        )
        if not check.ok:
            raise RuntimeError("config: " + "; ".join(check.errors))
        dds = check.resolved["dds"]
        db_path = str(dds.get("db_path") or "")
        directory = (
            Path(args.backup_dir) if args.backup_dir else Path(db_path).resolve().parent / "backups"
        )
        result = create_compressed_backup(
            db_path,
            str(directory),
            keep=int(dds.get("backup_keep") or 0),
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
