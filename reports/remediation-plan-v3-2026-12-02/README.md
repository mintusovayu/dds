# DDS: план устранения узких и критичных мест v3

Дата: 2026-12-02  
Основание: [независимый аудит 1.1.92](../independent-audit-2026-12-02/README.md)  
Целевая версия: 1.1.93+  
Схема: 30  
Target: `192.168.0.151`, 154 311 документов, 14.49 ГБ.

## 1. Цель и принципы

Цель — довести DDS из состояния **AMBER** до production-ready
состояния с приоритетом:

1. отсутствие потери данных при старте/миграции;
2. предсказуемая деградация под нагрузкой;
3. измеримая производительность поиска, тегов и сканирования;
4. воспроизводимый release из чистого checkout;
5. отсутствие скрытых рассинхронизаций FTS/page_text;
6. управляемый shutdown без orphan-процессов и обращений к закрытой БД.

Принципы:

- Сначала **P0/P1**, потом оптимизации;
- каждое изменение — с тестом, benchmark и rollback;
- не менять несколько независимых подсистем в одном релизе без
  отдельного canary;
- не переносить на другой язык ради «скорости» без профиля;
- production-изменения — только из чистого commit/tag.

## 2. Базовые показатели (baseline)

Текущие измерения:

```text
target schema:             30
target app:                1.1.92
DB size:                   14 488 043 520 bytes
documents:                 154 311
page_text:                 2 294 601
search «гидро» limit50:    p50 25.3 ms, p95 32.6 ms
search «корпус» limit50:   p50 23.8 ms, p95 31.6 ms
tags «1550» limit50:       p50 125.2 ms, p95 131.3 ms
40 concurrent search/8:    p50 87.8 ms, max 119.7 ms
unit:                      1220 passed
smoke:                     94 passed
line coverage:             79.58%
branch coverage:           67.14%
```

## 3. Целевые показатели (Definition of Production Quality)

| Метрика | Цель | Контроль |
|---|---|---|
| Startup без миграции | ≤ 30 с на target | startup timing |
| Startup с миграцией | только offline + backup | gate/runbook |
| Search p95 (limit50) | ≤ 300 мс | perf gate |
| Tags substring p95 | ≤ 250 мс | perf gate |
| FTS/page parity | 0 mismatches | startup + diagnostics |
| Poтери данных при миграции | 0, backup verified | migration gate |
| Shutdown | ≤ 30 с, 0 orphan | lifecycle tests |
| Process/DB errors after shutdown | 0 | integration |
| Coverage | line ≥ 80%, branch ≥ 75% | CI |
| Release | clean tag + reproducible hash | CI |
| Direct supervisor exposure | 0 | deploy audit |

Цели по памяти и scan throughput уточнить на baseline target
(см. этап 3), не задавать произвольные цифры.

## 4. Приоритеты

- **P0** — остановить/предотвратить потерю данных, OOM, port exposure.
- **P1** — нарушение корректности, CI/release/наблюдаемости,
  деградация под нагрузкой.
- **P2** — оптимизация, legacy cleanup, удобство эксплуатации.

## 5. Дорожная карта

```text
Phase 0  Hotfix P0 + release hygiene           2–3 дня
Phase 1  Data integrity: FTS, backup, migration 5–8 дней
Phase 2  Lifecycle, workers, shutdown           5–8 дней
Phase 3  Performance: tags, FTS, load           8–12 дней
Phase 4  Network/security/deploy                4–6 дней
Phase 5  CI, clean checkout, legacy tools       6–10 дней
Phase 6  Observability and runbooks             4–6 дней
Phase 7  Canary, full rollout, postmortem       3–5 дней
```

Ориентир: **35–55 person-days** для одного сильного разработчика
плюс review/QA; при двух разработчиках — 5–7 недель.

---

# Phase 0. Hotfix P0

## R-001. Startup не должен читать всю БД

**Проблема:** `run.py:134` — `candidate.read_bytes()[:16]`.

**Изменения:**

- читать ровно 16 байт через `open("rb").read(16)`;
- вынести helper `read_sqlite_header(path)` в infrastructure;
- не открывать SQLite до проверки сигнатуры.

**Тесты:**

- unit на файл 16 байт/пустой/не-SQLite;
- regression на sparse-файл 14 ГБ: `read_bytes` не вызывается,
  RSS не растёт;
- startup test.

**Acceptance:** чтение ≤ 16 байт; нет `read_bytes`; startup
на target не растёт по RSS.

## R-002. Release discipline

- commit текущего состояния (после approve);
- tag `v1.1.93`;
- build только из clean checkout;
- сравнить SHA с artifact.

**Acceptance:** `git status --short` пуст; release manifest
воспроизводим; target deploy только из tag.

## R-003. Rollback checkpoint

- зафиксировать `dds_database.db.pre-v30` + old code;
- убедиться, что restore-кандидат виден в UI/ручном runbook;
- rehearsal restore на копии.

---

# Phase 1. Data integrity

## R-010. Реальная FTS parity-проверка

**Проблема:** `index_status` и diagnostics считают FTS живым по
`page_text`; тест с пустым `document_search_fts` дал
`requires_reindex=False`.

**Изменения:**

- `DatabaseManager.index_health()`:
  ```sql
  SELECT COUNT(*) FROM page_text;
  SELECT COUNT(*) FROM text_index_fts;
  SELECT COUNT(*) FROM document_search_fts;
  ```
  Contentless FTS поддерживает COUNT.
- `DatabaseIndexStatus` отдельно: `page_rows`, `page_fts_rows`,
  `doc_fts_rows`.
- `requires_reindex = documents > 0 and (page_rows == 0 or
  page_rows != page_fts_rows or documents != doc_fts_rows)`.
- `database_diagnostics` и `tools/scan_invariants` используют
  реальные counts, не подменяют.
- Startup: mismatch → reindex-required, не «ready».
- CLI `tools/check_fts_parity.py` для offline-проверки.

**Тесты:**

- удалить одну строку page FTS;
- удалить один doc FTS row;
- пустой один из индексов;
- корректная БД.

**Acceptance:** любой mismatch даёт `requires_reindex=True`/
degraded; тест воспроизводит старый false-negative.

## R-011. Backup перед миграцией

**Проблема:** auto migration не создаёт backup.

**Решение:**

1. При `status.state == migratable` preflight:
   - проверить free space ≥ 2× DB + 256 МБ;
   - создать compressed backup через существующий
     `create_compressed_backup`;
   - проверить `quick_check` и metadata;
   - только затем `migrate`.
2. Если backup невозможен — **fail closed**:
   `migration_mode=ask` или recovery; не мигрировать.
3. `DDS_MIGRATION_BACKUP_REQUIRED=1` по умолчанию.
4. `tools/migrate_v30.py` и будущие migration tools используют
   тот же gate.

**Тесты:**

- недостаточно места → migration aborted, DB unchanged;
- backup check fail → aborted;
- успешный backup → migration;
- rollback из backup.

**Acceptance:** ни одна migratable-миграция не начинается без
проверенного backup.

## R-012. Backup/restore visibility

- `.pre-v30`/plain rollback backup получает metadata `.json`
  или отображается в maintenance UI;
- restore candidate validation;
- backup age alert после успешного restore.

## R-013. Migration runbook

- offline migration window;
- WAL/shm checkpoint;
- free-space check;
- VACUUM only offline;
- post-check counts/quick_check/FTS parity;
- rollback drill.

---

# Phase 2. Lifecycle and workers

## R-020. BackgroundTaskRegistry shutdown

**Проблема:** после timeout задачи cancel/clear без гарантии
завершения; возможен доступ к закрываемым ресурсам.

**Изменения:**

- после cancel — `await asyncio.gather(..., return_exceptions=True)`;
- жёсткий timeout, затем force-cancel и log;
- не очищать registry, пока task не done;
- resource close только после registry stop.

**Тесты:** shutdown во время tag rebuild/secondary/SSE; task
игнорирует cancel; no DB access after close.

## R-021. ConnectionPool acquire timeout

**Проблема:** `acquire_read()` блокируется бесконечно.

**Изменения:**

- `DB_POOL_ACQUIRE_TIMEOUT` (например 5 с);
- 503/`DatabaseBusy` вместо вечного ожидания;
- metric `pool_wait_ms`, `pool_exhausted_total`;
- test saturation.

## R-022. Supervisor request body limits

**Проблема:** `_proxy` читает весь `Content-Length` в память;
неаутентифицированный клиент может отправить большой body.

**Изменения:**

- streaming upload в worker (без полного buffer);
- max request body (100 МБ или по endpoint);
- 413 до чтения;
- chunked/Content-Length handling;
- убрать duplicate `_send_json` в `/api/bootstrap/backups`.

**Тесты:** 100 МБ body, превышение, chunked, auth.

## R-023. Scan worker/process tree

- повторить kill -9 parent, SIGTERM, startup failure;
- assert no orphans/process groups;
- assert DB/command/event stores closed;
- add process count metric.

## R-024. Shutdown timeout policy

- единый бюджет: cancel scan → drain writers → stop workers →
  close DB;
- каждый шаг с timeout и метрикой;
- интеграционный test shutdown under scan.

---

# Phase 3. Performance

## R-030. Tag page-size alignment

**Проблема:** UI 500, API 100.

**Решение (выбрать один вариант):**

A. разрешить API 1–500 и tag repository limit 500;
B. ограничить UI тегов 100 и показывать лимит.

Рекомендуется A: 500 строк таблицы — нормальный объём, response
~300 КБ; сервисный clamp убрать.

**Тесты:**

- `/api/tags/search?limit=500` → 500 items;
- UI page-size 500 → 500 rows;
- pagination total consistent.

## R-031. Tag search index

**Проблема:** `%LIKE%` сканирует 136k тегов; p95 131 ms.

**Шаги:**

1. `EXPLAIN QUERY PLAN` baseline;
2. рассмотреть prefix index/trigram FTS/`tag_entity` normalized;
3. сохранить substring semantics;
4. benchmark до/после;
5. acceptance p95 ≤250 ms; no full scan on common query.

## R-032. Doc FTS temp B-tree

**Проблема:** top-N сортирует совпавшие docs через temp B-tree.

**Шаги:**

1. benchmark common/broad terms (9700+ docs);
2. варианты: bounded candidate, materialized doc rank, keyset-aware
   rank index;
3. не менять семантику выдачи;
4. query-plan test; acceptance p95 budget.

## R-033. Response size guards

- `/api/search` default `page_limit=0` может вернуть все страницы
  для 500 docs; ограничить default/response size;
- validate `limit`, `offset`, `page_limit`;
- metric response bytes;
- frontend uses page_limit=1 for table.

## R-034. Tag rebuild streaming

**Проблема:** `rebuild()` accumulates entities/evidence/relations/
statements.

**Изменения:**

- entities map — bounded;
- evidence/relations — batch 10k, controlled transactions;
- checkpoint; progress; cancellation;
- no giant `statements` list;
- RSS metric/gate (e.g. peak < 1.5× baseline);
- idempotent retry.

**Тесты:** 100k pages synthetic; 1M; crash/resume; RSS.

## R-035. Load tests

Scenarios:

- 20/40/80 concurrent search;
- tag empty + substring;
- document card + page text;
- SSE reconnect;
- scan start/cancel while search;
- large page size.

Thresholds: no 5xx, p95 search ≤300 ms, tags ≤250 ms, no
event loop block >100 ms, no pool deadlock.

## R-036. Target baseline

- record CPU/RSS/host metrics during load;
- compare after changes;
- no target benchmark without backup.

---

# Phase 4. Network, security, deployment

## R-040. Reverse proxy / TLS

**Проблема:** target direct `0.0.0.0:8000` with
`DDS_SUPERVISOR_ALLOW_REMOTE=1`.

**Изменения:**

- supervisor bind `127.0.0.1`;
- nginx/IIS reverse proxy 443/TLS;
- trusted proxy CIDRs;
- firewall only trusted LAN;
- HSTS/security headers;
- supervisor action token in secret store;
- document `DDS_SUPERVISOR_ALLOW_REMOTE` emergency only.

**Acceptance:** external port only 443; direct 8000 closed;
X-Forwarded-For spoof tests.

## R-041. Supervisor auth/action hardening

- action token rotation;
- backup/restore/migrate require token + confirm;
- no public paths/leaks;
- one response per request;
- audit log.

## R-042. Deployment gate

- preflight target backup;
- canary 1–2 users;
- full rollout;
- rollback to `.pre-v30` + old code;
- post-rollout checks.

---

# Phase 5. CI, reproducibility, legacy

## R-050. Update CI perf/bench for schema30

- `tools/perf_smoke_gate.py` use writer/no normalized;
- `tests/benchmarks/bench_fast.py` use v30 imports/writer;
- add FTS parity test;
- run CI jobs.

**Acceptance:** perf gate exit 0; bench fixture passes.

## R-051. Coverage gate

- add tests for new migration/search/page-size paths;
- target line ≥80%, branch ≥75%;
- keep `coverage report --fail-under=80`;
- branch gate raise from 68 to 75 after stable.

## R-052. Clean release

- commit all changes on branch;
- tag;
- clean checkout;
- build bundle/release;
- compare SHA;
- deploy only tag.

## R-053. Legacy cleanup

- update `docs/deployment.md` auth sessions (SQLite store);
- `workers.py`/run.py/docs multi-worker decision in one ADR;
- mark/remove `build_external_fts_db`, `migrate_external_fts`,
  `perf_smoke_gate` old;
- update/remove `tag_control_research`,
  `export_suggestion_dictionary` v30 assumptions;
- update plan B-03 text to actual decision;
- docs/ADR consistency.

## R-054. CI quality matrix

- vulture, ruff, mypy, lint-imports;
- unit + coverage;
- smoke/Playwright;
- Node SSE;
- bundle freshness;
- docs links;
- migration test v29→30;
- clean archive test.

---

# Phase 6. Observability

## R-060. Event/SSE metrics

- `dropped_events`, `subscriber_dropped`, `gap_total`;
- queue depth;
- reconnect count;
- expose in `/api/system/metrics`.

## R-061. FTS/migration/tag metrics

- FTS latency by query class;
- parity mismatch gauge;
- tag rebuild RSS/duration/progress;
- migration duration/backup age;
- scan lease age;
- pool wait/exhaustion;
- process/orphan count.

## R-062. Alerts

- FTS parity mismatch — critical;
- migration without backup — critical;
- backup stale — warning;
- pool exhausted — warning;
- tag rebuild RSS above budget — warning;
- direct supervisor exposure — deployment audit.

## R-063. Runbooks

- migration/rollback;
- FTS rebuild;
- tag rebuild;
- pool exhaustion;
- orphan scan worker;
- supervisor restart.

---

# Phase 7. Rollout and acceptance

1. Freeze features.
2. Build from clean tag.
3. Backup target; verify restore candidate.
4. Canary 1–2 users.
5. Full rollout.
6. Verify:
   - `ready`, schema, counts, parity;
   - search/tags/page-size/cursor;
   - login/SSE/scan/cancel;
   - no 5xx;
   - target metrics baseline.
7. Hypercare 24–48h.
8. Postmortem; remove old rollback only after acceptance.

## Test matrix

| Область | Тесты |
|---|---|
| Startup | large DB header, migration, failure rollback |
| FTS | parity, delete/reindex, query plans |
| DB | pool timeout, WAL, backup/restore |
| Workers | SIGTERM, kill -9, orphan, scan cancel |
| Search | p95, cursor, page size, tags |
| Network | TLS/proxy, upload limits, auth |
| Frontend | page size, cursor, tags, SSE |
| CI | coverage/perf/bench/clean archive |
| Target | canary, load, rollback |

## Risk register

| Риск | Вероятность | Влияние | Мера |
|---|---|---|---|
| Повреждение БД при миграции | низкая | критическое | backup gate + restore drill |
| OOM tag rebuild | средняя | высокое | streaming/batches/RSS gate |
| Ошибка FTS parity | средняя | высокое | counts + repair |
| CI не отражает v30 | высокая | высокое | update gates |
| Грязный release | высокая | высокое | clean tag |
| Reverse proxy misconfig | средняя | высокое | canary/firewall |
| Temp-sort деградация | средняя | среднее | benchmark/budget |

## Definition of Done

Задача закрыта только если:

- [ ] код/миграция/конфиг;
- [ ] happy path + failure/race тесты;
- [ ] query plan/perf evidence;
- [ ] docs/ADR;
- [ ] rollback;
- [ ] CI green;
- [ ] clean release;
- [ ] target canary (для production-изменения).

## Итог

План не про «переписать DDS». Он про устранение конкретных
P0/P1/P2, найденных независимым аудитом: безопасный startup,
FTS parity, backup/migration, tag memory, CI/release, сетевая
экспозиция и измеримая производительность.

Порядок обязателен: **Phase 0 → 1 → 2 → 3 → 4 → 5 → 6 → 7**.
Нельзя начинать оптимизацию поиска, пока FTS parity и backup gate
не закрыты.
