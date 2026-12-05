# DDS: полный анализ сценариев и готовности к промышленной эксплуатации

Дата: 2026-11-23

## 1. Итоговая оценка

| Область | Оценка |
|---|---:|
| Пользовательские сценарии | 8/10 |
| Административные сценарии | 7/10 |
| Эксплуатация и lifecycle | 7/10 |
| Backup/restore/DR | 7/10 |
| Security | 7/10 |
| Observability | 6/10 |
| Масштаб/нагрузка | 5/10 |
| Платформенная готовность | 4/10 |
| **Промышленная готовность в целом** | **5–6/10** |

**Решение:**

- **Conditional Go** для контролируемого пилота;
- **No-Go** для необслуживаемого 24/7 production
  без закрытия оставшихся P0-пунктов.

Причина: функциональное ядро и пользовательские сценарии
проработаны хорошо, но production-контур ещё зависит от
ручных процедур, внешнего service manager, не проведённых
50k/72h-тестов и платформенного smoke.

## 2. Текущая фактическая база

```text
documents          41 395
FTS pages          128 402
TQR entries        219
DB size            ~3,0 ГБ
full scan          28 мин 51 с
secondary scan     4 мин 52 с
backup 3 ГБ        ~10 мин 8 с
restore            < 1 мин до health ready
backup checksum    SHA-256
schema             16
```

Тесты:

```text
unit/API .................................. 1009 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

## 3. Пользовательские сценарии

### U1. Вход по логину/паролю

Работает:

- форма `/login`;
- cookie `HttpOnly`, `SameSite=Lax`, `Secure` при HTTPS;
- PBKDF2-хеши;
- rate limit 5 попыток / 15 минут;
- logout;
- смена пароля через `/api/auth/change-password`.

Риски:

- rate limiter in-memory, single-worker;
- нет MFA;
- нет UI управления пользователями (создание/блокировка —
  через config/env);
- нет журнала входов в UI (только events/logs).

Оценка: **yellow/green**.

### U2. Автологин по IP

Работает:

- IP-карта;
- opt-out cookie;
- trusted proxies для `X-Forwarded-For`;
- аудит события.

Риски:

- ошибка `trusted_proxies` ломает определение IP;
- auto-login — опасная функция для общих сетей;
- нет UI-индикатора «вход автоматический» кроме роли/сессии.

Оценка: **yellow**.

### U3. Поиск

Работает:

- FTS5 + BM25;
- пустой запрос;
- фильтры object/discipline/type/file name/path;
- TQR/AS/FD;
- подсветка терминов сервером;
- пагинация;
- кеш.

Риски:

- PDF без текстового слоя (5 332 документа) не ищутся
  по содержимому;
- OCR не реализован;
- поиск по аннотациям сознательно отключён;
- качество зависит от имени файла/метаданных.

Оценка: **yellow/green** для текущего корпуса.

### U4. Просмотр документа

Работает:

- карточка;
- рендер страниц;
- thumbnails;
- highlights;
- native-файл;
- download.

Риски:

- preview/PDF рендер зависит от PyMuPDF;
- vector-only/image-only PDF не имеют текстовой подсветки;
- длинные пути/ACL Windows не проверены;
- нет полноценного OCR.

Оценка: **yellow**.

### U5. Комплекты документов

Работает:

- ZIP последних ревизий;
- merged PDF;
- native-ссылки;
- TQR-связи.

Риски:

- большие комплекты могут потреблять CPU/RAM;
- нет квоты/лимита на размер архива;
- Windows long paths.

Оценка: **yellow**.

### U6. Ошибки и пустые результаты

Работает:

- 404 документ;
- 403 path traversal;
- пустой поиск;
- сообщения UI.

Риски:

- ошибки рендера/парсинга могут показываться техническим текстом;
- нет централизованного пользовательского каталога ошибок.

Оценка: **green/yellow**.

## 4. Административные сценарии

### A1. Первый запуск и config

Работает:

- `config_version`;
- preflight путей;
- валидация;
- относительные пути от config.json;
- `--validate-config`;
- `dds_base`/`dds_logs`.

Риски:

- нет installer;
- нет автоматического создания сервиса;
- не все advanced-константы в config;
- ошибка config может остановить запуск (это правильно,
  но требует Ops).

Оценка: **yellow**.

### A2. Изменение настроек

Работает:

- RD, DB path, log dir, TQR path;
- проверка путей;
- предупреждение о restart.

Риски:

- DB path не переносит старую БД;
- log dir не переносит старые логи;
- scan-worker использует старые настройки до restart;
- нет автоматического restart.

Оценка: **yellow**.

### A3. Управление пользователями

Работает:

- пользователи из config/env;
- смена пароля;
- роли admin/user.

Не работает как industrial-сценарий:

- нет UI создания/блокировки пользователей;
- нет аудита действий пользователей;
- нет MFA;
- нет сброса пароля администратором.

Оценка: **red/yellow** для production.

### A4. Сканирование

Работает:

- start/cancel;
- primary/secondary;
- status/ETA;
- errors;
- TQR/metadata;
- adaptive workers.

Критический риск:

- `/api/scan/start` и `/api/scan/cancel` требуют только
  авторизации, не admin. Обычный user может запустить
  тяжёлый scan или отменить чужой.
- Нет UI-подтверждения/лимита на запуск scan.
- 50k load test не выполнен.
- Long paths/ACL/disk-full не проверены.

Оценка: **yellow**, с P1-риском прав.

### A5. TQR

Работает:

- upload XLSX;
- импорт;
- поиск;
- карточки;
- связи.

Риски:

- файл до 100 МБ;
- импорт в scan executor;
- ошибка импорта после сохранения файла;
- нет истории импорта/аудита.

Оценка: **yellow/green**.

### A6. Backup

Работает:

- supervisor action;
- xz;
- SHA-256;
- metadata;
- quick_check;
- retention (`backup_keep`);
- free-space preflight.

Риски:

- нет автоматического расписания «из коробки»;
- нет offsite;
- `.corrupt.*` и старые backup занимают место;
- backup в тот же диск.

Оценка: **yellow/green**.

### A7. Restore

Работает:

- проверка checksum;
- quick_check/FK;
- sidecars removal;
- auth preserve;
- post-restore search.

Риски:

- только maintenance/supervisor;
- при реальном restore нужен полный stop service;
- old backup без sha256 совместим, но не проверяем;
- 3 ГБ restore требует места для `.corrupt.*`;
- нет автоматического post-restore smoke в UI.

Оценка: **yellow**.

### A8. Диагностика

Работает:

- `/api/database/health`;
- `/api/diagnostics`;
- `/api/system/metrics`;
- `/api/readyz`;
- supervisor status.

Риски:

- metrics по запросу, без Prometheus;
- quick_check в metrics = `not_checked`;
- процессный count неполный;
- алерты не отправляются наружу.

Оценка: **yellow**.

## 5. Эксплуатационные сценарии

### O1. Запуск/остановка

Работает:

- supervisor;
- instance lock;
- process tree;
- graceful shutdown;
- readiness.

Риски:

- сервис/autostart — шаблоны, не установлены;
- Windows branches не проверены;
- supervisor crash не поднимается без service manager.

Оценка: **yellow**.

### O2. Обновление

Работает:

- release build/verify/stage/switch;
- backup before update;
- update/rollback tool;
- cutover preflight/dry-run/execute.

Риски:

- реальный production cutover не выполнялся;
- symlink current на Windows требует junction/privilege;
- runtime venv обновляется отдельно;
- нет установленного service stop/start.

Оценка: **yellow**.

### O3. DR

Работает:

- DDS backup/restore;
- checksum;
- sidecars;
- DR drill;
- restore rehearsal.

Риски:

- RPO зависит от внешнего cron/Task Scheduler;
- нет offsite;
- 72h soak не выполнен;
- restore RTO для 3 ГБ не зафиксирован SLA.

Оценка: **yellow**.

### O4. Security

Работает:

- security headers/CSP/HSTS;
- trusted proxies;
- login rate limit;
- admin endpoints;
- cookie flags.

Риски:

- TLS только через reverse proxy;
- CSP `unsafe-inline`;
- rate limiter single-worker;
- user может запускать scan;
- нет MFA/аудита UI.

Оценка: **yellow**.

### O5. Мониторинг

Работает:

- metrics/alerts/ready;
- logs rotation;
- hypercare/soak tools.

Риски:

- нет push/алертинга;
- нет автоматического daily job;
- process count ограничен;
- quick_check не в каждом запросе.

Оценка: **yellow**.

## 6. Критические оставшиеся риски

### P0 — блокеры полного production

1. **Права на scan**: start/cancel доступны обычному пользователю.
2. **Реальный cutover** на целевой площадке не проведён.
3. **Windows/ACL/long paths** не проверены.
4. **50k load** и **72h soak** не выполнены.
5. **Автоматическое backup-расписание** не установлено.
6. **Внешний alerting** отсутствует.
7. **Service/autostart** не установлен и не проверен.
8. **Offsite backup** отсутствует.

### P1 — важные улучшения

- UI управления пользователями;
- аудит действий администратора;
- MFA (при требовании);
- строгий CSP без unsafe-inline;
- native TLS или подтверждённый reverse proxy;
- автоматический post-restore smoke;
- лимиты на размер комплектов/архивов.

## 7. Что уже можно считать production-grade

- SQLite/FTS5 и поиск;
- backup/restore с checksum;
- release build/verify;
- instance lock;
- shutdown порядка;
- config preflight;
- security headers;
- metrics/readiness;
- DR drill;
- тестовая база.

## 8. Рекомендация

### Для пилота

Разрешить ограниченному кругу пользователей при:

- ежедневном backup;
- известном RPO;
- Ops-сопровождении;
- отсутствии 24/7 SLA;
- контроле scan-прав.

### Для промышленной эксплуатации

Сначала:

1. запретить scan start/cancel обычным пользователям;
2. провести cutover на целевой площадке;
3. закрыть Windows/ACL/long paths;
4. выполнить 50k load и 72h soak;
5. установить backup schedule + offsite;
6. подключить внешний alerting;
7. зафиксировать RPO/RTO и SLA.

## 9. Итог

DDS прошёл путь от рабочего прототипа до **управляемой
пилотной системы**. Основные пользовательские и
административные сценарии работают.

Но **полной промышленной готовности пока нет**: оставшиеся
риски связаны не с поиском или UI, а с правами, нагрузкой,
платформенным smoke, расписанием backup и внешней
эксплуатацией.

**Формулировка для решения:**

> DDS готов к контролируемому пилоту и cutover rehearsal.
> Для промышленной эксплуатации требуется закрыть P0-пункты,
> прежде всего права на scan, 50k/72h, Windows/ACL и
> автоматический backup/alerting.
