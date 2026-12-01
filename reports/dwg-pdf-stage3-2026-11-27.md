# DWG → PDF matcher: Stage 3 — persistence и schema v19

Дата: 2026-11-27
Статус: **completed — ready for Stage 4**

## 1. Что реализовано

### Schema v19

```text
CURRENT_SCHEMA_VERSION = 19
```

Добавлена audit-таблица:

```sql
CREATE TABLE document_dwg_pdf_links (
    dwg_path TEXT PRIMARY KEY,
    pdf_path TEXT,
    method TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.0,
    variant TEXT NOT NULL DEFAULT '',
    candidates_count INTEGER NOT NULL DEFAULT 0,
    ambiguous INTEGER NOT NULL DEFAULT 0,
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_document_dwg_pdf_links_pdf
ON document_dwg_pdf_links (pdf_path);
```

Свойства:

- одна строка на каждый DWG;
- `pdf_path = NULL` — unmatched;
- PDF может иметь несколько DWG-вариантов;
- `document_native_files` не изменена;
- UI/поиск не изменяются.

### Repository

```text
dds_core/infrastructure/sqlite_dwg_pdf_link_repository.py
```

Методы:

```text
replace_all
for_dwg
for_pdf
count
```

### Application service

```text
dds_core/application/dwg_pdf_audit_service.py
```

Политики:

```text
legacy → audit-таблица не заполняется, UI как раньше
v1     → audit-таблица пересобирается через pure matcher
```

Важно: даже `v1` на этом этапе **не меняет** `document_native_files`
и не влияет на UI. Это Stage 4.

### Feature flag

Добавлены константы:

```python
DWG_PDF_MATCH_POLICY_DEFAULT = "legacy"
DWG_PDF_MATCH_POLICY_ENV = "DDS_DWG_PDF_POLICY"
```

Сервис валидирует только `legacy`/`v1`.

## 2. Миграция

Добавлена миграция v19:

```text
18 → 19
```

Она:

- создаёт `document_dwg_pdf_links`;
- создаёт индекс по `pdf_path`;
- идемпотентна;
- не трогает `documents`, `page_text`, FTS и native-таблицу.

Проверено:

- new DB → schema v19;
- v18 → v19;
- синтетическая старая БД без `page_text` не ломает ensure_fts;
- повторный migrate идемпотентен.

## 3. Тесты

Новые тесты:

```text
tests/test_dwg_pdf_audit_service.py
```

Проверяют:

- fresh schema v19 + индекс;
- v18 → v19;
- `legacy` не пишет;
- `v1` пишет полную карту;
- unmatched сохраняется с `pdf_path=NULL`;
- `document_native_files` не меняется;
- вариант `NATIVE_EN` идёт в translation PDF;
- policy_version пишется.

Итог:

```text
unit/API .......................... 1060 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 213 files, strict
lint-imports ...................... 5 kept, 0 broken
```

## 4. Что не изменено

- `native_file_matcher.py` — production legacy matcher без изменений;
- `NativeFileService` — поведение UI без изменений;
- `document_native_files` — контракт и данные не меняются;
- поиск/карточка/UI — без изменений;
- target production DB — не мигрировалась.

## 5. Готовность к Stage 4

Stage 4 — интеграция:

1. bootstrap `DwgPdfAuditService` с feature flag;
2. пересборка audit при secondary scan;
3. переключение выбора native-копии на v1 за флагом;
4. shadow/active режим;
5. тесты API/UI и откат на legacy;
6. миграция target DB v19 с backup.

**Stage 3 закрыт. Готов к Stage 4.**
