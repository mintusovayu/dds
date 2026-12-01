# DDS: нужен ли API для доступа к БД

Дата: 2026-11-24

## 1. Короткий вывод

Для штатной работы DDS **отдельный API доступа к БД не нужен**.

Для анализа производительности безопаснее и практичнее:

1. read-only snapshot БД;
2. логи;
3. redacted config;
4. диагностический bundle, собранный локально.

Универсальный SQL API (`/api/db/query`) добавлять не следует: он
создаёт риск DoS, утечки данных и обхода ограничений приложения,
но не ускоряет БД.

## 2. Что уже есть

В DDS уже есть административные диагностические endpoint'ы:

```text
GET /api/database/health
GET /api/diagnostics
GET /api/readyz
GET /api/system/metrics
GET /api/system/alerts
GET /api/system/file-names-export
```

Этого достаточно для мониторинга. Для глубокого анализа нужны
снимок БД и журналы, а не новый сетевой API.

## 3. Почему не давать доступ к live-БД

- SQLite — встроенная СУБД; открывать файл по SMB/NFS нельзя:
  блокировки и WAL ненадёжны, возможна порча.
- Любой произвольный SQL может выполнить тяжёлый `COUNT(*)`,
  `integrity_check`, `VACUUM` и заблокировать рабочую систему.
- В БД есть конфиденциальные имена/фрагменты документов.
- API с произвольным SQL — это фактически отдельная СУБД без
  ограничений, audit и rate limit.

## 4. Рекомендуемый способ анализа

Собрать локально на целевой машине:

```text
diag-YYYYMMDD.zip
  meta.json                 версия, build, ОС, Python, SQLite
  config.redacted.json      без паролей
  schema.sql
  indexes.json
  table_stats.json          размеры/оценки без full scan
  query_plans.json          фиксированные запросы
  timings.json              безопасные замеры
  slow_queries.json         агрегат из dds.log
  logs/dds.log              последние N строк
  files.csv                 имена (опционально, чувствительно)
```

Снимок БД лучше делать через `sqlite3 .backup`, а не копированием
живого `*.db` + `*.db-wal`.

Для анализа достаточно:

- snapshot БД;
- `-wal`/`-shm` на момент снимка;
- `dds.log`;
- redacted `config.json`;
- сведения о диске/RAM/CPU.

## 5. Если API всё-таки нужен

Только **фиксированные read-only диагностические presets**, не SQL:

```text
GET /api/admin/db/info
GET /api/admin/db/schema
GET /api/admin/db/tables
GET /api/admin/db/query-plan?preset=family_set
GET /api/admin/db/slow-queries
```

Требования:

- только admin + отдельный diagnostic token;
- bind только localhost/VPN;
- timeout 3–5 с и ограничение размера ответа;
- `PRAGMA query_only=ON`;
- никаких `sql=`/`query=` параметров;
- `deep`/`integrity_check` — отдельный явный режим;
- audit/rate limit;
- по умолчанию endpoint выключен.

## 6. Вывод

Для задачи «предоставить доступ аналитику» API не требуется.
Нужен воспроизводимый read-only snapshot + bundle.

API оправдан только как узкий административный инструмент
наблюдения, а не как универсальный доступ к базе.
