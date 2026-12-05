# CADCraft: изученные алгоритмы и применимость в DDS

Источник: <https://github.com/storytold/cadcraft> (sparse clone:
`crates/fonts`, `crates/render`, `crates/doc`, `crates/io`, `docs`).
Цитаты — ссылки на исходники, код не копировался.

## 1. Общая архитектура

CADCraft не рендерит acadrust-модель напрямую:

```text
DWG → acadrust → DXF bytes → CADCraft dxf_read → Drawing
     → render::build → DisplayList → wgpu / CPU PNG / PDF / SVG
```

Это важно: layout/viewport/text semantics восстанавливаются на DXF
уровне, а не из acadrust entities. В DDS сейчас прямой acadrust-scene,
поэтому часть семантики пришлось реализовать самим.

- [architecture.md](https://github.com/storytold/cadcraft/blob/main/docs/architecture.md)
- `crates/io`: DXF read/write, PDF/SVG/PNG export
- `crates/render`: display list, viewports, hatch, table, text, plot styles

## 2. TEXT / MTEXT

| Что | Где | Алгоритм |
|---|---|---|
| Plain MTEXT | `crates/fonts/src/mtext.rs::plain_mtext` | `\P`/`\N` → `\n`, `\~` → space, stacked fractions, braces, unknown codes as typed |
| MTEXT params | `MTextParams` | `insert`, `height`, `width` (rectangle), `attach` 1..9, rotation, line spacing, width factor, oblique, columns |
| Wrap | `layout_mtext_with` | words wrap at spaces to `rectangle_width`; over-wide word splits by Thai words; `width=0` no wrap |
| Baselines | same | first line below top; `5/3 * line_spacing` pitch; attach row 0/1/2 selects top/middle/bottom |
| Attach | same | col 0 left, 1 center, 2 right; block bounds + per-line x placement |
| TEXT align | `crates/render/src/text_entity.rs::text_params` | `insert` + `align_pt`, `halign`/`valign`, width factor, oblique |
| Bidi/columns | `mtext.rs` | Unicode bidi reorder; dynamic columns |
| Fonts | `crates/fonts/src/ttf.rs`, `shx/mod.rs` | TTF/OpenType outlines via skrifa; SHX pen programs; fallback/FONTALT |

**Что DDS уже использует:** `text_layout` (halign/valign/attach/
rectangle_width/line_spacing/width_factor/oblique/style), wrap,
attach, baseline, font family mapping (Arial/Times/Courier), white
paper mode.

**Что можно взять дальше:** реальный SHX parser (нужны font files),
TTF glyph outlines, CJK fallback, columns, bidi reorder, точные
font metrics для wrap.

## 3. Paper units / layouts / viewports

`crates/render/src/paper.rs`:

- `paper_unit_mm`: `MEASUREMENT=1` → 1 mm, иначе 25.4.
- `page_unit_mm` / `unit_mm_of`: mm на paper unit для layout.
- `PaperSize`, margins, sheet/printable area.

`crates/render/src/viewports.rs`:

```text
viewport_rect = center ± width/2, height/2
s = viewport.height / viewport.view_height
model_to_paper = T(center) · R(twist) · S(s) · T(-view_center)
```

- viewport id 1 = paper itself, not drawn;
- hidden/off/frozen layer → only border or nothing;
- clip to rectangle or polyline clip boundary;
- `PSLTSCALE`: line dashes scaled `1/s` on paper;
- frozen layers removed inside viewport;
- `viewport_content` builds model clipped to area;
- paper units used for lineweight/hatch/plot.

**DDS сейчас:** server materializes model through viewport, paper
layouts have content, paper default, paper white mode, table bbox fit.
**Не хватает:** реальный `paper_unit_mm` для lineweight/hatch scale,
polygon clip boundary, frozen layers per viewport, PSLTSCALE.

## 4. Plot styles / lineweights

`crates/render/src/plotstyle.rs`:

- `Styler` applies CTB/STB by object colour/layer;
- plot style can replace colour and lineweight;
- colour 7 prints black on paper;
- lineweights drawn only if enabled;
- end/join caps controlled by style.

`EntityCommon.line_weight` is `ByLayer/ByBlock/Default/Value(mm)`.

**DDS сейчас:** lineweight from entity/layer is exported and rendered
as `lineweight*2 px` (clamped), white paper, colour inversion.
**Не хватает:** CTB/STB tables, plot style replacement, exact mm→px,
paper plot scale, transparency.

## 5. Hatch

`crates/render/src/hatch.rs`:

- boundary paths → loops; even-odd fill triangles;
- solid / `SOLID` / gradient;
- pattern lines from `.pat` library; scale/angle; dense pattern
  falls back to solid at screen resolution;
- gradient (linear/spherical/hemispherical/curved) via colour-step
  triangles;
- clipping to loops and viewport.

**DDS сейчас:** solid `fill` from line/polyline boundary edges;
fills drawn under lines; alpha.
**Не хватает:** pattern lines, gradients, holes/islands, hatch scale,
boundary arcs/splines.

## 6. TABLE

`crates/render/src/table.rs`:

- `table_covered`: merges, bounded marking;
- `table_geometry`: rows/columns/cell styles, merged anchor;
- borders: one segment per grid edge, joined while unchanged;
- cell text: margins, cell align (1..9), cell height, wrap width;
- broken tables/parts.

**DDS сейчас:** table is only a bbox rect; PDF-import sample uses
MTEXT + lines, so table cells not visible as TABLE.
**What can use:** implement cell rectangles/borders/text from
`Table.rows[].cells[].contents`, `row.height`, `column.width`,
`insertion_point`, `horizontal_direction`; output one SceneEntity per
cell text/border.

## 7. Clipping

`crates/render/src/clip.rs`:

- axis-aligned rect clip for viewports;
- polygon clip boundary (Sutherland–Hodgman style);
- lines/polylines/text clipped before display list;
- limits on primitives/points.

**DDS сейчас:** entity bbox intersection only.
**Next:** implement segment clipping against paper viewport rect at
server transform; text skip if outside; polygon clip later.

## 8. Fonts

- TTF/OpenType via `skrifa`, per-character fallback, FONTALT;
- SHX compiled container parser + pen program;
- no fonts bundled in CADCraft repo; resolves from drawing dirs/
  `CADCRAFT_SHXPATH`.

**DDS сейчас:** CSS family mapping only.
**What can use now:** family fallback + measureText; no SHX without
font files. Could port SHX parser and load fonts from RD/target later.

## 9. Что применимо в DDS сейчас

| CADCraft алгоритм | DDS статус |
|---|---|
| MTEXT width/attach/line spacing | **implemented** |
| TEXT align_pt/halign/valign | **implemented** |
| viewport model→paper transform | **implemented** |
| paper white/plot page | **implemented (viewer)** |
| solid hatch fill | **implemented** |
| hatch pattern lines | **basic implemented** |
| lineweight | **implemented basic** |
| TABLE cell borders/text | **basic implemented** |
| built-in mono/gray plot styles | **implemented** |
| gradient hatch | **linear basic implemented** |
| CTB/STB file parsing | **impossible without format/converter** |
| exact plot scale/lineweight mm->px | partial |
| built-in mono/gray plot style | implemented |
| TABLE cell borders/text | basic implemented |
| pattern hatch | basic implemented |
| polygon viewport clip | **rect implemented, polygon next** |
| polygon viewport clip | **rect implemented, polygon next** |
| SHX/TTF outlines | **impossible without SHX files** |

## 10. Следующий инкремент

1. paper_unit_mm + lineweight/hatch mm→px;
2. viewport rect/polygon clipping in Rust;
3. TABLE cell extraction;
4. hatch pattern lines (ANSI31 etc.) and gradients;
5. SHX parser + font search path (only if font files available);
6. plot style CTB/STB.
