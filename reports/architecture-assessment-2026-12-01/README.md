# Независимая архитектурная оценка DDS

Дата: 2026-12-01
Код: рабочее дерево (HEAD `89f68ae` + незакоммиченные изменения)
Схема: 29
Target: недоступен (`192.168.0.151`)

## 1. Назначение и границы

Оценка проведена независимо от предыдущих аудитов: заново
проверялись код, тесты, схемы, конфигурация и документация.
Основные ограничения:

- target выключен, production-наблюдения и нагрузочные замеры
  на нём невозможны;
- БД открывалась только read-only; миграции/запись не выполнялись;
- часть выводов — статический анализ + тесты, а не production-профиль;
- рабочее дерево содержит большое количество незакоммиченных
  изменений, поэтому «HEAD» и фактический код различаются.

## 2. Главный вывод

DDS имеет **хорошо разделённые слои и продуманные локальные
механизмы**:

- domain/application/infrastructure соблюдают направление зависимостей;
- FTS5, scan pipeline, event bus и repositories разделены;
- есть тесты, миграции, ADR и guardrails.

Но **границы доверия и владения процессами не соответствуют
заявленной архитектуре**. Систему нельзя считать production-ready
для многопользовательского/многопроцессного режима до закрытия
критических пунктов ниже.

## 3. Структурные схемы

- [Обзор системы](diagrams/system-overview.png)
- [Startup / shutdown lifecycle](diagrams/startup-lifecycle.png)
- [Scan state machine](diagrams/scan-state.png)
- [Event bus / outbox / SSE](diagrams/events-sse.png)
- [Детальный разбор событий](events.md)
- [Auth trust boundary](diagrams/auth-trust.png)
- [DB ownership](diagrams/db-ownership.png)
- [Frontend state](diagrams/frontend-state.png)

Исходники диаграмм — рядом в `diagrams/*.dot`.

## 4. Оценка подсистем

| Подсистема | Оценка | Кратко |
|---|---|---|
| Domain contracts / слои | 🟢 хорошо | import-linter 5/5, направление зависимостей соблюдено |
| Application orchestration | 🟡 средне | scan/relation/tag сервисы большие, часть SQL и full-scan логики протекает |
| Infrastructure / SQLite | 🟡 средне | корректные WAL/бэкапы/индексы, но FTS и tag-rebuild не масштабируются |
| Startup/shutdown lifecycle | 🔴 плохо | startup не транзакционен, worker-процессы не reap-аются |
| Supervisor | 🟡 средне | fail-closed admin token, но публичный status/log и sticky readiness |
| Auth/security | 🔴 критично | XFF spoofing, auto-login/rate-limit boundary, постоянный auth-store |
| Scan state machine | 🔴 плохо | cancel/secondary/worker recovery не гарантированы |
| Event bus/SSE | 🟡 средне | terminal preserve/replay есть, но drop/backpressure/timeout остаются |
| Frontend UI state | 🟡 средне | несколько источников истины, лишний трафик, SSE/polling конкуренция |
| Tests/CI/release | 🟡 средне | тесты сильные, но CI/код не закоммичены; часть guardrails с дырами |
| Target | ⚫ неизвестно | недоступен; последняя известная 1.1.72/schema27 |

## 5. Критические и высокие риски

### C-01. Подделка `X-Forwarded-For` → обход аутентификации

`dds_web/security.py::client_ip` берёт **первый слева** элемент
`X-Forwarded-For`, а nginx добавляет клиентское значение слева
(`$proxy_add_x_forwarded_for`). При `trusted_proxies`, как в
документации, клиент может подставить любой IP и получить
auto-login-сессию (включая admin) либо обнулить rate-limit.

**Действие:** доверять только последнему hop/числу доверенных
прокси; отклонять цепочки неверной длины; регрессионный тест на
подделку левого элемента.

### C-02. Supervisor/admin surface

- `GET /api/bootstrap/status` публичен и отдаёт `log_tail`,
  crash history, пути;
- `/api/bootstrap/*` admin-мутации защищены action-token (это
  сделано), но публичный status обходит модель;
- supervisor слушает внешний интерфейс; документация требует
  loopback.

**Действие:** закрыть status/maintenance, не отдавать log_tail,
bind 127.0.0.1 + nginx, убрать debug-логи из production.

### C-03. Orphan scan-worker / несколько writers

Scan-worker запускается в отдельной сессии, supervisor при
рестарте web-процесса не убивает его потомков; SIGTERM не
обрабатывается. После падений остаются процессы, которые
продолжают claim-ить команды и писать в ту же SQLite.

**Действие:** дерево процессов с reaper, SIGTERM handler,
owner_id/heartbeat, запрет второго primary scan.

### C-04. Startup не транзакционен

`lifespan` вызывает shutdown только после успешного startup.
Если `create_components`/modules/auth падают, уже созданные
executors, event bus, scan-worker и leader lock не закрываются.

**Действие:** ResourceStack/rollback, shutdown идемпотентный.

### H-01. Cancel скана часто игнорируется

- `run_primary_scan` сбрасывает `_cancel_requested` в начале;
- cancel, пришедший до создания pipeline, теряется;
- secondary service создан без `cancel_check`;
- worker отмечает cancel done, даже если активного скана нет
  (или его забрал idle worker).

**Действие:** хранить cancel в `scan_state`, связывать команду с
owner/scan_id, всегда передавать cancel_check, не подтверждать
cancel без владельца.

### H-02. Multi-worker / queue

`--workers>1` отключает autostart scan-worker, но supervisor
запускает child без `--workers`; очередь не имеет consumer.
`DDS_ALLOW_MULTI_WORKER=1` выставляется автоматически — защитный
guard разоружён.

**Действие:** пробросить workers, один scan-worker под lease,
не включать multi-worker без явного согласия.

### H-03. Recovery DB mismatch

Web применяет `DDS_DB_PATH_OVERRIDE`/recovery, scan-worker читает
исходный config path. Очередь/события/auth-store разъезжаются;
worker может мигрировать «деградировавшую» БД.

**Действие:** единый resolver effective DB path, запрет autostart
в recovery без согласованного пути.

### H-04. Secondary ownership

При queue-режиме secondary может выполняться и web-leader, и
scan-worker; блокировки process-local. Два процесса пересобирают
relations/native/modules и пишут в documents.

**Действие:** один владелец secondary (lease/queue), incremental
вместо full rebuild, cross-process lock.

### H-05. FTS/tag performance

- FTS count и page проходят через temp GROUP BY/temp sort;
  стоимость зависит от числа совпавших страниц, а не limit.
- `tags_only` фильтр делает `LIKE` по всему `page_text`
  (замер ~33 с на stage4).
- tag rebuild читает `page_text` через `fetchall` (потоковый
  `iter_rows` в текущем коде не используется).
- `page_text` хранит и сырой, и normalized текст (+~5 ГБ).
- `COLLATE NOCASE` не работает для кириллицы.

**Действие:** doc-level FTS/keyset, tag_evidence filter, streaming
build, normalized columns/FTS, Unicode collation.

### H-06. События/SSE

Подробно: [events.md](events.md).

- ручной reconnect создаёт новый EventSource, поэтому
  `Last-Event-ID` не отправляется и replay почти недостижим;
- даже при заголовке replay ограничен 200 записями без догона;
- SSE per-connection queue = 10, потери молчаливые, без `gap`;
- журнал не дренируется при shutdown;
- `LoggingSubscriber` не подписан на `scan.secondary.*`/`module.*`;
- сбой outbox оставляет SSE «живым, но пустым».

**Действие:** lastEventId в URL/reconnect, пакетный replay,
gap-событие, большая/коалесцирующая очередь, drain журнала,
подписка на все типы, degraded-режим outbox.

### H-07. Frontend state

- `resultsPerPage` зависит от viewport, offset/limit и totalPages
  расходятся → дубли/пропуски;
- чипы фильтров живут applied snapshot, но снятие чипа не
  перезапускает поиск;
- SSE и polling одновременно; повторные EventSource;
- навигация по страницам не коалесцируется, лишние запросы
  метаданных/рендера;
- fallback рендера навсегда блокирует кнопку «Рендер».

### H-08. CI/VCS

Рабочее дерево содержит сотни незакоммиченных файлов; CI workflow
и значительная часть bootstrap/JS/тестов отсутствуют в HEAD.
Release собирается из рабочего дерева, не воспроизводим из git.

## 6. Матрица взаимодействий

| Владелец | С кем | Конфликт/риск |
|---|---|---|
| Supervisor | Web worker | restart/kill, readiness sticky, no XFF |
| Supervisor | Scan worker | не управляет потомком, orphan |
| Web leader | Scan worker | оба secondary/tag refresh, разные DB paths |
| Web follower | Leader | lease только для background, scan worker не гейтится |
| API | SQLite | sync CPU/DB в event loop (scan worker) |
| Event bus | SSE/outbox | bounded queues, drop/backpressure |
| Frontend | API | SSE + polling + manual reconnect, stale responses |
| Auth | nginx/supervisor | XFF trust, loopback bucket, persistent auth-store |
| FTS | DB | count/page/group/sort, LIKE filters |
| Tag index | Scan | full rebuild on startup, memory |
| Modules | Web/worker | `initialize_modules` only web; worker parity broken |

## 7. Устаревшее и мёртвое

- `snippet_terms_extractor` удалён, но docs/exceptions/docstrings
  ещё ссылаются на него; ADR-006 частично обновлён.
- `CurrentSessionDep`, `AdminPageDep`, `OptionalSessionDep` не
  используются.
- `DDS_ALLOW_MULTI_WORKER`/`--workers` путь фактически не
  поддерживает scan.
- deployment docs описывают `/opt/dds/python`, unit — `/opt/dds`.
- `config.json.example` не содержит `tqr_registry_path`.
- `tests/test_security.py` фиксирует неверную семантику XFF.
- часть ADR/architecture.md отстаёт от кода.

## 8. Что проверить на target

1. Включить target, снять backup БД/WAL/SHM/auth.
2. Развернуть актуальный релиз, schema29.
3. Задать `DDS_SUPERVISOR_ACTION_TOKEN`.
4. Проверить:
   - `/api/search` без cookie → 401;
   - login/auto-login;
   - подделку XFF (запрос с левым IP);
   - rate-limit (5 неудач);
   - SSE heartbeat/reconnect;
   - scan start/cancel/secondary;
   - supervisor status/admin;
   - multi-worker/queue consumer;
   - recovery DB path;
   - FTS p95, tag rebuild RSS, tags_only latency;
   - disk/WAL under load.
5. Rollback к backup.

## 9. Оценка готовности

| Режим | Готовность |
|---|---|
| Single-process, один пользователь, без auto-login | 🟡 ограниченно |
| LAN, несколько пользователей | 🔴 нет (XFF/auth store/rate bucket) |
| Multi-worker + queue | 🔴 нет (scan consumer/secondary) |
| Recovery | 🔴 нет (DB path mismatch) |
| Большой FTS/tag rebuild | 🟡 требует оптимизации |
| Target production | ⚫ не проверено |

## 10. Приоритетный roadmap

### P0 — безопасность и ownership

1. XFF: trust only last hop, tests.
2. Supervisor status/maintenance/admin surface.
3. Scan worker process tree + SIGTERM + drain.
4. Startup transactional shutdown.
5. Multi-worker/queue consumer + scan ownership.
6. Recovery DB path.
7. One secondary owner.

### P1 — состояние и данные

8. Cancel contract (queued/early/secondary).
9. Tag rebuild streaming/evidence batches.
10. FTS doc-level/keyset + tags filter via tag_evidence.
11. Event backpressure/SSE heartbeat.
12. Frontend single source of truth, SSE/polling, page size.

### P2 — гигиена

13. Commit tree; CI from clean clone.
14. Legacy docs/config/ADR cleanup.
15. Module budgets for scan_orchestrator/scan/documents/module_loader.
16. Remove dead aliases; update ADR-006/exceptions.

## 11. Метод и доказательства

- `lint-imports` 5/5; `mypy` 249 files; `ruff` clean.
- Unit 1157 passed; smoke 95 passed (local).
- Read-only EXPLAIN QUERY PLAN и замеры на копии БД
  (17.74 ГБ, 154 060 docs, 2.29M pages).
- Статический анализ AST, grep, runtime-тесты FastAPI/Playwright.
- Независимые подагенты проверяли lifecycle, auth, scan, events,
  DB, frontend, interactions, quality.

## 12. Ограничение независимости

Оценка проводилась на текущем рабочем дереве с незакоммиченными
изменениями. `HEAD` не содержит часть кода/CI; выводы о production
нельзя переносить на git-релиз без проверки чистого checkout.
