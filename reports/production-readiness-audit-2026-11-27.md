# Аудит production-готовности DDS

Дата: 2026-11-27
Фокус: только критические риски стабильности и работоспособности

## 1. Вердикт

**Production-ready: НЕТ.**

Код и локальные тесты в хорошем состоянии, но production-контур
не завершён и имеет несколько критических операционных рисков:

1. target недоступен;
2. Stage 5 cutover не выполнен;
3. индекс неполный;
4. backup не подтверждён;
5. performance target/native rebuild требует проверки.

До устранения P0-пунктов включать v1 или менять production DB нельзя.

## 2. Факты последнего измерения

| Показатель | Значение |
|---|---:|
| Документов в DDS | 154 060 |
| Файлов в РД | 222 271 |
| PDF в РД | 157 213 |
| PDF не в индексе | 3 176 |
| Путей DDS нет на диске | 23 |
| DB size | 16.7 GB |
| schema | 18 (последнее подтверждённое) |
| `/api/index/status` | 154 037 / 157 211 |
| target release | 1.1.4 не подтверждён |
| target schema v19 | не применена |

## 3. Критические findings

### P0-1. Target недоступен

```text
22/tcp    closed
445/tcp   closed
3389/tcp  closed
8000/tcp  closed
```

Последний HTTP-ответ — `503 Service Unavailable`, затем узел
перестал отвечать.

Риск: невозможно выполнить backup, миграцию, deploy, проверку
и rollback.

### P0-2. Stage 5 cutover не выполнен

- target DB остаётся на schema 18;
- v19 и `document_dwg_pdf_links` не применены;
- `DDS_DWG_PDF_POLICY=shadow/v1` не включалась;
- full DWG→PDF audit на production отсутствует;
- UI native-иконки работают на старом состоянии.

Локальная репетиция v18→v19 и v1/shadow прошла, но **production
не подтверждён**.

### P0-3. Индекс неполный

```text
DDS documents        154 060
PDF на диске         157 213
не проиндексировано    3 176
DDS-путей нет на диске    23
UI index status      154 037 / 157 211
```

Последствия:

- часть PDF не находится поиском;
- native-связи и карточки неполные;
- `index status` вводит пользователя в заблуждение.

Нужен reconciliation scan/repair, а не только UI refresh.

### P0-4. Backup не подтверждён

Последняя попытка backup на target:

```text
POST /api/database/backup → 502 Bad Gateway
file dds_backup_...db.xz
size ~323 MB, процесс ещё рос
```

Не подтверждено:

- завершение backup;
- `quick_check`;
- metadata/SHA;
- restore drill;
- пригодность для rollback.

Риск: миграция/сбой без проверенной точки восстановления.

### P0-5. Нет надёжного доступа к C:\DDS\app

SMB `fulledit` даёт доступ только к `D:\doc`; `C:\DDS\app`
недоступен. Deploy/restart выполняется только вручную через
target-пользователя.

Риск: нельзя автоматически развернуть release, остановить/запустить
DDS и откатиться в инциденте.

### P1-1. Производительность target

Последнее измерение target API на 100 смешанных запросах:

```text
target: p50 421.93 ms, p95 3127.05 ms, max 8727.57 ms
local:  p50 118.87 ms, p95  853.01 ms, max 2534.52 ms
```

Риск: широкие запросы и пиковые ответы >3 s на target.
Нужно проверить CPU/disk/page cache и таймаутные пороги.

### P1-2. Native rebuild v1 дважды обходит PDF-дерево

`NativeFileService` при `shadow/v1` дополнительно вызывает
`scanner.scan_directory(rd)` после `scan_native_files(rd)`.
На 157k PDF/222k files это дополнительный обход и I/O.

Локальная репетиция v1: **5.98 s** на копии; target I/O медленнее.
Нужно переиспользовать уже полученный список PDF из scan pipeline.

## 4. Архитектурное состояние

Сильные стороны:

- pure domain matcher (`dwg_pdf_matching.py`);
- schema v19 audit table отдельно от UI;
- feature flag `legacy|shadow|v1`, default legacy;
- idempotent migration;
- repository boundary;
- 1 DWG → ≤1 PDF invariant;
- audit видит все PDF на диске, native — только проиндексированные.

Архитектурно приемлемо. Критических дефектов слоёв не обнаружено.

Основные риски — **операционные и данные**, не архитектура.

## 5. Тесты

```text
unit/API .......................... 1063 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 214 files, strict
lint-imports ...................... 5 kept, 0 broken
release 1.1.4 verify .............. OK
```

Локальная репетиция:

```text
v18 → v19              0.01 s
v1 audit               39 847 строк, 225 unmatched
v1 native              39 282
shadow native          37 402
idempotent             true
```

## 6. Что делать до production

P0:

1. Включить target/сеть.
2. Снять и проверить backup + restore drill.
3. Выполнить reconciliation индекса.
4. Развернуть 1.1.4, мигрировать v19, включить `shadow`.
5. Проверить audit=39 847, unmatched=225, UI без изменений.
6. Включить `v1`, проверить native/UI, оставить rollback `legacy`.
7. Обеспечить доступ к `C:\DDS\app` для deploy/restart.

P1:

- убрать повторный scan PDF в native rebuild;
- проверить target p95/CPU/IO;
- сделать backup API с прогрессом/таймаутом и restore drill.

## 7. Статус

**К production не готово.**
Код готов к controlled cutover, но production-контур заблокирован
target и незавершёнными P0-проверками.
