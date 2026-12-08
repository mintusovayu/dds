"""Фасад семейств, связей и карточек документов."""

from __future__ import annotations

import copy
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..domain import config as core_config
from ..domain.documents import ITextExtractor
from ..domain.maintenance import IEditableFileRepository
from ..domain.repositories import (
    IDocumentCardRepository,
    IDocumentRelationRepository,
    ITqrResolutionRepository,
)
from .document_card_query import DocumentCardQuery
from .document_relation_builder import DocumentRelationBuilder
from .tqr_reference_extractor import TqrReferenceExtractor
from .tqr_resolution_service import TqrResolutionService


class DocumentRelationService:
    """Тонкий фасад над builder, card query и TQR service."""

    def __init__(
        self,
        *,
        extractor: TqrReferenceExtractor | None = None,
        text_extractor: ITextExtractor | None = None,
        rd_directory: str | Path | None = None,
        tqr_repository: ITqrResolutionRepository | None = None,
        card_repository: IDocumentCardRepository | None = None,
        relation_repository: IDocumentRelationRepository | None = None,
        editable_repository: IEditableFileRepository | None = None,
    ) -> None:
        if tqr_repository is None:
            raise ValueError("tqr_repository обязателен.")
        if card_repository is None:
            raise ValueError("card_repository обязателен.")
        if relation_repository is None:
            raise ValueError("relation_repository обязателен.")
        self._tqr_service = TqrResolutionService(
            tqr_repository,
            text_extractor=text_extractor,
            rd_directory=rd_directory,
        )
        self._builder = DocumentRelationBuilder(
            relation_repository,
            extractor=extractor,
            tqr_service=self._tqr_service,
        )
        self._card_query = DocumentCardQuery(
            card_repository,
            resolution_provider=lambda doc_id: self.ensure_tqr_resolution(
                doc_id,
                allow_layout=False,
            ),
            editable_repository=editable_repository,
        )
        self._card_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._card_cache_lock = threading.Lock()
        self._card_cache_size = core_config.CARD_CACHE_SIZE
        self._card_cache_ttl = core_config.CARD_CACHE_TTL_SECONDS

    def rebuild(
        self,
        tqr_text_provider: Callable[[str, str], str | None] | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        self.invalidate_card_cache()
        result = self._builder.rebuild(tqr_text_provider, on_progress)
        self.invalidate_card_cache()
        return result

    def refresh_incremental(self) -> dict[str, int]:
        self.invalidate_card_cache()
        result = self._builder.refresh_incremental()
        self.invalidate_card_cache()
        return result

    def refresh_registry_links(self) -> dict[str, int]:
        self.invalidate_card_cache()
        result = self._builder.refresh_registry_links()
        self.invalidate_card_cache()
        return result

    def has_pending_documents(self) -> bool:
        return self._builder.has_pending_documents()

    def ensure_tqr_resolution(
        self,
        doc_id: str,
        force: bool = False,
        *,
        allow_layout: bool = True,
    ) -> dict[str, Any]:
        result = self._tqr_service.ensure_tqr_resolution(
            doc_id,
            force=force,
            allow_layout=allow_layout,
        )
        if force:
            self.invalidate_card_cache()
        return result

    def precompute_tqr_resolutions(self, limit: int | None = None) -> dict[str, int]:
        """Offline-пересчёт TQR через общий сервис."""
        return self._tqr_service.precompute_all(force=True, limit=limit)

    def invalidate_card_cache(self) -> None:
        """Сбрасывает кэш карточек после изменения связей/скана."""
        with self._card_cache_lock:
            self._card_cache.clear()

    def get_card(self, doc_id: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._card_cache_lock:
            cached = self._card_cache.get(doc_id)
            if cached is not None and now - cached[0] <= self._card_cache_ttl:
                self._card_cache.move_to_end(doc_id)
                return copy.deepcopy(cached[1])
        card = self._card_query.get_card(doc_id)
        if card is None:
            return None
        with self._card_cache_lock:
            self._card_cache[doc_id] = (time.monotonic(), copy.deepcopy(card))
            self._card_cache.move_to_end(doc_id)
            while len(self._card_cache) > self._card_cache_size:
                self._card_cache.popitem(last=False)
        return copy.deepcopy(card)

    def get_search_flags(self, doc_ids: list[str]) -> dict[str, tuple[bool, bool, bool]]:
        return self._card_query.search_flags(doc_ids)
