# DDS: детальный план исправления по итогам аудита

Дата: 2026-12-01
Основание: `reports/full-code-audit-2026-12-01.md`
Текущий код: 1.1.77
Схема: 28
Статус target: 1.1.72, схема 27

План построен так, чтобы сначала закрыть границы доверия и
жизненный цикл скана, затем производительность и только потом
архитектурную «косметику».

---

# 0. Принципы и порядок

## 0.1. Инварианты, которые вводим

1. **Fail closed.** Если проверка безопасности не настроена,
   операция запрещается, а не разрешается.
2. **Один писатель.** В один момент времени один primary-скан и
   один writer; новый скан не стартует, пока старый не drained.
3. **Состояние в БД — истина.** Журнал событий — производная и
   не может переопределять `scan_state` без проверки владельца и
   свежести.
4. **Терминальное событие гарантировано.** Любой скан/фаза
   заканчивается ровно одним терминальным событием.
5. **Отмена кооперативная + drain.** Отмена не оставляет
   in-flight запись в БД.
6. **Один источник состояния UI.** «Применённые фильтры» и
   «текущая форма» — разные объекты.
7. **Никакого SQL в application.** Новый SQL — только в
   infrastructure/tools/tests.
8. **Всё, что архитектурно важно, проверяется тестом или
   CI-правилом, а не комментарием.**

## 0.2. Порядок

```text
Phase 0  немедленно: target security + deploy
Phase 1  P0: scan state machine, queue, cancel, events
Phase 2  P1: FTS/DB, secondary, client, bundle
Phase 3  P2: split modules, dead code, CI, docs
```

---

# Phase 0. Немедленные действия

## P0-0. Развернуть 1.1.77 на target

**Проблема:** target 1.1.72 отдаёт `/api/search` и
`/api/documents/*` без сессии.

**Действия:**

1. Остановить DDS.
2. Backup: `dds_database.db`, `-wal`, `-shm`, auth-store.
3. Развернуть `dist/dds-1.1.77.zip`.
4. `python -m pip install -r requirements.txt`.
5. Запустить DDS.
6. Проверить:
   ```bash
   curl -i http://target/api/search?q=test       # 401
   curl -i http://target/api/healthz             # 200
   curl -i http://target/api/readyz              # 200
   ```
7. Войти в UI, выполнить поиск, открыть карточку, SSE.
8. Rollback при ошибке: остановить, вернуть backup и 1.1.72.

**Тесты/правила:**

- `tests/test_api_auth.py` (уже добавлен);
- новый route-inventory тест (P0-2);
- smoke с логином (уже переведён на `/api/readyz` + cookie).

**Приёмка:** все API кроме probe дают 401 без cookie; UI штатно
работает после логина.

---

## P0-1. Supervisor admin API: fail closed

**Проблема:** `_action_allowed()` при отсутствии
`DDS_SUPERVISOR_ACTION_TOKEN` разрешает действия с `127.0.0.1`.
nginx проксирует всё с `127.0.0.1`, значит внешний клиент проходит.

**Изменения:**

1. Все мутирующие `/api/bootstrap/*` требуют токен **всегда**.
2. Сравнение токена — `hmac.compare_digest`.
3. `GET /api/bootstrap/backups` тоже требует токен (утечка путей).
4. Проверка `Content-Type` для JSON-мутаций и Origin/CSRF.
5. Вариант инфраструктуры: отдельный localhost/Unix-socket для
   maintenance UI; nginx не проксирует `/api/bootstrap/*`.
6. Если токен не задан — supervisor **не стартует** в
   production-режиме (или стартует, но admin API отвечает 503/403).
7. Обновить `docs/security.md` и `docs/deployment.md`.

**Тесты:**

- `tests/test_supervisor_auth.py`:
  - нет токена → 403 даже с `client_address=127.0.0.1`;
  - неверный токен → 403;
  - верный токен → 202;
  - `GET /backups` без токена → 403;
  - `backup/restore/migrate/retry` — все защищены;
  - токен не логируется;
  - nginx-подобный `X-Forwarded-For` не влияет.
- integration: supervisor + worker, restore в temp DB.

**Правило:** новый раздел architecture-rules:
«Bootstrap/admin mutation endpoints fail closed; loopback не
является аутентификацией при наличии reverse proxy».

**Приёмка:** тест с `client_address=127.0.0.1` и пустым токеном
не может вызвать restore/backup/migrate.

---

## P0-2. API trust boundary: закрепить правилом

**Сделано в 1.1.77:** router-level `require_api_session`.
Нужно не потерять это при добавлении новых роутеров.

**Изменения:**

1. Явный allowlist публичных путей:
   ```text
   /api/healthz
   /api/readyz
   ```
2. `tests/test_api_auth_route_inventory.py`:
   - обходит `api_router.routes`;
   - для каждого пути без allowlist делает запрос без cookie;
   - ожидает 401/403, а не 200/422;
   - отдельно проверяет cookie, Bearer, auto-login token;
   - проверяет SSE `/api/scan/progress` без cookie.
3. В `docs/architecture-rules.md`: «Каждый новый `/api` route
   обязан попасть в auth-inventory тест; публичность — только
   через allowlist».
4. Новый роутер нельзя добавить без обновления теста.

**Приёмка:** добавление тестового route без auth валит CI.

---

# Phase 1. P0: сканирование, отмена, события

## P0-3. Авторитетное состояние скана и владелец

**Проблемы:**

- `scan_state` сбрасывается любым web-процессом;
- журнал событий может переопределить состояние;
- stale `running` блокирует старт;
- `scan_id` не во всех событиях;
- secondary может идти параллельно primary.

**Схема v29 (миграция):**

Добавить в `scan_state`:

```text
owner_id       TEXT    -- pid/uuid процесса-владельца
heartbeat_at   TEXT    -- обновляется раз в N секунд
cancel_requested INTEGER NOT NULL DEFAULT 0
state_version  INTEGER NOT NULL DEFAULT 0
```

Индексы:

```text
idx_scan_state_status_heartbeat(status, heartbeat_at)
```

**Изменения:**

1. `ScanStatusService.get_status()`:
   - первичный источник — `scan_state`;
   - событие используется только как fallback для свежих
     записей с тем же `scan_id`;
   - `scan.started` → `running`, `scan.cancelled` → `interrupted`;
   - никакой `running` без живого heartbeat.
2. `reset_stale_running_scans()`:
   - только `status='running' AND heartbeat_at < now - TTL`;
   - не трогает запись живого scan-worker.
3. `scan_id` обязателен в `ScanStarted/Progress/Completed/
   Cancelled/Secondary*`.
4. `ScanStateRepository` — единственный writer состояния.
5. `finalizing` — явное состояние; `_current_pipeline` не
   обнуляется до завершения cleanup.
6. Secondary recovery запускается только при отсутствии
   активного primary.

**Тесты:**

- `tests/test_scan_state_machine.py`:
  - матрица допустимых переходов:
    `idle→running→completed/interrupted/error`;
    запрещены `completed→running` без нового scan_id;
  - stale running с heartbeat TTL;
  - живой running не сбрасывается вторым процессом;
  - `scan.started` без state;
  - `scan.progress` от старого scan_id игнорируется;
  - finalizing не отменяется;
  - SSE snapshot не закрывается на старом completed.
- `tests/test_scan_recovery_multiprocess.py`:
  - два процесса: web + scan-worker; restart web;
  - проверить, что scan не помечен interrupted.
- `tests/test_scan_status_event_fallback.py`.

**Правила:**

- Таблица переходов в `docs/scan-state-machine.md` (или ADR-026).
- Запрет записи `scan_state` вне repository — AST/import guard.
- `scan.started` должен нести `owner_id` и `scan_id`.

---

## P0-4. Очередь команд: идемпотентность и восстановление

**Проблемы:**

- двойной start;
- start во время running;
- `claimed` не восстанавливается;
- cancel не доходит до исполняющегося скана.

**Изменения:**

1. Уникальный `command_id`/idempotency key.
2. `enqueue("start")`:
   - отклоняет, если есть `pending/claimed start`;
   - отклоняет, если активный primary есть;
   - повторный тот же ключ возвращает существующую команду.
3. `claim_next`:
   - `lease_expires_at`, `worker_id`;
   - reclaim `claimed` с истёкшим lease;
   - ограничение числа попыток.
4. Cancel:
   - отдельная команда, не ждёт завершения scan;
   - worker читает её во время scan через общий store;
   - `cancel_requested` в `scan_state`.
5. API cancel отвечает `202` только после записи команды;
   статус — `cancel_requested`, а не «отменено».

**Тесты:**

- `tests/test_scan_queue_idempotency.py`:
  - 10 параллельных start → 1 команда;
  - start при running → 409;
  - тот же idempotency key → та же команда;
  - crash после claim → reclaim;
  - lease не истёк → не reclaim;
  - cancel pending → отмена до старта;
  - cancel running → флаг виден worker.
- SQLite concurrency test с двумя соединениями.

**Правило:** «Start scan идемпотентен; в очереди не более
одного pending start; claimed lease обязателен».

---

## P0-5. Отмена и drain in-flight записи

**Проблемы:**

- `task.cancel()` бросает writer без ожидания;
- новый скан разрешён, пока старый пишет;
- buffer loss не учитывается.

**Изменения:**

1. `cancel_scan()` — только кооперативный сигнал.
2. Pipeline проверяет `cancel_requested` на:
   hash, extract, batch write, finalize, secondary.
3. `task.cancel()` только после drain executor futures.
4. Writer futures удерживаются и отменяются/дожидаются.
5. Новый scan запрещён, пока `draining=true`.
6. BufferLossHandler учитывает потерянный буфер при cancel.
7. API cancel: `202`, затем polling статуса до terminal.

**Тесты:**

- `tests/test_scan_cancel.py`:
  - cancel в hashing/extracting/writing/finalizing/secondary;
  - нет записей после terminal;
  - нет второго writer;
  - buffer loss записан;
  - повторный start до drain → 409.
- Stress: cancel + start в цикле 100 раз, DB consistency check.

**Правило:** «Отмена не считается завершённой, пока не завершён
drain; новый primary запрещён до terminal».

---

## P0-6. Event contract: терминальные события и SSE

**Проблемы:**

- `EventBus.publish()` и очередь подписчика молча теряют события;
- terminal-события могут быть вытеснены;
- SSE не имеет replay;
- SSE не закрывается при secondary error (исправлено в 1.1.77,
  нужно закрепить).

**Изменения:**

1. Терминальные события (`ScanCompleted`, `ScanCancelled`,
   `ScanSecondaryCompleted`) — приоритетная очередь/отдельный
   канал.
2. Никакого silent drop для terminal; backpressure → явная
   ошибка/лог/событие.
3. `event_id`/`sequence` + replay по `Last-Event-ID`.
4. SSE:
   - закрывается на terminal;
   - heartbeat с таймаутом;
   - ошибка подписки не оставляет клиента навсегда.
5. Relay двигает курсор только после успешной доставки.
6. Listener exception изолирован; ошибка одного не ломает
   остальных.
7. `AsyncEventBus.stop()` — drain перед отменой.

**Тесты:**

- `tests/test_event_delivery.py`:
  - terminal не теряется при 10k non-terminal;
  - очередь подписчика переполнена → terminal доставлен;
  - listener exception не блокирует других;
  - duplicate subscribe/unsubscribe;
  - stop() дренирует события;
  - SSE replay по Last-Event-ID.
- `tests/test_sse_terminal.py`: secondary error → поток закрыт,
  клиент не в running.

**Правило:** «Terminal event delivery is at-least-once; SSE
terminates on terminal; no silent drop».

---

## P0-7. Фоновые задачи и shutdown

**Проблемы:**

- rebuild в default executor;
- futures не удерживаются;
- shutdown закрывает БД до завершения;
- leader activation после отмены задач.

**Изменения:**

1. Все rebuild — в `scan_executor`.
2. Future/задача хранится в `AppState`.
3. Shutdown: stop accepting → cancel → await with timeout →
   close DB.
4. Leader watch проверяет stop flag; после stop не стартует
   задачи.
5. `ThreadPoolExecutor.shutdown(wait=True)` — вне event loop или
   с общим timeout.

**Тесты:**

- `tests/test_shutdown_drain.py`:
  - shutdown во время tag rebuild;
  - shutdown во время secondary;
  - БД не закрыта до завершения;
  - leader activation после stop игнорируется.
- `tests/test_leader_lease.py`.

---

# Phase 2. P1: производительность и клиент

## P1-1. FTS: count/top-N и пагинация

**Проблема:** `COUNT(*) OVER()` + `GROUP BY` до LIMIT.

**Изменения:**

1. Отдельный count-запрос `COUNT(DISTINCT doc_id)`.
2. Page-запрос без window-функции: `GROUP BY` + `ORDER BY` +
   LIMIT/OFFSET.
3. Keyset-пагинация для больших offset.
4. Не считать total, если UI его не требует (опциональный
   `with_total`).
5. Кэш total на короткое время.

**Тесты/правила:**

- `tests/test_query_plans.py`:
  - EXPLAIN содержит индекс FTS и не содержит полного
    temp-sort для page-запроса;
  - p95 на фикстуре 75k страниц в бюджете.
- `tests/benchmarks/bench_search.py` baseline.
- Правило: изменения поиска сопровождаются query-plan тестом.

---

## P1-2. Secondary scan: полные обходы и N+1

**Изменения:**

1. `page_text` читать потоково/батчами.
2. `update_all_documents` — один batch upsert.
3. Relations/native/tag — инкрементально по changed docs.
4. Не пересобирать всё, если `has_pending_documents=false`.
5. Прогресс по документам, а не только этапам.

**Тесты:**

- fixture 10k docs; проверить число SQL-запросов (query counter);
- отсутствие N+1;
- память < бюджета;
- secondary cancel.

---

## P1-3. Tag rebuild / repair

**Сделано:** `iter_rows`, schema28, batch repair.
**Осталось:**

1. Evidence писать чанками, не держать 1.3M tuples.
2. Ограничить fallback документами без карточки.
3. `extractor_version` в `tag_doc_state` для автоматического
   repair после изменения экстрактора.
4. Repair: прогресс/ETA/лимиты уже есть; добавить checkpoint.
5. Метрика RSS/времени.

**Тесты:**

- 100k page_text fixture, RSS budget;
- повторный rebuild идемпотентен;
- repair не теряет evidence;
- Ctrl+C/резюм.

---

## P1-4. Клиентское состояние и сеть

**Изменения:**

1. Applied filters snapshot — отдельный объект; chips из него.
2. `loadDocument` кэширует metadata в записи вкладки.
3. `_loadDocumentPages` — generation/AbortController.
4. SSE reconnect — backoff + лимит; не запускать
   `startScanMonitoring` в обход.
5. Polling — только visible tab, 10–15 с или SSE.
6. pan handlers — pointer capture/pointercancel/blur.
7. tag results — generation guard (сделано).

**Тесты:**

- JS unit: applied snapshot, stale response, pan cleanup.
- Playwright: фильтр → content-only → снять → чипы/результаты;
- SSE error → backoff, нет storm;
- два быстрых поиска → применяется последний.

---

## P1-5. Bundle/cache-busting

**Изменения:**

1. build_hash по sha256 содержимого JS/CSS, а не git HEAD.
2. CI: `python tools/build_frontend_bundle.py --check`.
3. Release build всегда пересобирает бандлы.
4. Тест: изменение JS меняет URL.

**Тесты:**

- `tests/test_build_hash.py`;
- CI job.

---

# Phase 3. P2: архитектура и сопровождаемость

## P2-1. Разбиение модулей

1. `routers/system.py` → settings/logs/database/imports/health.
2. `bootstrap/supervisor.py` → supervisor lifecycle + admin_http +
   maintenance template.
3. `scan_pipeline`/`scan_orchestrator` — ScanContext + phase
   collaborators.

**Правила/тесты:**

- `tests/test_architecture_budgets.py`: max lines/public methods.
- import-linter contracts для новых модулей.
- API URL/response contract tests.

## P2-2. SQL boundary

1. `metadata_filter_query_builder` → infrastructure.
2. `scan_directory UPDATE` → IScanStateRepository.
3. AST-тест: SQL-литералы и `execute*` в application.
4. Legacy allowlist не расширять.

## P2-3. Dead code

1. Удалить `snippet_terms_extractor`/тесты или подключить.
2. Удалить неиспользуемые aliases/reexports.
3. Обновить ADR-006.
4. vulture baseline в CI.

## P2-4. CI и docs

1. CI jobs:
   ```text
   ruff
   mypy
   lint-imports
   generate_importlinter_config.py --check
   pytest unit
   pytest smoke
   bundle check
   docs consistency
   ```
2. Pre-commit синхронизировать.
3. Deployment/security docs — актуальные auth/workers.

---

# 4. Матрица «правило → тест/CI»

| Архитектурное правило | Принуждение |
|---|---|
| API auth | `tests/test_api_auth.py` + route inventory |
| Supervisor fail closed | `tests/test_supervisor_auth.py` |
| Scan transitions | `tests/test_scan_state_machine.py` |
| Один активный scan | `test_scan_queue_idempotency.py` |
| Cancel/drain | `tests/test_scan_cancel.py` |
| Terminal events | `tests/test_event_delivery.py` |
| SSE close/replay | `tests/test_sse_terminal.py` |
| Background shutdown | `tests/test_shutdown_drain.py` |
| SQL only infra | enhanced `test_architecture_rules.py` |
| Layer direction | `lint-imports` |
| Module size | `test_architecture_budgets.py` |
| Applied UI state | JS tests + Playwright |
| Bundle freshness | CI + `test_build_hash.py` |
| Query budgets | `test_query_plans.py` |
| Tag memory | fixture/RSS test |
| Docs/ADR | `verify_docs_consistency.py` |

---

# 5. Definition of Done для каждого пункта

Пункт считается закрытым, только если:

- [ ] код/миграция реализованы;
- [ ] unit-тесты на happy path и failure path;
- [ ] тест на гонку/повтор/отмену (где применимо);
- [ ] правило добавлено в `docs/architecture-rules.md` или ADR;
- [ ] CI-проверка или тест реально падает при нарушении;
- [ ] `ruff`, `mypy`, `lint-imports` чистые;
- [ ] smoke (если затронут UI/API);
- [ ] обновлены docs/ADR;
- [ ] проверено на копии БД, не на боевой;
- [ ] есть rollback.

---

# 6. Порядок и оценка

| Этап | Задачи | Оценка |
|---|---|---|
| 0 | deploy 1.1.77, supervisor token, route inventory | S |
| 1 | scan state v29, queue, cancel, events | L |
| 2 | FTS, secondary, tag batching, client | L |
| 3 | split, SQL, dead code, CI | M |

**Не начинать P1/P2, пока не закрыты P0-3…P0-6:** иначе
оптимизация будет маскировать гонки и потерю терминальных
событий.

---

# 7. Риски и rollback

- Миграция v29 — только additive columns/index; backup обязателен.
- Scan state изменения — feature flag `DDS_SCAN_STATE_V2` на один
  релиз.
- Event delivery — dual-publish старый/новый канал на переходный
  период.
- Supervisor token — сначала выставить env, затем включить
  fail-closed.
- Любой этап: остановка, backup, deploy, smoke, иначе rollback
  на 1.1.77.
