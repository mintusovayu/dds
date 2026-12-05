# DDS lifecycle: запуск, остановка, autostart

## Один экземпляр

`run.py` при старте (кроме `--worker` и `--validate-config`) берёт
блокировку:

```text
<db_path>.instance.lock
```

Повторный запуск с той же БД завершается:

```text
Ошибка: DDS уже запущен
```

Блокировка снимается при завершении процесса (POSIX `flock`,
Windows `msvcrt.locking`).

## Дерево процессов

```text
supervisor
  └── application worker
        └── scan-worker
              └── extraction workers
```

Supervisor запускает application worker в отдельной группе процессов.
Остановка отправляет мягкий сигнал, ждёт до 15 с, затем завершает
группу принудительно. Scan-worker supervisor делает то же для
scan-worker.

## Graceful shutdown

1. Остановка приёма scan-команд.
2. Отмена/ожидание scan.
3. Остановка scan-worker.
4. Остановка модулей.
5. Закрытие process runner и пулов.
6. Закрытие БД, event bus и логов.

`shutdown_runtime` останавливает scan-worker **до** закрытия БД.

## Сигналы

Supervisor обрабатывает `SIGINT`, `SIGTERM` и, если доступен,
`SIGBREAK`. Остановка выполняется в отдельном потоке, чтобы не
блокировать `serve_forever`.

## Autostart

### Linux / systemd

Шаблон:

```text
deploy/systemd/dds.service
```

Установка:

```bash
sudo cp deploy/systemd/dds.service /etc/systemd/system/dds.service
sudo systemctl daemon-reload
sudo systemctl enable --now dds
```

Сервис использует `KillMode=control-group`, поэтому останавливает
всё дерево процессов.

### Windows / WinSW

Шаблон:

```text
deploy/windows/dds-service.xml
```

Требуется WinSW и сервисная учётка с правами на:

```text
C:\DDS\dds_base
C:\DDS\dds_logs
RD-каталог
```

`stoptimeout` и `onfailure` задают graceful stop и перезапуск.

### Windows / Task Scheduler

Для пилота допустим Task Scheduler:

```text
Триггер: At startup
Действие: C:\DDS\.venv\Scripts\python.exe
Аргументы: C:\DDS\run.py --config C:\DDS\config.json
Рабочий каталог: C:\DDS
```

Для production предпочтителен Windows Service: Task Scheduler
не даёт такого же контроля дерева процессов.

## Проверка

```bash
python run.py --validate-config --config config.json
python run.py --config config.json
curl http://127.0.0.1:8000/healthz
```

Остановка:

```bash
kill -TERM <supervisor-pid>
```

Supervisor должен остановить worker, scan-worker и освободить
instance lock.
