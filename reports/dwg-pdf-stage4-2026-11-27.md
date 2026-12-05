# DWG → PDF matcher: Stage 4 — интеграция за feature flag

Дата: 2026-11-27
Статус: **completed — ready for Stage 5**

## 1. Что подключено

### Feature flag

```text
DDS_DWG_PDF_POLICY=legacy|shadow|v1
```

По умолчанию:

```text
legacy
```

То есть существующее production-поведение не меняется без
явного включения.

### Bootstrap

В `dds_web/bootstrap/components.py`:

- создаётся `SqliteDwgPdfLinkRepository`;
- создаётся `NativeFileService` с:
  ```text
  dwg_pdf_link_repository
  dwg_pdf_policy
  ```
- политика читается из env;
- неизвестное значение → warning + `legacy`;
- репозиторий доступен в `ApplicationComponents`.

### NativeFileService

Три режима:

| Режим | Audit-таблица | `document_native_files` | UI |
|---|---|---|---|
| `legacy` | не пишется | старый DDS-матчер | без изменений |
| `shadow` | пишется v1 | старый DDS-матчер | без изменений |
| `v1` | пишется v1 | v1-выбор native | меняется только при включении |

В `v1`:

- каждый DWG получает ≤ 1 PDF в audit-таблице;
- для каждого PDF выбирается один лучший native;
- unmatched DWG сохраняются с `pdf_path=NULL`;
- выбор native детерминирован:
  ```text
  variant compatibility
  → confidence
  → same parent
  → same top-level
  → длина/путь
  ```

При `shadow` audit-таблица заполняется, но UI-таблица
`document_native_files` остаётся legacy. Это безопасный режим
для production-наблюдения.

## 2. Schema

Используется v19 из Stage 3:

```text
document_dwg_pdf_links
```

Миграция выполняется при старте приложения.
На target production DB миграция **ещё не выполнялась** —
это Stage 5.

## 3. Тесты

Добавлены проверки:

- `legacy` не пишет audit;
- `shadow` пишет audit, но native legacy;
- `v1` пишет audit и v1-native;
- `v1` требует link repository;
- unmatched сохраняется;
- `_NATIVE_EN` выбирает translation PDF;
- `document_native_files` не меняется в shadow;
- schema v19 и миграция v18→v19.

Итог:

```text
unit/API .......................... 1063 passed, 1 skipped
smoke/Playwright .................. 53 passed
ruff .............................. passed
mypy .............................. 213 files, strict
lint-imports ...................... 5 kept, 0 broken
```

## 4. Что не изменено по умолчанию

```text
DDS_DWG_PDF_POLICY=legacy
native_file_matcher.py       без изменений
document_native_files        без изменений
UI                           без изменений
target production DB         не мигрировалась
```

## 5. Порядок Stage 5

1. Backup target DB.
2. Остановить DDS.
3. Запустить release с миграцией v19.
4. Включить:
   ```text
   DDS_DWG_PDF_POLICY=shadow
   ```
5. Пересобрать native/audit на secondary scan.
6. Сверить:
   - `document_dwg_pdf_links` count;
   - `matched`/`unmatched`;
   - отсутствие изменений UI.
7. После проверки:
   ```text
   DDS_DWG_PDF_POLICY=v1
   ```
8. Проверить native-иконки, карточки, скачивание.
9. Rollback:
   ```text
   DDS_DWG_PDF_POLICY=legacy
   ```
   и/или вернуть предыдущий release/DB backup.

## 6. Готовность к Stage 5

- [x] feature flag `legacy|shadow|v1`;
- [x] bootstrap wiring;
- [x] audit-репозиторий;
- [x] v1 native selection;
- [x] shadow-режим без изменения UI;
- [x] schema v19;
- [x] unit/smoke/ruff/mypy;
- [x] production default остаётся legacy;
- [x] rollback — переключение на legacy.

**Stage 4 закрыт. Готов к Stage 5 — production cutover/hypercare.**
