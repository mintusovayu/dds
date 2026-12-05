# Stage 4: hypercare после production cutover

Дата: 2026-11-24
Статус: **cutover подтверждён; hypercare идёт**

## 1. Production cutover подтверждён

Target:

```text
http://192.168.0.151:8000
C:\DDS\app
C:\DDS\app\dds_base\dds_database.db
```

Проверено:

```text
/api/healthz       200
/api/readyz        200
schema_version     18
documents          154060
DB size            16 704 339 968 bytes
search             works
card               works
lazy pages         works
```

`page_text`/external FTS:

- `text_index_page_map` в таблицах БД отсутствует;
- `text_index_fts` есть, external-content;
- `/api/database/health` problems=0, recommendations=[].

## 2. UI cutover smoke

Playwright на target:

```text
login                         OK
search "гидро"                OK
rows                          16
pages total first doc         18
expand first doc              0 → 18 page rows
screenshot                    reports/target-stage3-ui.png
```

## 3. Golden parity

Сравнение target API с локальным приложением на том же
`stage2_db.db`:

```text
queries                        100
target_vs_local result diffs    0
errors                          0
```

Сравнение с исходным raw-FTS baseline не использовать как
production gate: `/api/search` дополнительно применяет
identifier-маршрутизацию и UI-фильтры. Например, `ЕС-423-1`
возвращает 15 связанных документов, а raw FTS — 477 страниц.

## 4. Производительность target

100 смешанных golden-запросов через API:

```text
target: p50 421.93 ms, p95 3127.05 ms, max 8727.57 ms
local:  p50 118.87 ms, p95  853.01 ms, max 2534.52 ms
```

Простые операции:

```text
health              6.8 ms
readyz             18.0 ms
database/health    13.8 ms
search "гидро"    258–287 ms (cold-ish)
card               31.9 ms
page text          20.3 ms
```

Вывод: функционально target совпадает с локальным приложением,
но target заметно медленнее на широких запросах. Нужен отдельный
hypercare-разбор CPU/disk/page cache; это не ошибка схемы.

## 5. Index status

UI показывает:

```text
154037 / 157211
```

`documents=154060`, поиск доступен. Это существующее расхождение
файлов на диске и индекса, а не потеря данных cutover. Пересчёт
`/api/index/status?refresh=true` и решение о дозаписи — отдельная
операция hypercare.

## 6. Backup

Первый post-cutover backup запущен через
`POST /api/database/backup`.

Состояние на момент проверки:

```text
path: C:\DDS\app\dds_base\backups\dds_backup_20261124_063757.db.xz
count: 1
size:  ~323 MB и растёт
```

Важно: HTTP-запрос вернул 502 из-за таймаута supervisor, но
процесс backup продолжился в фоне. Backup **не считается принятым**
до завершения, проверки metadata и restore drill.

## 7. Что проверить в hypercare

- [ ] дождаться завершения backup;
- [ ] проверить `quick_check` и `documents` в metadata backup;
- [ ] restore drill на копии;
- [ ] 24h p50/p95/errors;
- [ ] refresh index status;
- [ ] проверить scan errors/SSE;
- [ ] сохранить rollback DB/release;
- [ ] не менять схему до стабилизации.

## 8. Rollback

Доступны:

```text
C:\DDS\app\dds_base\dds_database.db.pre-stage3 (если создан)
dist/dds-1.1.0-minimal.zip
stage2_db.db + SHA-256
```

Rollback — Stop DDS, вернуть DB/release, Start DDS, проверить
`/api/healthz` и `/api/readyz`.
