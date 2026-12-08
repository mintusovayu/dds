"""
Построитель SQL-условий для фильтрации по метаданным документов.

Модуль предоставляет класс :class:`MetadataFilterQueryBuilder`, который
преобразует поля фильтрации из :class:`~dds_core.domain.models.SearchFilters`
в готовые фрагменты SQL-условий и соответствующие параметры.

Фильтрация выполняется по колонкам таблицы ``documents``:
``object_code``, ``discipline_code``, ``document_type_code``,
а также по признаку ``unmatched_flag`` для режима отбора только
несоответствующих документов.

Компонент изолирует логику построения WHERE-условий от поискового
бэкенда (:class:`~dds_core.infrastructure.fts5_search_backend.FTS5SearchBackend`),
обеспечивая соблюдение принципа единственной ответственности (SRP)
и упрощая тестирование.

Принципы:
- Не зависит от конкретной базы данных или поискового движка.
- Не выполняет запросы, только формирует их фрагменты.
- Полностью типизирован.
"""

from __future__ import annotations

from ...domain.models import SearchFilters


class MetadataFilterQueryBuilder:
    """Строит SQL-фрагменты для фильтрации по метаданным документов.

    Используется в поисковом бэкенде при формировании запроса
    полнотекстового поиска с дополнительными фильтрами.

    Логика работы:

    - Если ``unmatched_only`` истинно, добавляется только условие
      ``d.unmatched_flag = 1``; все прочие фильтры игнорируются.
      Это соответствует режиму контроля полноты справочников.
    - В противном случае для каждого из заданных кодов
      (``object_code``, ``discipline_code``, ``document_type_code``)
      добавляется условие сравнения с параметром.
    - Условия объединяются через ``AND``.

    Example:
        builder = MetadataFilterQueryBuilder()
        filters = SearchFilters(
            object_code="7350",
            discipline_code=None,
            document_type_code="DTL",
            unmatched_only=False,
        )
        conditions, params = builder.build(filters)
        # conditions -> ["d.object_code = ?", "d.document_type_code = ?"]
        # params     -> ("7350", "DTL")
    """

    def build(self, filters: SearchFilters) -> tuple[list[str], tuple]:
        """Возвращает список SQL-условий и кортеж параметров.

        Args:
            filters: Объект фильтров поиска, содержащий поля
                ``object_code``, ``discipline_code``,
                ``document_type_code``, ``unmatched_only``.

        Returns:
            Кортеж из двух элементов:
            - список строк SQL-условий (без ``WHERE`` и ``AND``);
            - кортеж параметров, соответствующих плейсхолдерам ``?``.
        """
        conditions: list[str] = []
        params: list[object] = []

        # Режим «поиск по имени» имеет приоритет над всеми
        # остальными фильтрами.
        if filters.file_name_pattern:
            value = filters.file_name_pattern
            escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append("d.file_path LIKE ? ESCAPE '\\'")
            params.append(f"%{escaped}%")
            return conditions, tuple(params)

        # Режим «только несоответствующие» – приоритетный.
        if filters.unmatched_only:
            conditions.append("d.unmatched_flag = 1")
            return conditions, tuple(params)

        # Обычные фильтры по кодам.
        if filters.object_code:
            conditions.append("d.object_code = ?")
            params.append(filters.object_code)

        if filters.discipline_code:
            conditions.append("d.discipline_code = ?")
            params.append(filters.discipline_code)

        if filters.document_type_code:
            conditions.append("d.document_type_code = ?")
            params.append(filters.document_type_code)

        # Режим «Только теги»: документ должен содержать тег с
        # заданным текстовым префиксом/фрагментом в текстовом слое.
        # Это ограничение применяется поверх FTS-запроса.
        if filters.tags_only and filters.tag_query:
            value = filters.tag_query.strip()
            if value:
                escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                # Use the tag index instead of scanning every page text.
                # Tags are normalized and queried by prefix; this lets
                # SQLite use idx_tag_evidence_tag_doc.
                conditions.append(
                    "EXISTS (SELECT 1 FROM tag_evidence te "
                    "WHERE te.doc_id = d.doc_id "
                    "AND te.tag LIKE ? ESCAPE '\\')"
                )
                params.append(f"{escaped}%")

        allowed_roles = tuple(role for role in filters.roles if role in {"fd", "as", "tqr"})
        if allowed_roles:
            placeholders = ", ".join("?" for _ in allowed_roles)
            conditions.append(
                "EXISTS (SELECT 1 FROM document_family_members m "
                "WHERE m.doc_id = d.doc_id "
                f"AND m.role IN ({placeholders}))"
            )
            params.extend(allowed_roles)

        if filters.latest_revisions_only:
            # Оставляем все AS/FD/TQR и не-семейные документы,
            # но для official-документов — только самый новый
            # в своей семье (по last_modified, затем doc_id).
            conditions.append(
                "("
                "NOT EXISTS (SELECT 1 FROM document_family_members lm "
                "WHERE lm.doc_id = d.doc_id) "
                "OR EXISTS (SELECT 1 FROM document_family_members lm "
                "WHERE lm.doc_id = d.doc_id AND lm.role <> 'official') "
                "OR NOT EXISTS ("
                "SELECT 1 FROM document_family_members lm "
                "JOIN documents dx ON dx.doc_id = lm.doc_id "
                "WHERE lm.family_id = ("
                "SELECT lm0.family_id FROM document_family_members lm0 "
                "WHERE lm0.doc_id = d.doc_id AND lm0.role = 'official' "
                "LIMIT 1"
                ") AND lm.role = 'official' "
                "AND (dx.last_modified > d.last_modified "
                "OR (dx.last_modified = d.last_modified AND dx.doc_id > d.doc_id))"
                ")"
                ")"
            )

        return conditions, tuple(params)
