# DWG viewer: visual fidelity analysis (2026-12-04)

## 1. Метод

Сравнивались:

- одна и та же страница PDF (`pymupdf` render);
- native DWG в viewer;
- сцена API (`/dwg/scene?layout=...`) и поля acadrust;
- исходники CADCraft: DWG → DXF bridge, `fonts/mtext`,
  `render/text_entity`, `render/viewports`.

Скриншоты: [09-paper-title.png](../phase-f-screenshots/09-paper-title.png),
[10-paper-table.png](../phase-f-screenshots/10-paper-table.png),
[08-text-layout-sdd.png](../phase-f-screenshots/08-text-layout-sdd.png).

## 2. CADCraft: что важно в его алгоритмах

CADCraft не рендерит acadrust entities напрямую. По
[architecture.md](https://github.com/storytold/cadcraft/blob/main/docs/architecture.md)
он конвертирует DWG через acadrust в DXF, затем читает DXF в свою
модель и строит display list.

Ключевые места:

| CADCraft | Алгоритм |
|---|---|
| `crates/fonts/src/mtext.rs` | `MTextParams`: insert, width, attach 1..9, line spacing, width factor, oblique; `layout_mtext_with` режет строки по `rectangle_width`, считает baselines, применяет attach. |
| `crates/render/src/text_entity.rs` | TEXT: `align_pt`, `halign`/`valign`, rotation, width factor; MTEXT: attach/width/line spacing. |
| `crates/render/src/viewports.rs` | paper layout viewport: `model_to_paper_matrix()` (`scale = height / view_height`, view twist), clip to viewport rectangle, model↔paper conversion. |
| `crates/io` | DWG → DXF, paper units, plot styles, layouts. |

Прямой acadrust-scene в DDS не имел этих слоёв: мы теряли
attachment/width/alignment, не материализовали viewport и рисовали
весь Model (в PDF-import DWG это несколько страниц PDF).

## 3. Найденные причины

### 3.1 Model vs paper

`LST-001` содержит 8 paper layouts; каждый — `VIEWPORT` на фрагмент
модели. Старый scene:

- Model: все 8 страниц;
- paper: только `VIEWPORT` как `unsupported`, без содержимого.

Поэтому PDF page 1 и DWG Model визуально не совпадали: в Model
несколько таблиц/страниц, а в paper было пусто.

**Исправлено:** materialize viewport: model entities преобразуются
матрицей `paper = center + R(scale * (model - view_center))`, clip по
bbox viewport; paper layouts теперь содержат страницу. По умолчанию
открывается первый paper layout.

### 3.2 Текст: потеря layout-полей

Старый scene отдавал только:

```text
text, anchor(insertion_point), height, rotation
```

Не отдавались:

- TEXT `alignment_point`, `horizontal_alignment`, `vertical_alignment`;
- MTEXT `attachment_point`, `rectangle_width`, `line_spacing`;
- `width_factor`, `oblique`, style.

Canvas рисовал `fillText` в одну строку с `font = max(8px, height*scale)`.
Отсюда:

- все MTEXT — одна строка;
- текст не центрировался по attachment;
- при fit тысячи фрагментов получали 8 px и превращались в «шум»;
- привязка визуально смещалась.

**Исправлено:** scene format v6:

```text
text_layout: halign, valign, attach, width, line_spacing,
             width_factor, oblique, style
```

TEXT anchor = `alignment_point` при наличии; Canvas:

- перенос по `width`/bbox;
- attach 1..9 и halign/valign;
- baseline/line spacing;
- width factor;
- минимальный размер 1.2 px вместо 8.

### 3.3 Прогрессивная загрузка

`_loadVisible` заменял `STATE.scene` результатом viewport и отправлял
`min_span`, поэтому при pan/zoom часть уже загруженных элементов
исчезала.

**Исправлено:**

- `entityMap` merge, а не replace;
- padded viewport 12%;
- initial `limit=200000`;
- без `min_span`;
- текст рисуется после линий.

### 3.4 Что сделано во втором слое

После первого разбора добавлены:

- paper mode: белый лист, инверсия светлых цветов, чтобы PDF-import
  выглядел как PDF, а не как белые линии на чёрном;
- hatch/solid fill geometry (`fill`) и отрисовка заливок под линиями;
- TABLE bbox вместо нулевого rect;
- font mapping: Arial/Times/Courier по style;
- centered zoom для `+`/`−` и поиск с ограниченным fit;
- feed-back: `3rd Party` больше не рвётся на две строки из-за
  bbox-fallback; wrap только по явному MTEXT rectangle width;
- layer counts пересчитываются на layout.

Сейчас close-up таблицы (`11-table-closeup.png`) читаем и
сопоставим с PDF по структуре; титул (`09-paper-title.png`) близок
к PDF page 1.

### 3.5 Что ещё не совпадает

- paper units/viewport scale: таблица на листе занимает меньшую
  часть страницы, чем в PDF;
- hatch patterns/gradients и plot styles/lineweights;
- `TABLE` cells как отдельная геометрия (в PDF-import это в
  основном MTEXT + линии);
- SHX/TTF mapping — только семейство Arial/Times/Courier, без
  реального SHX;
- viewport clip по bbox, без точного polygon clip.

Это следующий слой: paper units/plot styles + полный viewport clip +
table/hatch geometry + SHX fonts.

## 4. Проверки

```text
unit                                  1373 passed, 5 skipped
smoke                                 101 passed
Rust dwg_extract                      5 passed
ruff / mypy / lint-imports            clean
```

## 5. Ссылки

- [CADCraft repository](https://github.com/storytold/cadcraft)
- [architecture.md](https://github.com/storytold/cadcraft/blob/main/docs/architecture.md)
- [fonts/mtext.rs](https://github.com/storytold/cadcraft/blob/main/crates/fonts/src/mtext.rs)
- [render/text_entity.rs](https://github.com/storytold/cadcraft/blob/main/crates/render/src/text_entity.rs)
- [render/viewports.rs](https://github.com/storytold/cadcraft/blob/main/crates/render/src/viewports.rs)


## 6. Tool palette / ruler

[12-tool-palette-ruler.png](../phase-f-screenshots/12-tool-palette-ruler.png):
выбор, панорама, линейка, fit, сброс; расстояние в единицах
чертежа и мм для paper layout, угол.

## 7. ГОСТ-рамка и proxy graphics

Причина отсутствия рамки — не VIEWPORT, а `EXTENDED_ENTITY` с
proxy-graphics. `collect_proxy()` декодирует `CheckedProxyGraphics`
и рисует рамку/боковую колонку. См. скриншоты 09/10.

## 8. Hatch fill

Переход на boundary loops + arcs + Canvas `fill("evenodd")`;
остаточный артефакт логотипа — незамкнутый proxy/boundary path.
