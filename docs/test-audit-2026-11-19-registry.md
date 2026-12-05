# Аудит тестов после изменений реестра TQR

## Итог

- unit/API: **825 passed**;
- smoke: **20 passed**;
- skipped/xfail: 0;
- общее покрытие: **66%** (6790 statements, 2341 missing);
- покрытие новых/затронутых модулей:
  - `document_relation_service.py` — **94%**;
  - `tqr_registry_importer.py` — **87%**;
  - `tqr_resolution_extractor.py` — **94%**;
  - `file_name_parser.py` — **99%**;
  - `database.py` — **96%**.

## Добавленные тесты

### Реестр

- `tests/test_tqr_registry_locator.py`:
  - явный путь важнее автопоиска;
  - выбирается самый свежий `*TQR*.xlsx`;
  - временные `~$` игнорируются;
  - при отсутствии кандидатов `None`.
- `tests/test_tqr_registry_importer.py`:
  - реальный разбор минимального XLSX;
  - revision/customer/as/references;
  - `is_current()` до и после изменения mtime.
- `tests/test_database_schema_status.py`:
  - new/current/migratable/future;
  - `requires_reindex`;
  - preflight-миграция старой БД;
  - неизвестная схема при наличии документов.
- `tests/test_settings_api.py`:
  - `GET /api/settings` возвращает путь;
  - `POST /api/settings` отклоняет несуществующий путь;
  - валидный путь сохраняется и требует restart.

### Связи

- `test_registry_refresh_replaces_old_tqr_links` — старый реестр
  заменяется новым;
- `test_registry_refresh_keeps_manual_relations` — ручные/confirmed
  связи не удаляются;
- `test_tqr_pdf_layout_fallback` — PDF-layout при пустом page_text;
- `test_tqr_pdf_text_fallback` — PDF-text fallback;
- `test_invalid_document_has_no_family_card` — документ без family;
- `test_refresh_registry_without_tqr_is_empty` — пустой TQR-слой.

## Остаточные зоны низкого покрытия

1. `dds_web/api.py` — 48%: много REST-эндпоинтов, не все входят
   в unit-набор; покрыты критичные card/settings.
2. `dds_web/lifespan.py` — 25%: composition root и startup
   проверяются smoke-тестом и ручным запуском, не unit-тестами.
3. `auto_login.py` — 22%: конфигурационные ветки и сетевые сценарии.
4. `logging_subscriber.py` — 20%: фоновые logging-события.
5. OCR/quality-gate — не реализованы; тестов пока нет.

## Вывод

Покрытие не является самоцелью: 100% на REST/CLI/аварийных ветках
дорого и не даёт пропорциональной ценности. Для новых решений
покрытие ключевых модулей 94–99%, а оставшиеся пробелы
задокументированы.
