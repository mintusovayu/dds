# DWG → PDF matcher: Stage 5 — подготовка cutover

Дата: 2026-11-27
Статус: **подготовлено; production cutover ожидает target**

## 1. Релиз

Финальный кандидат:

```text
dist/dds-1.1.4.zip
version: 1.1.4
files:   209
SHA-256: 843ec07939aa06b57286fb49349ecd9b757ecde255c51539d59ec200a9640417
verify:  OK
```

Содержит:

- schema v19;
- `document_dwg_pdf_links`;
- feature flag `DDS_DWG_PDF_POLICY=legacy|shadow|v1`;
- audit по **всем PDF на диске**;
- native UI не меняется при `legacy`.

## 2. Полная репетиция миграции

На writable-копии `stage2_db.db`:

```text
schema 18 → 19
migration            0.01 s
audit                39 847 строк
audit unmatched         225
unique PDF             39 622
```

### Режим v1

```text
build                      5.98 s
native rows                39 282
audit rows                 39 847
audit unmatched                225
idempotent                 true
```

`native rows` меньше `audit matched`, потому что native-таблица
содержит только PDF, которые есть в `documents` (39 282 из
индексированных PDF). Audit при этом видит все PDF на диске.

### Режим shadow

```text
build                      8.33 s
native rows               37 402
audit rows                39 847
audit unmatched               225
idempotent                true
```

В shadow audit уже полный, native-таблица остаётся legacy.

## 3. Что проверено

- v18 → v19 на копии реальной БД;
- audit-таблица заполняется;
- unmatched225;
- один native на PDF;
- v1 и shadow идемпотентны;
- повторный rebuild не меняет счётчики;
- UI-таблица не меняется в shadow.

## 4. Блокер production

Target `192.168.0.151` недоступен:

```text
22/tcp    closed
445/tcp   closed
3389/tcp  closed
8000/tcp  closed
```

Последний HTTP-ответ до отключения — `503 Service Unavailable`.

Production cutover **не выполнен**:

- backup target DB не сделан;
- DDS не остановлен;
- release не развёрнут;
- target schema не мигрирована;
- shadow/v1 не включены;
- UI не проверен.

## 5. Runbook для target

После включения target:

```text
1. Backup C:\DDS\app\dds_base\dds_database.db
2. Stop DDS
3. Deploy dds-1.1.4.zip
4. Start DDS → schema19
5. DDS_DWG_PDF_POLICY=shadow
6. Rebuild native/audit (secondary scan)
7. Check:
   SELECT COUNT(*) FROM document_dwg_pdf_links;  -- 39847
   audit unmatched; UI unchanged
8. DDS_DWG_PDF_POLICY=v1
9. Check native icons/cards/download
10. Hypercare + rollback:
    DDS_DWG_PDF_POLICY=legacy
```

## 6. Тесты

```text
unit/API .......................... 1063 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 214 files, strict
lint-imports ...................... 5 kept, 0 broken
release verify .................... OK
```

## 7. Статус

Подготовка и полная репетиция завершены.
Production cutover ожидает доступности target; успешное завершение
Stage 5 пока невозможно подтвердить.
