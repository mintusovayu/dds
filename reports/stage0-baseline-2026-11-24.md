# Stage 0: baseline и готовность к Stage 1

Дата: 2026-11-24
Статус: **completed — ready for Stage 1**

## 1. Артефакты

- [Baseline JSON](stage0-baseline-2026-11-24.json)
- [Golden queries](stage0-golden-queries-2026-11-24.json)
- [Target API baseline](stage0-api-baseline-2026-11-24.json)
- [Snapshot manifest](stage0-snapshot-manifest.json)
- [Baseline runner](../tools/dds_baseline.py)
- [Baseline tests](../tests/test_dds_baseline.py)

## 2. Снимок БД

```text
path                 /run/media/amin/Shared/dds_base_target/dds_database.db
size                 29 943 648 256 bytes (28 GB)
WAL                  11 717 312 bytes
page_size            4096
page_count           7 310 461
freelist_count       727
documents            154 060
families              59 277
members              153 081
page_text           2 293 577
sqlite               3.54.1
```

Снимок открыт **mode=ro + immutable=1**:

- файл БД и WAL не изменялись;
- `-wal/-shm` не создавались;
- WAL копии зафиксирован в manifest, но не применялся;
- для миграции будет сделан отдельный `.backup` snapshot.

## 3. Baseline поиска

100 golden-запросов, top-10 результатов:

```text
queries               100
errors                  0
zero-result queries     9
p50                 108.61 ms
p95               2 580.51 ms
max               5 000.88 ms
```

Самые тяжёлые запросы:

| ms | query | total |
|---:|---|---:|
| 5000.9 | песчанка | 45 970 |
| 4429.5 | часть | 10 259 |
| 3625.7 | номер | 33 776 |
| 2891.1 | проект | 50 615 |
| 2580.5 | медного | 39 810 |
| 1540.8 | раздел | 5 689 |

Это не ошибки БД, а широкие термины; они остаются stress-case для
Stage 1/2.

Golden set включает:

- доменные термины;
- фразы;
- раскладку `ЕС/EC`;
- реальные термины из `page_text`;
- коды/стемы документов.

Top-10 doc_id/страниц сохранены для сравнения после миграции.

## 4. Baseline карточек/семейств

```text
family LIKE       p50 92.05 ms, max 93.46 ms
family range      p50  0.01 ms, max  0.08 ms
set_members       p50  0.01 ms, max  0.04 ms
set_all_members   p50  0.01 ms, max  0.04 ms
set_gen_identifiers p50 0.00 ms, max 0.05 ms
```

Query plans подтверждают:

```text
family LIKE  → SCAN m
family range → SEARCH f USING UNIQUE INDEX
empty search  → SCAN documents + TEMP B-TREE
```

Последние два — цель Stage 1 (NOCASE-индекс и устранение лишней
сортировки).

## 5. Baseline API целевого узла

```text
/healthz                    3.55 ms
/api/healthz                7.65 ms
/api/scan/status          606.52 ms
/api/index/status          15.63 ms
/api/readyz                38.00 ms
/api/search (холодный)    669.17 ms
/api/search (тёплый)       21.22 ms
/api/database/health       12.73 ms
/api/system/metrics        39.45 ms
/api/documents/{id}/card   32.17 ms
/api/documents/{id}/pages/0 9.49 ms
/api/search?q= (пустой)   330.40 ms
/api/search?q=корпус     1746.96 ms
```

Конкурентно 10 клиентов:

```text
/healthz       10/10 OK, p50 11.40 ms, max 16.16 ms
/api/search    10/10 OK, p50 118.92 ms, max 162.40 ms
```

## 6. SLO для Stage 1

| Операция | Target p95 |
|---|---:|
| health (fast) | < 100 ms |
| card | < 300 ms |
| page text | < 100 ms |
| warm search | < 300 ms |
| empty search API | < 500 ms |
| broad corpus search | < 3 000 ms |
| 16 concurrent readers | 0 errors |
| golden set errors | 0 |

SLO фиксируются по baseline; после Stage 1 значения не должны
ухудшиться, целевые улучшения — query latency/размер.

## 7. Backup/rollback

- Исходная копия БД не изменялась (read-only immutable).
- Manifest: размер, mtime, WAL.
- Перед Stage 2 обязателен отдельный `.backup` snapshot.
- Rollback Stage 0 не требуется: схема и данные не менялись.

## 8. Tests

```text
baseline tool ............................ 2 passed
unit/API ................................. 1028 passed, 2 warnings
smoke/Playwright .......................... 52 passed
ruff ...................................... passed
mypy ...................................... 203 files, strict
```

Baseline tool проверяет:

- read-only/immutable;
- отсутствие WAL/SHM side effects;
- форму отчёта;
- детерминированность golden queries.

## 9. Готовность к Stage 1

- [x] baseline DB/API;
- [x] 100 golden queries + top-10;
- [x] query plans;
- [x] SLO;
- [x] read-only snapshot/manifest;
- [x] baseline test coverage;
- [x] full unit/smoke green;
- [x] rollback не требуется (no writes).

**Решение: переходить к Stage 1 можно.**

Stage 1 начинается с:

1. partial index `idx_family_official`;
2. NOCASE-индекса `documents(file_path)`;
3. lazy snippets;
4. card/search cache;
5. повторного baseline и сравнения с golden set.
