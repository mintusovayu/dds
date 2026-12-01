# План тестирования: карточка документа, AS/FD/TQR и автообновление

## 1. Автоматические тесты

### Парсер и доменная модель

`tests/test_document_name_parser.py`:

- official с несколькими ревизиями;
- AS и FD;
- TQR;
- `PAS` не считается AS;
- compound-имена;
- невалидные имена.

### Связи документов

`tests/test_document_relations.py`:

- базовое семейство и все ревизии;
- AS/FD → base;
- TQR → один/несколько документов;
- unresolved-код;
- registry как приоритетный источник;
- family-only цель без ревизии;
- API карточки: 200/404;
- идемпотентность повторного rebuild;
- **инкрементальное обновление** после добавления новых документов;
- `has_pending_documents()` до/после обновления;
- невалидное имя не создаёт вечный pending;
- повторный incremental не создаёт дублей.

### TQR decisions

- `tests/test_tqr_resolution_extractor.py` — решение Заказчика/АН,
  русские и английские заголовки, очистка формы, отсутствие поля,
  **нижняя граница по подписи/дате**, отсечение протокола совещания,
  coordinate-layout для Customer box, фильтрация `X`/control-символов;
- `tests/test_document_relations.py` — registry/page_text/PDF fallback,
  API `resolutions`;
- `tests/test_tqr_resolutions_migration.py` — schema v12 → v13.

### TQR extraction

`tests/test_tqr_reference_extractor.py`:

- блок `References`;
- несколько кодов;
- `、`/переносы;
- `A9PKS300`;
- дедупликация;
- fallback без заголовка.

### Реестр TQR

- `tests/test_tqr_registry_locator.py` — приоритет явного пути,
  автопоиск `*TQR*.xlsx`, самый свежий файл, отсутствие кандидатов.

### Автоматический watcher

`tests/test_relation_refresh_watcher.py`:

- watcher вызывает `refresh_incremental`, если есть новые документы;
- после обновления pending исчезает;
- корректная отмена задачи.

### API/карточка

- API-тест в `test_document_relations.py`;
- smoke `test_document_card_engineer_metadata`:
  - шапка — имя файла, не doc_id;
  - нет идентификатора;
  - нет хеша;
  - нет даты индексирования;
  - дата изменения `ДД.ММ.ГГГГ`;
  - фон карточки прозрачный (не белый блок).

### Существующие регрессии

- `test_fts_rowids_optimization.py`;
- `test_file_names_export.py`;
- `test_index_status_concurrency.py`;
- `test_search_cache_concurrency.py`;
- `test_word_index_singleflight.py`;
- `test_render_cache.py`;
- `test_scan_status_fallback.py`;
- все smoke-тесты.

## 2. Ручная/интеграционная проверка

- реальная карточка official с ревизиями и TQR;
- TQR-карточка из реестра;
- TQR-карточка из текста;
- AS/FD после индексации целевой БД;
- переход по ссылке на другую ревизию: заголовок — имя файла;
- проверка в каждой теме (dark/coffee/forest/nord/ocean/purple/sunset);
- контраст текста, badge и unresolved;
- ширина/скролл при 1366×768 и 1920×1080.

## 3. Данные для проверки

- `dds_file_names.db` — только промежуточный снимок; не считать полным;
- `dds_database.db` — локальная БД с TQR;
- реестр TQR — 219 строк / 203 TQR;
- AS/FD — 186 имён в снимке имён, но пока не в локальной БД;
- после полной индексации целевой БД повторить:
  1. импорт реестра;
  2. `rebuild_document_relations`;
  3. проверку AS/FD;
  4. сравнение registry/text на 100–150 TQR.

## 4. Команды

```bash
.venv/bin/ruff check dds_core dds_web tests tools
.venv/bin/mypy dds_core dds_web tools
.venv/bin/lint-imports
.venv/bin/pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q

.venv/bin/pytest tests/smoke/ -q
```

## 5. Критерии покрытия

- все ветки `parse_document_name`;
- все роли карточки: official/as/fd/tqr;
- registry/text/unresolved;
- пустая/заполненная БД;
- первичный rebuild и инкремент;
- повторный запуск без дублей;
- missing document/404;
- автоматический watcher;
- UI: имя файла, дата, отсутствие технических полей, фон карточки.

## 6. Известные непокрытые участки

- PDF-fallback TQR без `page_text`;
- ручная модерация `confirmed/rejected`;
- сравнение registry/text на размеченной выборке;
- AS/FD на реальной целевой БД (пока нет индексации этих файлов);
- нагрузочный тест сотен одновременных карточек.
