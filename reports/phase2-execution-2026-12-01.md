# Phase 2: статус выполнения

Дата: 2026-12-01
Версия: 1.1.81
Схема: 29

## 1. Выполнено локально

### FTS: count и page разделены

`Fts5SearchBackend._search_and_count` больше не использует
`COUNT(*) OVER()`:

- отдельный `COUNT(DISTINCT fts.doc_id)`;
- page-запрос без window-функции, с LIMIT/OFFSET;
- total не зависит от размера страницы.

Это снимает принудительную материализацию всех совпадений
window-функцией. Keyset-пагинация и production-бенчмарк остаются
задачами target-масштаба.

### Клиент

- SSE recovery имеет лимит 5 попыток и backoff; больше нет
  бесконечного цикла `startScanMonitoring`;
- `settings` polling: 5 секунд, пропуск при `document.hidden`;
- чипы применённых фильтров сохраняют snapshot результатов, а не
  текущую форму;
- ленивое раскрытие документа отбрасывает ответ старого запроса;
- build hash считается по содержимому JS/CSS, а не по git HEAD.

### Bundle/CI

- `test_frontend_static` использует `sys.executable`;
- добавлен CI job:
  `ruff`, `mypy`, `lint-imports`, unit, bundle build/check.

### Проверки

```text
unit/API .......................... 1177 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 243 files, strict
```

## 2. Что перенесено на target-масштаб

Следующие пункты требуют production-размера БД и/или target:

- keyset-пагинация FTS и бенчмарки p95 на 2.3M страниц;
- полный query-plan аудит FTS/secondary на target;
- batch-evidence для tag rebuild: потоковое чтение page_text уже
  сделано, но evidence list ещё копится в памяти;
- оптимизация secondary full rebuild связей/native по результатам
  target-профиля;
- финальные лимиты/таймауты после замеров target.

Они не меняют API и не являются блокерами для локального Phase 3.

## 3. Release

```text
dist/dds-1.1.81.zip
SHA-256: 405d5df23994a76b0dcf10d06d662909f04336c33af6d34367d7e8f99357f66a
files: 236
verify: OK
```

## 4. Target

Target по-прежнему недоступен:

```text
ping → 100% loss
:8000 → connection refused
SMB → NT_STATUS_CONNECTION_REFUSED
```

Не выполнены только target-операции:

1. upload 1.1.81;
2. deploy/restart;
3. миграция schema28→29;
4. `DDS_SUPERVISOR_ACTION_TOKEN`;
5. проверка 401, UI, SSE, scan, supervisor;
6. target-бенчмарки FTS/secondary/tag;
7. backup/rollback.

## 5. Вывод

**Локальная часть Phase 2 выполнена и проверена.**
Переход к Phase 3 (архитектурная очистка) возможен; production-
приёмка Phase 2 остаётся заблокированной недоступностью target.
