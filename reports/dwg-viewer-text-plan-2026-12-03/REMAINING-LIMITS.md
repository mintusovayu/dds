# Оставшиеся ограничения и причины

## 1. paper_unit_mm / paper plot scale

Реализовано:

- `SceneArtifact.paper_unit_mm` (MEASUREMENT: 1 → mm, иначе 25.4);
- ruler показывает и единицы чертежа, и мм для paper layout;
- viewport transform использует `height/view_height`;
- lineweight из entity/layer переводится в px по 96 dpi;
- hatch pattern offset/dashes масштабируются вместе с viewport.

Не реализовано полностью:

- физический plot scale для PDF/plot device: нужен page setup и DPI
  конкретного устройства; viewer использует экранные 96 dpi.

## 2. CTB/STB plot styles

Сейчас: built-in `Цвет / Монохром / Серый`, lineweights.

**Уточнение после исследования open-source:** полный CTB/STB
**возможен** через MIT-код `ezdxf.addons.acadctb` (zlib-compressed
text, ACI/named styles, lineweights). Ранее утверждение «невозможно»
было слишком сильным; нужен порт/optional dependency ezdxf.

## 3. Hatch patterns/gradients

Реализовано:

- solid fill;
- pattern lines (angle/base/offset/dashes);
- linear gradient по цветам.

Не реализовано:

- полный `.pat` library и вложенные islands;
- spherical/curved gradients;
- hatch boundary arcs/splines.

Причина: acadrust даёт pattern lines, но для полного совпадения нужен
CADCraft-подобный hatch engine с clipping islands и pattern scale.

## 4. TABLE cells

Реализовано basic:

- cell borders (rect);
- cell text, attach 1..9;
- cell width wrap;
- row/column sizes.

Не реализовано:

- merged cells, cell styles, block cells, broken tables;
- точные margins/rotation как в CADCraft table_geometry.

Причина: в доступных sample DWG таблицы — MTEXT + линии, нет TABLE
entity для визуальной проверки; код table cells компилируется, но
требует отдельного fixture/реального TABLE DWG.

## 5. Polygon viewport clip

Сейчас: paper viewport transform + bbox/rect clip.

Не реализовано:

- polygon clip boundary (`clip_boundary_handle`);
- точное разрезание линий/текста по границе.

Причина/план: нужен resolve clip boundary entity + Sutherland–Hodgman
по paper coordinates; это следующий инкремент.

## 6. SHX stroke font

Сейчас: Arial/Times/Courier family mapping.

**Уточнение:** парсер SHX **возможен** (CADCraft `fonts/shx`,
ezdxf `fonts` + `UnifiedTextRenderer`), но **font files отсутствуют**.
Без `.shx`/`.shp`/`.lff` реальный stroke font отрисовать нельзя.
LibreCAD LFF fonts are GPL-2.0; для закрытого DDS нужен другой
public-domain/Hershey источник или optional external font dir.

## 7. ГОСТ-рамка чертежа — найдена и исправлена

Рамка **есть** в DWG: она хранится в `EXTENDED_ENTITY` /
proxy-graphics, а не в обычных LINE/LWPOLYLINE и не в VIEWPORT.

Проверка `Лист0`:
- Model_Space содержит 8 `EXTENDED_ENTITY` с proxy graphics;
- decoded `CheckedProxyGraphics` даёт полилинии/текст рамки;
- ранее scene игнорировал `Extended` (kind EXTENDED_ENTITY), поэтому
  рамка отсутствовала.

Исправлено: `collect_proxy()` в scene.rs декодирует
`CheckedProxyGraphics` (circle/arc/polyline/polygon/text/color/
lineweight/transform) и добавляет рамку в сцену.

Скриншоты 09/10 теперь содержат ГОСТ-рамку и боковую колонку.

## 8. Валидность corpus

- source_unchanged=true;
- 11 sample-файлов повторно прогнаны текущим binary: stats
  `entities/text/mtext/attributes/dimensions/tables/inserts/
  nonempty_text/text_chars/effective_text_units` — **diff none**;
- значит aggregate stats валидны;
- corpus запускался до synthetic-handle/scene-layout изменений;
  per-handle provenance старого прогона не соответствует текущему
  extractor. Для handle-level correlation нужен re-run/delta.

## 9. Обновление 2026-12-04

- SHX: загружена коллекция `assets/fonts/shx` (iso3098/azomix/
  azomix_i/kst32b) и parser `ShxFontReader` (ezdxf MIT). В сцену
  текст ещё не инжектится — нужен style→font mapper.
- CTB/STB: vendored `acadctb` (MIT), API `/api/dwg/plotstyles`,
  `DDS_PLOT_STYLE_FILE`; UI применяет встроенные стили, не CTB.
- Polygon clip: добавлен clip страницы по extents; полноценный
  polygon clip (ClippingPortal) ещё нет.
- Hatch: loops/arcs/evenodd + proxy fill; остаточный артефакт
  логотипа.
