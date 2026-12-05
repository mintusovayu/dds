# Rotation diagnostics и hard-token tests

Дата: 2026-11-20

## 1. Анализ слов в БД

Выборка: 6 000 страниц `page_text` из БД 41 395 документов.

| Класс | Вхождений | Примеры |
|---|---:|---|
| одиночные символы | 278 763 | `В`, `4`, `-` |
| завершающая пунктуация | 208 502 | `1:50`, `Н.контр.`, `30.05.23` |
| цифровые токены | 191 428 | `474`, `476` |
| дефисы | 80 876 | `1800-2100-210-DTL-001`, `TAKE-UP` |
| скобки | 58 555 | `(1800-2100-210-DTL-014)`, `(м3)` |
| слэши | 32 534 | `35/6`, `ENTRANCE/EXIT` |
| двоеточия | 21 560 | `SCALE:`, `1:500` |
| кавычки | 19 145 | `"Пожар"`, `"ГДК` |
| звёздочки | 14 142 | `7535*`, `19281-89*` |
| смешанная кириллица/латиница | 12 406 | `3856-ГП-...`, `CХЕМА` |
| `№` | 8 081 | `№1`, `№2A`, `№23).` |
| длинные >30 | 3 681 | `...DTL-080`, `OIL-.../...` |
| проценты | 2 074 | `5%`, `10%` |
| подчёркивания | 1 079 | `TP_014`, `081_ТР` |

На основе этих классов добавлены synthetic-PDF и FTS5-тесты.

## 2. Hard-token coverage

`tests/test_highlight_hard_tokens.py` проверяет:

- `A/B` и component `B`;
- `"fire"` и `fire`;
- `cable-channel` и component `cable` / `channel`;
- `equipment.` и `equipment`;
- длинные коды `1800-2330-265-DTL-026`;
- `(1800-2100-210-DTL-014)` и код без скобок;
- `3x70`, `0,4`, `1:500`, `A-A`, `TP_014`;
- prefix `1800-2330-265` и `cabl`;
- смешанную кириллицу/латиницу (`ЕС-423-1` ↔ `EC-423-1`);
- `№1` alias через `_word_alias_parts`.

`tests/test_fts5_search_backend.py` дополнительно проверяет поиск
по `1800-2330-265-DTL-026`, `A/B`, `бетон` из `Ж/бетон`,
`кабел*`, `TP_014`, `№1`.

### Исправление outer punctuation

Для токена `(1800-2100-210-DTL-014)` WordIndex теперь получает
alias без обрамляющих скобок, сохраняя внутренние дефисы.
Аналогично работают `"Пожар"`, `оборудование.`, `№1`.

## 3. Rotation diagnostics

`diagnose_word_index`:

- OOB: доля bbox за `[0,W] × [0,H]` > `COORD_TEXT_OOB_THRESHOLD`
  (строгое `>`);
- Dominance: доля вертикальных слов > `COORD_TEXT_DOMINANCE_THRESHOLD`;
- слово вертикально при `h > w * aspect_t`, горизонтально при
  `w > h * aspect_t`, квадратные не учитываются;
- OOB + dominance = `high`, один признак = `medium`,
  нет = `none`;
- `HighlightsService` автоматически применяет transform только
  при `high`; `medium` не двигает координаты;
- alias-записи дедуплицируются по identity, чтобы не искажать
  веса OOB/Dominance.

`transform_bbox`:

```text
new_x0 = old_y0
new_x1 = old_y1
new_y0 = page_height - old_x1
new_y1 = page_height - old_x0
```

`transform_bbox_for_rotation`:

```text
90:  (W - y1, x0, W - y0, x1)
180: (W - x1, H - y1, W - x0, H - y0)
270: (y0, H - x1, y1, H - x0)
```

Для 90/270 `W/H` — размеры уже повёрнутой страницы
(`page.rect`), а не исходного PDF.

## 4. Добавленные тесты

| Файл | Что покрывает |
|---|---|
| `tests/test_coordinate_diagnostics.py` | 45 проверок OOB/Dominance, строгие пороги, aspect, пустые/нулевые страницы, dedupe, transform guards |
| `tests/test_coordinate_rotation.py` | 25 проверок rotation 0/45/90/180/270/360/-90, manual override, anomaly high/medium, phrase/out-of-page/zero-area |
| `tests/test_rotation_pdf_integration.py` | 5 проверок реального PDF: highlight bbox совпадает с rendered text для 0/90/180/270 |
| `tests/test_highlights_transform_matrix.py` | существующая матрица режимов transform |
| `tests/test_highlight_hard_tokens.py` | 19 hard-token highlight проверок |
| `tests/test_fts5_search_backend.py` | 6 hard-query FTS5 проверок |

Покрытие:

```text
coordinate_diagnostics.py  97 %
highlights_service.py      79 % (в связке с transform-тестами)
overall                    75 %
```

Непокрытые строки `transform_bbox`/`transform_bbox_for_rotation`
— защитные проверки, недостижимые для конечных валидных bbox
(`ny1 <= ny0` математически невозможно при `x1 > x0`).

## 5. Проверки

```text
unit/API .... 825 passed
smoke ....... 20 passed
full ........ 845 passed
coverage .... 75 %
ruff ........ passed
mypy ........ 160 files
lint ........ 5 kept, 0 broken
docs ........ Errors: 0
```
