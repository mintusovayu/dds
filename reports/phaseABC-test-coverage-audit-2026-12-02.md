# Аудит тестового покрытия Phase A/B/C и архитектурных правил

Дата: 2026-12-02
Код: 1.1.86
Метод: coverage.py 7.16.1 + pytest + статический анализ правил
Full unit: 1183 passed, 95 smoke passed

## 1. Краткий вывод

Покрытие **не равномерное**:

- Phase A: 46 профильных тестов, сильное покрытие
  `security.py`, но `supervisor.py` — только 41%.
- Phase B: 22 профильных теста, хорошо покрыты ResourceStack,
  registry и startup, но `scan_worker.py` — **0%** в unit-coverage,
  потому что он работает в отдельном процессе.
- Phase C: 24 профильных теста, хорошо покрыты cancel/gap/journal,
  но SSE-client, outbox-failure, recovery и часть status fallback
  не покрыты.

Общий line coverage unit-набора: **82%**
Branch coverage (отдельный прогон): **80%**

Архитектурные правила работают, но **не покрывают новые крупные
модули и не имеют coverage-gate**, поэтому часть защиты держится
только на тестах, которые можно случайно удалить/ослабить.

## 2. Как измерялось

```bash
# full line coverage
COVERAGE_FILE=/tmp/dds_cov_full \
  .venv/bin/coverage run --source=dds_core,dds_web \
  -m pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q

# branch coverage
COVERAGE_FILE=/tmp/dds_branch \
  .venv/bin/coverage run --branch --source=dds_core,dds_web \
  -m pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q
```

Важно:

- покрытие считается по unit/API, **без** smoke и benchmarks;
- `scan_worker.py` запускается subprocess-ом, coverage его не видит;
- JS-код не измеряется coverage.py;
- phase-coverage ниже — **direct coverage профильных тестов**,
  а не вклад фазы в общий процент.

## 3. Покрытие по фазам

### Phase A — security

Профильные тесты: **46**
Direct coverage выбранных модулей: **68%**

| Модуль | Cover | Комментарий |
|---|---:|---|
| `dds_web/security.py` | 91% | canonical IP, spoof, headers |
| `dds_web/bootstrap/supervisor_http.py` | 77% | status/token/proxy частично |
| `dds_web/bootstrap/supervisor.py` | 41% | main loop/restart/bind не покрыты |

Пробелы:

- `supervisor.py:209-393` — основной `run_supervisor` loop,
  restart/backoff, bind, signal handling;
- `security.py:127-128` — loopback/internal header branch;
- auto-login middleware не проверяется end-to-end с spoofed XFF
  (проверен только `client_ip`);
- реальный ingress nginx→supervisor→app не тестируется.

### Phase B — process ownership

Профильные тесты: **22**
Direct coverage выбранных модулей: **57%**

| Модуль | Cover | Комментарий |
|---|---:|---|
| `resource_stack.py` | 94% | rollback |
| `background_registry.py` | 96% | stop/drain |
| `scan_worker_supervisor.py` | 69% | cancel/reaper частично |
| `startup.py` | 80% | rollback, recovery частично |
| `shutdown.py` | 67% | error/drain ветки |
| `scan_worker.py` | **0%** | subprocess, не трассируется |
| `scan_orchestrator.py` | 45% | в Phase B-наборе |

Критичный blind spot:

- `scan_worker.py` весь 0% в coverage, хотя live/e2e тесты
  запускают его как процесс. Они проверяют поведение, но **не
  измеряют** строки, а coverage не собирает subprocess;
- `--workers > 1` rejection в `run.py` не тестируется;
- recovery path mismatch/effective path не имеет прямого теста;
- фактический SIGTERM worker-а не проверяется (только cancel task);
- фактический restart/backoff supervisor-а не покрыт.

### Phase C — scan correctness/events

Профильные тесты: **24**
Direct coverage выбранных модулей: **49%**

| Модуль | Cover | Комментарий |
|---|---:|---|
| `event_bus.py` | 69% | main queue overflow/terminal edge |
| `scan_event_journal.py` | 78% | drain-ветка не покрыта |
| `logging_subscriber.py` | 69% | stop/unknown/level ветки |
| `scan_status_service.py` | 64% | secondary/completed fallback |
| `scan_orchestrator.py` | 34% | в Phase C-наборе |
| `routers/scan.py` | 37% | start/cancel/SSE ветки |

Пробелы:

- `event_bus.py:254-274` — переполнение основной очереди;
- `event_bus.py:511-519` — terminal при переполнении подписчика;
- `event_bus.py:536-541` — gap при занятой terminal-очереди;
- `scan_event_journal.py:94-105` — фактический drain в `stop()`;
- `scan_status_service.py:169-207` — secondary/completed
  fallback;
- `routers/scan.py:756-811` — SSE-ветки;
- SSE query `lastEventId` не тестируется (только header);
- SSE `gap`-сериализация не тестируется;
- JS `sse.js` (lastEventId/gap/backoff) не имеет unit-тестов;
- outbox failure fallback в `startup.py:199-209` не тестируется.

## 4. Общие метрики

| Метрика | Значение |
|---|---:|
| Unit/API tests | 1183 |
| Smoke tests | 95 |
| Test files | 160 |
| Statements (unit) | 14 819 |
| Missed statements | 2 606 |
| Line coverage | **82%** |
| Branch coverage | **80%** (3804 ветки, 737 пропущено) |
| Phase A tests | 46 |
| Phase B tests | 22 |
| Phase C tests | 24 |

## 5. Архитектурные правила

### 5.1. Что реально защищено

| Правило | Проверка | Вердикт |
|---|---|---|
| Слои domain/application/infrastructure | `lint-imports` 5/5 | 🟢 |
| Domain не импортирует верхние слои | `test_architecture_rules` | 🟢 |
| Routers не импортируют infrastructure | AST-тест | 🟢 |
| Web не импортирует infrastructure вне bootstrap | AST-тест | 🟢 |
| Application не импортирует sqlite3 | AST-тест | 🟢 |
| SQL в application | AST-тест + allowlist | 🟢 |
| SQL-литералы в application | AST-тест + allowlist | 🟢 |
| Route auth inventory | `test_api_auth.py` | 🟢 |
| Admin route inventory | `test_api_auth.py` | 🟢 |
| XFF spoof | `test_security.py` + `test_supervisor_auth.py` | 🟢 |
| Supervisor public status | `test_public_status...` | 🟢 |
| Startup rollback | `test_startup_failure_rolls_back_resources` | 🟢 |
| ResourceStack LIFO | `test_resource_stack.py` | 🟢 |
| Secondary lease | `test_secondary_lease.py` | 🟢 |
| Background registry | `test_background_registry.py` | 🟢 |
| Cancel/terminal | `test_scan_cancel_contract.py`, `test_terminal_events.py` | 🟡 |
| Event gap | `test_event_gap.py` | 🟡 |
| SSE replay | `test_scan_sse.py` | 🟡 |
| Module size budgets | `test_module_size_budgets_do_not_grow` | 🟡 |
| ADR/docs consistency | `verify_docs_consistency`, links | 🟢 |
| CI quality | workflow | 🟡 |

### 5.2. Дыры в правилах

1. **Нет coverage-gate.** CI запускает тесты, но не требует
   минимального line/branch coverage; удаление теста не ломает
   сборку.
2. **Module budgets неполные.** В бюджетах нет:
   - `dds_core/application/scan_orchestrator.py` — 1238 строк;
   - `dds_web/routers/scan.py` — 838;
   - `dds_web/bootstrap/startup.py` — 468;
   - `dds_web/security.py` — 458;
   - `dds_core/infrastructure/logging_subscriber.py` — 668;
   - `dds_web/bootstrap/scan_worker.py` — 211;
   - новых Phase B/C модулей.
3. **Нет AST-правила на `asyncio.create_task` вне registry.**
   `BackgroundTaskRegistry` используется, но новый код может
   создать task напрямую.
4. **Нет правила на единственного scan-worker/consumer**,
   кроме runtime-теста; `--workers>1` rejection не тестируется.
5. **Нет static-проверки SSE-контракта** (`lastEventId`, `gap`,
   heartbeat) и JS не покрыт unit-тестами.
6. **CI не проверяет subprocess coverage**, поэтому scan_worker
   остаётся 0% и может регрессировать незаметно.
7. **Allowlist SQL** (`scan_directory.py` и др.) не имеет срока
   истечения/владельца; риск расширения.
8. **`test_scan_sse`** использует header, а не query; ручной
   reconnect-путь клиента не проверен.
9. **`test_journal_drains_queue_on_stop`** не покрывает строки
   фактического drain (94-105), значит тест проходит по другой
   ветке.
10. **Smoke 95** не эмулирует SSE-обрыв, gap, replay и JS
    lastEventId.

## 6. Приоритетные добавления тестов

### P0

1. Subprocess coverage для `scan_worker`:
   - `COVERAGE_PROCESS_START`, `.coveragerc`, sitecustomize;
   - отдельный job/порог.
2. SSE:
   - query `lastEventId`;
   - gap-сериализация;
   - >5000 replay → gap;
   - JS unit: manual reconnect URL, gap warning, backoff.
3. Failure branches:
   - outbox failure → live bus fallback;
   - recovery effective path;
   - `run.py --workers 2` rejection;
   - actual SIGTERM worker;
   - supervisor restart/backoff.
4. Auto-login middleware spoof XFF (end-to-end).

### P1

5. Event bus main queue overflow/terminal/gap edge.
6. Journal drain direct test with pre-filled subscription.
7. Status secondary/completed fallback.
8. Supervisor run loop/bind/signal.
9. Module budgets for new/large modules + AST rule for
   `create_task`.
10. Coverage gate: line ≥80%, branch ≥75% (начальный уровень),
    затем повышать.

### P2

11. CI clean checkout + coverage artifact.
12. Security job отдельно от unit.
13. JS test harness (Vitest/Node) или Playwright route-level
    SSE mock.

## 7. Вердикт

- **Phase A:** логика защиты покрыта хорошо, но supervisor
  process-loop и реальный ingress — слабое место.
- **Phase B:** структурные инварианты покрыты тестами, но
  ключевой worker-процесс не измеряется coverage и часть
  failure-путей не проверена.
- **Phase C:** поведение cancel/gap/journal проверено, но
  SSE-client/replay-edge и outbox/recovery failure — нет.

Архитектурные правила **работают как барьер для слоёв/SQL/auth**,
но **недостаточны как барьер для роста модулей, subprocess-кода,
JS-контрактов и coverage-регрессий**.

Итоговая оценка защищённости: 🟡 **частичная**.
До production-деплоя необходимо закрыть P0-пункты и добавить
coverage-gate.
