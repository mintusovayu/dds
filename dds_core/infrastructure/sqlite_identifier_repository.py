"""Чтение/поиск по индексу идентификаторов (ADR-013).

Таблица `document_identifiers` хранит оригинал и offsets; trigram-FTS
`identifier_fts` используется только для кандидатов при нечётком
поиске. Заполнение — `tools/build_identifier_index.py`.
"""

from __future__ import annotations

from ..application.identifier_extraction import edit_distance, skeletonize
from ..domain.interfaces import IDatabase
from ..domain.models import IdentifierHit


class SqliteIdentifierRepository:
    """Поиск идентификаторов по skeleton/trigram."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def count(self) -> int:
        rows = self._db.execute("SELECT count(*) FROM document_identifiers")
        return int(rows[0][0]) if rows else 0

    def search(self, query: str, limit: int = 50) -> list[IdentifierHit]:
        """Ищет идентификаторы: exact skeleton, затем fuzzy-кандидаты."""
        skeleton = skeletonize(query)
        if not skeleton:
            return []
        safe_limit = max(1, min(int(limit), 500))
        exact = self._db.execute(
            "SELECT doc_id, page_number, original, skeleton "
            "FROM document_identifiers WHERE skeleton = ? LIMIT ?",
            (skeleton, safe_limit),
        )
        if exact:
            return [
                IdentifierHit(
                    doc_id=str(row[0]),
                    page_number=int(row[1]),
                    original=str(row[2]),
                    skeleton=str(row[3]),
                    score=1.0,
                )
                for row in exact
            ]

        candidate_ids = self._candidate_ids(skeleton)
        if not candidate_ids:
            return []
        placeholders = ",".join("?" for _ in candidate_ids)
        rows = self._db.execute(
            "SELECT identifier_id, doc_id, page_number, original, skeleton "
            "FROM document_identifiers "
            f"WHERE identifier_id IN ({placeholders})",
            tuple(candidate_ids),
        )
        max_distance = 1 if len(skeleton) < 12 else 2
        hits: list[IdentifierHit] = []
        for row in rows:
            candidate = str(row[4])
            if skeleton in candidate:
                score = 0.75
            else:
                if abs(len(candidate) - len(skeleton)) > max_distance:
                    continue
                distance = edit_distance(skeleton, candidate)
                if distance > max_distance:
                    continue
                score = 1.0 - distance / max(len(skeleton), len(candidate))
            hits.append(
                IdentifierHit(
                    doc_id=str(row[1]),
                    page_number=int(row[2]),
                    original=str(row[3]),
                    skeleton=candidate,
                    score=score,
                )
            )
        hits.sort(key=lambda item: (-item.score, len(item.skeleton), item.doc_id))
        return hits[:safe_limit]

    def _candidate_ids(self, skeleton: str) -> list[int]:
        """Возвращает rowid кандидатов через trigram-LIKE по фрагментам."""
        # Два фрагмента достаточно: опечатка почти всегда оставляет
        # целым префикс или суффикс, а лишние LIKE-запросы дороги.
        # Suffix обычно селективнее (коды часто различаются в конце).
        fragments = (
            [skeleton] if len(skeleton) <= 8 else [skeleton[-8:], skeleton[:8]]
        )
        found: dict[int, None] = {}
        for fragment in dict.fromkeys(fragments):
            if len(fragment) < 3:
                continue
            rows = self._db.execute(
                "SELECT rowid FROM identifier_fts "
                "WHERE skeleton LIKE ? LIMIT 100",
                (f"%{fragment}%",),
            )
            for row in rows:
                found[int(row[0])] = None
            # Если suffix дал кандидатов, prefix обычно не нужен:
            # это вдвое сокращает fallback.
            if found:
                break
        if found:
            return list(found)[:200]
        # Prefix fallback для случая, когда фрагмент не попал в trigram.
        rows = self._db.execute(
            "SELECT identifier_id FROM document_identifiers "
            "WHERE skeleton LIKE ? LIMIT 200",
            (f"{skeleton}%",),
        )
        return [int(row[0]) for row in rows]
