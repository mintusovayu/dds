"""Read-model карточки документа.

Модуль не строит связи и не пишет в БД: только читает family/members/
relations/resolutions и формирует JSON-совместимую структуру карточки.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from ..domain.document_set import revision_sort_key
from ..domain.editable_files import NativeFileRecord
from ..domain.maintenance import IEditableFileRepository
from ..domain.repositories import IDocumentCardRepository

_SET_CODE_RE = re.compile(
    r"^[A-Za-z0-9]{4,8}-[A-Za-z0-9]{4}-[A-Za-z0-9]{3}"
    r"-[A-Za-z]{2,5}-\d{3,4}(?:-[A-Za-z0-9]+)?$"
)
_EXCLUDED_SET_TYPES = frozenset({"TQR", "AS", "FD"})


class DocumentCardQuery:
    """Формирует карточку документа из relation-таблиц."""

    def __init__(
        self,
        repository: IDocumentCardRepository,
        resolution_provider: Callable[[str], dict[str, Any]] | None = None,
        editable_repository: IEditableFileRepository | None = None,
    ) -> None:
        self._repository = repository
        self._resolution_provider = resolution_provider
        self._editable_repository = editable_repository

    def search_flags(self, doc_ids: list[str]) -> dict[str, tuple[bool, bool, bool]]:
        return self._repository.search_flags(doc_ids)

    @staticmethod
    def _apply_native(item: dict[str, Any], native: NativeFileRecord | None) -> None:
        if native is None:
            item["native_file_path"] = None
            item["native_file_name"] = None
            item["native_extension"] = None
            return
        path = str(native[1])
        item["native_file_path"] = path
        item["native_file_name"] = path.replace("\\", "/").rsplit("/", 1)[-1]
        item["native_extension"] = str(native[2])

    def _apply_editable_files(self, item: dict[str, Any], doc_id: str) -> None:
        repository = self._editable_repository
        if repository is None:
            item["editable_files"] = []
            return
        item["editable_files"] = repository.list_for_doc(doc_id)

    @staticmethod
    def _dwg_descriptor(doc: dict[str, Any]) -> dict[str, Any]:
        path = doc.get("native_file_path")
        name = doc.get("native_file_name")
        extension = str(doc.get("native_extension") or "").lower()
        if path and (extension == ".dwg" or str(name or "").lower().endswith(".dwg")):
            return {
                "available": True,
                "native_file_name": name,
                "native_file_path": path,
            }
        return {"available": False}

    def get_card(self, doc_id: str) -> dict[str, Any] | None:
        doc = self._repository.document(doc_id)
        if doc is None:
            return None
        self._apply_native(doc, self._repository.native_for_docs([doc_id]).get(doc_id))
        self._apply_editable_files(doc, doc_id)
        indexing = self._repository.is_indexing()
        member = self._repository.member(doc_id)
        if not member:
            return {
                "document": doc,
                "role": "official",
                "family": {
                    "family_key": None,
                    "official_revisions": [],
                    "as": [],
                    "fd": [],
                    "tqr": [],
                },
                "related": {
                    "base": None,
                    "affected_documents": [],
                    "unresolved": [],
                },
                "diagnostics": {"status": "not_built", "indexing": indexing},
                "dwg": self._dwg_descriptor(doc),
            }
        family_id, role, _official_rev, _c_kind, _c_num, _c_rev = member
        family_key = self._repository.family_key(str(family_id))
        result: dict[str, Any] = {
            "document": doc,
            "role": role,
            "family": {
                "family_key": family_key,
                "official_revisions": [],
                "as": [],
                "fd": [],
                "tqr": [],
            },
            "related": {"base": None, "affected_documents": [], "unresolved": []},
            "diagnostics": {"status": "built", "indexing": indexing},
        }
        if family_id:
            members = self._repository.members(str(family_id))
            member_ids = [str(row[0]) for row in members]
            native_map = self._repository.native_for_docs(member_ids)
            editable_map = (
                self._editable_repository.list_for_docs(member_ids)
                if self._editable_repository is not None
                else {}
            )
            for row in members:
                item = {
                    "doc_id": row[0],
                    "role": row[1],
                    "revision": row[2],
                    "file_path": row[3],
                    "file_hash": row[4],
                    "file_size": row[5],
                    "page_count": row[6],
                }
                self._apply_native(item, native_map.get(str(row[0])))
                item["editable_files"] = editable_map.get(str(row[0]), [])
                if row[1] == "official":
                    result["family"]["official_revisions"].append(item)
                elif row[1] in {"as", "fd"}:
                    result["family"][row[1]].append(item)
        result["family"]["official_revisions"].sort(
            key=lambda item: (
                (
                    0,
                    int(item["revision"]),
                )
                if str(item.get("revision") or "").isdigit()
                else (1, str(item.get("revision") or ""))
            )
        )
        if family_key:
            document_set = self._build_document_set(family_key, doc_id)
            if document_set is not None:
                tags_for_doc = getattr(self._repository, "tags_for_doc", None)
                if callable(tags_for_doc):
                    related_tags = tags_for_doc(doc_id)
                    if related_tags:
                        document_set["related_tags"] = related_tags
                result["document_set"] = document_set
        if role == "tqr":
            self._fill_tqr(result, doc_id)
            if self._resolution_provider is not None:
                result["resolutions"] = self._resolution_provider(doc_id)
        else:
            self._fill_base_tqr(result, family_id)
        if role in {"as", "fd"}:
            base = self._repository.base_relation(doc_id)
            if base:
                result["related"]["base"] = {
                    "family_key": base[2],
                    "doc_id": base[1],
                    "file_path": base[3],
                }
                self._apply_native(
                    result["related"]["base"],
                    self._repository.native_for_docs([str(base[1])]).get(str(base[1])),
                )
        self._apply_native_to_related(result)
        result["dwg"] = self._dwg_descriptor(result.get("document") or {})

        return result

    @staticmethod
    def _set_prefix(family_key: str) -> str | None:
        """Возвращает префикс комплекта: проект-объект-дисциплина."""
        parts = family_key.split("-")
        if len(parts) < 5:
            return None
        return "-".join(parts[:3])

    @staticmethod
    def _canonical_code(code: str) -> str:
        """Убирает хвостовую ревизию из кода документа."""
        parts = code.split("-")
        return "-".join(parts[:5]) if len(parts) >= 5 else code

    @staticmethod
    def _revision_sort_key(value: str | None) -> tuple[object, ...]:
        text = str(value or "")
        return revision_sort_key(text)

    def _build_document_set(self, family_key: str, active_doc_id: str) -> dict[str, Any] | None:
        """Собирает фактический комплект и дополняет его перечнем GEN.

        Фактический каталог по префиксу считается основным источником
        для доступных документов. GEN используется как декларация
        состава: коды, которых нет в каталоге, попадают в ``missing``.
        Ревизии группируются по ``family_key``.
        """
        set_key = self._set_prefix(family_key)
        if not set_key:
            return None

        rows = self._repository.set_members(set_key)
        families: dict[str, dict[str, Any]] = {}
        for row in rows:
            code, doc_id, revision, path, file_hash, file_size, page_count = row
            code = str(code)
            type_code = code.split("-")[3] if len(code.split("-")) >= 5 else ""
            if type_code in _EXCLUDED_SET_TYPES:
                continue
            item = families.setdefault(
                code,
                {
                    "family_key": code,
                    "type_code": type_code,
                    "sequence_code": (code.split("-")[4] if len(code.split("-")) >= 5 else ""),
                    "revisions": [],
                    "missing": False,
                    "source": "actual",
                },
            )
            item["revisions"].append(
                {
                    "doc_id": doc_id,
                    "role": "official",
                    "revision": revision,
                    "file_path": path,
                    "file_hash": file_hash,
                    "file_size": file_size,
                    "page_count": page_count,
                }
            )

        listed_codes: set[str] = set()
        for _gen_family, _doc_id, _page, original in self._repository.set_gen_identifiers(set_key):
            if not _SET_CODE_RE.match(str(original)):
                continue
            code = self._canonical_code(str(original))
            if not code.startswith(f"{set_key}-"):
                continue
            type_code = code.split("-")[3] if len(code.split("-")) >= 5 else ""
            if type_code in _EXCLUDED_SET_TYPES:
                continue
            listed_codes.add(code)

        for code in listed_codes:
            if code in families:
                families[code]["source"] = "actual+gen"
                continue
            type_code = code.split("-")[3] if len(code.split("-")) >= 5 else ""
            families[code] = {
                "family_key": code,
                "type_code": type_code,
                "sequence_code": (code.split("-")[4] if len(code.split("-")) >= 5 else ""),
                "revisions": [],
                "missing": True,
                "source": "gen",
            }

        for item in families.values():
            item["revisions"].sort(key=lambda rev: self._revision_sort_key(rev.get("revision")))
            item["current"] = item["family_key"] == family_key

        doc_ids = [str(rev["doc_id"]) for item in families.values() for rev in item["revisions"]]
        native_map = self._repository.native_for_docs(doc_ids)
        for item in families.values():
            for rev in item["revisions"]:
                native = native_map.get(str(rev["doc_id"]))
                if native is not None:
                    rev["native_file_path"] = native[1]
                    rev["native_file_name"] = str(native[1]).replace("\\", "/").rsplit("/", 1)[-1]
                    rev["native_extension"] = native[2]

        items = sorted(families.values(), key=lambda item: revision_sort_key(item["family_key"]))
        gen_items = [item for item in items if item["type_code"] == "GEN" and item["revisions"]]
        gen_doc_id = None
        gen_revision = None
        if gen_items:
            latest_gen = max(
                gen_items,
                key=lambda item: self._revision_sort_key(item["revisions"][-1].get("revision")),
            )
            latest_rev = latest_gen["revisions"][-1]
            gen_doc_id = latest_rev.get("doc_id")
            gen_revision = latest_rev.get("revision")

        missing_count = sum(1 for item in items if item["missing"])
        return {
            "set_key": set_key,
            "active_doc_id": active_doc_id,
            "gen_doc_id": gen_doc_id,
            "gen_revision": gen_revision,
            "counts": {
                "positions": len(items),
                "documents": sum(len(item["revisions"]) for item in items),
                "listed_in_gen": len(listed_codes),
                "missing": missing_count,
            },
            "items": items,
        }

    def _apply_native_to_related(self, result: dict[str, Any]) -> None:
        doc_ids = [
            str(item["doc_id"])
            for item in result["related"]["affected_documents"]
            if item.get("doc_id")
        ]
        doc_ids.extend(
            str(item["doc_id"]) for item in result["family"]["tqr"] if item.get("doc_id")
        )
        if not doc_ids:
            return
        native_map = self._repository.native_for_docs(list(dict.fromkeys(doc_ids)))
        for item in result["related"]["affected_documents"]:
            if item.get("doc_id"):
                self._apply_native(item, native_map.get(str(item["doc_id"])))
        for item in result["family"]["tqr"]:
            if item.get("doc_id"):
                self._apply_native(item, native_map.get(str(item["doc_id"])))

    def _fill_tqr(self, result: dict[str, Any], doc_id: str) -> None:
        rows = self._repository.tqr_relations(doc_id)
        for row in rows:
            item = {
                "doc_id": row[0],
                "family_key": row[6],
                "raw_code": row[2],
                "source": row[3],
                "confidence": row[4],
                "review_status": row[5],
                "file_path": row[7],
            }
            if row[0] is None and row[6] is None:
                result["related"]["unresolved"].append(item)
            else:
                result["related"]["affected_documents"].append(item)

    def _fill_base_tqr(self, result: dict[str, Any], family_id: str | None) -> None:
        if not family_id:
            return
        rows = self._repository.tqr_for_family(family_id)
        for row in rows:
            result["family"]["tqr"].append(
                {
                    "doc_id": row[0],
                    "raw_code": row[1],
                    "source": row[2],
                    "confidence": row[3],
                    "review_status": row[4],
                    "file_path": row[5],
                    "tqr_code": str(row[5]).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0],
                }
            )
