# DDS на Windows Server + RDP: сценарии и готовность к production

Дата: 2026-11-23
Текущая среда разработки: Linux
Целевая среда: Windows Server, доступ разработчика по RDP
Текущие пути: `dds_base/`, `dds_logs/`

## 1. Краткий вывод

DDS **функционально готов** как однопользовательское приложение:
поиск, FTS, сканирование, backup/restore, supervisor UI и тесты
работают.

Но для **промышленной эксплуатации на Windows Server** текущая
конфигурация **не готова**. Основные причины:

1. Нет Windows Service / автозапуска, независимого от RDP-сессии.
2. Обновление файлов, backup и restore не имеют единого
   остановленного процесса; на Windows файлы БД и `.venv` блокируются.
3. Supervisor при restore останавливает только application worker,
   но не весь дерево процессов (scan-worker, render-worker).
4. Leader lease на Windows не работает (`fcntl` отсутствует;
   текущий fallback считает лидером любой процесс).
5. Render-worker использует Unix socket — на Windows не работает.
6. Пути, права, firewall и длинные имена не документированы и
   не проверены на Windows.
7. Нет Windows CI/VM-тестов и нет runbook обновления/отката.

**Оценка:**

| Сценарий | Готовность |
|---|---|
| Локальная разработка | 8/10 |
| Один пользователь, ручной запуск через RDP | 5/10 |
| Windows Server, unattended service | **2/10 — не готово** |
| Регулярные обновления и restore | **3/10 — требует регламента** |
| Промышленная эксплуатация | **не готова** |

## 2. Текущая архитектура запуска

```text
run.py
  → supervisor :8000
       → application worker 127.0.0.1:<port>
            → scan-worker (subprocess)
            → thread/process extraction workers
            → optional render-worker (Unix socket)
```

Плюсы:

- внешний порт открывается до готовности БД;
- maintenance UI;
- auto-restart application worker;
- backup/restore actions;
- логи в `dds_logs/`;
- БД/backup в `dds_base/`.

Ограничения для Windows:

- нет Windows service integration;
- supervisor рассчитан на console/session;
- Unix socket;
- `fcntl` leader lock;
- process tree не управляется Job Object.

## 3. Сценарии

### S1. Первый запуск на Windows Server

Текущий порядок:

```powershell
cd C:\DDS
.\.venv\Scripts\python.exe run.py --config C:\DDS\config.json
```

Проблемы:

- если `--config` не абсолютный, путь зависит от текущего каталога;
- Windows Service часто стартует из `C:\Windows\System32`;
- `.venv` и `dds_base` должны быть доступны сервисной учётке;
- нет проверки прав на `dds_base/`, `dds_logs/`, `rd_directory`.

Оценка: **yellow**. Нужен абсолютный config path и рабочий каталог.

### S2. Запуск через RDP и отключение RDP

Сценарий:

1. Разработчик подключается по RDP.
2. Открывает PowerShell, запускает `run.py`.
3. Отключает RDP-клиент (не logoff).
4. Позже переподключается.

Риски:

- при **disconnect** процесс обычно продолжает работать;
- при **logoff**/завершении сеанса процесс завершается;
- закрытие консоли может отправить CTRL_CLOSE_EVENT;
- нет Windows Service, который переживёт сеанс;
- supervisor не является службой.

Вывод: **нельзя считать RDP-сессию production-хостингом**.
Нужен Windows Service (NSSM/WinSW/PyWin32) или Scheduled Task
«At startup» под сервисной учёткой.

### S3. Обновление файлов программы

Текущий порядок отсутствует.

Правильный порядок:

```text
1. Остановить DDS Service.
2. Создать backup БД штатным DDS backup.
3. Сохранить config.json и .env/секреты.
4. Развернуть новую версию в отдельный versioned каталог.
5. Обновить .venv (pip install).
6. Запустить DDS.
7. Проверить /healthz, /api/index/status, поиск.
8. При ошибке — вернуть предыдущий каталог и backup.
```

Риски текущего подхода:

- запущенный Python блокирует `.venv\Scripts\python.exe` и DLL;
- замена `.py`/`.pyc` под работающим процессом даёт mixed version;
- миграция БД выполняется при старте, без отдельного окна и backup;
- нет версии приложения в UI до запуска;
- нет rollback.

Оценка: **red** без runbook/service.

### S4. Обновление зависимостей

Нужно:

- отдельный venv на версию;
- `pip install -r requirements.txt` при остановленном сервисе;
- проверка `python -c "import pymupdf"`;
- фиксация lock-файла зависимостей;
- откат venv.

Сейчас зависимости ставятся в общий `.venv`, версия не фиксируется
в runtime-артефакте.

### S5. Изменение папки БД

Через UI:

```text
Настройки → Система → Путь к файлу БД
```

Сейчас:

- config обновляется;
- требуется перезапуск;
- старую БД никто не копирует и не удаляет;
- backup-путь вычисляется от нового пути;
- работающий scan-worker продолжает использовать старую БД.

На Windows:

- нельзя перемещать/удалять открытый `.db` и `-wal/-shm`;
- нужен полный stop service;
- права сервисной учётки на новый каталог;
- нужно перенести backup-каталог.

Оценка: **yellow**, требует ручного runbook.

### S6. Изменение папки логов

Через UI:

```text
Настройки → Система → Папка для логов
```

Сейчас:

- создаётся каталог;
- проверяется запись;
- `log_directory` сохраняется;
- требуется перезапуск.

Риски:

- supervisor пишет свой лог в `dds_logs/dds-supervisor-worker.log`;
- старые логи не переносятся;
- `DDS_LOG_FILE` env override имеет приоритет и может игнорировать config;
- Windows antivirus может блокировать ротацию.

Оценка: **yellow**, работает после restart.

### S7. Backup

Штатно:

```text
supervisor → POST /api/bootstrap/backup
или Настройки → База данных → «Создать сжатый backup»
```

Плюсы:

- SQLite backup API;
- xz;
- проверка `quick_check`;
- metadata JSON.

Риски Windows:

- backup в тот же диск — не защищает от отказа диска;
- при активном scan backup консистентен, но нагрузка/IO;
- нужен свободный диск (source + temp + xz);
- backup-файл может быть заблокирован antivirus;
- нет retention/ротации.

Оценка: **green/yellow**, работает, но нужна политика хранения
и внешняя копия.

### S8. Restore

Штатно:

```text
supervisor restore action:
  stop application worker
  restore_from_backup()
  restart application worker
```

Критический Windows-риск:

- supervisor останавливает **application worker**, но не обязательно
  его дочерние процессы (scan-worker, extraction workers);
- на Windows открытый `.db`/`-wal`/`-shm` нельзя заменить;
- `restore_from_backup` может упасть с PermissionError;
- sidecar-файлы (`auth`, `scan_events`, `scan_commands`, `leader.lock`)
  не входят в backup и остаются от старой БД;
- после restore возможны stale scan commands/events.

Правильный Windows-порядок:

```text
stop Windows Service
stop/kill process tree (Job Object)
backup current DB
delete/rename DB + -wal + -shm + scan/event/auth sidecars
restore main DB
restore/clean sidecars
start service
verify integrity, schema, counts, search
```

Оценка: **red** для unattended restore; ручной restore возможен
после полного остановленного сервиса.

### S9. Восстановление после corruption

Сценарии:

- `PRAGMA quick_check` fail;
- startup recovery mode;
- restore from backup.

Нужно:

- автоматический backup перед restore;
- возможность выбрать backup;
- сохранить повреждённый оригинал;
- очистить sidecars;
- проверить schema version;
- запустить maintenance UI при ошибке.

Сейчас recovery-режим есть, но Windows-блокировки и sidecars
не покрыты.

### S10. Два экземпляра DDS

Риски:

- `FileLeaderLease` на Windows: `fcntl=None` → **любой процесс
  считается лидером**;
- два экземпляра могут одновременно писать в БД;
- port 8000 collision;
- scan-worker каждого экземпляра.

Оценка: **red**. Нужен Windows named mutex / `msvcrt.locking`.

### S11. Render worker

`render_worker.py` использует:

```python
asyncio.start_unix_server(...)
```

`unix_render_client.py` использует:

```python
asyncio.open_unix_connection(...)
```

На Windows Unix domain sockets не гарантированы.
Сейчас приложение без `DDS_RENDER_SOCKET` рендерит in-process,
но если оператор включит socket — preview сломается.

Оценка: **yellow/red** в зависимости от конфигурации.

### S12. Сканирование

Плюсы:

- Windows `spawn` уже выбран в `ProcessTaskRunner`;
- scan-worker subprocess;
- auto-restart;
- 44k PDF проходят.

Риски:

- длинные пути >260 (в БД встречаются до **327** символов);
- права на RD/UNC;
- антивирус;
- `terminate()` на Windows не убивает дерево процессов;
- scan-worker может остаться после падения web-процесса.

Оценка: **yellow**.

### S13. RDP + browser

Разработчик может открыть:

```text
http://<server-ip>:8000/
```

Риски:

- Windows Firewall должен разрешить 8000;
- auth/auto-login по IP;
- HTTP без TLS;
- если app запущен в RDP-сессии, доступ зависит от сессии;
- при logoff сервер становится недоступен.

Оценка: **yellow**, нужен service + firewall rule.

### S14. Конфигурация

Сейчас `config.json` содержит:

```text
dds.db_path
dds.log_directory
dds.log_level
dds.rd_directory
dds.modules_directory
dds.tqr_registry_path
dds.host / dds.port
auth.*
modules.*
```

Но часть параметров остаётся в `dds_core/domain/config.py`:

```text
SCAN_EXTRACT_WORKERS
SCAN_HASH_WORKERS
SCAN_COMMIT_INTERVAL
MAX_DOCUMENT_SIZE_MB
OPERATION_TIMEOUTS
RENDER_*
```

Правило «все настройки в config» **сейчас не выполнено**.
Нужна схема конфигурации с валидацией и значениями по умолчанию.

Риски:

- неверный `host/port` не диагностируется до запуска;
- относительные пути зависят от cwd;
- неверный `log_directory` ломает логирование;
- `DDS_LOG_FILE` override может перекрыть config;
- редактирование вручную может оставить невалидный JSON.

Оценка: **yellow**.

### S15. Длинные пути Windows

В текущей БД:

```text
max length(file_path) = 327
min length(file_path) = 17
```

Windows default `MAX_PATH=260`. Без LongPathsEnabled или `\\?\`
часть документов не откроется.

Оценка: **red** для конкретного RD.

### S16. Firewall/TLS

- порт 8000 не открывается автоматически;
- TLS нет;
- cookie-сессии передаются по HTTP;
- для LAN допустимо, для промышленного контура — нужен reverse proxy/TLS.

## 4. Матрица готовности

| № | Сценарий | Сейчас | Production |
|---|---|---|---|
| 1 | Первый запуск | yellow | нужен installer/service |
| 2 | RDP disconnect | yellow | service |
| 3 | Обновление файлов | red | runbook + stop service |
| 4 | Обновление зависимостей | red | versioned venv |
| 5 | Смена папки БД | yellow | stop + move + restart |
| 6 | Смена папки логов | yellow | restart |
| 7 | Backup | green/yellow | retention + offsite |
| 8 | Restore | red | stop process tree + sidecars |
| 9 | Corruption recovery | yellow | runbook |
| 10 | Два экземпляра | red | Windows lock |
| 11 | Render worker | yellow | disable/TCP on Windows |
| 12 | Scan | yellow | long paths/permissions |
| 13 | RDP + browser | yellow | service + firewall |
| 14 | Config | yellow | schema/validation |
| 15 | Long paths | red | LongPathsEnabled/UNC |
| 16 | TLS/firewall | red | reverse proxy/firewall |

## 5. Что сделать до production

### P0 — блокеры

1. **Windows Service** (NSSM/WinSW) + сервисная учётка.
2. **Job Object / process tree kill** для supervisor, scan-worker
   и render-worker.
3. **Restore runbook**: полный stop, backup, sidecars, restore,
   start, verify.
4. **Windows leader lock** (msvcrt/ named mutex).
5. **Long paths** (`LongPathsEnabled` или `\\?\`) и UNC-пути.
6. **Windows CI/VM smoke**: запуск, RDP disconnect, update,
   backup, restore, file replacement.
7. **Единая конфигурация** с валидацией.

### P1

1. Render worker: Windows TCP или явно отключить Unix socket.
2. Windows Firewall rule / reverse proxy TLS.
3. Retention backup и offsite copy.
4. Update procedure с версионированными каталогами и rollback.
5. Disk space monitoring.

### P2

1. Config schema в UI.
2. Health/metrics endpoint для service monitoring.
3. Windows Event Log integration.
4. Automatic startup recovery checks.

## 6. Рекомендуемая production-схема

```text
Windows Service (NSSM/WinSW)
  WorkingDirectory C:\DDS
  Account: DDS_SERVICE
  Start: automatic
  Restart: on failure
       ↓
  python run.py --config C:\DDS\config.json
       ↓
  dds_base/   (DB, backups)
  dds_logs/   (all logs)
  C:\RD\      (UNC/local, service account ACL)
```

Обновление:

```text
service stop
DDS backup
copy release to C:\DDS\releases\<version>
pip install into versioned venv
switch junction/current
service start
health/index/search verify
rollback on failure
```

Restore:

```text
service stop
kill process tree
backup current
remove DB + sidecars
restore main DB
start
verify
```

## 7. Итоговая оценка

- **Как локальный инструмент:** готов.
- **Как один пользователь через RDP, вручную:** условно готов,
  но зависит от сессии и дисциплины.
- **Как промышленный Windows Server:** **не готов**.
- **Что критично:** service, process tree, restore sidecars,
  Windows lock, Unix render socket, long paths, обновление/rollback.
- **После P0:** можно выходить в ограниченный production-pilot.
- **После P1/P2:** можно считать промышленной эксплуатацией.
