# Этап 2. Lifecycle, instance lock и дерево процессов

Дата: 2026-11-23

## 1. Цель

Закрыть эксплуатационный слой:

- один экземпляр DDS на одну БД;
- управляемое дерево процессов;
- graceful shutdown;
- корректный порядок остановки scan-worker/БД;
- защита от «второго экземпляра»;
- шаблоны autostart;
- тесты жизненного цикла.

## 2. Instance lock

### Реализация

`dds_web/bootstrap/leader_lease.py`:

- POSIX — `fcntl.flock`;
- Windows — `msvcrt.locking`;
- если backend недоступен — lock **не считается полученным**
  (раньше ошибочно возвращался `True`);
- `InstanceLock` — отдельный тип для экземпляра DDS.

`run.py`:

```text
<db_path>.instance.lock
```

берётся после preflight и до supervisor/uvicorn.

`--worker` и `--validate-config` lock не берут.

### Реальная проверка

Запущен DDS:

```text
supervisor pid=2
worker pid=5
```

Второй запуск с тем же config:

```text
Ошибка: DDS уже запущен
(блокировка .../dds_database_restored_20261120_0208.db.instance.lock)
exit=1
```

После остановки первого экземпляра второй запуск прошёл успешно.

## 3. Дерево процессов

Новый модуль:

```text
dds_web/bootstrap/process_control.py
```

- POSIX: отдельная session/process group + `killpg`;
- Windows: `CREATE_NEW_PROCESS_GROUP` + `taskkill /T`;
- мягкий сигнал → таймаут → принудительное завершение.

Supervisor запускает application worker в отдельной группе.
ScanWorkerSupervisor запускает scan-worker в отдельной группе.

Тест:

```text
test_terminate_process_tree_kills_grandchild
```

проверяет, что завершается не только worker, но и его дочерний
процесс.

## 4. Graceful shutdown

`shutdown_runtime` исправлен:

раньше `scan_worker_supervisor.stop()` вызывался **после**
закрытия БД. Теперь порядок:

```text
cancel scan
wait/cancel scan task
stop scan-worker supervisor
stop modules
clear caches
close process runner
close executors
close DB
...
```

Это устраняет ситуацию, когда scan-worker ещё держит БД,
а основной процесс уже закрывает соединение.

Тест порядка обновлён и включает `scan-worker-stop`.

## 5. Supervisor

- application worker запускается в отдельной группе;
- stop worker завершает всё дерево;
- сохранён auto-restart worker;
- добавлена обработка `SIGBREAK` (если доступна);
- instance lock защищает от двух supervisor.

## 6. Autostart

Добавлены шаблоны:

```text
deploy/systemd/dds.service
deploy/windows/dds-service.xml
```

Документация:

```text
docs/lifecycle.md
```

Для Linux:

```bash
sudo cp deploy/systemd/dds.service /etc/systemd/system/dds.service
sudo systemctl daemon-reload
sudo systemctl enable --now dds
```

`KillMode=control-group` останавливает всё дерево.

Для Windows:

- WinSW/service template;
- Task Scheduler как допустимый pilot-вариант;
- сервисная учётка должна иметь права на `dds_base`,
  `dds_logs` и RD.

## 7. Тесты

Добавлены:

```text
test_process_control.py
test_instance_lock.py
test_supervisor_stops_child (обновлён)
test_shutdown_runtime_stops_in_order (обновлён)
```

Результат:

```text
unit/API .................................. 975 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 194 files, strict
```

## 8. Реальная проверка на Linux

```text
RD                    смонтирован
config preflight      OK
DDS_BUILD_HASH        phase2-lifecycle-2026-11-23
startup               29,2 с
/healthz              200 ready
state                 fully_indexed
documents             41 395
duplicates            2 951
search_available      true
```

Проверено:

- запуск из другого cwd;
- второй экземпляр блокируется;
- после остановки lock освобождается;
- повторный запуск проходит;
- scan-worker не мешает закрытию БД;
- health/index после перезапуска корректны.

## 9. Ограничения

- Windows-ветки `msvcrt`/`taskkill` не могут быть исполнены
  в текущей Linux-среде; они покрыты кодом и документацией,
  но требуют Windows-smoke перед production.
- Шаблоны systemd/WinSW не устанавливались автоматически —
  это deployment-артефакты.
- Render-worker не включён в supervisor; он остаётся отдельным
  процессом (этап 5/6).

## 10. Готовность к этапу 3

Этап 2 закрыт:

- instance lock работает и проверен реально;
- дерево процессов завершается;
- shutdown порядок исправлен;
- scan-worker останавливается до БД;
- autostart-шаблоны и документация есть;
- тесты расширены.

**К этапу 3 (backup/restore hardening) можно переходить.**
