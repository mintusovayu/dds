# Полный аудит DDS: код, архитектура, события, клиент-сервер, БД

Дата: 2026-12-01
База аудита: текущее рабочее дерево, релиз-кандидат 1.1.77
Режим: read-only анализ; исправлены только перечисленные ниже
безопасные дефекты.

## 1. Методика

Проверены:

- `dds_core/domain`, `application`, `infrastructure`;
- `dds_web` (routers, bootstrap, lifespan, SSE, auth);
- `dds_web/static/js` и шаблоны;
- миграции и схема SQLite, FTS5, индексы;
- тесты, CI, ADR и документация.

Инструменты:

```text
ruff, mypy, lint-imports, vulture (80/60), pytest,
архитектурные тесты, docs/importlinter checkers,
выборочные EXPLAIN QUERY PLAN на синтетических фикстурах.
```

Базовая линия:

```text
lint-imports ................ 5/5 kept
ruff ........................ clean
mypy ........................ 242 files, strict
docs consistency ............ 0 errors
```

## 2. Критические находки

### P0-1. API был доступен без сессии — ИСПРАВЛЕНО

До исправления:

```text
GET /api/search          → 200 без cookie
GET /api/documents/{id}  → 200 без cookie
GET /api/tags/search     → 200 без cookie
```

На target это подтверждено прямым запросом. Любой, кто мог
достучаться до порта, мог перечислять и скачивать документы.
`auto_login` создавал сессию только для известных IP, но API
не проверял её наличие.

Исправление:

- `dds_web/auth.py` — `require_api_session`;
- `dds_web/api.py` — router-level dependency на весь `/api`;
- публичными оставлены только `/api/healthz` и `/api/readyz`;
- OPTIONS пропускается;
- при отсутствии `app.state.auth_service` (unit-тесты,
  встроенные сценарии) проверка не включается.

Проверено тестами `tests/test_api_auth.py`.

**Важно:** target всё ещё на 1.1.72, то есть пока уязвим.
Нужен deploy 1.1.77.

### P0-2. Supervisor admin API fail-open — НЕ ИСПРАВЛЕНО

`dds_web/bootstrap/supervisor.py::_action_allowed`:

```python
if not token:
    return client in ("127.0.0.1", "::1")
```

nginx проксирует все запросы с `127.0.0.1`, поэтому внешний
клиент проходит проверку. Под ударением:

```text
POST /api/bootstrap/restore
POST /api/bootstrap/backup
POST /api/bootstrap/migrate
POST /api/bootstrap/retry
GET  /api/bootstrap/backups
```

Рекомендация: сделать токен обязательным (fail-closed),
сравнивать через `hmac.compare_digest`, либо закрыть
`/api/bootstrap/*` на nginx и оставить только локальный Unix
socket. Это операционное изменение, требующее согласованного
обновления maintenance UI.

### P0-3. Scan status может навсегда остаться RUNNING — НЕ ИСПРАВЛЕНО

`ScanStatusService.get_status()` приоритетно читает журнал
событий. `scan.progress` без терминального события после
краха/рестарта остаётся «running»; `scan_state` сбрасывается,
а журнал живёт по retention. Следствия:

- `/api/scan/start` → 409;
- `/api/index/status?refresh=true` → 409;
- SSE висит;
- статус-бар блокирует refresh.

Нужен `scan_id` в событиях, проверка живости, обработка
`scan.started`/`scan.cancelled` и инвалидация stale running.

### P0-4. Очередь сканирования / отмена — НЕ ИСПРАВЛЕНО

- `scan_worker` выполняет скан синхронно в цикле и не читает
  cancel до его окончания;
- API отвечает «отмена поставлена в очередь», хотя идущий скан
  не остановить;
- `enqueue("start")` не дедуплицирует — два клиента запускают
  два полных скана;
- `claimed`-команды не восстанавливаются после падения воркера;
- `task.cancel()` в API не дожидается in-flight writes, возможны
  два писателя и потери буфера.

Это следующая P0-задача после auth/скриптов.

## 3. Высокие находки

### Исправлено

- **Secondary scan при исключении не публиковал терминальное
  событие.** SSE-клиент навсегда оставался в «running».
  Исправлено: `ScanSecondaryCompleted(status="error")` в `except`
  (с защитой от двойной публикации); тест добавлен.
- **Клик по тегу в сниппете не работал** из-за замыкания на
  `match`, который к моменту клика равен `null`. Исправлено
  захватом `var tag = match[0]`.
- **Гонка запросов tag-поиска**: старый `.then/.finally` мог
  перерисовать/скрыть новую страницу. Добавлен generation guard
  и abort при выходе из режима.
- **Scan watcher** каждые 10 секунд опрашивал статус вечно.
  Добавлены остановка при idle/secondary и лимит 6 попыток.
- **`tag_evidence`/`tag_relation` без индекса `doc_id`** —
  schema v28 (сделано ранее), ускоряет related tags и repair.
- **Полный tag-rebuild читал весь `page_text` через
  `fetchall()`**. Добавлен потоковый `iter_rows`; evidence
  по-прежнему копится в памяти, это остаётся ограничением.

### Не исправлено

- **EventBus теряет события при переполнении очередей**
  (`publish` и очередь подписчика). Терминальные scan-события
  могут быть вытеснены; SSE/Last-Event-ID replay отсутствует.
- **Поиск FTS**: `COUNT(*) OVER()` и `GROUP BY` материализуют
  все совпадения до LIMIT; время почти не зависит от размера
  страницы. Нужен отдельный count / top-N план.
- **Вторичная фаза** делает несколько полных обходов
  `page_text`, N+1 и rebuild связей; на 154k документов это
  главный потребитель времени.
- **Реиндексация файла** удаляет `documents` и каскадно
  уничтожает family/native/TQR/identifiers, провоцируя полную
  пересборку связей.
- **Application-layer SQL** в `metadata_filter_query_builder.py`
  и `scan_directory.py` обходит архитектурный guard.
- **`--workers N`**: supervisor запускает одного child и
  отключает scan-worker autostart — очередь сканов не
  обслуживается.
- **Клиент**: фильтры/chips расходятся с applied snapshot;
  `loadDocument` повторно запрашивает метаданные на каждом
  перелистывании; pan-обработчики могут накапливаться;
  `_loadDocumentPages` может применить ответ старого запроса.
- **SSE reconnect storm**: `scan_monitor` при ошибке снова
  запускает `startScanMonitoring`, обходя лимит
  `_reconnectAttempts`.
- **Polling**: 2-секундный опрос в настройках + 10-секундный
  watcher + SSE одновременно.

## 4. Архитектура и мёртвый код

- `dds_web/bootstrap/supervisor.py` — 1179 строк, внутри второй
  HTTP-сервер и maintenance HTML.
- `dds_web/routers/system.py` — 812 строк и 21 endpoint из
  несвязанных доменов; требуется разбиение.
- `ScanPipeline.__init__` — 161 строка, `ScanOrchestrator.run_primary_scan`
  — 249 строк.
- `snippet_terms_extractor.extract_terms_from_snippet` не имеет
  production-вызовов; живой путь — `build_snippet`, у которого
  нет прямых тестов. ADR-006/architecture.md устарели.
- `CurrentSessionDep`, `AdminPageDep`, `OptionalSessionDep` не
  используются; `dds_web/api.py` реэкспортирует схемы без
  потребителей.
- Сгенерированные JS-бандлы не в git, но UI грузит только их;
  clean clone без сборки не работает. Нет CI-проверки свежести
  бандлов.
- CI workflow не запускает pytest/ruff/mypy/lint-imports,
  хотя pre-commit утверждает обратное.
- `build_hash` вычисляется из `git HEAD`, а не из содержимого
  статики; после пересборки JS без коммита URL immutable-кэша
  не меняется.

## 5. Приоритетный план

### P0 — до production

1. Deploy 1.1.77 (API auth).
2. Закрыть/затокенизировать supervisor bootstrap API.
3. Починить scan status/queue/cancel (stale running, duplicate
   start, claimed recovery, drain writers).
4. Добавить backup/rollback и мониторинг 401/сбоев SSE.

### P1 — производительность и корректность

5. FTS count/top-N и вторичные обходы.
6. EventBus: терминальные события, backpressure, SSE replay.
7. Клиент: applied snapshot, SSE backoff, убрать лишние fetch.
8. Вынести application SQL в infrastructure.

### P2 — сопровождаемость

9. Разбить supervisor/system/scan-классы.
10. Удалить мёртвый snippet-extractor/алиасы.
11. CI: pytest/ruff/mypy/lint-imports/bundle check.
12. Исправить docs/ADR drift.

## 6. Проверки исправлений

```text
unit/API .......................... 1157 passed
smoke ............................. 95 passed
ruff .............................. clean
mypy .............................. 242 files, strict
```

## 7. Вывод

Архитектурный каркас DDS в целом соблюдён: слои не нарушены,
import-linter зелёный. Главные риски сосредоточены не в
«мертвом коде», а в **границах доверия** (auth API/supervisor) и
**асинхронном жизненном цикле скана**.

Исправления этого прохода повышают безопасность API, устраняют
два пользовательских дефекта и улучшают наблюдаемость/память
tag-сборки. Остальные P0/P1 требуют отдельных изменений и
регрессионных прогонов; они перечислены выше с точными файлами.

## 8. Release 1.1.77

```text
dist/dds-1.1.77.zip
SHA-256: c44da5ec6882ae456bfa9d0ec38f830c2e39ef0be504972c65faf772091e29ac
files: 235
verify: OK
```

Релиз загружен в SMB-target. Target 1.1.72 остаётся уязвимым
до deploy/restart.
