"""Контракт relation-service."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IDocumentRelationService(Protocol):
    """Построение семейств, связей и карточек документов."""

    def rebuild(
        self,
        tqr_text_provider: Callable[[str, str], str | None] | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        """Полная пересборка auto-связей."""
        ...

    def refresh_incremental(self) -> dict[str, int]:
        """Добавление связей для новых документов."""
        ...

    def refresh_registry_links(self) -> dict[str, int]:
        """Пересборка TQR-связей после обновления реестра."""
        ...

    def has_pending_documents(self) -> bool:
        """Есть ли документы без relation-записи."""
        ...

    def ensure_tqr_resolution(self, doc_id: str, force: bool = False) -> dict[str, Any]:
        """Возвращает решения TQR, при необходимости извлекая их."""
        ...

    def get_card(self, doc_id: str) -> dict[str, Any] | None:
        """Возвращает карточку документа."""
        ...

    def get_search_flags(self, doc_ids: list[str]) -> dict[str, tuple[bool, bool, bool]]:
        """Возвращает флаги T/A/F для результатов поиска."""
        ...
