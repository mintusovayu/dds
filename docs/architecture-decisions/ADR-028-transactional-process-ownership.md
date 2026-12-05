# ADR-028: Транзакционный startup и владение процессами

| Поле | Значение |
|---|---|
| Дата | 2026-12-02 |
| Автор | DDS team |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-026 |
| Фаза внедрения | B |

## Контекст

Startup DDS создаёт event bus, executors, scan event outbox,
scan-worker, компоненты БД, auth store и leader lease. При
исключении на любой фазе Starlette не вызывает shutdown, поэтому
executors, дочерние процессы и открытые БД оставались жить.
Scan-worker запускался в отдельной сессии до инициализации
компонентов и не имел гарантированного `finally`/SIGTERM.
Multi-worker не имел consumer-а очереди, recovery-БД могла
разъехаться с путями sidecar-хранилищ, а secondary-фазу могли
одновременно выполнять web-leader и scan-worker.

## Альтернативы

### Альтернатива 1: оставить текущий startup

**Описание.** Полагаться на то, что startup не падает, а процессы
завершатся вместе с ОС.

**Плюсы.** Нет изменений.

**Минусы.** Осиротевшие scan-worker, несколько writers, утечки
executors и БД при каждом сбое.

**Причина отказа.** Нарушает ADR-026 и приводит к повреждению
данных/гонкам.

### Альтернатива 2: внешний process manager

**Описание.** Передать жизненный цикл systemd/supervisor-у.

**Плюсы.** Меньше кода.

**Минусы.** Не решает startup rollback внутри процесса и
межпроцессную блокировку secondary; усложняет локальный запуск.

**Причина отказа.** Нужна гарантия на уровне приложения.

### Альтернатива 3: ResourceStack + явные lease

**Описание.** LIFO-стек ресурсов, rollback при любой ошибке startup,
process group/reaper для scan-worker, единый effective DB path,
файловый secondary lease и registry фоновых задач.

**Плюсы.** Детерминированное завершение; один владелец secondary;
тестируемые инварианты.

**Минусы.** Больше явных регистраций и тестов; файловые lease
требуют общей ФС.

**Причина выбора.** Минимально инвазивно и закрывает класс проблем.

## Решение

1. `ResourceStack` регистрирует каждый ресурс до использования;
   при исключении startup закрывает их в обратном порядке.
2. `ScanWorkerSupervisor` запускается после `components`,
   использует process group, `try/finally` и reaper; worker
   обрабатывает SIGTERM и кооперативно отменяет текущий scan.
3. `--workers>1` запрещён; поддерживается один web-worker +
   отдельный scan-worker через `DDS_SCAN_QUEUE=1`.
4. Effective DB path передаётся worker-у через
   `DDS_EFFECTIVE_DB_PATH`; recovery sidecar переоткрываются на
   effective path; autostart worker в recovery отключён.
5. Secondary phase выполняется под `FileLeaderLease`
   (`<db>.secondary.lock`) в web и worker.
6. Все фоновые задачи создаются через `BackgroundTaskRegistry`,
   который отменяет и дожидается их при shutdown.

## Последствия

- Startup failure больше не оставляет процессов/ресурсов.
- Secondary имеет одного владельца; при занятом lease фаза
  пропускается и повторяется позже.
- Multi-worker web явно отклоняется; оператор использует
  single-worker + queue.
- Recovery требует, чтобы sidecar-хранилища были доступны на
  effective path.
- Добавлены тесты ResourceStack, registry, secondary lease,
  worker cancellation и startup rollback.

## Ссылки

- ADR-026: scan lifecycle.
- `dds_web/bootstrap/resource_stack.py`
- `dds_web/bootstrap/background_registry.py`
- `dds_web/bootstrap/scan_worker_supervisor.py`
