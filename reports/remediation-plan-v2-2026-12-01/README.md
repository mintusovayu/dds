# DDS: план устранения узких и критичных мест

Дата: 2026-12-01
Основание: [независимая архитектурная оценка](../architecture-assessment-2026-12-01/README.md)
Текущий код: рабочее дерево 1.1.83+, схема 29
Target: недоступен

## 0. Цель плана

Не «добавить функций», а довести DDS до состояния, в котором:

- границы доверия не обходятся;
- один scan и один secondary имеют одного владельца;
- startup/shutdown не оставляют процессов и ресурсов;
- FTS/tag-слой выдерживает 154k документов и 2.3M страниц;
- SSE/события не теряют терминальные и диагностически важные события;
- UI имеет один источник истины;
- релиз воспроизводим из чистого checkout;
- каждое правило защищено тестом/CI.

Приоритет: **надёжность → безопасность → производительность →
сопровождаемость**. Нельзя оптимизировать код, пока не остановлены
гонки и утечки процессов.

## 1. Целевые показатели (Definition of Production Quality)

| Метрика | Цель |
|---|---|
| Обход API без сессии | 0 успешных запросов (кроме health/ready) |
| Подмена client IP через XFF | 0 успешных spoof-сценариев |
| Orphan scan-worker после рестарта | 0 |
| Одновременных primary scan | 1 (жёстко) |
| Одновременных secondary writer | 1 (жёстко) |
| Cancel до terminal | ≤5 с, без потери записи |
| Потеря terminal scan event | 0 |
| SSE replay после обрыва | 0 пропусков, `gap` при невозможности |
| FTS p95 (частый термин) | ≤1 с; max ≤3 с |
| Tag-only фильтр | ≤2 с (вместо ~33 с) |
| Tag rebuild RSS | ≤2 ГБ |
| Startup index check | без полного скана page_text |
| Release | собирается из чистого git checkout |

## 2. Архитектурные инварианты и правила

Ввести как обязательные правила в `docs/architecture-rules.md` и
защитить тестами.

### R-01. Canonical client IP

Приложение использует **только canonical client IP**, вычисленный на
доверенном ingress. `X-Forwarded-For` от клиента и первый элемент
цепочки не являются доверенными. Один IP используется для
rate-limit, auto-login и аудита.

**Защита:** `tests/test_security.py` + spoof matrix; nginx/supervisor
contract test.

### R-02. Fail-closed admin surface

Все bootstrap/admin/status с чувствительными данными требуют
action token или локальный Unix socket. Публичный maintenance status
содержит только `phase/ready`, без `log_tail`, путей и backup list.

**Защита:** `test_supervisor_auth.py` + response-schema test.

### R-03. Один владелец scan/secondary

Один primary scan и один secondary writer на БД. Владелец
подтверждается lease/heartbeat; чужой процесс не может выполнять
secondary или помечать scan завершённым.

**Защита:** state machine/lease тесты, multi-process integration.

### R-04. Startup transaction

Любой ресурс регистрируется в `ResourceStack` до использования.
Исключение на любой фазе startup вызывает полный rollback:
задачи, executors, event bus, scan-worker, БД, leader lock.

**Защита:** failure-injection tests для каждой фазы startup.

### R-05. Scan FSM

Переходы разрешены только матрицей:

```text
idle → running
running → completed | completed_with_errors | interrupted | error
terminal → terminal (idempotent same status)
```

Cancel — отдельное состояние/флаг, связанный с `scan_id` и owner.
Ранний cancel не теряется; secondary/finalizing его видят.

**Защита:** `test_scan_transitions.py`, `test_scan_cancel.py`.

### R-06. Terminal events

Любой scan/фаза завершается ровно одним terminal-событием;
terminal не теряется; при пропуске non-terminal клиент получает
`gap` с числом потерянных событий.

**Защита:** event bus/SSE tests.

### R-07. Data ownership

Все записи в БД идут через repository; application не содержит SQL;
процесс-локальные lock не считаются межпроцессной блокировкой.

**Защита:** AST SQL guard, import-linter, multi-process tests.

### R-08. Query budgets

FTS и tag-фильтры имеют зафиксированные query-plan тесты и
бюджеты; появление temp GROUP BY/sort или LIKE по page_text
блокирует CI.

**Защита:** `test_query_plans.py`, benchmark gate.

### R-09. UI single source of truth

Есть один `SearchRequestState` (query+filters+page+pageSize) и один
applied snapshot. SSE/polling не меняют состояние в обход
контроллера. Stale responses отбрасываются generation/abort.

**Защита:** JS unit + Playwright race tests.

### R-10. Reproducible release

Release собирается из чистого git checkout; CI прогоняет
ruff/mypy/lint-imports/unit/smoke/bundle; рабочее дерево не является
источником релиза.

**Защита:** CI clean-checkout job; release manifest.

## 3. Порядок выполнения

```text
Phase A  Security containment (P0)
Phase B  Process ownership and lifecycle (P0)
Phase C  Scan correctness and events (P0/P1)
Phase D  Data and performance (P1)
Phase E  Frontend state and traffic (P1)
Phase F  Reproducibility, legacy, docs (P2)
Phase G  Target rollout and load validation
```

Фазы A–C — блокирующие. D–E можно вести параллельно после B, но
нельзя деплоить раньше A.

---

# Phase A. Security containment (P0)

## A-01. Canonical client IP / XFF

**Проблема:** `client_ip()` берёт первый XFF; nginx добавляет
клиентский XFF слева → spoof auto-login/admin/rate-limit.

**Решение:**

1. nginx:
   - `proxy_set_header X-Real-IP $remote_addr;`
   - `proxy_set_header X-Forwarded-For "";` (не передавать
     клиентскую цепочку).
2. supervisor:
   - `DDS_TRUSTED_PROXY_CIDRS` — CIDR nginx;
   - если peer в trusted, берёт `X-Real-IP`; иначе — peer IP;
   - всегда удаляет входящие `X-Real-IP`/`X-Forwarded-For`;
   - передаёт приложению `X-DDS-Client-IP` (internal).
3. app:
   - `client_ip()` читает `X-DDS-Client-IP` только от loopback/
     supervisor; никогда не читает XFF;
   - rate limiter, auto-login, audit используют один canonical IP.
4. `tests/test_security.py` переписать под новую семантику.

**Тесты:** spoof left/middle/right; missing header; malformed;
trusted/untrusted proxy; rate limit per IP; auto-login mapping.

**Acceptance:** spoof-запрос не меняет canonical IP; auto-login
admin невозможен с чужого IP.

## A-02. Supervisor status/log/admin

**Проблема:** публичный `/api/bootstrap/status` отдаёт log_tail,
пути, историю падений; maintenance слушает внешний интерфейс.

**Решение:**

1. `/api/bootstrap/status` — только `ready/phase/worker_alive`;
2. полный status, log_tail, backups — только с action token;
3. `GET /api/bootstrap/backups` — token;
4. bind supervisor `127.0.0.1`; nginx — единственный внешний вход;
5. maintenance UI: token input; не хранить token в localStorage;
6. CSP/security headers для maintenance.

**Тесты:** ответ без token не содержит log_tail/путей; token;
remote bind; UI token flow.

## A-03. API auth verification

Текущий route-level auth уже есть; закрепить:

- route-inventory тест (рекурсивный обход `_IncludedRouter`);
- 401 для всех `/api` кроме health/ready;
- cookie/Bearer/auto-login;
- admin-гейты scan start/cancel/settings/database/imports/logs;
- SSE auth.

**Тесты:** `test_api_auth.py`, smoke login.

## A-04. Auth store и auto-login

- auth store — persistent SQLite рядом с БД, не `:memory:`;
- parent dir writable check на startup;
- session cleanup/expiry;
- auto-login только для allowed_networks + ip map, с canonical IP;
- audit auto-login (`AutoLoginPerformed`) без секретов;
- опция полностью отключить auto-login в production.

**Тесты:** restart сохраняет сессии; expiry; disabled; spoof IP;
cleanup.

## A-05. Security regression suite

Добавить `tests/security/`:

- XFF spoof matrix;
- API unauth inventory;
- supervisor admin/status;
- session fixation/rotation;
- password rate limit;
- security headers/CSP;
- CSRF/Origin для bootstrap mutations.

**CI:** job `security`.

---

# Phase B. Process ownership and lifecycle (P0)

## B-01. ResourceStack / transactional startup

**Проблема:** startup не вызывает shutdown при исключении.

**Решение:**

1. `ResourceStack` с LIFO-регистрацией:
   - event bus, logging subscriber, runtime executors,
     process runner, scan journal/relay, command store,
     scan-worker supervisor, leader lock, auth store, components DB.
2. `startup_runtime()` оборачивает все шаги:
   ```python
   stack = ResourceStack()
   try:
       ...
   except BaseException:
       await stack.aclose()
       raise
   ```
3. `shutdown_runtime()` идемпотентен, использует тот же stack.
4. `scan_worker_supervisor.start()` регистрируется до spawn, cleanup
   убивает процесс/группу.

**Тесты:** inject exception на каждой фазе startup; assert no
processes, no open DB, no tasks, no lock files.

## B-02. Scan-worker process tree

**Проблема:** отдельная сессия, нет try/finally, SIGTERM не
обрабатывается, supervisor не reap-ает.

**Решение:**

1. `ScanWorkerSupervisor`:
   - `try/finally` вокруг `_run`;
   - process group terminate/kill;
   - reaper на смерть child;
   - не стартовать до успешного `create_components`;
   - idempotent stop.
2. scan worker:
   - SIGTERM/SIGINT handler;
   - cooperative cancel current scan;
   - drain writers;
   - close command/event stores, DB, runtime;
   - exit code.
3. Supervisor restart: kill old process group before spawn new.

**Тесты:** `test_scan_worker_lifecycle.py`: startup failure, SIGTERM,
kill -9 parent, no orphan; process tree count.

## B-03. Multi-worker / queue consumer

**Проблема:** `--workers>1` отключает autostart scan-worker; child
запускается без workers; `DDS_ALLOW_MULTI_WORKER` авто.

**Решение:**

1. Прокинуть `--workers` в child; не форсировать env.
2. Multi-worker разрешён только при:
   - `DDS_SCAN_QUEUE=1`;
   - отдельном scan-worker (один);
   - shared leader lease.
3. `DDS_ALLOW_MULTI_WORKER` — явный opt-in, не auto.
4. Startup fail, если workers>1 и нет queue consumer.
5. Smoke `--workers 2` + enqueue scan → completed.

**Тесты:** integration multiworker; queue consumer count.

## B-04. Recovery DB path

**Проблема:** web использует `DDS_DB_PATH_OVERRIDE`, worker —
исходный config.

**Решение:**

- единый `EffectiveDatabasePath` resolver;
- startup resolve один раз;
- передавать effective path worker-у/env;
- worker отказывается стартовать, если path не совпадает;
- command/event/auth stores строятся от effective path;
- recovery mode запрещает auto scan worker.

**Тесты:** recovery + queue; DB path equality; no migration of
degraded DB.

## B-05. Single secondary owner

**Проблема:** web leader и scan worker могут одновременно выполнять
secondary.

**Решение:**

1. `secondary_lease` в `scan_state`/leader store;
2. owner_id+heartbeat;
3. перед secondary acquire; heartbeat каждые 15с;
4. web leader не запускает secondary, если очередь worker
   включена;
5. `relation/native/tag` refresh только под lease;
6. stale takeover после TTL.

**Тесты:** two processes race; only one runs; stale takeover;
no duplicate module data.

## B-06. Background task registry

- все `create_task` регистрируются в `BackgroundTaskRegistry`;
- shutdown: stop accepting → cancel → await with timeout;
- leader watch проверяет stop flag;
- no task starts after stop.

**Тесты:** shutdown during tag rebuild/secondary/SSE; no dangling.

---

# Phase C. Scan correctness and events (P0/P1)

## C-01. Cancel contract

**Проблема:** флаг сбрасывается; ранний cancel теряется;
secondary не получает; подтверждение без владельца.

**Решение:**

1. `cancel_requested` хранится в `scan_state` по scan_id.
2. `cancel` command связана с owner/scan_id.
3. `cancel_scan()`:
   - pending start → cancel before start;
   - running → set flag + heartbeat;
   - no active → status `no_active`, not done.
4. `SecondaryScanService` всегда получает `cancel_check`.
5. finalizing heartbeat/cancel checks.
6. cancel terminal exactly once.

**Тесты:** cancel in each phase; early cancel; cancel other scan;
second cancel idempotent.

## C-02. Terminal event exactly once

- terminal event dedupe by `scan_id+status+correlation`;
- no publish after terminal;
- journal/outbox terminal preserved;
- SSE closes only after terminal.

**Тесты:** duplicate terminal; crash between DB complete/event; SSE
close.

## C-03. Event bus backpressure/gap

**Проблема:** non-terminal drop silently; per-connection queue 10.

**Решение:**

1. Per-subscriber policy:
   - progress coalesce by stage;
   - terminal priority;
   - on overflow emit `gap{lost,from_seq,to_seq}`;
   - expose `dropped` per subscriber.
2. queue size configurable; SSE queue 100+.
3. journal drain on stop.
4. logging subscriber subscribes all event types.
5. outbox failure → `sse_event_bus=None`/degraded + 503.

**Тесты:** overflow; gap; logging includes secondary/module; journal
drain; outbox failure.

## C-04. SSE Last-Event-ID

**Проблема:** manual reconnect new EventSource no Last-Event-ID;
replay one batch 200.

**Решение:**

1. keep EventSource on transient error; browser auto-reconnect;
2. manual reconnect sends `lastEventId` in query/header;
3. server replay in batches until cursor catches up;
4. `id:` sequence; epoch;
5. heartbeat 15с; proxy timeout 60с;
6. gap event if replay impossible.

**Тесты:** kill connection; reconnect; >200 events; gap; heartbeat.

## C-05. Scan status authority

- state first, event fallback only same scan_id + fresh heartbeat;
- no stale running;
- `scan_state` counts/last metrics;
- startup stale recovery TTL.

**Тесты:** stale state; event old id; fresh heartbeat.

---

# Phase D. Data and performance (P1)

## D-01. Doc-level FTS

**Проблема:** FTS группирует все страницы до LIMIT; count/page
temp B-tree; deep offset.

**Решение:**

1. New schema v30:
   - `document_search_fts` — одна строка на doc (doc_id, title,
     path, body?);
   - или materialized doc rank;
2. Document search:
   - query doc-level FTS, count/keyset;
   - page hits only for selected docs;
3. Keep page FTS for snippets.
4. keyset pagination `(rank,doc_id)`; client cursor.
5. benchmark p95; EXPLAIN plan tests.

**Acceptance:** common term page ≤1s; count not rescan page FTS;
no temp B-tree for doc-level.

## D-02. Tag filter via tag_evidence

**Проблема:** `tags_only` filter `LIKE` page_text ~33s.

**Решение:** `EXISTS (SELECT 1 FROM tag_evidence e WHERE
e.doc_id=d.doc_id AND e.tag LIKE ?)` using `idx_tag_evidence_doc`
and tag prefix; or tag_entity join; cap tags.

**Tests:** query plan uses index; latency; semantic parity.

## D-03. Tag rebuild streaming/batches

**Проблема:** `_extract_all_tags` calls `self._db.execute`/fetchall;
memory; `iter_rows` currently unused.

**Решение:**

1. use `iter_rows` with batch1000;
2. write evidence in chunks (e.g., 10k) within controlled
   transaction/checkpoint;
3. don't accumulate all evidence;
4. `extractor_version` in `tag_doc_state`;
5. startup full rebuild only empty; repair incremental.

**Tests:** 100k pages RSS; idempotence; crash/resume.

## D-04. Page_text normalized duplication

- store normalized once / contentless FTS;
- generated column or trigger;
- migration v30 with backup;
- measure disk freed.

## D-05. Startup index check

- no full `page_text` scan;
- use counts/FTS table count/schema version;
- background warmup.

## D-06. Deletion/cleanup

- delete document cascades `tag_evidence`, `document_identifiers`,
  native/family relations;
- orphan sweep; tests.

## D-07. Query budgets

- `tests/test_query_plans.py`:
  - FTS no temp group for doc query;
  - tag filter uses idx;
  - relations join indexes;
  - startup check no full scans.
- Benchmark gate with target thresholds.

---

# Phase E. Frontend state/traffic (P1)

## E-01. SearchController single source

- one `SearchRequestState`:
  `{query, filters, page, pageSize, requestId, sort}`;
- applied snapshot separate from form;
- pageSize fixed (e.g. 50), not viewport;
- AbortController/generation;
- one in-flight search; queue last.

**Tests:** rapid query/filter changes; stale response; page count;
chips.

## E-02. Chips

- chips render applied snapshot;
- click remove -> issue new search;
- reset -> clear applied + form;
- no divergence.

## E-03. SSE/polling

- one SSE manager; no manual new EventSource on error;
- lastEventId;
- polling only if SSE unavailable/hidden tab;
- visibility-aware intervals (15с+).

## E-04. Document/tag cards

- metadata cache per open doc;
- abort page loads; generation;
- tag card modal; close focus;
- render fallback retry, no permanent disabled state.

## E-05. Load tests

- Playwright race: two queries; filter mode toggles; tags-only empty;
- network throttle; reconnect;
- memory/listener leak count.

---

# Phase F. Reproducibility/legacy (P2)

## F-01. Commit/branch/clean checkout

- commit current tree to `agent/architecture-hardening` (with user
  permission);
- CI from clean clone;
- release only from tagged commit.

## F-02. CI gates

- ruff/mypy/lint-imports/unit/smoke/security/query-plan/bundle;
- clean checkout;
- build bundle before tests;
- docs consistency.

## F-03. Architecture rules

- module budgets for all large modules;
- SQL literal guard;
- route auth inventory;
- process/lease tests;
- dead code vulture.

## F-04. Legacy cleanup

- update ADR-006 references, remove old names;
- remove unused auth aliases/reexports;
- align deployment/systemd/config example;
- add config contract test.

## F-05. Observability

- metrics: dropped events/gaps, scan lease age, orphan processes,
  FTS latency, tag rebuild RSS, SSE reconnect/gap;
- alerts thresholds.

---

# Phase G. Target rollout

1. Backup DB/WAL/SHM/auth store.
2. Set `DDS_SUPERVISOR_ACTION_TOKEN`, trusted proxy CIDRs.
3. Deploy release from clean CI; schema migrations.
4. Verify:
   - 401 API, XFF spoof tests;
   - login/auto-login/rate limit;
   - SSE reconnect/gap;
   - scan start/cancel/secondary;
   - supervisor status/admin;
   - worker/multi-worker/queue;
   - recovery DB path;
   - FTS/tag benchmarks;
   - backup/restore.
5. Canary 1–2 users, then full.
6. Rollback plan to backup+previous release.

## Deployment order

```text
A (security) → B (ownership) → C (scan/events) → D (FTS/tag)
→ E (frontend) → F (CI) → G (target)
```

Do not deploy D/E before B/C: worse performance is safer than
multiple writers.

---

# 4. Test matrix

| Область | Тесты |
|---|---|
| Security | spoof matrix, API 401, supervisor, auth store, rate limit |
| Lifecycle | startup failure injection, reaper, SIGTERM, shutdown drain |
| Scan | transitions, cancel phases, queue idempotency/lease, secondary lease |
| Events | terminal, overflow/gap, journal drain, logging types, replay |
| DB | migrations v30, query plans, FTS, tag memory, deletion cleanup |
| Frontend | SearchController race, chips, SSE reconnect, page size, card |
| Integration | worker+web+SQLite, multiworker+queue, recovery |
| CI | clean checkout, bundle, budgets, config contract |

# 5. Definition of Done

For each task:

- [ ] design/ADR if architectural;
- [ ] code/migration;
- [ ] tests for happy path + failure/race;
- [ ] rule added to architecture-rules/tests;
- [ ] benchmarks before/after;
- [ ] docs updated;
- [ ] rollback verified;
- [ ] target smoke.

# 6. Risk register

| Risk | Mitigation |
|---|---|
| schema v30 corruption | backup, additive migration, shadow table, rollback |
| FTS migration long | background build, feature flag, dual read |
| auth break users | canary, auto-login audit, fallback |
| worker orphans during deploy | process-tree reaper, maintenance window |
| SSE changes miss events | gap/replay tests, metrics |
| frontend regression | Playwright matrix, feature flag |

# 7. Оценка

| Phase | Scope | Size |
|---|---|---|
| A | security | M |
| B | lifecycle/ownership | L |
| C | scan/events | L |
| D | FTS/tag data | L |
| E | frontend | M |
| F | CI/legacy | S/M |
| G | target rollout | M |

Critical path: A → B → C → D. E and F can run partly in parallel
after B. G only after A–D green and target available.

# 8. Итог

Этот план устраняет не отдельные симптомы, а классы проблем:

- доверие к сетевым заголовкам;
- владение процессами и БД;
- жизненный цикл scan;
- доставку событий;
- масштабирование FTS/tag;
- состояние UI;
- воспроизводимость релиза.

Каждый архитектурно важный инвариант получает тест или CI-правило,
поэтому повторение проблем должно блокироваться на уровне сборки,
а не обнаруживаться в production.
