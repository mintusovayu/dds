"""Быстрый performance-gate: FTS5-поиск на синтетической БД в CI."""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.domain.models import SearchFilters  # noqa: E402
from dds_core.domain.text_normalization import normalize_text  # noqa: E402
from dds_core.infrastructure.database import DatabaseManager  # noqa: E402
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend  # noqa: E402
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter  # noqa: E402

_DOCS = 2_000
_PAGES = 5
_LIMIT_MS = 1_500.0


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="dds-perf-") as temp:
        db_path = str(Path(temp) / "perf.db")
        db = SQLiteAdapter(db_path)
        try:
            DatabaseManager(db).ensure_all()
            rows: list[tuple[str, tuple]] = []
            doc_pages: dict[int, list[str]] = {}
            for index in range(_DOCS):
                doc_id = f"doc-{index}"
                file_path = f"dir/{doc_id}.pdf"
                rows.append(
                    (
                        "INSERT INTO documents (doc_id, file_path, file_hash) "
                        "VALUES (?, ?, ?)",
                        (doc_id, file_path, doc_id),
                    )
                )
                doc_pages[index] = []
                for page in range(_PAGES):
                    page_rowid = index * _PAGES + page + 1
                    text = f"corpus sealant foundation document {index} page {page}"
                    doc_pages[index].append(text)
                    rows.append(
                        (
                            "INSERT INTO page_text "
                            "(rowid, doc_id, page_number, text_content) "
                            "VALUES (?, ?, ?, ?)",
                            (page_rowid, doc_id, page, text),
                        )
                    )
                    rows.append(
                        (
                            "INSERT INTO text_index_fts(rowid, normalized_text) "
                            "VALUES (?, ?)",
                            (page_rowid, normalize_text(text)),
                        )
                    )
            for index in range(_DOCS):
                doc_id = f"doc-{index}"
                file_path = f"dir/{doc_id}.pdf"
                rows.append(
                    (
                        "INSERT INTO document_search_fts(rowid, normalized_text) "
                        "VALUES (?, ?)",
                        (
                            index + 1,
                            normalize_text(
                                f"{doc_id} {file_path} " + " ".join(doc_pages[index])
                            ),
                        ),
                    )
                )
            db.execute_write_many(rows)
            backend = FTS5SearchBackend(db)
            backend.search("corpus", SearchFilters(), limit=20)  # warm-up
            started = time.perf_counter()
            results, total = backend.search_with_count(
                "corpus", SearchFilters(), limit=20
            )
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if not results or total == 0:
                print("PERF GATE FAIL: no search results")
                return 1
            print(
                f"PERF GATE OK: docs={_DOCS} pages={_DOCS * _PAGES} "
                f"search={elapsed_ms:.1f} ms (limit {_LIMIT_MS:.0f} ms)"
            )
            if elapsed_ms > _LIMIT_MS:
                print("PERF GATE FAIL: search too slow")
                return 1
            return 0
        finally:
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
