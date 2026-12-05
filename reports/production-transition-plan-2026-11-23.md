# План перехода DDS к production

Дата: 2026-11-23

Исходная точка:

```text
documents                 41 395
DB size                   ~3,0 ГБ
backup                    ~332 МБ, xz
primary scan              28 мин 51 с
secondary scan            4 мин 52 с
backup creation           ~9 мин 46 с
unit/API                  953 passed, 1 skipped
smoke                     41 passed
```

Текущая оценка готовности: **3–4/10**.
Цель плана — не «добавить функций», а превратить работающий
пилот в управляемую систему с предсказуемыми обновлениями,
backup, restore и сопровождением.

## 1. Принципы

1. **Сначала эксплуатационный слой, потом новые функции.**
2. Любая миграция схемы — только после backup.
3. Обновление и restore — только в режиме остановленного сервиса.
4. Релизы — версионированные, неизменяемые, с rollback.
5. Данные (`dds_base`), логи (`dds_logs`) и код разделены.
6. Все пути и параметры — из config, без правки кода.
7. Каждый этап заканчивается проверяемым gate.
8. Никаких «горячих» замен файлов и БД.
9. Один экземпляр DDS на одну БД.
10. Runbook важнее памяти конкретного разработчика.

## 2. Целевые параметры production

До начала работ зафиксировать:

| Параметр | Пример |
|---|---|
| Документов | до 50 000 |
| Пользователей | 5–20 |
| Доступность | 99,5 % в рабочие часы |
| RPO | ≤ 24 ч |
| RTO | ≤ 30 мин |
| Окно обслуживания | ночь/выходные |
| Платформа | согласованный сервер + ОС |
| Срок хранения backup | 30–90 дней |
| Внешняя копия | отдельный диск/сервер |

Без этих цифр нельзя считать систему «готовой»: у production
должны быть измеримые критерии.

## 3. Общий график

| Этап | Длительность | Результат |
|---|---:|---|
| 0. Baseline и решения | 1–2 дня | зафиксированы требования |
| 1. Config и пути | 3–5 дней | конфиг как контракт |
| 2. Lifecycle | 1–2 недели | stop/start/lock/service |
| 3. Backup/restore | 1–2 недели | проверенный DR |
| 4. Update/rollback | 1–2 недели | безопасные релизы |
| 5. Scan/performance | 1–2 недели | устойчивый скан |
| 6. Security/network | 1 неделя | TLS/firewall |
| 7. Observability | 1 неделя | алерты и метрики |
| 8. Acceptance/DR | 2–3 недели | доказанная готовность |
| 9. Cutover/hypercare | 1 + 2 недели | production |

Ориентир: **8–12 недель** для одного инженера с частичной
занятостью; 6–8 недель для минимального production-контура
(этапы 0–5, 7, 8).

## 4. Этап 0. Baseline и freeze

### Задачи

- Заморозить новые функции.
- Зафиксировать целевую платформу и железо.
- Зафиксировать SLA/RPO/RTO.
- Снять baseline:
  - размер БД;
  - scan/backup/restore timings;
  - memory/CPU;
  - ошибки;
  - время старта.
- Составить реестр рисков.
- Согласовать окно обслуживания.
- Определить ответственного за production.

### Deliverables

```text
production-requirements.md
risk-register.md
baseline-metrics.json
maintenance-window.md
```

### Gate 0

- требования подписаны;
- baseline сохранён;
- новые функции не мержатся;
- определён target deployment.

## 5. Этап 1. Конфигурация и пути

### Цель

Сделать `config.json` единственным контрактом запуска.

### Задачи

1. Ввести **схему конфигурации**:
   ```text
   config_version
   runtime.profile
   dds.db_path
   dds.log_directory
   dds.rd_directory
   dds.modules_directory
   dds.tqr_registry_path
   dds.host/port
   auth.*
   modules.*
   runtime.workers
   runtime.timeouts
   ```
2. Все относительные пути разрешать:
   - относительно каталога `config.json`;
   - либо требовать absolute path.
3. Добавить preflight-проверку:
   - config JSON валиден;
   - каталоги существуют/создаются;
   - права на запись;
   - RD доступен;
   - DB открывается;
   - свободное место.
4. Убрать зависимость от текущего working directory.
5. Перенести оставшиеся hardcoded-параметры в config
   или явно пометить их как compile-time.
6. Добавить `config validate` CLI.
7. Не менять поведение без необходимости.

### Deliverables

```text
config schema
config validator
preflight report
migration notes
```

### Gate 1

- запуск из произвольного cwd;
- неверный config даёт понятную ошибку, а не traceback;
- смена `db_path`/`log_directory` валидируется;
- ни один путь не зависит от cwd.

## 6. Этап 2. Lifecycle и процессы

### Цель

Управляемый запуск/остановка/restart и защита от второго экземпляра.

### Задачи

1. Единый instance lock:
   - один DDS на одну БД;
   - lock снимается при падении.
2. Управление деревом процессов:
   - application worker;
   - scan-worker;
   - extraction workers;
   - render-worker.
3. Graceful shutdown:
   - остановка scan;
   - flush;
   - закрытие БД;
   - таймаут;
   - принудительное завершение.
4. `stop` не должен оставлять sidecar/lock/child.
5. Supervisor watchdog:
   - restart worker;
   - restart supervisor/service.
6. Autostart:
   - системный сервис или эквивалент;
   - рабочий каталог;
   - сервисная учётка;
   - права на `dds_base`, `dds_logs`, RD.
7. Команды/скрипты:
   ```text
   dds start
   dds stop
   dds restart
   dds status
   ```
8. Startup timeout и maintenance-страница при ошибке.

### Deliverables

```text
lifecycle service
stop/start scripts
instance lock
process-tree control
```

### Gate 2

- после restart нет orphan-процессов;
- второй экземпляр не стартует;
- после reboot DDS поднимается;
- остановка не оставляет lock/WAL;
- scan отменяется корректно.

## 7. Этап 3. Backup и restore

### Цель

Гарантированный RPO/RTO и проверенное восстановление.

### Задачи

1. Backup:
   - только штатной функцией;
   - metadata;
   - checksum;
   - retention (daily/weekly/monthly);
   - внешняя копия;
   - запрет backup в тот же каталог как единственную копию.
2. Restore:
   - полный stop;
   - backup текущей БД;
   - замена основной БД;
   - обработка sidecars:
     ```text
     auth.sqlite
     scan_events.sqlite
     scan_commands.sqlite
     leader.lock
     ```
   - проверка schema;
   - `quick_check`;
   - `foreign_key_check`;
   - counts;
   - поиск;
   - post-restore health.
3. Очистка stale queues после restore.
4. Ротация и удаление старых backup.
5. Проверка свободного места до backup.

### Deliverables

```text
backup policy
restore runbook
restore verification script
DR rehearsal report
```

### Gate 3

- restore на чистую машину;
- restore из повреждённого backup отклоняется;
- restore не оставляет старых sidecar;
- counts/schema/search совпадают;
- RTO измерен и укладывается в цель.

## 8. Этап 4. Обновление и rollback

### Цель

Безопасное обновление без ручной импровизации.

### Задачи

1. Версионированные релизы:
   ```text
   releases/1.2.0/
   current -> releases/1.2.0
   ```
2. Неизменяемый артефакт:
   - код;
   - runtime requirements;
   - checksum;
   - release notes.
3. Отдельный runtime venv.
4. Pre-update:
   - stop;
   - backup DB;
   - backup config.
5. Update:
   - распаковать релиз;
   - переключить `current`;
   - миграция схемы;
   - start.
6. Post-update:
   - health;
   - schema;
   - counts;
   - search;
   - scan smoke.
7. Rollback:
   - остановить;
   - вернуть previous;
   - восстановить DB backup;
   - start.
8. Dry-run обновления на копии БД.

### Deliverables

```text
release pipeline
update script
rollback script
release checklist
```

### Gate 4

- обновление N → N+1 на копии;
- ошибка обновления откатывается;
- миграция не запускается без backup;
- версия и schema видны в UI/логах;
- rollback укладывается в окно.

## 9. Этап 5. Scan, производительность, устойчивость

### Задачи

1. Secondary progress:
   - relations;
   - native files;
   - проценты/ETA.
2. Adaptive workers:
   - CPU/RAM;
   - профили `lite`/`managed`/`server`.
3. Restart во время scan:
   - resume или корректный abort;
   - без duplicate writes.
4. Ошибки:
   - corrupt PDF;
   - encrypted;
   - long path;
   - permission denied.
5. Load test:
   - 50k PDF;
   - memory;
   - duration;
   - DB size.
6. Ограничения:
   - max document size/pages;
   - disk full;
   - queue overflow.

### Deliverables

```text
capacity report
scan runbook
performance baseline
```

### Gate 5

- полный скан 50k без ошибок;
- restart в середине не ломает БД;
- ETA/прогресс secondary информативны;
- память в пределах железа.

## 10. Этап 6. Security и сеть

### Задачи

1. TLS/reverse proxy.
2. Firewall/port.
3. Auth:
   - пароли;
   - session TTL;
   - admin actions.
4. Секреты:
   - config permissions;
   - не хранить в репозитории.
5. Аудит:
   - вход;
   - backup;
   - restore;
   - update.
6. Ограничение доступа к maintenance/action endpoints.
7. Backup encryption (по требованию).

### Gate 6

- HTTP не доступен снаружи как единственный канал;
- действия restore/update требуют admin/action token;
- секреты не в git;
- аудит включён.

## 11. Этап 7. Observability

### Задачи

1. Health/readiness.
2. Метрики:
   - scan progress/ETA;
   - DB size;
   - WAL;
   - disk free;
   - backup age;
   - error count;
   - process count.
3. Alerts:
   - disk < 10 %;
   - backup > 24 ч;
   - scan stuck;
   - worker restart loop.
4. Log rotation и retention.
5. Runbook для оператора.

### Gate 7

- алерты срабатывают на тестовых условиях;
- оператор понимает статус без чтения кода;
- логи не растут бесконтрольно.

## 12. Этап 8. Acceptance и DR

### Обязательные тесты

| № | Тест | Критерий |
|---|---|---|
| 1 | Первый запуск | health/schema/search |
| 2 | Restart | без orphan/lock |
| 3 | Update N→N+1 | успех |
| 4 | Неудачный update | rollback |
| 5 | Backup idle | файл + metadata |
| 6 | Backup во время scan | консистентность |
| 7 | Restore clean | counts/search/schema |
| 8 | Restore corrupt backup | отказ без потери текущей |
| 9 | Смена DB path | работает после restart |
| 10 | Смена log path | логи в новом месте |
| 11 | Full scan | SLA/errors=0 |
| 12 | Cancel scan | нет зависших процессов |
| 13 | Crash worker | auto-restart |
| 14 | Second instance | отказ |
| 15 | Disk full | понятная ошибка/восстановление |
| 16 | Long run | 72 ч без утечек |

### Gate 8

- все тесты пройдены;
- RPO/RTO подтверждены;
- runbook проверен другим человеком;
- известные ограничения задокументированы.

## 13. Этап 9. Cutover и hypercare

### До cutover

- backup;
- проверить rollback;
- окно обслуживания;
- уведомить пользователей;
- заморозить изменения.

### Cutover

```text
stop old
backup
deploy
migrate
start
health
search smoke
monitor
```

### Hypercare

- 2 недели усиленного мониторинга;
- ежедневная проверка backup;
- readiness к rollback;
- сбор инцидентов;
- только исправления, без новых функций.

### Критерии успеха

- 14 дней без потери данных;
- backup ежедневно;
- restore rehearsal успешен;
- нет orphan/lock;
- SLA соблюдается.

## 14. Роли

| Роль | Ответственность |
|---|---|
| Владелец продукта | SLA, приоритеты, приёмка |
| Разработчик | код, миграции, тесты |
| Ops/администратор | service, права, backup, мониторинг |
| Ответственный за данные | backup/restore rehearsal |

Один человек может совмещать роли, но не в момент cutover.

## 15. Definition of Done для production

- [ ] config-контракт и валидация
- [ ] один экземпляр и process tree
- [ ] service/autostart
- [ ] versioned update + rollback
- [ ] backup retention + offsite
- [ ] restore с sidecars и проверкой
- [ ] смена путей через runbook
- [ ] TLS/firewall
- [ ] мониторинг/алерты
- [ ] acceptance/DR
- [ ] обученный оператор
- [ ] runbook проверен

## 16. Минимальный production scope

Если сроки жёсткие, минимальный набор:

```text
Этапы 0,1,2,3,4,7,8,9
```

Без них production будет ручным и рискованным.
Этапы 5,6 можно выполнить после pilot, но до расширения
пользователей/данных.

## 17. Итог

Переход к production — это **6–12 недель** управляемой работы,
а не один релиз.

Порядок критичен:

```text
config
→ lifecycle
→ backup/restore
→ update/rollback
→ scan/performance
→ security
→ monitoring
→ acceptance
→ cutover
```

После этапов 0–4 и 8 система станет пригодной для
ограниченного production. После 5–7 — для полноценной
промышленной эксплуатации.
