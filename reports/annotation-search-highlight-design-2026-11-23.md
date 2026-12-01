# Поиск и подсветка по аннотациям PDF

Дата: 2026-11-23
Контекст: 45 % текстовой выборки — PDF без page-text, но с текстом
в аннотациях.

## 1. Текущее поведение

Сейчас:

- индексируется только `page.get_text("text")`;
- аннотации не попадают ни в `text_index_fts`, ни в `page_text`;
- подсветка строится через `WordIndex`, который создаётся из
  `page.get_text("words")`;
- у векторного PDF слов нет → поиск ничего не находит,
  подсветка пустая.

То есть **без доработки аннотации не работают**.

## 2. Что предлагается

Два уровня:

1. **Поисковый текст** из аннотаций.
2. **Геометрическая подсветка** по `annot.rect`.

### 2.1. Извлечение

В том же worker, где уже открыт PDF:

```python
for page in doc:
    text = page.get_text("text")
    annotations = []
    for annot in page.annots() or []:
        info = annot.info or {}
        content = (info.get("content") or "").strip()
        if not content:
            continue
        annotations.append(
            AnnotationRecord(
                annot_id=annot.xref,
                content=content,
                kind=annot.type,
                rect=annot.rect,
                visible=not annot.is_hidden,
            )
        )
```

Никакого OCR.

### 2.2. Что хранить

Новая таблица:

```sql
CREATE TABLE page_annotations (
    doc_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    annot_id INTEGER NOT NULL,
    annot_type TEXT NOT NULL,
    content TEXT NOT NULL,
    normalized_content TEXT NOT NULL,
    x0 REAL, y0 REAL, x1 REAL, y1 REAL,
    visible INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (doc_id, page_number, annot_id)
);
```

Для FTS — два варианта.

#### Вариант A: merge в page text (проще)

Для страницы без текста:

```text
[annotation]
content 1
content 2
```

Записывается в `text_index_fts`/`page_text`, как обычная страница.
`page_annotations` хранит provenance и bbox.

Плюсы:

- минимум изменений поиска;
- сниппеты и группировка уже работают;
- search result — обычная страница.

Минусы:

- нужно помечать `source=annotation`;
- нельзя отдельно взвесить annotation-текст;
- текст в `page_text` не является настоящим page text.

#### Вариант B: отдельный FTS-слой (точнее)

```text
text_index_fts       — page text
annotation_fts       — annotation text
                         (doc_id, page_number, annot_id)
```

Поиск делает UNION, дедуплицирует page/doc, а в результате
указывает `source`.

Плюсы:

- честная семантика;
- можно задать weight/BM25 ниже;
- не смешивать реальный текст и аннотации.

Минусы:

- сложнее пагинация/ранжирование/дедупликация;
- больше изменений backend.

**Рекомендация:** начать с A, затем при необходимости перейти к B.

## 3. Поиск

Пример запроса:

```text
"Ось опирания A"
```

Что происходит:

1. FTS5 ищет по `text_content`/`normalized_text`, куда попал
   annotation text.
2. Возвращается `PageHit` с:
   - `page_number`;
   - `snippet`;
   - `terms`;
   - `source="annotation"`;
   - `annotation_count`.
3. В результатах:

```text
1800-...pdf
  [аннотация]  стр. 1
  ... Ось опирания A ...
```

Сниппет формируется из текста аннотации. Если аннотаций
несколько, между ними вставляется разделитель, чтобы фраза
не склеивалась через границу.

### Ограничения поиска

- Аннотации — это **метки, размеры, штампы**, а не полный текст.
- Медиана длины строки — 6 символов, p95 — 51.
- Много повторов: `Лист`, `Стадия`, `Изм.`, `Подпись и дата`.
- Их нужно либо отфильтровать, либо понизить вес.
- 45 % — доля от textless vector PDF, а не от всех документов.

## 4. Подсветка

### 4.1. Обычный page text

Сейчас:

```text
PDF → page.get_text("words") → WordIndex
    → HighlightsService → bbox → page-render-highlight
```

### 4.2. Annotation fallback

Для страницы без `WordIndex`:

```text
page_annotations
  → фильтр по terms
  → annot.rect
  → нормализация page.rect
  → PageHighlight
  → тот же overlay
```

Координаты:

```text
x = (rect.x0 - page.rect.x0) / page.rect.width
y = (rect.y0 - page.rect.y0) / page.rect.height
w = rect.width / page.rect.width
h = rect.height / page.rect.height
```

С учётом rotation — использовать существующий
`transform_bbox_for_rotation`/`diagnose_word_index`.

### 4.3. Что именно подсвечивается

- **FreeText annotation** — рамка самой аннотации, внутри
  отрисованного PNG виден её текст.
- **Stamp** — рамка штампа.
- **Комментарий/markup** — рамка аннотации/иконки; если текст
  не виден на странице, показывать всплывающую подсказку/панель.

Важно: это **не подсветка слова**, а подсветка области аннотации.
Точные координаты слов внутри annotation appearance PyMuPDF
не отдаёт.

### 4.4. Если на странице есть и текст, и аннотации

- подсветка page text — как сейчас;
- annotation bbox — дополнительным слоем;
- в UI можно показать два типа:
  - «текст страницы»;
  - «аннотация».

## 5. UI

В результатах поиска:

```text
[документ]  стр. 1  ·  [аннотация]
```

В просмотрщике:

- бирюзовые прямоугольники — page text;
- янтарные/пунктирные — annotation;
- при наведении `title` = содержимое аннотации;
- опционально боковая панель «Аннотации на листе».

Для скрытых аннотаций:

- не рисовать bbox на странице;
- показывать в панели «Комментарии».

## 6. Что нужно изменить

1. `PageRecord`/`DocumentIndexPlan`: добавить annotation-поля
   или отдельный `AnnotationRecord`.
2. `PyMuPDFTextDocument`: метод `get_page_annotations()`.
3. `build_index_plan_result`: fallback annotation text.
4. `SqliteIndexWriter`: запись `page_annotations` + annotation text.
5. Миграция схемы (v17).
6. `FTS5SearchBackend`: source/annotation_count.
7. `PageHit`: source/provenance.
8. `/highlights`: annotation fallback.
9. `document.js`: стиль annotation overlay.
10. Search UI: бейдж `[аннотация]`.
11. Tests.

## 7. Тесты

- synthetic PDF с FreeText annotation;
- поиск термина из аннотации → страница/сниппет;
- highlight API → bbox;
- rotation 90/180/270;
- annotation outside page → clip;
- hidden annotation → нет bbox, но есть в панели;
- повторяющиеся штампы → дедупликация;
- страница с текстом + аннотацией → два слоя;
- векторный PDF без аннотаций → пустой результат.

## 8. Ограничения и риски

- 45 % — только часть векторных PDF; остальные 55 % без текста
  останутся неиндексируемыми.
- Аннотации часто короткие и повторяющиеся.
- bbox приблизительный; для штампов/комментариев может быть
  большим.
- Нельзя восстановить текст, вшитый в кривые, без OCR.
- Нужна аккуратная дедупликация и фильтрация boilerplate-меток.

## 9. Вывод

Поиск по аннотациям **возможен без OCR**:

- текст аннотаций индексируется как дополнительный источник;
- результат помечается `[аннотация]`;
- подсветка рисует bbox аннотации на рендере страницы;
- для страниц с обычным текстом сохраняется существующая
  word-level подсветка.

Это даёт частичную, но полезную поисковую функциональность
примерно для 45 % векторных PDF без текстового слоя.
