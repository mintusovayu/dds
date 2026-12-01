# DDS: сценарии запуска и эксплуатации

Дата: 2026-11-23
Текущая конфигурация:

```text
db_path       = dds_base/dds_database_restored_20261120_0208.db
log_directory = dds_logs
tqr_registry  = docs/Реестр TQR ...xlsx
RD            = /run/media/amin/Shared/РД/
```

## 1. Краткая оценка

| Область | Оценка |
|---|---:|
| Функциональное ядро | 7/10 |
| Первый запуск | 6/10 |
| Штатный restart | 7/10 |
| Обновление программы | **2/10** |
| Смена путей хранения | 4/10 |
| Backup | 7/10 |
| Restore | **3/10** |
| Recovery после сбоя | 4/10 |
| Scan lifecycle | 6/10 |
| Промышленная готовность | **3–4/10** |

Вывод: DDS готов к локальной/пилотной эксплуатации с ручным
сопровождением, но **не готов к промышленной эксплуатации**
без формальных процедур обновления, restore и управления
процессами.

## 2. Режимы запуска

| Режим | Команда | Назначение |
|---|---|---|
| Supervisor (по умолчанию) | `python run.py --config config.json` | внешний порт, maintenance, worker |
| Direct | `python run.py --direct --config config.json` | отладка/smoke |
| Worker | `python run.py --worker --internal-port N` | внутренний процесс |

Supervisor:

```text
run.py
  → supervisor :8000
  → application worker :internal
  → scan-worker
  → extraction workers
```

Плюсы:

- порт доступен до готовности БД;
- maintenance UI;
- auto-restart worker;
- backup/restore actions.

Минусы:

- supervisor не является службой;
- при падении supervisor никто его не поднимает;
- restore не управляет всем деревом процессов;
- обновление файлов не оркестрировано.

## 3. Сценарии

### S1. Первый запуск (нет БД)

Что происходит:

1. config читается;
2. schema создаётся;
3. TQR-реестр импортируется;
4. UI открывается.

Плюсы:

- автоматическое создание схемы;
- supervisor maintenance;
- TQR import.

Риски:

- нет installer/preflight-проверки прав;
- при относительных путях запуск зависит от cwd;
- нет проверки свободного места;
- нет проверки, что RD доступен.

Оценка: **yellow**.

### S2. Штатный restart

Работает:

- supervisor поднимает новый worker;
- БД открывается;
- индекс читается;
- поиск работает.

Риски:

- если остался старый worker/sidecar, возможен lock;
- нет проверки, что завершились все дочерние процессы;
- нет автоматической проверки целостности после restart.

Оценка: **yellow/green**.

### S3. Обновление программы

Сейчас нет штатного механизма.

Требуемая процедура:

```text
1. Остановить DDS.
2. Создать DDS backup.
3. Сохранить config.json.
4. Развернуть новую версию в versioned каталог.
5. Обновить runtime-venv.
6. Запустить DDS.
7. Проверить health/index/search.
8. При ошибке — rollback.
```

Проблемы:

- работающий Python блокирует `.venv`/DLL;
- замена `.py` под работающим процессом даёт mixed version;
- миграция схемы выполняется при старте без автоматического backup;
- нет версии приложения/схемы в UI до старта;
- нет rollback-скрипта.

Оценка: **red**.

### S4. Обновление зависимостей

Нужен отдельный runtime-venv на версию.

Сейчас:

- общий `.venv` смешивает dev и runtime;
- нет lock-файла зависимостей;
- обновление `pip install` не оркестрировано.

Оценка: **red/yellow**.

### S5. Смена папки БД

Через UI:

```text
Настройки → Система → Путь к файлу БД
```

Что делает:

- пишет config;
- требует restart;
- не копирует и не удаляет старую БД;
- не проверяет существование каталога;
- не мигрирует backup.

Риски:

- работающий scan-worker остаётся на старой БД;
- backup-путь вычисляется от нового пути;
- при ошибке можно потерять связь с данными.

Оценка: **yellow/red**, требуется runbook.

### S6. Смена папки логов

Через UI:

```text
Настройки → Система → Папка для логов
```

Что делает:

- создаёт каталог;
- проверяет запись;
- сохраняет `log_directory`;
- требует restart.

Риски:

- supervisor пишет свой лог отдельно;
- старые логи не переносятся;
- `DDS_LOG_FILE` env может перекрыть config;
- нет ротации старого каталога.

Оценка: **yellow**.

### S7. Смена RD / modules / TQR

- RD меняется в config и текущем web-контексте;
- scan-worker может использовать старое значение до restart;
- modules загружаются при старте;
- TQR import выполняется при старте;
- UI upload TQR импортирует сразу.

Оценка: **yellow**, нужен явный restart и проверка.

### S8. Backup

Работает:

```text
POST /api/bootstrap/backup
или Настройки → База данных
```

- SQLite online backup;
- xz;
- metadata;
- `quick_check`.

Риски:

- нет retention-политики;
- backup на тот же диск;
- нет offsite-копии;
- backup во время scan создаёт нагрузку;
- нет автоматической проверки restore после backup.

Оценка: **green/yellow**.

### S9. Restore

Supervisor:

```text
stop application worker
restore_from_backup
restart application worker
```

Критические проблемы:

- sidecars (`auth`, `scan_events`, `scan_commands`, lock) не входят
  в backup и остаются;
- scan-worker/дочерние процессы не обязательно остановлены;
- restore может упасть из-за открытой БД;
- после restore нет автоматической проверки schema/counts/search;
- пользовательские сессии/очереди могут быть stale.

Оценка: **red**.

### S10. Corruption / migration failure

Есть recovery-режим, но:

- нет автоматического backup перед миграцией;
- нет rollback;
- sidecars могут мешать;
- нет формального runbook.

Оценка: **yellow/red**.

### S11. Scan lifecycle

Работает:

- primary scan;
- secondary;
- queue mode;
- progress/ETA;
- warnings;
- errors.

Недостатки:

- secondary progress внутри relations/native слабый;
- статус API/метрики не всегда полны;
- при смене настроек worker может работать по старым значениям;
- остановка не гарантирует завершение дерева процессов.

Оценка: **yellow**.

### S12. Crash / auto-restart

Supervisor перезапускает application worker.

Не покрыто:

- падение самого supervisor;
- падение scan-worker;
- зависший worker без exception;
- системный reboot/autostart;
- накопление старых процессов.

Оценка: **yellow**.

### S13. Multi-instance

Риски:

- два supervisor на одном порту;
- два worker с одной БД;
- leader lease может не защитить все операции;
- scan commands/event sidecars общие.

Оценка: **red/yellow** — нужна явная защита одного экземпляра.

### S14. Диск/логи

- нет контроля свободного места;
- нет retention backup;
- ротация логов ограничена;
- при заполнении диска SQLite/backup падают.

Оценка: **yellow**.

### S15. Сеть/безопасность

- auth есть;
- TLS нет;
- cookie по HTTP;
- firewall/port не настраивается автоматически;
- auto-login по IP.

Для внутренней сети — допустимо; для промышленного контура —
нужен reverse proxy/TLS.

## 4. Матрица готовности

| Сценарий | Готовность | Что нужно |
|---|---|---|
| First run | yellow | preflight/installer |
| Normal restart | green/yellow | full process check |
| Update program | red | versioned deploy/rollback |
| Update deps | red | runtime venv/lock |
| Change DB path | yellow/red | stop/move/validate |
| Change log path | yellow | restart |
| Change RD/modules/TQR | yellow | restart + validate |
| Backup | green/yellow | retention/offsite |
| Restore | red | full stop + sidecars |
| Corruption | yellow/red | backup/rollback |
| Scan | yellow | secondary progress |
| Crash/autorestart | yellow | supervisor watchdog |
| Multi-instance | red/yellow | instance lock |
| Disk/logs | yellow | monitoring |
| TLS/firewall | red | reverse proxy |

## 5. Промышленная готовность

### Что уже production-grade

- SQLite/FTS5;
- supervisor maintenance;
- backup API;
- structured logging;
- auth;
- tests/benchmarks;
- deterministic scan pipeline.

### Что блокирует production

1. Нет обновления с версионированием и rollback.
2. Restore не управляет полным деревом процессов и sidecars.
3. Смена путей не оркестрирована.
4. Нет service/watchdog для supervisor.
5. Нет retention/offsite backup.
6. Нет единой схемы config/валидации.
7. Нет TLS/firewall автоматизации.

## 6. Минимальный production-runbook

### Обновление

```text
stop
DDS backup
copy release to versions/<version>
update runtime venv
start
verify /healthz, /api/index/status, search
rollback on failure
```

### Restore

```text
stop
kill process tree
backup current
remove DB + sidecars
restore main DB
start
verify schema/counts/search
```

### Смена путей

```text
stop
move DB and backups
edit config
start
verify
```

## 7. Итог

**Сейчас:**

- DDS можно использовать в пилотном режиме;
- обязательны ручные backup/restore/update;
- нельзя назвать систему промышленной без runbook.

**Оценка:** 3–4/10 для промышленной эксплуатации,
7/10 для функционального пилота.

**Критический путь:** обновление/rollback, restore sidecars,
полный stop, оркестрация смены путей, service/watchdog.
