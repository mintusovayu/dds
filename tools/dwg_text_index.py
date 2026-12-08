# Known-inactive DWG text subsystem; ask before deletion (see docs/dead-code-known-inactive.md).
"""Populate schema32 DWG text/FTS from native files associated with documents.

This is an explicit Phase E indexing job. It does not modify DWG/PDF files.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from dds_core.application.dwg_extraction_service import DwgExtractionService
from dds_core.application.dwg_text_correlation_service import DwgTextCorrelationService
from dds_core.application.dwg_text_index_service import DwgTextIndexService
from dds_core.domain.dwg import DwgLimits
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.file_dwg_artifact_cache import FileDwgArtifactCache
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.pymupdf_pdf_text_source import PyMuPDFPdfTextSource
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_dwg_text_repository import SqliteDwgTextRepository
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--rd-directory", required=True)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--cache-dir", default="")
    args = parser.parse_args()
    db = SQLiteAdapter(args.db)
    DatabaseManager(db).ensure_all()
    rows = db.execute(
        "SELECT n.doc_id, n.file_path, d.file_path "
        "FROM document_native_files n JOIN documents d ON d.doc_id = n.doc_id "
        "WHERE lower(n.extension) = '.dwg' ORDER BY n.file_path"
    )
    if args.limit:
        rows = rows[: args.limit]
    limits = DwgLimits(timeout_seconds=300, max_entities=250_000)
    with tempfile.TemporaryDirectory(prefix="dds-dwg-index-") as cache_dir:
        cache_root = Path(args.cache_dir or cache_dir)
        extractor = SubprocessDwgExtractor(args.binary)
        extractor_service = DwgExtractionService(
            extractor,
            FileDwgArtifactCache(cache_root),
            FileHasher(),
            limits,
        )
        correlator = DwgTextCorrelationService(PyMuPDFPdfTextSource())
        indexer = DwgTextIndexService(SqliteDwgTextRepository(db))
        rd = Path(args.rd_directory)
        indexed = 0
        failed = 0
        for doc_id, native_rel, pdf_rel in rows:
            native = rd / str(native_rel)
            pdf = rd / str(pdf_rel)
            try:
                artifact = extractor_service.extract(str(native))
                if pdf.is_file():
                    correlation = correlator.correlate(artifact, str(pdf))
                else:
                    correlation = correlator.correlate_pages(artifact, ())
                indexer.index(str(doc_id), artifact, correlation)
                indexed += 1
            except Exception as exc:  # one bad native must not stop the batch
                failed += 1
                print(f"FAILED {native_rel}: {type(exc).__name__}: {exc}")
        print(f"indexed={indexed} failed={failed} total={len(rows)}")
    db.close()
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
