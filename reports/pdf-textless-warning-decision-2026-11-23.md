# Решение: не индексировать текст аннотаций

Дата: 2026-11-23

## 1. Решение

Текст аннотаций **не извлекать и не индексировать**.

Вместо этого:

- фиксировать факт: «PDF не имеет текстового слоя»;
- фиксировать наличие аннотаций и их количество;
- формировать предупреждение, а не ошибку;
- не менять поиск, подсветку и схему разметки страниц.

## 2. Почему

Примеры показывают неоднородность:

| PDF | Длина | Уникальность | Качество |
|---|---:|---:|---|
| `1800-1421-235-PLN-002-0_TRANSLATION.pdf` | 2915 | 202/468 | хорошее техническое указание |
| `1800-1414-250-DST-008-4.pdf` | 591 | 35/101 | полезно, но popup без видимого текста |
| `1800-1411-270-CAL-001-1_TRANSLATION1.pdf` | 2312 | 34/473 | повторяющийся шум |

Даже «хороший» пример требует:

- отдельного индекса/источника;
- provenance в результатах;
- annotation bbox-подсветки;
- обработки popup и скрытых аннотаций;
- фильтрации boilerplate и дублей.

Это большие изменения search/highlight/schema без гарантии качества.
Для 45 % аннотаций выигрыш не оправдывает сложность.

## 3. Что делать вместо этого

### 3.1. Предупреждение

Добавить категорию:

```text
PDF_NO_TEXT_LAYER
```

Поля:

```text
doc_id
file_path
pages
has_annotations
annotation_count
kind: vector | image | corrupt | encrypted
warning: true
```

Это **warning**, не `error_files` и не `scan_errors`.

### 3.2. Статистика

Сохранять в отчёте сканирования:

```text
textless_total
textless_with_annotations
textless_without_annotations
textless_vector
textless_image
corrupt_pdf
encrypted_pdf
```

Пример для текущей БД:

```text
textless_total = 5332
из них с аннотациями ≈ 45 % (по выборке)
```

Точные значения появятся после инвентаризации.

### 3.3. Что не делать

- не извлекать `annot.info.content`;
- не добавлять annotation text в FTS;
- не менять `PageHit`/`PageHighlight`;
- не добавлять annotation bbox в подсветку;
- не показывать annotation-текст в результатах поиска.

Поиск по-прежнему работает по:

- тексту страниц;
- имени файла;
- метаданным/идентификаторам.

## 4. Подавление MuPDF

Цель — не дать MuPDF засорять основной лог.

Рекомендуемая схема:

1. `mupdf_display_warnings(False)`;
2. для диагностического probe — `mupdf_display_errors(False)`;
3. один короткий probe в изолированном процессе:
   - open;
   - pages;
   - `get_text("text")` (без annotations content);
   - `len(page.annots())` — **только количество**;
4. timeout на файл;
5. stderr не пробрасывать;
6. в JSONL писать только агрегат:
   ```json
   {"event":"pdf.no_text_layer","has_annotations":true,
    "annotation_count":117}
   ```

Важно: полностью «не вызывать MuPDF» нельзя — чтобы узнать
`pages`, `has_text`, `annotations`, PDF нужно открыть. Но можно
не выполнять повторное извлечение и не логировать внутренние
ошибки.

## 5. Поведение сканирования

Для PDF без текста:

```text
open PDF
  → page_count
  → проверить текст (без annotation content)
  → если текста нет:
       has_annotations = bool(page.annots())
       warning PDF_NO_TEXT_LAYER
       не индексировать страницы
  → перейти к следующему файлу
```

Документ остаётся в `documents` с `page_count`, но без FTS-страниц.
Это уже текущее поведение; добавляется только диагностика.

## 6. Почему не менять поиск/подсветку

Если не индексировать annotation text:

- поиск не находит аннотации — это ожидаемо;
- подсветка не нужна;
- нет ложных срабатываний;
- нет проблем с popup/скрытыми аннотациями;
- не нужна миграция search-схемы.

Это соответствует принципу: **не поощрять плохой PDF-экспорт**.

## 7. Тесты

- PDF с текстом: warning отсутствует;
- PDF vector без текста, без аннотаций: `PDF_NO_TEXT_LAYER`,
  `has_annotations=false`;
- PDF vector без текста, с аннотациями:
  `has_annotations=true`, `annotation_count>0`;
- PDF image-only: warning;
- PDF 0 страниц: `corrupt` warning;
- encrypted;
- проверка, что `annot.info.content` не попадает в БД/FTS;
- проверка, что в основном логе нет `MuPDF error` от probe;
- статистика scan_metrics.

## 8. Итог

Решение:

- annotation text **не извлекать**;
- фиксировать только наличие/количество аннотаций;
- выдавать предупреждение `PDF_NO_TEXT_LAYER`;
- подавлять MuPDF-вывод и не повторять извлечение;
- поиск и подсветка не меняются.

Это проще, надёжнее и не создаёт ложного ощущения
полнотекстового поиска по чертежу.

## 9. Реализация

Реализовано:

- `IndexPlanResult.has_annotations` / `annotation_count`;
- `PyMuPDFTextDocument.get_page_annotation_count()` — только
  количество, без `annot.info.content`;
- `PdfTextlessDetected` (`pdf.no_text_layer`) — WARNING;
- `ScanMetricsRecorder` details:
  ```text
  textless_total
  textless_with_annotations
  textless_without_annotations
  ```
- MuPDF warnings и errors по умолчанию не выводятся:
  ```text
  DDS_MUPDF_WARNINGS=1
  DDS_MUPDF_ERRORS=1
  ```
  включают диагностический вывод;
- SSE warning `pdf.no_text_layer`;
- поиск и подсветка **не изменялись**.

Проверка на реальных файлах:

```text
PLN-002: pages=0, has_annotations=true, annotation_count=347
TQR-001-C2: pages=0, has_annotations=false, annotation_count=0
CAL-001: pages=0, has_annotations=true, annotation_count=117
```

Текст аннотаций нигде не извлекался.

### Тесты

```text
test_result_reports_annotations_only_for_textless_document
test_result_textless_without_annotations
test_textless_event_fields_and_level
test_worker_preserves_annotation_count
```

Итог:

```text
unit/API .................................. 951 passed
smoke ..................................... 39 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```


## 10. Дефект, найденный при полном прогоне

В полном скане 2026-11-23 первый вариант реализации потерял
`has_annotations`/`annotation_count` при возврате из subprocess:
`build_index_plan_in_subprocess` не передавал поля в итоговый
`IndexPlanResult`.

Последствия первого прогона:

```text
textless_with_annotations = 0
textless_without_annotations = 5330
```

Исправлено и покрыто тестом:

```text
test_worker_preserves_annotation_count
```

Диагностический проход по всем 5 332 PDF:

```text
textless_total               = 5 332
textless_with_annotations    = 2 109
textless_without_annotations = 3 223
annotation_count_total       = 543 262
```

Текущая БД сохраняет старые нулевые значения в scan_metrics
до следующего полного скана; текст аннотаций не извлекался.
