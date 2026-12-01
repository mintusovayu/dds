"""Offline-пересчёт решений TQR (Заказчик/АН)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.tqr_resolution_service import TqrResolutionService
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_tqr_resolution_repository import (
    SqliteTqrResolutionRepository,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--rd", required=True)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Записать результаты в БД; без флага только показать количество.",
    )
    parser.add_argument("--progress-every", type=int, default=100)
    args = parser.parse_args()
    db = SQLiteAdapter(args.db)
    try:
        repository = SqliteTqrResolutionRepository(db)
        ids = repository.tqr_document_ids()
        if not args.apply:
            print(json.dumps({"tqr_documents": len(ids), "applied": False}))
            return
        service = TqrResolutionService(
            repository,
            text_extractor=PyMuPDFTextExtractor(),
            rd_directory=args.rd,
        )

        def _progress(done: int, total: int) -> None:
            if args.progress_every > 0 and (done == total or done % args.progress_every == 0):
                print(f"TQR precompute: {done}/{total}", flush=True)

        print(
            json.dumps(
                service.precompute_all(
                    force=True,
                    limit=args.limit,
                    progress_callback=_progress,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
