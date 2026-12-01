# Архитектура запуска без блокирующих действий

Дата: 2026-11-22

## 1. Что произошло в текущем запуске

В логе/консоли последняя строка:

```text
INFO:     Проверка БД: v16 -> v16 (current)
```

После этого — 30 минут тишины.

Это соответствует коду `run.py::_preflight_database`:

```python
if status.state in {"current", "new"}:
    check = adapter.execute("PRAGMA quick_check")
```

У `PRAGMA quick_check`:

- нет таймаута;
- нет прогресса;
- нет heartbeat;
- он выполняется синхронно до создания uvicorn;
- при этом файловое логирование ещё не является источником
  пользовательского статуса.

Поэтому процесс может выглядеть «зависшим», хотя SQLite выполняет
долгую проверку/ждёт блокировку. Это не баг миграции v16 — миграция
уже завершилась успешно.

## 2. Все блокирующие операции при запуске

+---+--------------------------------+---------------------------+
| № | Операция                       | Риск                      |
+===+================================+===========================+
| 1 | `input()` подтверждения        | вечное ожидание, нет      |
|   | миграции                       | автоматического запуска   |
+---+--------------------------------+---------------------------+
| 2 | `PRAGMA quick_check`           | минуты/часы, без timeout  |
+---+--------------------------------+---------------------------+
| 3 | `DatabaseManager.migrate`      | долгий backfill v16       |
+---+--------------------------------+---------------------------+
| 4 | `configure_recovery`           | копирование/создание БД   |
+---+--------------------------------+---------------------------+
| 5 | открытие SQLite и PRAGMA       | ожидание lock/диска       |
+---+--------------------------------+---------------------------+
| 6 | `ensure_all`/`index_status`    | подсчёт больших таблиц    |
+---+--------------------------------+---------------------------+
| 7 | инициализация компонентов      | TQR, модули, auth, native  |
+---+--------------------------------+---------------------------+
| 8 | uvicorn bind после lifespan    | порт закрыт, пока всё     |
|   |                                | выше не завершится        |
+---+--------------------------------+---------------------------+

Проблема не в одной строке: вся модель «сначала полностью
инициализироваться, потом слушать порт» непригодна для большой
внешней БД.

## 3. Варианты архитектуры

### Вариант A. Только таймауты и прогресс preflight

Оставить проверку до uvicorn, но:

- `quick_check` в отдельном процессе с timeout;
- heartbeat каждые 5 секунд;
- прогресс миграции;
- без `input()`.

Плюсы: минимальные изменения.
Минусы: пока БД не готова, порт всё равно закрыт; администратор
не может открыть интерфейс и увидеть проблему.

**Недостаточно для требования «сначала интерфейс, потом БД».**

### Вариант B. Bootstrap-приложение в том же процессе (рекомендуется)

Сначала поднять HTTP, а инициализацию БД/компонентов выполнять
фоновым worker-процессом.

```text
run.py
  → читает config
  → создаёт BootstrapApp
  → uvicorn.bind(:8000)  (сразу)
  → bootstrap UI и /health
  → background DB worker:
       inspect → migrate → components
  → состояние READY
  → тот же процесс переключает маршруты на полноценное приложение
```

Плюсы:

- порт доступен сразу;
- интерфейс показывает этап, elapsed, heartbeat, ETA;
- ошибки БД видны в UI;
- можно сделать backup/migrate/retry из UI;
- не нужен второй постоянный сервис.

Минусы:

- нужен readiness-gate на всех обычных API;
- нужен отдельный worker для блокирующих операций;
- переключение маршрутов/состояния требует аккуратности.

### Вариант C. Supervisor + отдельный application worker

`run.py` — supervisor, который сразу слушает порт и проксирует
запросы к application worker после его готовности.

Плюсы:

- полная изоляция: зависший/упавший worker не блокирует HTTP;
- можно убить worker по timeout;
- проще аварийное восстановление.

Минусы:

- второй процесс/порт/сокет;
- сложнее deployment;
- нужен прокси/handoff.

Рекомендуется как следующий шаг, если Вариант B окажется
недостаточно устойчивым к зависанию SQLite.

### Вариант D. Всегда стартовать recovery-БД

Сразу открывать пустую recovery-БД и показывать интерфейс.

Плюсы: порт доступен.
Минусы: пользователь видит пустой поиск, возможна путаница;
не подходит как основной режим.

## 4. Рекомендуемая архитектура: B с DB-worker

### 4.1. Состояния

```text
CONFIG
  → DB_INSPECTING
  → DB_READY | MIGRATION_REQUIRED | DB_ERROR
MIGRATION_REQUIRED
  → MIGRATION_RUNNING
  → READY | MIGRATION_FAILED
DB_READY
  → COMPONENTS_INITIALIZING
  → READY | COMPONENT_ERROR
```

`READY` — единственное состояние, в котором открываются обычные
API и поиск.

### 4.2. HTTP endpoints

```text
GET  /healthz
     {status, phase, ready, elapsed_seconds, message}

GET  /api/bootstrap/status
     {phase, progress, elapsed, eta, last_event, error}

GET  /api/bootstrap/events       (SSE)
POST /api/bootstrap/check
POST /api/bootstrap/migrate      {confirm: true}
POST /api/bootstrap/backup
POST /api/bootstrap/restore
POST /api/bootstrap/retry
```

Пока `ready=false`:

- `/` → maintenance-страница;
- обычные API → `503` + `Retry-After`;
- `/healthz` всегда доступен.

### 4.3. Bootstrap UI

На странице:

- этап и progress bar;
- elapsed и heartbeat;
- последние 20 строк startup-лога;
- кнопки:
  - «Проверить БД»;
  - «Создать backup»;
  - «Мигрировать» (с подтверждением);
  - «Восстановить из backup»;
  - «Повторить запуск».

Никакой `input()` в консоли.

### 4.4. DB worker

Все блокирующие операции выполняются в отдельном процессе:

- открытие SQLite;
- schema_status;
- быстрый/глубокий quick_check;
- миграция;
- backup;
- восстановление.

Worker отправляет в родительский процесс события:

```json
{
  "phase": "migration",
  "step": "v16 backfill",
  "processed": 12000,
  "total": 96000,
  "elapsed_seconds": 42,
  "eta_seconds": 298,
  "message": "text_index_page_map"
}
```

Родитель:

- обновляет `/api/bootstrap/status`;
- пишет JSONL;
- при timeout убивает worker и переводит в `DB_ERROR`;
- не блокирует event loop.

### 4.5. Порядок запуска

```text
1. read config
2. create BootstrapApp
3. uvicorn.bind/listen
4. spawn DB worker
5. UI polls /healthz
6. DB worker:
   a. schema check without quick_check by default
   b. if current: optional deep check by request
   c. if migratable: migration (progress)
   d. if error: DB_ERROR + recovery actions
7. initialize components in worker/executor
8. ready=true
9. normal routes become active
```

### 4.6. Быстрый старт

- `quick_check` не выполнять автоматически; только по кнопке
  «Полная проверка».
- schema check — лёгкий запрос.
- миграция/backfill — только по подтверждению, с прогрессом.
- все блокирующие вызовы — в worker.
- все ожидания имеют timeout.

## 5. Что сделать в первую очередь

### P0

1. Убрать `input()` из автоматического запуска
   (`DDS_DB_MIGRATION_MODE=auto`).
2. Убрать/сделать опциональным `PRAGMA quick_check` на старте.
3. Добавить BootstrapApp и `/healthz`.
4. Все DB-операции выполнять в worker-процессе с timeout.
5. Переключение `ready` только после успешной проверки/инициализации.

### P1

1. Bootstrap UI с progress/ETA и логом.
2. Кнопки backup/migrate/restore.
3. SSE-статус.
4. `run_id` и startup event во всех фазах.

## 6. Ожидаемый результат

```text
Запуск процесса → порт :8000 через <1–2 с
/healthz          → 503 + phase
/                  → страница «DDS загружается»
миграция           → progress + elapsed/ETA
ошибка БД          → страница с причиной и действиями
готовность         → тот же сервер начинает обслуживать поиск
```

Никакой сценарий не должен оставлять администратора перед пустым
чёрным терминалом без признаков жизни.

## 8. Что уже сделано в этом инкременте

- убран обязательный `input()`: режим по умолчанию — `auto`;
- `--migration-mode` (`auto|ask|never`);
- `StartupReporter` с elapsed/heartbeat;
- progress callback миграции;
- `quick_check` больше не блокирует старт по умолчанию:
  - `DDS_DB_QUICK_CHECK=0` — пропустить (по умолчанию);
  - `--quick-check` или `DDS_DB_QUICK_CHECK=1` — включить;
- приложение стартует до тяжёлой проверки целостности;
- текущий запуск с БД v16 успешно поднялся без `quick_check`.

Полная схема **BootstrapApp + readiness gate + DB worker** из
раздела 4 остаётся рекомендуемым следующим крупным шагом: сейчас
порт всё ещё открывается после preflight/миграции, а не до неё.
