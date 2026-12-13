"""SQLite implementation of the tag evidence index (ADR-024)."""

from __future__ import annotations

import pickle
import re
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from ..domain.database import IDatabase
from ..domain.tags import (
    ITagRepository,
    TagCard,
    TagEvidence,
    TagRelation,
    TagSearchItem,
    normalize_tag,
    tag_type,
    tag_wbs,
)

TAG_STD = re.compile(r"(?<![\w-])(\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?)(?![\w-])")
IND_TAG_LINE = re.compile(r"^(\d{4}-[A-Z]{2,6}\s*-\s*\d{3,4}[A-Z]?)$")
IND_TYPE = re.compile(r"^([A-Z]{2,4})\s*-\s*(.+)$")
IND_PID = re.compile(r"^\d{4}-\d{3}-PID-\d+$")
IND_FIELD = re.compile(r"^(?:---|\d{4}-[\w-]+-(?:LYD|DST|PID|DTL)-[\w-]+)$")
IND_LYD = re.compile(r"(?<![\w-])((?:A9PKS\d+-)?\d{4}-\d{3,4}-LYD-[\w-]+)")
IND_DST = re.compile(r"(?<![\w-])(\d{4}-\d{4}-\d{3}-DST-[\w-]+|\d{4}-\d{3}-\d{3}-DST-[\w-]+)")
IND_IO = re.compile(r"^(?:HART_)?(?:AI|AO|DI|DO|AIH|AOH|DIH|DOH|RTD|TC)(?:\s+\S+)?$")
IND_LINE = re.compile(r"\b\d{4}-W[A-Z0-9]{2,4}-[\w-]+")
BLD_TAG = re.compile(r"(?<![\w-])(\d{4}-BLD-\d{3,4})(?![\w-])")
CABLE = re.compile(r"^[CKК]-\d+(?:\.\d+)+[A-ZА-Я]?$")
TAG_ANY = re.compile(
    r"(?<![\w-])(\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?"
    r"|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?)(?![\w-])"
)
CABLE_TAG = re.compile(r"^[CKК]-\d+(?:\.\d+)+[A-ZА-Я]?$")
CABLE_ENDPOINT = re.compile(r"^[0-9A-ZА-Я][0-9A-ZА-Я._-]*$")
CABLE_SIZE = re.compile(r"^\d+x\d+(?:x\d+(?:[.,]\d+)?)?$")
CABLE_BRAND = re.compile(r"(?:КПС|KPS|ВВГ|N2XH|NYM|FRLS)", re.IGNORECASE)
CABLE_LENGTH = re.compile(r"^\d+(?:[.,]\d+)?$")
LOCAL_ALIAS = re.compile(
    r"\b([A-ZА-Я]{1,4}\d{1,4})\s*\(\s*(\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?)\s*\)"
)
_LOOKALIKE = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")
_CABLE_TRANSLIT = str.maketrans(
    {
        "А": "A",
        "В": "B",
        "Е": "E",
        "К": "K",
        "М": "M",
        "Н": "H",
        "О": "O",
        "Р": "P",
        "С": "C",
        "Т": "T",
        "У": "Y",
        "Х": "X",
        "Ш": "SH",
        "Щ": "SCH",
        "Ю": "YU",
        "Я": "YA",
    }
)
PANEL_TYPES = {
    "PCC",
    "RIO",
    "CJB",
    "EJB",
    "IJB",
    "CP",
    "MCC",
    "PDP",
    "PLC",
    "UPS",
    "ERM",
    "SWG",
    "XFP",
    "FCP",
}
EQUIP_TYPES = {
    "TNK",
    "PUM",
    "FAN",
    "HTR",
    "AHU",
    "CVB",
    "PKG",
    "WTP",
    "STP",
    "BIN",
    "CYC",
    "MLB",
    "MLS",
    "LUS",
    "THK",
    "CRA",
    "CRH",
    "PHT",
    "EQP",
    "HST",
    "HTU",
    "SYC",
    "HFL",
    "NER",
    "RCP",
    "XFI",
    "BCH",
    "SWG",
    "MCC",
    "PDP",
    "FCP",
    "XFP",
    "UPS",
}
NOT_SERVICE = re.compile(r"^(?:---|\d+|[A-Z0-9-]+)$")
INSTRUMENT_TYPES = {
    "XV",
    "HTR",
    "FIT",
    "PIT",
    "PG",
    "TE",
    "TT",
    "LT",
    "LIT",
    "PSV",
    "FE",
    "HS",
    "ZSO",
    "ZSC",
    "ZI",
    "XA",
    "XY",
    "XYC",
    "XYO",
    "XS",
    "TAH",
    "TAHH",
    "FAL",
    "PAH",
    "PAL",
    "PI",
    "PT",
    "PDIT",
    "FIC",
    "FV",
    "FY",
    "ZS",
    "TC",
    "TI",
    "AI",
    "AO",
    "DI",
    "DO",
    "RIO",
    "CP",
}
SUFFIXES = ("-PAC", "-PDC", "-M", "-H01", "-A", "-B", "-C", "-1", "-2", "-3", "-4", "-5")


def _clean(value: str) -> str:
    return " ".join(value.split())


def _field_score(record: dict[str, Any]) -> int:
    return sum(
        bool(record.get(key))
        for key in (
            "service",
            "instrument_type",
            "pid",
            "location_drawing",
            "datasheet",
            "io_type",
            "panel",
            "equipment",
            "line",
            "manufacturer",
            "model",
        )
    )


class _SpoolList(list[tuple[Any, ...]]):
    """List-compatible spool that keeps large tag-rebuild rows on disk.

    Extractors call ``append``; the rebuild then iterates the spooled
    rows lazily. This avoids keeping hundreds of thousands of evidence
    tuples in RAM while preserving one write transaction.
    """

    def __init__(self) -> None:
        super().__init__()
        self._file = tempfile.TemporaryFile()  # noqa: SIM115 — closed in close()
        self._count = 0

    def append(self, item: tuple[Any, ...]) -> None:
        pickle.dump(item, self._file, protocol=5)
        self._count += 1

    def __iter__(self) -> Iterator[tuple[Any, ...]]:
        self._file.flush()
        self._file.seek(0)
        while True:
            try:
                yield pickle.load(self._file)
            except EOFError:
                break

    def __len__(self) -> int:
        return self._count

    def close(self) -> None:
        self._file.close()


class SqliteTagRepository(ITagRepository):
    """Builds and reads tag cards from raw page text and document titles."""

    def __init__(self, db: IDatabase) -> None:
        self._db = db

    # ------------------------------------------------------------------
    # Read side
    # ------------------------------------------------------------------
    def count(self) -> int:
        rows = self._db.execute("SELECT COUNT(*) FROM tag_entity")
        return int(rows[0][0]) if rows else 0

    def get(self, tag: str) -> TagCard | None:
        requested = normalize_tag(tag)
        if not requested:
            return None
        rows = self._db.execute(
            "SELECT tag, kind, wbs, type_code, service, instrument_type, "
            "equipment, panel, pid, location_drawing, datasheet, io_type, line, "
            "manufacturer, model, building, cable_from, cable_to, cable_brand, "
            "cable_size, cable_length, source_doc_id, source_page, source_title, "
            "source_path, confidence FROM tag_entity WHERE tag = ?",
            (requested,),
        )
        alias_of = ""
        if not rows:
            alias = self._db.execute("SELECT tag FROM tag_alias WHERE alias = ?", (requested,))
            if not alias:
                return None
            canonical = str(alias[0][0])
            alias_of = requested
            rows = self._db.execute(
                "SELECT tag, kind, wbs, type_code, service, instrument_type, "
                "equipment, panel, pid, location_drawing, datasheet, io_type, line, "
                "manufacturer, model, building, cable_from, cable_to, cable_brand, "
                "cable_size, cable_length, source_doc_id, source_page, source_title, "
                "source_path, confidence FROM tag_entity WHERE tag = ?",
                (canonical,),
            )
            if not rows:
                return None
        row = rows[0]
        evidence_rows = self._db.execute(
            "SELECT kind, field, value, doc_id, page, doc_title, file_path, "
            "snippet, confidence FROM tag_evidence WHERE tag = ? "
            "ORDER BY confidence DESC, evidence_id LIMIT 40",
            (row[0],),
        )
        relation_rows = self._db.execute(
            "SELECT relation_type, target_tag, doc_id, page, confidence "
            "FROM tag_relation WHERE source_tag = ? "
            "ORDER BY confidence DESC, relation_id LIMIT 40",
            (row[0],),
        )
        evidence = tuple(
            TagEvidence(
                kind=str(item[0]),
                field=str(item[1]),
                value=str(item[2]),
                doc_id=str(item[3]),
                page=int(item[4] or 0),
                doc_title=str(item[5]),
                file_path=str(item[6]),
                snippet=str(item[7]),
                confidence=float(item[8] or 0.0),
            )
            for item in evidence_rows
        )
        relations = tuple(
            TagRelation(
                relation_type=str(item[0]),
                target_tag=str(item[1]),
                doc_id=str(item[2]),
                page=int(item[3] or 0),
                confidence=float(item[4] or 0.0),
            )
            for item in relation_rows
        )
        return TagCard(
            tag=str(row[0]),
            kind=str(row[1]),
            wbs=str(row[2]),
            type_code=str(row[3]),
            service=str(row[4]),
            instrument_type=str(row[5]),
            equipment=str(row[6]),
            panel=str(row[7]),
            pid=str(row[8]),
            location_drawing=str(row[9]),
            datasheet=str(row[10]),
            io_type=str(row[11]),
            line=str(row[12]),
            manufacturer=str(row[13]),
            model=str(row[14]),
            building=str(row[15]),
            cable_from=str(row[16]),
            cable_to=str(row[17]),
            cable_brand=str(row[18]),
            cable_size=str(row[19]),
            cable_length=str(row[20]),
            source_doc_id=str(row[21]),
            source_page=int(row[22] or 0),
            source_title=str(row[23]),
            source_path=str(row[24]),
            confidence=str(row[25]),
            alias_of=alias_of,
            evidence=evidence,
            relations=relations,
        )

    def search_tags(
        self, query: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[TagSearchItem], int]:
        """Searches canonical tags by any part of the tag or type code.

        An empty query returns the whole catalogue. Non-empty queries match
        both a substring of the canonical tag and the exact type code
        (for example ``CC`` finds every CC instrument).

        For 3+ character queries schema31 uses the trigram FTS index
        ``tag_search_fts`` instead of scanning 136k tags with ``%LIKE%``.
        Shorter queries and legacy schemas keep the exact previous
        fallback semantics.
        """
        value = normalize_tag(query)
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        order_params: list[object] = []
        use_fts = bool(value) and len(value) >= 3 and self._db.table_exists("tag_search_fts")
        if not value:
            where = "1 = 1"
            params: list[object] = []
            order_by = "tag"
            from_sql = "tag_entity"
        elif use_fts:
            match_value = '"' + value.replace('"', '""') + '"'
            where = (
                "(t.rowid IN (SELECT rowid FROM tag_search_fts "
                "WHERE tag_search_fts MATCH ?) OR t.type_code = ?)"
            )
            params = [match_value, value]
            escaped_value = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            order_by = (
                "CASE WHEN t.tag = ? THEN 0 "
                "WHEN t.tag LIKE ? ESCAPE '\\' THEN 1 "
                "WHEN t.type_code = ? THEN 2 ELSE 3 END, length(t.tag), t.tag"
            )
            order_params = [value, f"{escaped_value}%", value]
            from_sql = "tag_entity t"
        else:
            variants = {value}
            compact = re.match(r"^(\d{4})([A-Z]{2,6}.*)$", value)
            if compact and "-" not in value[:5]:
                variants.add(f"{compact.group(1)}-{compact.group(2)}")
            clauses: list[str] = []
            params = []
            for variant in sorted(variants):
                escaped = variant.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                pattern = f"%{escaped}%"
                clauses.append("tag LIKE ? ESCAPE '\\'")
                clauses.append("type_code = ?")
                params.extend([pattern, variant])
            where = "(" + " OR ".join(clauses) + ")"
            escaped_value = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            order_by = (
                "CASE WHEN tag = ? THEN 0 "
                "WHEN tag LIKE ? ESCAPE '\\' THEN 1 "
                "WHEN type_code = ? THEN 2 ELSE 3 END, length(tag), tag"
            )
            order_params = [value, f"{escaped_value}%", value]
            from_sql = "tag_entity"

        try:
            total_row = self._db.execute(
                f"SELECT COUNT(*) FROM {from_sql} WHERE {where}", tuple(params)
            )
            rows = self._db.execute(
                "SELECT tag, kind, wbs, type_code, service, instrument_type, "
                "equipment, panel, location_drawing, source_title, confidence "
                f"FROM {from_sql} "
                f"WHERE {where} ORDER BY {order_by} LIMIT ? OFFSET ?",
                (*tuple(params), *tuple(order_params), limit, offset),
            )
        except Exception:
            if not use_fts:
                raise
            # A malformed trigram query or an old/incomplete index must
            # not break tag search; use the legacy substring fallback.
            return self._search_tags_like(value, limit, offset)

        items = [
            TagSearchItem(
                tag=str(row[0]),
                kind=str(row[1]),
                wbs=str(row[2]),
                type_code=str(row[3]),
                service=str(row[4]),
                instrument_type=str(row[5]),
                equipment=str(row[6]),
                panel=str(row[7]),
                location_drawing=str(row[8]),
                source_title=str(row[9]),
                confidence=str(row[10]),
            )
            for row in rows
        ]
        return items, int(total_row[0][0]) if total_row else 0

    def _search_tags_like(
        self, value: str, limit: int, offset: int
    ) -> tuple[list[TagSearchItem], int]:
        """Legacy ``%LIKE%`` path used for short/malformed tag queries."""
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        where = "(tag LIKE ? ESCAPE '\\' OR type_code = ?)"
        params = (pattern, value)
        total_row = self._db.execute(f"SELECT COUNT(*) FROM tag_entity WHERE {where}", params)
        rows = self._db.execute(
            "SELECT tag, kind, wbs, type_code, service, instrument_type, "
            "equipment, panel, location_drawing, source_title, confidence "
            f"FROM tag_entity WHERE {where} "
            "ORDER BY CASE WHEN tag = ? THEN 0 "
            "WHEN tag LIKE ? ESCAPE '\\' THEN 1 "
            "WHEN type_code = ? THEN 2 ELSE 3 END, length(tag), tag LIMIT ? OFFSET ?",
            (*params, value, f"{escaped}%", value, limit, offset),
        )
        return [
            TagSearchItem(
                tag=str(row[0]),
                kind=str(row[1]),
                wbs=str(row[2]),
                type_code=str(row[3]),
                service=str(row[4]),
                instrument_type=str(row[5]),
                equipment=str(row[6]),
                panel=str(row[7]),
                location_drawing=str(row[8]),
                source_title=str(row[9]),
                confidence=str(row[10]),
            )
            for row in rows
        ], int(total_row[0][0]) if total_row else 0

    # ------------------------------------------------------------------
    # Build side
    # ------------------------------------------------------------------
    def rebuild(self) -> int:
        docs = self._documents()
        entities: dict[str, dict[str, Any]] = {}
        evidence: _SpoolList = _SpoolList()
        relations: _SpoolList = _SpoolList()
        aliases: dict[str, tuple[str, str]] = {}

        try:
            self._extract_ind(entities, evidence, relations)
            self._extract_titles(docs, entities, evidence)
            self._extract_cables(docs, entities, evidence, relations)
            self._extract_local_aliases(entities, aliases, evidence)
            self._extract_all_tags(docs, entities, evidence)
            self._extract_parent_relations(entities, relations)
            self._extract_building_entities(entities)

            now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

            def statements() -> Iterator[tuple[str, tuple[Any, ...]]]:
                yield ("DELETE FROM tag_evidence", ())
                yield ("DELETE FROM tag_relation", ())
                yield ("DELETE FROM tag_alias", ())
                yield ("DELETE FROM tag_entity", ())
                yield ("DELETE FROM tag_doc_state", ())
                for entity in entities.values():
                    yield (
                        "INSERT OR REPLACE INTO tag_entity "
                        "(tag, kind, wbs, type_code, service, instrument_type, "
                        "equipment, panel, pid, location_drawing, datasheet, io_type, "
                        "line, manufacturer, model, building, cable_from, cable_to, "
                        "cable_brand, cable_size, cable_length, source_doc_id, "
                        "source_page, source_title, source_path, confidence, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                        "?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            entity["tag"],
                            entity["kind"],
                            entity["wbs"],
                            entity["type_code"],
                            entity["service"],
                            entity["instrument_type"],
                            entity["equipment"],
                            entity["panel"],
                            entity["pid"],
                            entity["location_drawing"],
                            entity["datasheet"],
                            entity["io_type"],
                            entity["line"],
                            entity["manufacturer"],
                            entity["model"],
                            entity["building"],
                            entity["cable_from"],
                            entity["cable_to"],
                            entity["cable_brand"],
                            entity["cable_size"],
                            entity["cable_length"],
                            entity["source_doc_id"],
                            entity["source_page"],
                            entity["source_title"],
                            entity["source_path"],
                            entity["confidence"],
                            now,
                        ),
                    )
                for doc in docs.values():
                    yield (
                        "INSERT OR REPLACE INTO tag_doc_state "
                        "(doc_id, indexed_at, file_hash) VALUES (?, ?, ?)",
                        (doc["doc_id"], doc["indexed_at"], doc["file_hash"]),
                    )
                for item in evidence:
                    yield (
                        "INSERT OR IGNORE INTO tag_evidence "
                        "(tag, kind, field, value, doc_id, page, doc_title, file_path, "
                        "snippet, confidence) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        item,
                    )
                for alias, (tag, source) in aliases.items():
                    yield (
                        "INSERT OR IGNORE INTO tag_alias (alias, tag, source) VALUES (?, ?, ?)",
                        (alias, tag, source),
                    )
                for item in relations:
                    yield (
                        "INSERT OR IGNORE INTO tag_relation "
                        "(source_tag, target_tag, relation_type, doc_id, page, confidence) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        item,
                    )

            self._db.execute_write_many(statements())
        finally:
            evidence.close()
            relations.close()
        return len(entities)

    def refresh_incremental(self, doc_ids: set[str] | None = None) -> int:
        """Re-extracts changed documents, optionally only selected IDs.

        The full rebuild remains the initial population path. This method
        keeps the evidence index current for new and modified documents
        without rescanning 2.3M pages. With ``doc_ids`` it processes exactly
        those documents (used by the repair tool in bounded batches).
        """
        if doc_ids is not None:
            if not doc_ids:
                return 0
            if len(doc_ids) > 500:
                total = 0
                for start in range(0, len(doc_ids), 500):
                    chunk = set(sorted(doc_ids)[start : start + 500])
                    total += self.refresh_incremental(chunk)
                return total
            ids = tuple(sorted(doc_ids))
            placeholders = ",".join("?" for _ in ids)
            rows = self._db.execute(
                "SELECT d.doc_id, d.doc_title, d.file_path, d.document_type_code, "
                "d.indexed_at, d.file_hash FROM documents d "
                f"WHERE d.doc_id IN ({placeholders})",
                ids,
            )
        else:
            rows = self._db.execute(
                "SELECT d.doc_id, d.doc_title, d.file_path, d.document_type_code, "
                "d.indexed_at, d.file_hash FROM documents d "
                "LEFT JOIN tag_doc_state s ON s.doc_id = d.doc_id "
                "WHERE s.doc_id IS NULL OR s.indexed_at <> d.indexed_at "
                "OR s.file_hash <> d.file_hash"
            )
        if not rows:
            return 0
        changed = {
            str(row[0]): {
                "doc_id": str(row[0]),
                "title": str(row[1] or ""),
                "path": str(row[2] or ""),
                "type": str(row[3] or ""),
                "indexed_at": str(row[4] or ""),
                "file_hash": str(row[5] or ""),
            }
            for row in rows
        }
        entities = self._load_entities()
        evidence: list[tuple[Any, ...]] = []
        relations: list[tuple[Any, ...]] = []
        self._extract_ind(entities, evidence, relations, doc_ids=set(changed))
        self._extract_titles(changed, entities, evidence)
        self._extract_cables(changed, entities, evidence, relations, doc_ids=set(changed))
        aliases: dict[str, tuple[str, str]] = {}
        self._extract_local_aliases(entities, aliases, evidence, doc_ids=set(changed))
        affected_aliases = dict(aliases)
        self._extract_all_tags(changed, entities, evidence, doc_ids=set(changed))

        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        affected = {str(item[0]) for item in evidence}
        statements: list[tuple[str, tuple[Any, ...]]] = []
        for doc_id in changed:
            statements.append(("DELETE FROM tag_evidence WHERE doc_id = ?", (doc_id,)))
            statements.append(("DELETE FROM tag_relation WHERE doc_id = ?", (doc_id,)))
        for tag in affected:
            entity = entities.get(tag)
            if entity is None:
                continue
            statements.append(
                (
                    "INSERT OR REPLACE INTO tag_entity "
                    "(tag, kind, wbs, type_code, service, instrument_type, "
                    "equipment, panel, pid, location_drawing, datasheet, io_type, "
                    "line, manufacturer, model, building, cable_from, cable_to, "
                    "cable_brand, cable_size, cable_length, source_doc_id, "
                    "source_page, source_title, source_path, confidence, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                    "?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entity["tag"],
                        entity["kind"],
                        entity["wbs"],
                        entity["type_code"],
                        entity["service"],
                        entity["instrument_type"],
                        entity["equipment"],
                        entity["panel"],
                        entity["pid"],
                        entity["location_drawing"],
                        entity["datasheet"],
                        entity["io_type"],
                        entity["line"],
                        entity["manufacturer"],
                        entity["model"],
                        entity["building"],
                        entity["cable_from"],
                        entity["cable_to"],
                        entity["cable_brand"],
                        entity["cable_size"],
                        entity["cable_length"],
                        entity["source_doc_id"],
                        entity["source_page"],
                        entity["source_title"],
                        entity["source_path"],
                        entity["confidence"],
                        now,
                    ),
                )
            )
        for item in evidence:
            statements.append(
                (
                    "INSERT OR IGNORE INTO tag_evidence "
                    "(tag, kind, field, value, doc_id, page, doc_title, file_path, "
                    "snippet, confidence) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    item,
                )
            )
        for item in relations:
            statements.append(
                (
                    "INSERT OR IGNORE INTO tag_relation "
                    "(source_tag, target_tag, relation_type, doc_id, page, confidence) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    item,
                )
            )
        for alias, (canonical, source) in affected_aliases.items():
            statements.append(
                (
                    "INSERT OR IGNORE INTO tag_alias (alias, tag, source) VALUES (?, ?, ?)",
                    (alias, canonical, source),
                )
            )
        for doc in changed.values():
            statements.append(
                (
                    "INSERT OR REPLACE INTO tag_doc_state "
                    "(doc_id, indexed_at, file_hash) VALUES (?, ?, ?)",
                    (doc["doc_id"], doc["indexed_at"], doc["file_hash"]),
                )
            )
        self._db.execute_write_many(statements)
        return len(changed)

    def _load_entities(self) -> dict[str, dict[str, Any]]:
        rows = self._db.execute(
            "SELECT tag, kind, wbs, type_code, service, instrument_type, equipment, "
            "panel, pid, location_drawing, datasheet, io_type, line, manufacturer, "
            "model, building, cable_from, cable_to, cable_brand, cable_size, "
            "cable_length, source_doc_id, source_page, source_title, source_path, "
            "confidence FROM tag_entity"
        )
        keys = (
            "tag",
            "kind",
            "wbs",
            "type_code",
            "service",
            "instrument_type",
            "equipment",
            "panel",
            "pid",
            "location_drawing",
            "datasheet",
            "io_type",
            "line",
            "manufacturer",
            "model",
            "building",
            "cable_from",
            "cable_to",
            "cable_brand",
            "cable_size",
            "cable_length",
            "source_doc_id",
            "source_page",
            "source_title",
            "source_path",
            "confidence",
        )
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            entity = {key: row[index] for index, key in enumerate(keys)}
            entity["source_page"] = int(entity["source_page"] or 0)
            result[str(entity["tag"])] = entity
        return result

    def _documents(self) -> dict[str, dict[str, Any]]:
        rows = self._db.execute(
            "SELECT doc_id, doc_title, file_path, document_type_code, "
            "indexed_at, file_hash FROM documents"
        )
        return {
            str(row[0]): {
                "doc_id": str(row[0]),
                "title": str(row[1] or ""),
                "path": str(row[2] or ""),
                "type": str(row[3] or ""),
                "indexed_at": str(row[4] or ""),
                "file_hash": str(row[5] or ""),
            }
            for row in rows
        }

    def _ensure(
        self,
        entities: dict[str, dict[str, Any]],
        tag: str,
        *,
        kind: str = "equipment",
        confidence: str = "C",
        doc: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entity = entities.get(tag)
        if entity is None:
            entity = {
                "tag": tag,
                "kind": kind,
                "wbs": tag_wbs(tag),
                "type_code": tag_type(tag),
                "service": "",
                "instrument_type": "",
                "equipment": "",
                "panel": "",
                "pid": "",
                "location_drawing": "",
                "datasheet": "",
                "io_type": "",
                "line": "",
                "manufacturer": "",
                "model": "",
                "building": "",
                "cable_from": "",
                "cable_to": "",
                "cable_brand": "",
                "cable_size": "",
                "cable_length": "",
                "source_doc_id": "",
                "source_page": 0,
                "source_title": "",
                "source_path": "",
                "confidence": confidence,
            }
            entities[tag] = entity
        elif _confidence_rank(confidence) < _confidence_rank(str(entity["confidence"])):
            entity["confidence"] = confidence
        if doc is not None and not entity["source_doc_id"]:
            entity.update(
                source_doc_id=doc["doc_id"],
                source_page=0,
                source_title=doc["title"],
                source_path=doc["path"],
            )
        return entity

    def _extract_ind(
        self,
        entities: dict[str, dict[str, Any]],
        evidence: list[tuple[Any, ...]],
        relations: list[tuple[Any, ...]],
        doc_ids: set[str] | None = None,
    ) -> None:
        sql = (
            "SELECT p.doc_id, p.page_number, p.text_content, d.doc_title, d.file_path "
            "FROM page_text p JOIN documents d ON d.doc_id = p.doc_id "
            "WHERE d.document_type_code = 'IND'"
        )
        params: tuple[Any, ...] = ()
        if doc_ids is not None:
            ids = tuple(doc_ids)
            sql += f" AND p.doc_id IN ({','.join('?' for _ in ids)})"
            params = ids
        pages = self._db.iter_rows(sql, params, batch_size=1000)
        for doc_id, page, text, title, path in pages:
            lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
            starts: list[int] = []
            for index, line in enumerate(lines):
                if not IND_TAG_LINE.match(line):
                    continue
                if index + 1 >= len(lines):
                    continue
                nxt = lines[index + 1]
                if NOT_SERVICE.match(nxt) or IND_TAG_LINE.match(nxt):
                    continue
                cursor = index + 1
                found_type = False
                while cursor < len(lines) and cursor < index + 12:
                    if IND_TAG_LINE.match(lines[cursor]) and cursor > index + 1:
                        break
                    if IND_TYPE.match(lines[cursor]):
                        found_type = True
                        break
                    cursor += 1
                if found_type:
                    starts.append(index)
            page_buildings = BLD_TAG.findall("\n".join(lines))
            for position, start in enumerate(starts):
                end = starts[position + 1] if position + 1 < len(starts) else len(lines)
                segment = lines[start:end]
                type_index = next(
                    (i for i, line in enumerate(segment) if i > 0 and IND_TYPE.match(line)),
                    None,
                )
                if type_index is None:
                    continue
                match_type = IND_TYPE.match(segment[type_index])
                if match_type is None:
                    continue
                tag = re.sub(r"\s+", "", segment[0])
                if match_type.group(1) != tag_type(tag):
                    continue
                service_lines = [
                    line
                    for line in segment[1:type_index]
                    if line != "---" and not re.fullmatch(r"\d+", line)
                ]
                type_lines = [re.sub(r"\s+\d{4}-\d{3}-PID-\d+$", "", match_type.group(2).strip())]
                cursor = type_index + 1
                while cursor < len(segment) and len(type_lines) < 3:
                    if IND_PID.match(segment[cursor]) or segment[cursor] == "---":
                        break
                    if IND_TYPE.match(segment[cursor]) or IND_TAG_LINE.match(segment[cursor]):
                        break
                    type_lines.append(segment[cursor])
                    cursor += 1
                joined = "\n".join(segment)
                pid = next((line for line in segment if IND_PID.match(line)), "")
                location = next(
                    (
                        match.group(1)
                        for line in segment
                        for match in [IND_LYD.search(line)]
                        if match
                    ),
                    "",
                )
                datasheet = next(
                    (
                        match.group(1)
                        for line in segment
                        for match in [IND_DST.search(line)]
                        if match
                    ),
                    "",
                )
                io_type = next((line for line in segment if IND_IO.match(line)), "")
                all_tags = TAG_STD.findall(joined)
                panels = [
                    value
                    for value in all_tags
                    if value.split("-")[1] in PANEL_TYPES and value != tag
                ]
                equipment = [
                    value
                    for value in all_tags
                    if value.split("-")[1] in EQUIP_TYPES and value != tag
                ]
                line_value = next((match for match in IND_LINE.findall(joined)), "")
                record = {
                    "tag": tag,
                    "kind": "instrument",
                    "wbs": tag_wbs(tag),
                    "type_code": tag_type(tag),
                    "service": _clean(" ".join(service_lines)),
                    "instrument_type": _clean(" ".join(type_lines)),
                    "equipment": equipment[0] if equipment else "",
                    "panel": panels[0] if panels else "",
                    "pid": pid,
                    "location_drawing": location,
                    "datasheet": datasheet,
                    "io_type": io_type,
                    "line": line_value,
                    "manufacturer": "",
                    "model": "",
                    "building": next(
                        (value for value in page_buildings if value[:4] == tag[:4]),
                        "",
                    ),
                    "cable_from": "",
                    "cable_to": "",
                    "cable_brand": "",
                    "cable_size": "",
                    "cable_length": "",
                    "source_doc_id": str(doc_id),
                    "source_page": int(page),
                    "source_title": str(title or ""),
                    "source_path": str(path or ""),
                    "confidence": "A",
                }
                current = entities.get(tag)
                if current is None or _field_score(record) > _field_score(current):
                    entities[tag] = record
                source = (
                    tag,
                    "ind",
                    "service",
                    record["service"],
                    str(doc_id),
                    int(page),
                    str(title or ""),
                    str(path or ""),
                    record["service"],
                    0.98,
                )
                if record["service"]:
                    evidence.append(source)
                for field, _kind in (
                    ("instrument_type", "type"),
                    ("pid", "pid"),
                    ("location_drawing", "location"),
                    ("datasheet", "datasheet"),
                    ("io_type", "io"),
                    ("panel", "panel"),
                    ("equipment", "equipment"),
                    ("line", "line"),
                ):
                    if record[field]:
                        evidence.append(
                            (
                                tag,
                                "ind",
                                field,
                                str(record[field]),
                                str(doc_id),
                                int(page),
                                str(title or ""),
                                str(path or ""),
                                "",
                                0.95,
                            )
                        )
                if record["panel"]:
                    relations.append(
                        (tag, record["panel"], "monitored_by", str(doc_id), int(page), 0.95)
                    )
                if record["equipment"]:
                    relations.append(
                        (tag, record["equipment"], "installed_on", str(doc_id), int(page), 0.9)
                    )
                if record["building"]:
                    relations.append(
                        (tag, record["building"], "located_in", str(doc_id), int(page), 0.6)
                    )

    def _extract_titles(
        self,
        docs: dict[str, dict[str, Any]],
        entities: dict[str, dict[str, Any]],
        evidence: list[tuple[Any, ...]],
    ) -> None:
        for doc in docs.values():
            title = doc["title"]
            tags = {normalize_tag(value) for value in TAG_STD.findall(title)}
            for tag in tags:
                kind = "building" if tag_type(tag) == "BLD" else "equipment"
                entity = self._ensure(entities, tag, kind=kind, confidence="B", doc=doc)
                if not entity["service"]:
                    entity["service"] = title
                evidence.append(
                    (
                        tag,
                        "title",
                        "doc_title",
                        title,
                        doc["doc_id"],
                        0,
                        title,
                        doc["path"],
                        "",
                        0.75,
                    )
                )

    def _extract_cables(
        self,
        docs: dict[str, dict[str, Any]],
        entities: dict[str, dict[str, Any]],
        evidence: list[tuple[Any, ...]],
        relations: list[tuple[Any, ...]],
        doc_ids: set[str] | None = None,
    ) -> None:
        sql = (
            "SELECT p.doc_id, p.page_number, p.text_content, d.doc_title, d.file_path "
            "FROM page_text p JOIN documents d ON d.doc_id = p.doc_id "
            "WHERE (d.document_type_code = 'LOG' OR p.text_content LIKE '%CABLE MARKING%')"
        )
        params: tuple[Any, ...] = ()
        if doc_ids is not None:
            ids = tuple(doc_ids)
            sql += f" AND p.doc_id IN ({','.join('?' for _ in ids)})"
            params = ids
        pages = self._db.execute(sql, params)
        for doc_id, page, text, title, path in pages:
            doc = docs.get(
                str(doc_id),
                {"doc_id": str(doc_id), "title": str(title or ""), "path": str(path or "")},
            )
            lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
            for index, line in enumerate(lines):
                if not CABLE_TAG.match(line):
                    continue
                window = lines[index + 1 : index + 20]
                endpoints: list[str] = []
                seen_endpoints: set[str] = set()
                for value in window:
                    if not CABLE_ENDPOINT.match(value) or CABLE_TAG.match(value):
                        continue
                    key = value.upper().translate(_CABLE_TRANSLIT).replace(" ", "")
                    if key in seen_endpoints:
                        continue
                    seen_endpoints.add(key)
                    endpoints.append(value)
                if not endpoints:
                    continue
                cable = normalize_tag(line)
                brand = next(
                    (value for value in window if CABLE_BRAND.search(value)),
                    "",
                )
                size = next((value for value in window if CABLE_SIZE.match(value)), "")
                length = next(
                    (value for value in window if CABLE_LENGTH.match(value)),
                    "",
                )
                record = self._ensure(entities, cable, kind="cable", confidence="A", doc=doc)
                record["wbs"] = ""
                record["cable_from"] = endpoints[0]
                record["cable_to"] = endpoints[1] if len(endpoints) > 1 else ""
                record["cable_brand"] = brand
                record["cable_size"] = size
                record["cable_length"] = length
                record["service"] = f"{record['cable_from']} → {record['cable_to']}".strip(" →")
                record["source_page"] = int(page)
                for field, value in (
                    ("cable_from", record["cable_from"]),
                    ("cable_to", record["cable_to"]),
                    ("cable_brand", brand),
                    ("cable_size", size),
                    ("cable_length", length),
                ):
                    if value:
                        evidence.append(
                            (
                                cable,
                                "cable",
                                field,
                                value,
                                str(doc_id),
                                int(page),
                                doc["title"],
                                doc["path"],
                                "",
                                0.85,
                            )
                        )
                for endpoint, relation in (
                    (record["cable_from"], "cable_from"),
                    (record["cable_to"], "cable_to"),
                ):
                    if TAG_STD.fullmatch(endpoint):
                        relations.append((cable, endpoint, relation, str(doc_id), int(page), 0.8))

    def _extract_local_aliases(
        self,
        entities: dict[str, dict[str, Any]],
        aliases: dict[str, tuple[str, str]],
        evidence: list[tuple[Any, ...]],
        doc_ids: set[str] | None = None,
    ) -> None:
        sql = (
            "SELECT p.doc_id, p.page_number, p.text_content, d.doc_title, d.file_path "
            "FROM page_text p JOIN documents d ON d.doc_id = p.doc_id "
            "WHERE d.document_type_code = 'DST'"
        )
        params: tuple[Any, ...] = ()
        if doc_ids is not None:
            ids = tuple(doc_ids)
            sql += f" AND p.doc_id IN ({','.join('?' for _ in ids)})"
            params = ids
        pages = self._db.execute(sql, params)
        for doc_id, page, text, title, path in pages:
            for local, global_tag in LOCAL_ALIAS.findall(text or ""):
                alias = normalize_tag(local)
                if local in aliases:
                    continue
                canonical = normalize_tag(global_tag)
                aliases[alias] = (canonical, "datasheet")
                ascii_alias = alias.translate(_LOOKALIKE)
                if ascii_alias != alias:
                    aliases.setdefault(ascii_alias, (canonical, "datasheet"))
                parent_entity = self._ensure(entities, canonical, kind="equipment", confidence="B")
                if not parent_entity["service"]:
                    parent_entity["service"] = str(title or "")
                    parent_entity["source_doc_id"] = str(doc_id)
                    parent_entity["source_page"] = int(page)
                    parent_entity["source_title"] = str(title or "")
                    parent_entity["source_path"] = str(path or "")
                evidence.append(
                    (
                        canonical,
                        "datasheet",
                        "parent_tag",
                        normalize_tag(local),
                        str(doc_id),
                        int(page),
                        str(title or ""),
                        str(path or ""),
                        "",
                        0.8,
                    )
                )
                evidence.append(
                    (
                        alias,
                        "alias",
                        "parent_tag",
                        normalize_tag(global_tag),
                        str(doc_id),
                        int(page),
                        str(title or ""),
                        str(path or ""),
                        "",
                        0.8,
                    )
                )

    def _extract_all_tags(
        self,
        docs: dict[str, dict[str, Any]],
        entities: dict[str, dict[str, Any]],
        evidence: list[tuple[Any, ...]],
        doc_ids: set[str] | None = None,
    ) -> None:
        """Adds a fallback card for every standard tag in page text.

        This is intentionally a broad layer: structured extractors stay
        authoritative, while the page snippet gives every remaining tag
        at least one source and a context.
        """
        sql = "SELECT doc_id, page_number, text_content FROM page_text"
        params: tuple[Any, ...] = ()
        if doc_ids is not None:
            ids = tuple(doc_ids)
            sql += f" WHERE doc_id IN ({','.join('?' for _ in ids)})"
            params = ids
        pages = self._db.iter_rows(sql, params, batch_size=1000)
        # Ограничение — на пару (документ, тег), а не на тег глобально.
        # Иначе ревизии одного документа, идущие позже, не получают
        # evidence, и в их дереве комплекта нет «Связанных тегов».
        seen_snippets: dict[tuple[str, str], int] = {}
        for doc_id, page, text in pages:
            doc = docs.get(str(doc_id))
            if doc is None:
                continue
            raw = text or ""
            tags = {normalize_tag(value) for value in TAG_ANY.findall(raw)}
            if not tags:
                continue
            doc_key = str(doc_id)
            for tag in tags:
                cap_key = (doc_key, tag)
                if seen_snippets.get(cap_key, 0) >= 2:
                    continue
                index = raw.find(tag)
                if index < 0:
                    index = raw.find(tag.replace("-", " "))
                snippet = ""
                if index >= 0:
                    snippet = _clean(raw[max(0, index - 160) : index + 260])
                kind = "equipment"
                type_code = tag_type(tag)
                if type_code == "BLD":
                    kind = "building"
                elif type_code in INSTRUMENT_TYPES:
                    kind = "instrument"
                elif CABLE.match(tag):
                    kind = "cable"
                entity = self._ensure(entities, tag, kind=kind, confidence="C", doc=doc)
                if not entity["service"] and snippet:
                    entity["service"] = snippet[:300]
                    entity["source_doc_id"] = str(doc_id)
                    entity["source_page"] = int(page)
                    entity["source_title"] = doc["title"]
                    entity["source_path"] = doc["path"]
                evidence.append(
                    (
                        tag,
                        "context",
                        "snippet",
                        snippet,
                        str(doc_id),
                        int(page),
                        doc["title"],
                        doc["path"],
                        snippet,
                        0.45,
                    )
                )
                seen_snippets[cap_key] = seen_snippets.get(cap_key, 0) + 1

    def _extract_parent_relations(
        self,
        entities: dict[str, dict[str, Any]],
        relations: list[tuple[Any, ...]],
    ) -> None:
        for tag in list(entities):
            for suffix in SUFFIXES:
                if tag.endswith(suffix) and len(tag) > len(suffix) + 5:
                    parent = tag[: -len(suffix)]
                    relations.append((tag, parent, "child_of", "", 0, 0.7))
                    break

    def _extract_building_entities(
        self,
        entities: dict[str, dict[str, Any]],
    ) -> None:
        # Building tags are already discovered in titles; ensure that
        # their entities carry a stable kind and source.
        for tag, entity in list(entities.items()):
            if tag_type(tag) == "BLD":
                entity["kind"] = "building"
                if not entity["source_doc_id"]:
                    entity["confidence"] = "B"


def _confidence_rank(value: str) -> int:
    return {"A": 3, "B": 2, "C": 1}.get(value, 1)
