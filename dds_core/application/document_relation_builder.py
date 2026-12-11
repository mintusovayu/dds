"""Write-side построение семейств и auto-связей документов."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from typing import Any

from ..domain.file_name_parser import ParsedDocumentName, parse_document_name
from ..domain.repositories import IDocumentRelationRepository
from .tqr_reference_extractor import TqrReferenceExtractor
from .tqr_resolution_service import TqrResolutionService


def _family_id(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _now() -> str:
    return datetime.now(UTC).isoformat()


class DocumentRelationBuilder:
    """Пересобирает family/AS/FD/TQR-связи и TQR-решения."""

    def __init__(
        self,
        repository: IDocumentRelationRepository,
        extractor: TqrReferenceExtractor | None = None,
        tqr_service: TqrResolutionService | None = None,
    ) -> None:
        self._repository = repository
        self._extractor = extractor or TqrReferenceExtractor()
        if tqr_service is None:
            raise ValueError("tqr_service обязателен.")
        self._tqr_service = tqr_service
        self._write_lock = threading.Lock()

    def _batch_context(self) -> AbstractContextManager[None]:
        """Одна транзакция для всех relation-записей, если репозиторий умеет."""
        factory = getattr(self._repository, "write_batch", None)
        return factory() if callable(factory) else nullcontext()

    def _page_text(self, doc_id: str, _file_name: str) -> str | None:
        return self._repository.page_text(doc_id)

    def _tqr_candidates(
        self,
        doc_id: str,
        family_key: str,
        official_revision: str | None,
        registry: dict[str, dict[str, Any]],
        text_provider: Callable[[str, str], str | None] | None = None,
        file_name: str = "",
    ) -> tuple[list[str], str]:
        """Возвращает ссылки TQR и источник: registry или text."""
        registry_entry = registry.get(f"{family_key}-{official_revision or ''}".upper())
        if registry_entry is not None:
            candidates = self._extractor.extract(str(registry_entry["references_raw"] or ""))
            if candidates:
                return candidates, "registry"
        provider = text_provider or self._page_text
        text = provider(doc_id, file_name or family_key)
        return self._extractor.extract(text or ""), "text"

    def _insert_tqr_links(
        self,
        doc_id: str,
        candidates: list[str],
        source: str,
        doc_by_stem: dict[str, str],
        families: dict[str, str],
    ) -> int:
        """Вставляет tqr_affects; возвращает число unresolved."""
        unresolved = 0
        for raw_code in candidates:
            target_doc, target_family = self._resolve(raw_code, doc_by_stem, families)
            if target_doc is None and target_family is None:
                unresolved += 1
                self._insert_relation(
                    source_doc_id=doc_id,
                    target_family_id=None,
                    target_doc_id=None,
                    relation_type="tqr_affects",
                    raw_target_code=raw_code,
                    source=source,
                    confidence=0.0,
                    evidence=raw_code,
                    review_status="unresolved",
                )
                continue
            self._insert_relation(
                source_doc_id=doc_id,
                target_family_id=target_family,
                target_doc_id=target_doc,
                relation_type="tqr_affects",
                raw_target_code=raw_code,
                source=source,
                confidence=0.99 if source == "registry" else 0.85,
                evidence=raw_code,
            )
        return unresolved

    def rebuild(
        self,
        tqr_text_provider: Callable[[str, str], str | None] | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        """Пересобирает auto-связи из документов и реестра."""
        with self._write_lock, self._batch_context():
            return self._rebuild_locked(tqr_text_provider, on_progress)

    def _rebuild_locked(
        self,
        tqr_text_provider: Callable[[str, str], str | None] | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        rows = self._repository.all_documents()
        parsed: dict[str, ParsedDocumentName] = {}
        doc_by_stem: dict[str, str] = {}
        family_docs: dict[str, dict[str, str]] = {}
        families: dict[str, str] = {}

        for index, (doc_id, file_path, _file_hash) in enumerate(rows, 1):
            item = parse_document_name(str(file_path))
            if not item.is_valid or not item.family_key:
                if on_progress is not None:
                    on_progress(index, len(rows))
                continue
            parsed[str(doc_id)] = item
            if on_progress is not None:
                on_progress(index, len(rows))
            stem = str(file_path).replace("\\", "/").rsplit("/", 1)[-1]
            stem = stem.rsplit(".", 1)[0].upper()
            doc_by_stem[stem] = str(doc_id)
            families[item.family_key] = _family_id(item.family_key)
            if item.role == "official":
                family_docs.setdefault(item.family_key, {})[item.official_revision or ""] = str(
                    doc_id
                )

        now = _now()
        # Сохраняем только auto/registry/text; manual/confirmed не трогаем.
        self._repository.clear_auto_relations()
        self._repository.clear_members()

        for key, fid in families.items():
            parts = key.split("-")
            self._repository.upsert_family(
                fid,
                key,
                parts[0] if parts else "",
                parts[1] if len(parts) > 1 else "",
                parts[2] if len(parts) > 2 else "",
                parts[3] if len(parts) > 3 else "",
                parts[4] if len(parts) > 4 else "",
                now,
            )

        for index, (doc_id, item) in enumerate(parsed.items(), 1):
            assert item.family_key is not None
            self._repository.upsert_member(
                doc_id,
                families[item.family_key],
                item.role,
                item.official_revision,
                item.construction_kind,
                item.construction_number,
                item.construction_revision,
            )
            if on_progress is not None:
                on_progress(index, len(parsed))

        # AS/FD -> базовая семья.
        for doc_id, item in parsed.items():
            if item.role not in {"as", "fd"} or not item.family_key:
                continue
            target_doc = family_docs.get(item.family_key, {}).get(item.official_revision or "")
            self._insert_relation(
                source_doc_id=doc_id,
                target_family_id=families[item.family_key],
                target_doc_id=target_doc,
                relation_type=f"{item.role}_base",
                raw_target_code=item.family_key,
                source="filename",
                confidence=1.0,
                evidence=item.file_name,
            )

        registry = self._load_registry()
        tqr_count = 0
        unresolved = 0
        for index, (doc_id, item) in enumerate(parsed.items(), 1):
            if item.role != "tqr" or not item.family_key:
                if on_progress is not None:
                    on_progress(index, len(parsed))
                continue
            tqr_count += 1
            candidates, source = self._tqr_candidates(
                doc_id,
                item.family_key,
                item.official_revision,
                registry,
                tqr_text_provider,
                item.file_name,
            )
            unresolved += self._insert_tqr_links(doc_id, candidates, source, doc_by_stem, families)
            if on_progress is not None:
                on_progress(index, len(parsed))

        for doc_id, item in parsed.items():
            if item.role == "tqr":
                self.ensure_tqr_resolution(doc_id, force=True)

        return {
            "families": len(families),
            "members": len(parsed),
            "tqr": tqr_count,
            "unresolved": unresolved,
        }

    def refresh_registry_links(self) -> dict[str, int]:
        """Пересчитывает auto-связи TQR после обновления реестра.

        Старые auto/unresolved-связи TQR удаляются, ручные и
        подтверждённые записи сохраняются. Семейства AS/FD не
        перестраиваются — меняется только слой ``tqr_affects``.
        """
        with self._write_lock, self._batch_context():
            return self._refresh_registry_links_locked()

    def _refresh_registry_links_locked(self) -> dict[str, int]:
        families = self._repository.families()
        doc_by_stem = {
            str(path).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].upper(): str(doc_id)
            for doc_id, path in self._repository.all_doc_paths()
        }
        tqr_rows = self._repository.tqr_members()
        self._repository.delete_auto_tqr_relations()
        registry = self._load_registry()
        tqr_count = 0
        unresolved = 0
        for doc_id, family_key, official_revision in tqr_rows:
            tqr_count += 1
            candidates, source = self._tqr_candidates(
                str(doc_id),
                str(family_key),
                str(official_revision or ""),
                registry,
            )
            unresolved += self._insert_tqr_links(
                str(doc_id), candidates, source, doc_by_stem, families
            )

        self._tqr_service.invalidate_all()
        return {
            "tqr": tqr_count,
            "unresolved": unresolved,
        }

    def has_pending_documents(self) -> bool:
        """Проверяет, есть ли валидные документы без relation-записи.

        Невалидные имена (``0000DELETE_me`` и т.п.) не считаются
        pending: иначе watcher бесконечно пытался бы их обработать.
        """
        rows = self._repository.pending_documents()
        return any(parse_document_name(str(row[1])).is_valid for row in rows)

    def refresh_incremental(self) -> dict[str, int]:
        """Добавляет family/связи только для новых документов.

        Не удаляет существующие связи и не делает полный rebuild.
        Используется фоновым watcher'ом и после инкрементального скана.
        """
        with self._write_lock, self._batch_context():
            return self._refresh_incremental_locked()

    def _refresh_incremental_locked(self) -> dict[str, int]:
        rows = self._repository.pending_documents()
        if not rows:
            return {"new_documents": 0, "families": 0, "tqr": 0, "unresolved": 0}

        families = self._repository.families()
        family_docs: dict[str, dict[str, str]] = {}
        for key, revision, doc_id in self._repository.official_family_docs():
            family_docs.setdefault(str(key), {})[str(revision or "")] = str(doc_id)

        doc_by_stem = {
            str(path).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].upper(): str(doc_id)
            for doc_id, path in self._repository.all_doc_paths()
        }

        parsed_new: list[tuple[str, ParsedDocumentName]] = []
        now = _now()
        for doc_id, file_path, _file_hash in rows:
            item = parse_document_name(str(file_path))
            if not item.is_valid or not item.family_key:
                continue
            parsed_new.append((str(doc_id), item))
            if item.family_key not in families:
                fid = _family_id(item.family_key)
                families[item.family_key] = fid
                parts = item.family_key.split("-")
                self._repository.upsert_family(
                    fid,
                    item.family_key,
                    parts[0] if parts else "",
                    parts[1] if len(parts) > 1 else "",
                    parts[2] if len(parts) > 2 else "",
                    parts[3] if len(parts) > 3 else "",
                    parts[4] if len(parts) > 4 else "",
                    now,
                )
            self._repository.upsert_member(
                str(doc_id),
                families[item.family_key],
                item.role,
                item.official_revision,
                item.construction_kind,
                item.construction_number,
                item.construction_revision,
            )
            if item.role == "official":
                family_docs.setdefault(item.family_key, {})[item.official_revision or ""] = str(
                    doc_id
                )

        tqr_count = 0
        unresolved = 0
        registry = self._load_registry()
        for doc_id, item in parsed_new:
            if item.role not in {"as", "fd", "tqr"} or not item.family_key:
                continue
            if item.role in {"as", "fd"}:
                target_doc = family_docs.get(item.family_key, {}).get(item.official_revision or "")
                self._insert_relation(
                    source_doc_id=doc_id,
                    target_family_id=families[item.family_key],
                    target_doc_id=target_doc,
                    relation_type=f"{item.role}_base",
                    raw_target_code=item.family_key,
                    source="filename",
                    confidence=1.0,
                    evidence=item.file_name,
                )
                continue

            tqr_count += 1
            candidates, source = self._tqr_candidates(
                doc_id,
                item.family_key,
                item.official_revision,
                registry,
                file_name=item.file_name,
            )
            unresolved += self._insert_tqr_links(doc_id, candidates, source, doc_by_stem, families)

        for doc_id, item in parsed_new:
            if item.role == "tqr":
                self.ensure_tqr_resolution(doc_id)

        return {
            "new_documents": len(parsed_new),
            "families": len(families),
            "tqr": tqr_count,
            "unresolved": unresolved,
        }

    def ensure_tqr_resolution(self, doc_id: str, force: bool = False) -> dict[str, Any]:
        """Делегирует TQR-решения отдельному сервису."""
        return self._tqr_service.ensure_tqr_resolution(doc_id, force=force)

    def _load_registry(self) -> dict[str, dict[str, Any]]:
        """Делегирует чтение реестра TQR."""
        return self._tqr_service.load_registry()

    def _resolve(
        self,
        raw_code: str,
        doc_by_stem: dict[str, str],
        families: dict[str, str],
    ) -> tuple[str | None, str | None]:
        code = raw_code.strip().upper()
        if code in doc_by_stem:
            item = parse_document_name(code + ".pdf")
            return doc_by_stem[code], families.get(item.family_key or "")
        parsed = parse_document_name(code + ".pdf")
        if parsed.is_valid and parsed.family_key:
            family_id = families.get(parsed.family_key)
            if family_id:
                return None, family_id
        for family_key, family_id in families.items():
            if code == family_key or code.startswith(family_key + "-"):
                return None, family_id
        return None, None

    def _insert_relation(
        self,
        *,
        source_doc_id: str,
        target_family_id: str | None,
        target_doc_id: str | None,
        relation_type: str,
        raw_target_code: str | None,
        source: str,
        confidence: float,
        evidence: str,
        review_status: str = "auto",
    ) -> None:
        self._repository.insert_relation(
            source_doc_id,
            target_family_id,
            target_doc_id,
            relation_type,
            raw_target_code,
            source,
            confidence,
            evidence,
            review_status,
            _now(),
        )
