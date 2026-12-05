# Phase B: структурные изменения

Дата: 2026-12-02
Версия: 1.1.85
Основание: [Phase B execution](../phaseB-execution-2026-12-02.md)

Цель — показать **положительные структурные сдвиги** после Phase B:
транзакционный startup, владение процессами, единый DB path,
один secondary writer и детерминированный shutdown.

## 1. Startup: до/после

![Startup before/after](diagrams/startup-before-after.png)

### До

```text
event bus / executors
  → scan-worker запускается ДО components
  → create_components может упасть
  → shutdown не вызывается
  → утечка: процессы, БД, executors, lock
```

### После

```text
ResourceStack (LIFO)
  → runtime + components
  → scan-worker после components
  → любое исключение → stack.aclose()
  → все ресурсы закрыты в обратном порядке
```

Положительный эффект:

- нет orphan scan-worker после неудачного startup;
- нет открытых executor/DB/event bus;
- startup failure воспроизводим в тесте;
- scan-worker не стартует раньше БД.

## 2. Scan-worker lifecycle

![Scan worker lifecycle](diagrams/scan-worker-lifecycle.png)

Добавлено:

- process group (`start_new_session=True`);
- `try/finally` + reaper;
- SIGTERM/SIGINT/SIGBREAK;
- кооперативная отмена текущего scan;
- drain writers;
- `initialize_modules` в worker.

Положительный эффект:

- worker не остаётся orphan при рестарте web;
- SIGTERM не оставляет скан «running»;
- PDF-потомки не выживают после лидера;
- secondary-модули доступны worker-у.

## 3. Multi-worker / queue

![Multiworker queue](diagrams/multiworker-queue.png)

### До

```text
N web workers → queue → никто не читает
```

### После

```text
один web-worker → queue → один scan-worker consumer
--workers > 1 → parser.error
```

Положительный эффект:

- исчез сценарий «N writers без consumer-а»;
- `DDS_ALLOW_MULTI_WORKER` больше не включается автоматически;
- один scan-worker — один primary scan.

## 4. Effective DB path / recovery

![DB path recovery](diagrams/db-path-recovery.png)

```text
config.db_path
  → web startup / recovery fallback
  → effective_db_path
  → DDS_EFFECTIVE_DB_PATH
  → scan-worker применяет до components
  → auth/leader/secondary/events/commands — тот же path
```

Положительный эффект:

- worker не мигрирует degraded DB;
- sidecar-хранилища не разъезжаются;
- recovery autostart отключён;
- event/command store переоткрываются на effective path.

## 5. Единственный secondary owner

![Secondary ownership](diagrams/secondary-ownership.png)

```text
web leader ─┐
            ├─ <db>.secondary.lock ─ один secondary runner
scan-worker ┘
```

Положительный эффект:

- нет двух secondary writers;
- проигравший пропускает фазу и повторяет позже;
- lease освобождается в `finally`;
- web и worker используют один файл.

## 6. Общая карта владения процессами

![Process ownership overview](diagrams/process-ownership-overview.png)

Итоговая структура:

- supervisor — ingress/lifecycle;
- web worker — ResourceStack + BackgroundTaskRegistry;
- scan-worker — process group, SIGTERM, reaper;
- queue — один consumer;
- secondary lease — один writer;
- SQLite — WAL, контролируемые writers.

## 7. Чем защищено

| Инвариант | Тест |
|---|---|
| startup rollback | `test_startup_failure_rolls_back_resources` |
| ResourceStack LIFO | `test_resource_stack.py` |
| worker cancel → terminate | `test_scan_worker_supervisor.py` |
| SIGTERM/live worker | `test_scan_worker_live.py` |
| secondary lease | `test_secondary_lease.py` |
| background registry | `test_background_registry.py` |
| bootstrap lifecycle | `test_bootstrap_lifecycle.py` |

## 8. Проверки

```text
unit/API .......................... 1172 passed
smoke/Playwright .................. 95 passed
ruff .............................. clean
mypy .............................. 251 files, strict
lint-imports ...................... 5/5 kept
docs consistency .................. 0 errors
```

## 9. Ограничение

Диаграммы отражают код 1.1.85. Target `192.168.0.151`
недоступен, поэтому production-проверка Phase B ещё не выполнена.
