"""Пересборка семейств и связей документов без полного скана."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.document_relation_service import DocumentRelationService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_card_repository import (
    SqliteDocumentCardRepository,
)
from dds_core.infrastructure.sqlite_document_relation_repository import (
    SqliteDocumentRelationRepository,
)
from dds_core.infrastructure.sqlite_tqr_resolution_repository import (
    SqliteTqrResolutionRepository,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    args = parser.parse_args()
    adapter = SQLiteAdapter(args.db)
    try:
        DatabaseManager(adapter).ensure_all()
        result = DocumentRelationService(
            tqr_repository=SqliteTqrResolutionRepository(adapter),
            card_repository=SqliteDocumentCardRepository(adapter),
            relation_repository=SqliteDocumentRelationRepository(adapter),
        ).rebuild()
        print(result)
    finally:
        adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
