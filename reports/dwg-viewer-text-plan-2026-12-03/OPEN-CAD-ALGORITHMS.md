# Open-source DWG/DXF: алгоритмы для недостающих функций

Дата: 2026-12-04  
Цель: найти, что можно легально и практически заимствовать для DDS
viewer (CADCraft-подход), не изобретая viewport/hatch/CTB/SHX заново.

> Это исследование, а не утверждение, что всё уже внедрено. Код в DDS
> меняется отдельными инкрементами.

## 1. Рассмотренные проекты

| Проект | Язык | Лицензия | DWG/DXF | Что полезно |
|---|---|---|---|---|
| **ezdxf** | Python | **MIT** | DXF read/write; DWG нет | drawing addon, viewport clipping, CTB/STB, SHX/SHP/LFF через font manager |
| **dxf-viewer** | JS/WebGL | **MPL-2.0** | DXF | HatchCalculator (odd parity, holes), text, OCS, clipping |
| **LibreCAD / libdxfrw** | C++/Qt | **GPL-2.0** | DXF; DWG через ODA/LibreDWG | LFF/CXF stroke fonts, hatch loop classifier, pattern dedup |
| **LibreDWG** | C | **GPL-3.0** | DWG read, DWG→SVG/DXF | object decode, paper/model space, units |
| **CADCraft** | Rust | MIT/Apache-2.0 | DWG через acadrust→DXF | fonts/mtext, viewports, hatch, TABLE, plotstyle |
| **FreeCAD** | C++/Python | LGPL-2.1 | DXF/DWG через конвертеры | TechDraw/HLR, SVG/PDF, units |
| **QCAD** | C++ | GPL-3.0 (DWG plugin proprietary) | DXF; DWG plugin | DXF entities, viewports (нельзя тащить код в закрытый продукт) |
| **Open CASCADE** | C++ | LGPL-2.1 | DXF via import; DWG нет | HLR/clipping/geometry, для 2D избыточно |
| **ODA Drawings SDK** | C++ | proprietary | DWG/DXF | не open-source, не рассматриваем |

## 2. Что именно заимствовать

### 2.1 Paper units / viewport scale

**ezdxf**:
- `ezdxf.addons.drawing.properties.RenderContext.from_viewport()`;
- `DrawingPipeline.enter_viewport()` / `exit_viewport()`;
- `ClippingPortal`, `find_best_clipping_shape`;
- `ezdxf.units` (`INSUNITS`, `MEASUREMENT`).

**LibreCAD**:
- `libdxfrw` `DRW_Viewport`, paper-space flags;
- `RS_Graphic` layout/paper handling (менее полный, чем ezdxf).

**CADCraft**:
- `model_to_paper_matrix = T(center) · R(twist) · S(height/view_height) · T(-view_center)`;
- `paper_unit_mm`, PSLTSCALE.

**Брать:** матрицу CADCraft + `ClippingPortal`/rect clip ezdxf.
Физический plot scale всё равно требует DPI/page setup; viewer может
использовать 96 dpi, PDF/plotter — device DPI.

### 2.2 CTB/STB

**ezdxf `src/ezdxf/addons/acadctb.py` (MIT)** — это готовый
read/write CTB/STB:

- `load()`, `new_ctb()`, `new_stb()`;
- `ColorDependentPlotStyles` (ACI 0..255) и `NamedPlotStyles`;
- lineweight table, `scale_factor`, `apply_factor`, dithering,
  grayscale, linetype, fill/end/join styles;
- CTB binary: zlib-compressed text body; `write_content()`/`parse()`.

**Можно портировать** алгоритм в DDS Python (с attribution MIT) или
использовать ezdxf как optional dependency. Это снимает более раннее
«CTB/STB невозможно»: **возможно**, если не пытаться читать
закрытый формат вручную.

### 2.3 Hatch patterns/gradients/holes

**dxf-viewer `src/HatchCalculator.js` (MPL-2.0)** — самый полезный
алгоритм:

- `ClipCalculator`: пересечения pattern-line с boundary loops;
- сортировка узлов, `ODD_PARITY`, `OUTERMOST`,
  `THROUGH_ENTIRE_AREA`;
- обработка near-vertex/colinear edges, endpoint margin;
- результат — параметрические отрезки, пригодные для Canvas/WebGL;
- отдельно `_GenerateOddParitySegments()`.

**LibreCAD `rs_hatch.cpp` + `lc_loopclassifier` + `lc_patternlinededup`**
(GPL-2.0) — классификация внешних/внутренних loops и dedup pattern
lines; идеи полезны, код копировать только при GPL-совместимости.

**ezdxf `frontend.draw_hatch_entity` / `draw_hatch_pattern`** —
разбиение boundary paths, holes, pattern lines, gradient primitives.

**Брать:** `ClipCalculator`-подход (MPL позволяет файловое
заимствование с сохранением license notice) для odd-parity и holes;
librecad-идеи — как алгоритм, не код.

### 2.4 TABLE cells

**CADCraft `crates/render/src/table.rs`**:

- `table_covered` — merged cells с bounded marking;
- `table_geometry` — rows/columns/cell styles, merged anchor;
- borders: один сегмент на grid-edge, join;
- cell text: margins, attach 1..9, wrap width;
- broken tables/parts.

**ezdxf** не даёт готового TABLE renderer; **LibreCAD** table
поддержка ограничена. CADCraft — лучший источник.

### 2.5 Polygon viewport clip

**ezdxf**:

- `ClippingPortal` (rect/polygon/inverted);
- `ClippingStage2d`;
- `find_best_clipping_shape` / `make_inverted_clipping_shape`;
- `xclip` для block references.

**dxf-viewer**:
- `ClipCalculator` для hatch;
- OCS и matrix utilities.

**LibreCAD**:
- `LC_LoopUtils`/loop classifier для boundary loops.

**Брать:** `ClippingPortal`-style pipeline: clip before drawing primitives.
Для DDS server-side: polygon clip для line/polyline (Sutherland–Hodgman
или Cyrus–Beck) + text bbox skip; не только bbox.

### 2.6 SHX / stroke fonts

**ezdxf**:
- `ezdxf.addons.drawing.unified_text_renderer.UnifiedTextRenderer`
  поддерживает `.ttf/.ttc/.otf/.shx/.shp/.lff`;
- `ezdxf.fonts` — `make_font`, `find_best_match`, `SHX_RESOLVE_ORDER`;
- `text2path` — stroke fonts, но **fonts не bundled** (copyright).
- Docs: SHX font format undocumented, fonts must be supplied.

**LibreCAD**:
- `RS_Font::readLFF`/`readCXF`, `RS_FontChar` (block glyphs);
- bundled LFF fonts in `support/fonts`, **GPL-2.0**;
- LFF is a simple text format with polylines/arcs.

**CADCraft**:
- SHX parser `crates/fonts/src/shx`, but no fonts bundled.

**Вывод:** SHX **возможен** только при наличии `.shx`; парсер можно
портировать (ezdxf MIT / CADCraft), либо использовать LFF как
GPL-compatible fallback. Без font files — невозможно.

## 3. Лицензионная матрица

| Источник | Лицензия | Можно ли брать код в DDS |
|---|---|---|
| ezdxf | MIT | да, с copyright notice |
| dxf-viewer | MPL-2.0 | да, файл-уровень, сохранить MPL notice |
| CADCraft | MIT/Apache-2.0 | да, с attribution |
| LibreCAD | GPL-2.0 | только если DDS GPL-совместим; иначе — только идеи |
| LibreDWG | GPL-3.0 | только GPL-совместимо; иначе внешний процесс |
| FreeCAD | LGPL-2.1 | библиотечно, с LGPL условиями |
| QCAD | GPL-3.0 | только GPL; DWG plugin proprietary |
| ODA | proprietary | нет |

**Практический вывод:** лучше всего брать **ezdxf (MIT)** и
**dxf-viewer (MPL)**; CADCraft (MIT) уже частично используется.

## 4. Приоритетный план для DDS

1. **CTB/STB** — портировать/адаптировать `ezdxf.acadctb` (MIT);
   добавить `plot_style_path`; применить к lineweight/color.
2. **Polygon clip** — port `ClippingPortal`/rect+polygon; отдавать
   paper scene уже клипнутой.
3. **Hatch** — port `HatchCalculator` odd-parity; loops + holes +
   pattern families; gradient primitives.
4. **SHX** — optional `SHX_DIR`; parser/port ezdxf/CADCraft; без
   файлов оставить TTF fallback.
5. **TABLE** — port CADCraft table geometry; merged cells/styles.
6. **Paper/plot scale** — units + plot style + DPI page setup.

## 5. Ссылки

- ezdxf: <https://github.com/mozman/ezdxf>
- ezdxf CTB: <https://ezdxf.readthedocs.io/en/stable/addons/acadctb.html>
- ezdxf drawing: <https://ezdxf.readthedocs.io/en/stable/addons/drawing.html>
- ezdxf text2path: <https://ezdxf.mozman.at/docs/addons/text2path.html>
- dxf-viewer: <https://github.com/vagran/dxf-viewer>
- LibreCAD: <https://github.com/LibreCAD/LibreCAD>
- LibreDWG: <https://github.com/LibreDWG/libredwg>
- CADCraft: <https://github.com/storytold/cadcraft>
- FreeCAD: <https://github.com/FreeCAD/FreeCAD>
