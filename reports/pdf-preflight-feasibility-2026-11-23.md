# Предварительный контроль PDF и MuPDF-ошибки

Дата: 2026-11-23
Основание: анализ 5 332 PDF без текстового слоя
Связанные данные:

```text
reports/textless/textless_all_fast.csv
reports/textless/textless_deep_sample.csv
reports/textless/textless_annotations.json
reports/textless-pdf-analysis-2026-11-23.md
```

## 1. Что показал анализ

Из 41 395 документов **5 332 (12,88 %)** не имеют FTS-страниц.

По стратифицированной выборке 534:

| Класс | Документов | Доля |
|---|---:|---:|
| Векторные PDF, текст превращён в кривые | 497 | 93,1 % |
| Растровые/сканированные PDF | 36 | 6,7 % |
| NBSP-псевдотекст | 1 | 0,2 % |
| Битые PDF с 0 страниц (в полной выборке) | 2 | — |

Причины:

1. **AutoCAD → PDF с текстом в виде кривых.**
   `pdfplot16.hdi`, AutoCAD 2014–2024. `fonts=0`,
   `drawings=10 000–20 000+`, `pdftotext` возвращает 0.
2. **Растровые PDF.**
   Одна картинка на страницу, `contents_bytes` ≈ 60–100 байт.
3. **Повреждённые PDF.**
   `Invalid XRef`, `Missing endstream`, `pages=0`.
4. **NBSP-only.**
   Формально текст есть, но только неразрывные пробелы.

MuPDF-предупреждения:

```text
1 746 строк
51 уникальное сообщение
1 082 × invalid key in dict
много missing XObject / ExtGState
```

Они не были ошибками индексатора: `scan_errors=0`. Это
диагностика библиотеки при восстановлении структуры PDF.

## 2. Можно ли «избежать MyPDF-ошибок»?

Нужно разделять два понятия:

### A. Ошибки/шум MuPDF

MuPDF печатает предупреждения напрямую в stderr. Их **нельзя
полностью устранить**, если PDF действительно имеет дефекты.
Можно:

- отключить вывод предупреждений (`mupdf_display_warnings(False)`);
- перехватывать `TOOLS.mupdf_warnings()`;
- запускать проверку в изолированном процессе;
- классифицировать файл как `warning/corrupt` и не засорять
  основной лог.

Это уже частично сделано: предупреждения отключены по умолчанию,
включаются через `DDS_MUPDF_WARNINGS=1`.

### B. Ошибки результата индексации

Предварительная проверка может:

- выявить `pages=0`, encryption, xref/page-tree corruption;
- отличить image-only и vector-only PDF;
- найти аннотации с текстом;
- не пытаться извлечь текст там, где его физически нет;
- записать причину как **warning/excluded**, а не ERROR.

Полностью «избежать» проблему нельзя: если текст преобразован
в кривые, его нет в PDF. Но можно не тратить ресурсы и не
показывать это как сбой.

## 3. Что проверять до индексации

### Уровень 1 — дешёвый (открытие)

```text
file exists / readable
file size > 0
pymupdf.open()
doc.is_pdf
doc.needs_pass
len(doc) == 0
page tree / xref load
PDF version
```

Ловит:

- 2 битых PDF;
- encrypted;
- пустые/нечитаемые файлы;
- часть xref-повреждений.

Стоимость: открытие + page count.

### Уровень 2 — лёгкий (первая страница)

```text
page = doc.load_page(0)
text = page.get_text("text")
fonts = len(page.get_fonts())
images = len(page.get_images())
contents_bytes = сумма потоков page.get_contents()
drawings = len(page.get_drawings())   # дороже
```

Классификация:

- `image_only` — images > 0, contents маленький;
- `vector_only` — textures/drawings, fonts=0, text пуст;
- `text` — есть текст;
- `corrupt` — open/page error.

Первая страница не всегда представительна: титул может быть
скановым, а дальше — текст. Поэтому:

- либо проверять все страницы;
- либо проверять первые N и помечать «требует проверки».

### Уровень 3 — глубокий (все страницы/аннотации)

```text
for page in doc:
    text/words/rawdict
    annotations[].info.content
    attachments
```

Ловит:

- скрытый текст на поздних страницах;
- текст только в аннотациях (45 % векторной выборки);
- NBSP-only.

Стоимость близка к самой индексации. Для всех 41k PDF делать
отдельным проходом дорого.

## 4. Оценка стоимости

Замеры:

```text
лёгкий проход 5 332 текстовых PDF (16 потоков): 146 с
углублённая выборка 534 PDF:                  181 с
```

Экстраполяция лёгкого прохода на 44 346 PDF:

```text
≈ 20 минут
```

Это сопоставимо с primary-сканом (24 мин 32 с). Поэтому
**отдельный полный preflight перед каждым сканом невыгоден**.

Глубокий проход по всем 44k:

```text
≈ 4+ часа
```

Неприемлемо для каждого скана.

## 5. Варианты архитектуры

### Вариант A. Полный preflight отдельным этапом

```text
scan.start
  → preflight all PDF
  → classification table
  → index only OK
  → report
```

Плюсы:

- чёткая картина до индексации;
- можно остановиться/исключить bad files;
- удобно для аудита.

Минусы:

- +20 минут на 44k (лёгкий);
- двойное открытие файлов;
- нужно хранить результаты и инвалидировать кэш.

Вердикт: только для **первого аудита** или CLI-диагностики,
не для каждого скана.

### Вариант B. Inline preflight в extract-worker — рекомендуется

Один раз открыть PDF в worker и там же:

1. проверить `needs_pass`, `pages`, page tree;
2. извлечь текст;
3. если текста нет — извлечь аннотации;
4. классифицировать vector/image/corrupt;
5. вернуть статус в `IndexPlanResult`.

Плюсы:

- нет второго открытия;
- нет дополнительных 20 минут;
- ошибки привязаны к файлу;
- можно отключить stderr и вернуть структурированный warning.

Минусы:

- требуется расширение `IndexPlanResult`/`PageRecord`;
- классификация vector требует `drawings`/contents, что дороже;
- ошибки MuPDF всё равно возникают, но не шумят.

Вердикт: **оптимальный основной путь**.

### Вариант C. Инкрементальный кэш preflight — рекомендуется

Таблица:

```sql
CREATE TABLE pdf_probe (
    file_hash TEXT PRIMARY KEY,
    file_size INTEGER,
    mtime TEXT,
    pages INTEGER,
    encrypted INTEGER,
    kind TEXT,
    text_pages INTEGER,
    annotation_chars INTEGER,
    warning_count INTEGER,
    warning_hash TEXT,
    checked_at TEXT
);
```

- проверять только новые/изменённые файлы;
- повторный скан не тратит время;
- результаты доступны UI/отчётам.

Вердикт: лучший долгосрочный вариант вместе с B.

### Вариант D. Отдельный CLI-валидатор

```bash
python tools/pdf_preflight.py --rd /run/media/... --limit 500
```

Назначение:

- аудит перед миграцией;
- поиск битых/vector/image;
- экспорт CSV;
- не участвует в обычном скане.

Вердикт: полезен как эксплуатационный инструмент.

## 6. Что именно ловится preflight

| Проблема | Ловится | Действие |
|---|---|---|
| 0 страниц / битый xref | да | warning `corrupt`, не индексировать |
| encrypted | да | warning `encrypted` |
| vector-only | да (deep) | warning `no_text_vector` |
| image-only | да | warning `no_text_image` |
| NBSP-only | да (words=0) | warning `no_text` |
| скрытый текст на поздних страницах | да (deep) | text |
| текст только в аннотациях | да | annotation fallback |
| предупреждения MuPDF | да | счётчик/хэш, не ERROR |
| отсутствие ToUnicode/шрифтов | частично | deep probe |

## 7. Как избежать именно шума MuPDF

Рекомендуемая схема:

```python
TOOLS.mupdf_display_warnings(False)
TOOLS.reset_mupdf_warnings()
doc = pymupdf.open(path)
... операции ...
warnings = TOOLS.mupdf_warnings()
```

Плюс:

- каждый PDF проверять в **отдельном процессе** с timeout;
- stdout/stderr процесса не пробрасывать в основной лог;
- в основной JSONL писать только:
  ```json
  {"event":"pdf.warning","doc_id":"...","count":12,"category":"xref"}
  ```
- не смешивать с `scan_errors`; это диагностика файла.

Ограничение:

- MuPDF может писать предупреждения из C-кода до/после
  Python-вызовов; полный контроль невозможен.
- `mupdf_warnings()` — глобальное состояние; при параллельных
  потоках нужен lock или отдельный процесс.

## 8. Тестирование preflight

### Unit

- synthetic PDF с текстом → `text`;
- PDF только с image → `image_only`;
- PDF с drawings/fonts=0 → `vector_only`;
- 0-page/битый xref → `corrupt`;
- encrypted → `encrypted`;
- NBSP-only → `no_text`;
- annotation-only → `annotation_text`;
- 1000-страничный PDF → timeout/limit.

### Integration

- маленький каталог 100 PDF:
  - scan без preflight;
  - scan с preflight;
  - сравнить документы/страницы/ошибки;
- проверить, что основной лог не содержит строк `MuPDF error`;
- проверить, что статус содержит `warning`, а не `error`.

### Regression на реальных данных

- 5 332 известных PDF;
- ожидаемые классы:
  ```text
  vector ≈ 93 %
  image  ≈ 7 %
  corrupt = 2
  ```
- повторный прогон должен быть идемпотентным.

### Performance

- preflight 500/5000 PDF;
- overhead на файл;
- RAM/threads;
- timeout на больших PDF.

## 9. Рекомендуемое решение

1. **Inline preflight в worker** (вариант B) — не открывать файл
   дважды.
2. **Кэш `pdf_probe`** (вариант C) — не проверять неизменённые
   файлы.
3. **Fallback аннотаций** — сразу в том же worker.
4. **Структурированные warnings** вместо stderr.
5. **Отдельный CLI** для аудита больших каталогов.
6. **OCR** — только после всего, как резерв.

Ожидаемый эффект:

- нет лишних 20 минут на каждый скан;
- нет потока `MuPDF error` в основном логе;
- 2 битых PDF не попадают в индексацию;
- ~93 % vector-only получают статус «нет текста»;
- ~45 % vector-only получают annotation-текст;
- image-only (~7 %) остаются кандидатами на OCR/внешний источник.

## 10. Вывод

Предварительный контроль **возможен и полезен**, но:

- полный preflight всех 44k перед каждым сканом — слишком дорого
  (+~20 минут минимум);
- глубокий preflight всех — несколько часов;
- лучший вариант — **inline-проверка при том же открытии PDF**
  плюс кэш для неизменённых файлов;
- MuPDF-шум можно подавить/структурировать, но нельзя сделать
  так, чтобы дефектный PDF перестал быть дефектным;
- векторные PDF — не ошибка DDS, а следствие экспорта AutoCAD;
- OCR не нужен для vector-only; он остаётся резервом для
  image-only.
