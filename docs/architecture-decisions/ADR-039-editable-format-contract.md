# ADR-039: Единый контракт «Редактируемый формат»

| Поле | Значение |
|---|---|
| Дата | 2026-12-09 |
| Автор | DDS maintainers |
| Статус | accepted |
| Supersedes | — |

## Контекст

PDF может иметь несколько редактируемых копий, включая офисные файлы,
DWG и архивы ZIP/7Z/RAR. Ранее UI использовал два независимых
переключателя: статическую кнопку `DWG` и кнопку `Native`, а API
смешивал термины `native`, `editable` и `archive`.

## Альтернативы

1. Оставить `Native` и `DWG` как два режима. Отклонено: для одного
   выбранного файла появлялись две кнопки с одинаковым текстом.
2. Переименовать всё в `native` и считать это каноническим термином.
   Отклонено: архив и офисные копии не являются DWG/native в узком
   смысле, а термин уже перегружен.
3. Сделать `editable` каноническим термином, а `archive` — только
   контейнером ZIP/7Z/RAR. Принято.

## Решение

- Панель называется **«Редактируемый формат»**.
- В панели один селектор, который одновременно является кнопкой
  открытия формата.
- Текст кнопки — расширение активного файла (`DWG`, `DOCX`, `XLSX`,
  `PDF`, `ZIP`, `7Z`, `RAR`, `NO`).
- Файлы в дереве показываются без расширения: формат отображается
  badge-элементом справа.
- Архивы — папки внутри дерева; их entries загружаются лениво.
- Выбор файла передаёт `file_id` в DWG/preview API и определяет
  содержимое «Слоёв».
- `archive` сохраняется как domенный термин только для реального
  контейнера: `ArchiveService`, `ArchiveEntry`, `is_archive`,
  `archive_for_doc`.
- UI/API-обвязка меню использует `editable`; legacy-маршруты
  `/native/*` могут сохраняться как deprecated aliases на период
  миграции.

## Последствия

- Меняется публичный UI-контракт кнопки: `Native` → формат.
- Требуется миграция тестов и схем с `NativeFiles*` на
  `EditableFiles*`.
- Legacy `native_file_matcher` и `document_native_files` не должны
  использоваться новым кодом; их удаление — отдельный этап.
- Для DWG-entry внутри архива контракт пока не включает layers;
  это ограничение должно быть явно отражено в UI (`NO`).

## Реализация цикла 2

- Канонические маршруты: `/documents/{id}/editable/files`,
  `/editable/preview`, `/editable/download`,
  `/editable/archives/{file_id}/entries`,
  `/editable/archives/{file_id}/entries/preview`.
- Legacy `/native/*` сохранены как deprecated aliases.
- Схемы: `EditableFilesResponse`, `EditableFileResponseItem`,
  `EditablePreviewResponse`; старые имена — aliases.
- `NativePreviewService` → `OfficePreviewService` (alias сохранён).
- `NativeFileService` → `EditableFileService` (alias сохранён).
- `resolve_native_file` → `resolve_editable_primary` (alias сохранён).
- Состояние слоёв ключуется по `(docId, file_id)`.

## Реализация цикла 3

- Безопасное разрешение путей вынесено из `dds_web/documents.py`
  в `dds_web/document_paths.py`.
- `dds_web/documents.py` оставлен только для word-index helper.
- Публичные имена путей реэкспортируются для обратной совместимости.

## Реализация цикла 3 (router split)

- Native/editable/archive endpoints выделены в
  `dds_web/routers/document_preview.py`.
- DWG image/underlay/pdf-pair/plotstyle endpoints выделены в
  `dds_web/routers/dwg_assets.py`.
- Существующие публичные импорты сохранены через re-export.
- Маршруты и response-модели не менялись.

## Реализация цикла 4

- Editable-протоколы вынесены из `domain/maintenance.py`
  в `domain/editable_files.py`; maintenance реэкспортирует их.
- `get_document` и `get_document_card` вынесены в
  `dds_web/routers/document_card.py`.
- `dds_web/routers/documents.py` содержит оставшиеся set/export,
  pages, render и highlights endpoints.

## Реализация цикла 5

- `dds_web/routers/documents.py` reduced to set export/download shell
  and now only includes card/pages/preview sub-routers.
- `document_pages.py` contains page text, render, highlights and delete.
- `dwg_scene.py` contains mesh/bootstrap/meta/scene/tiles.
- `dwg_assets.py` contains image/underlay/pdf-pair/plotstyle/metrics.
- Public imports and routes preserved via re-exports.

## Реализация цикла 6

- Канонические application-сервисы переименованы:
  `editable_file_service.py`, `office_preview_service.py`.
- Legacy-модули `native_file_service.py` и `native_preview_service.py`
  оставлены compatibility wrappers.
- Добавлены переходные фасады:
  `application/scan/`, `application/dwg/`,
  `application/documents/`, `application/search/`.
- Перенос физических модулей в подпакеты остаётся отдельным
  механическим шагом.

## Реализация цикла 7

- Удалён legacy `application/native_file_matcher.py` и его тесты.
- `tools/dwg_pdf_association.py` переведён на `editable_matcher`.
- Канонические сервисы: `editable_file_service`, `office_preview_service`.
- Legacy-обёртки сохранены только для импортов.

## Реализация цикла 8

- `editable_file_service.py` и `office_preview_service.py` физически
  перенесены в `application/documents/`.
- Старые пути — compatibility wrappers.
- Facades и публичные импорты сохранены.

## Реализация цикла 8 (DWG grouping)

- `dwg_scene_service`, spatial index и viewport cache перенесены
  в `application/dwg/`.
- Старые пути — compatibility wrappers.

## Реализация цикла 9

- `search_engine` и `search_suggestion_service` физически перенесены
  в `application/search/`.
- Старые пути — compatibility wrappers.
- Static frontend contracts переведены на канонические пути.

## Реализация цикла 10

- Все `scan_*.py` физически перенесены в `application/scan/`.
- Старые пути — compatibility wrappers.
- Внутренние импорты разделены на `..` application-siblings и
  `...domain`.
- Static/architecture tests переведены на новые пути.

## Завершение группировки

- `dwg_asset_service` и `dwg_extraction_service` перенесены
  в `application/dwg/`; старые пути — wrappers.
- ed

## Реализация цикла 11: schema v36 и native view

- `document_native_files` больше не physical table, а updatable VIEW
  над `document_editable_files WHERE is_primary = 1`.
- `INSTEAD OF INSERT/UPDATE/DELETE`-триггеры обеспечивают write-through
  legacy-репозитория в editable primary.
- Migration v36 выполняет backfill native-only строк, удаляет legacy
  table и sync-триггеры v35.
- `NativeFileRecord` остаётся read-DTO для compatibility-view.
- Публичные `native_*`-поля API пока сохранены как deprecated aliases;
  их удаление — отдельный контрактный этап.

## Реализация цикла 12: удаление compatibility-обёрток

- Все 36 модулей `dds_core/application/*` с docstring
  `Compatibility wrapper`/`Compatibility re-export`/
  `Deprecated compatibility import` удалены.
- Внутренние импорты тестов и tools переведены на канонические пути
  (`application/scan/*`, `application/search/*`, `application/dwg/*`,
  `application/documents/*`, `domain/*`).
- Architecture guard теперь требует **0** таких модулей.
