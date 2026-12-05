# Архитектурный аудит после добавления реестра TQR

## Проверено

- границы слоёв (`lint-imports`);
- типы (`mypy`);
- путь обновления реестра и связей;
- composition root `lifespan.py`;
- CLI и повторное использование XLSX-парсера;
- тестовое покрытие новых веток.

## Найденные и исправленные проблемы

### 1. Новый реестр не обновлял связи TQR

**Было:** `TqrRegistryImporter` менял `tqr_registry_entries` и сбрасывал
кэш решений, но `document_relations` оставались от старого реестра.
Карточка могла показывать старые документы, затронутые TQR.

**Исправлено:** добавлен `DocumentRelationService.refresh_registry_links()`:

- удаляет только auto/unresolved-связи `tqr_affects`;
- сохраняет manual/confirmed;
- заново строит TQR-ссылки из нового реестра;
- при пустых references использует `page_text`;
- обновляет `unresolved`;
- очищает весь кэш TQR-решений: реестр приоритетнее `page_text`/PDF.

**Проверка:** `test_registry_refresh_replaces_old_tqr_links`,
`test_registry_refresh_keeps_manual_relations`.

### 2. Реестр импортировался при каждом старте

**Было:** каждый запуск заново импортировал XLSX и обновлял связи.

**Исправлено:** `TqrRegistryImporter.is_current()` сравнивает
`imported_at` с `mtime` файла. Если файл не менялся — импорт и
пересчёт связей пропускаются.

### 3. Web-слой знал о файловом поиске реестра

**Было:** `dds_web/api.py` импортировал infrastructure-функцию
`find_tqr_registry`, чтобы показать путь в настройках.

**Исправлено:** поиск выполняется один раз в composition root
(`lifespan.py`), путь передаётся в `APIContext.tqr_registry_path`.
API больше не зависит от infrastructure-поиска.

### 4. Дублирование XLSX-ридера в CLI

**Было:** `tools/import_tqr_registry.py` содержал собственную копию
разбора XLSX.

**Исправлено:** CLI использует `TqrRegistryImporter`; поведение
импорта и очистки кэша стало единым.

### 5. Дублирование сборки TQR-связей

**Было:** три похожих цикла в `rebuild`, `refresh_incremental` и
`refresh_registry_links`.

**Исправлено:** общие helpers:

- `_tqr_candidates()` — реестр → текст → источник;
- `_insert_tqr_links()` — resolve/unresolved/confidence.

## Остаточные ограничения

1. `document_relation_service.py` остаётся крупным: write-side
   rebuild и read-side card в одном классе. Следующий рефакторинг —
   разделить `DocumentRelationBuilder` и `DocumentCardQuery`.
2. `refresh_registry_links()` синхронный и выполняется при старте,
   если реестр изменился. Для очень большой БД это может добавить
   секунды к запуску.
3. Обновление реестра на лету не отслеживается: нужен перезапуск
   DDS (или CLI + rebuild).
4. XLSX-парсер не является потокобезопасным внешним API; он
   вызывается только в composition root/CLI.
5. OCR/quality-gate для повреждённых PDF всё ещё не реализованы.

## Проверки

```
ruff ............ All checks passed
mypy ............ Success: no issues found in 116 source files
lint-imports .... 5 kept, 0 broken
unit ............ 825 passed
smoke ........... 20 passed
```

Точное число unit-тестов фиксируется в отчёте тестового аудита.

## Дополнение: startup-проверка схемы

Добавлен `DatabaseSchemaStatus` и preflight в `run.py`:

- `new/current` — запуск без изменений;
- `migratable` — подтверждение (TTY) или автоматическая миграция
  с логом (non-TTY);
- `future/too_old` — остановка с сообщением о повторной индексации;
- ошибка миграции — остановка с тем же сообщением.

`lifespan` дополнительно проверяет версию до `ensure_all`.
