# DWG Viewer: анализ и план дальнейшей разработки

Дата: 2026-12-04  
Состояние: demo `http://127.0.0.1:8122/`, full corpus завершён.

## 1. Что уже работает

| Блок | Состояние | Доказательство |
|---|---|---|
| DWG parse | 39 959 / 39 981 (99.945%) | `CORPUS-COMPLETE.md` |
| TEXT/MTEXT/attrs/dims | извлечение + FTS | unit + corpus |
| Layouts/paper | model→paper viewport transform | screenshots 09/10 |
| ГОСТ-рамка | proxy-graphics decoded | screenshot 09 |
| Viewport outline | **убран** из отрисовки | screenshot 09 |
| Толщина ГОСТ-рамки | 0.13 mm cap | screenshot 09 |
| Layers/properties | палитра, BBox, единицы | screenshot 12 |
| Ruler | drawing units + mm + angle | screenshot 12 |
| Pan/zoom/fit/tiles | viewport cache | smoke |
| Table cells | basic borders/text | Rust test |
| Hatch fill | loops/arcs + even-odd | screenshot 13 |
| CTB/STB parser | vendored MIT, API | `/api/dwg/plotstyles` |
| SHX parser | ezdxf MIT + 4 fonts | `test_shx_font_reader.py` |

## 2. Проблемные места

### P1. Hatch boundary paths
- остаётся артефакт логотипа (самопересечение/незамкнутый loop);
- нет odd-parity, islands, pattern families;
- gradient только linear.

### P2. SHX не в сцене
- парсер и коллекция есть;
- нет style→font mapper;
- текст всё ещё TTF/Canvas;
- нет API/кэша glyph paths.

### P3. CTB/STB не в UI
- парсер/API работают;
- frontend не применяет ACI/lineweight;
- scene не отдаёт ACI.

### P4. Polygon clip
- есть page extents clip;
- нет clip boundary из viewport (`clip_boundary_handle`);
- нет polygon clipping линий/полилиний.

### P5. TABLE
- basic cells;
- нет merged cells, cell styles, block cells, broken tables.

### P6. Proxy graphics
- поддержаны circle/arc/polyline/polygon/text/color/lineweight/transform;
- не поддержаны все экзотические команды, штриховки, вложенные transform-семантики;
- legacy text encoding — UTF-8 lossy.

### P7. Corpus provenance
- aggregate stats валидны;
- handle-level старее текущего extractor;
- нужен re-run/delta для точной корреляции.

### P8. Performance/limits
- scene до 20k entities per request;
- paper proxy даёт +556 полилиний;
- нужен streaming/tiles/level-of-detail для больших листов.

### P9. Production/UAT
- target DB schema/backup/migration;
- Windows sidecar;
- release rebuild;
- UAT на реальных DWG.

## 3. План по фазам

### Phase 0 — стабилизация текущего UI (1–2 дня)
- [x] убрать VIEWPORT outline;
- [x] cap lineweight ГОСТ-рамки 0.13 mm;
- [ ] regression screenshot tests (paper title/table);
- [ ] проверка всех layout’ов на demo набора;
- DoD: screenshots 09/10 стабильны, smoke 102.

### Phase 1 — Scene contract v2 (3–5 дней) — **DONE**

- `aci`, `font`, `clip`, `hatch_loops`, `text_paths` optional fields;
- версионирование `extractor_version`;
- cache invalidation tests;
- DoD: old codecs совместимы (optional fields), unit/contract tests.

### Phase 2 — SHX integration (4–6 дней) — **DONE**
- `ShxFontReader` → `ShxTextRenderer`;
- style/font map (SHX name → file);
- inject text paths in scene for selected styles;
- cache glyph paths (LRU);
- fallback TTF;
- DoD: ISO3098 title text rendered as strokes; golden screenshot; tests.

### Phase 3 — Hatch engine (4–6 дней) — **DONE**
- port `dxf-viewer/HatchCalculator` (MPL-2.0) odd-parity;
- loops + holes + outermost;
- pattern families/gradient primitives;
- golden logo test;
- DoD: logo matches reference without left artifact.

### Phase 4 — CTB/STB UI (3–4 дня) — **DONE**
- API → frontend select;
- ACI mapping (scene `aci`);
- lineweight/grayscale;
- demo CTB screenshot;
- DoD: select CTB changes lineweights/colors; API test.

### Phase 5 — Polygon clip + plot scale (4–5 дней) — **DONE**
- ezdxf `ClippingPortal` algorithm (MIT);
- viewport clip boundary;
- paper units + plot DPI;
- DoD: clipped viewport sample; ruler mm; tests.

### Phase 6 — TABLE + corpus + release (5–7 дней) — **CODE/UAT/RELEASE DONE; CORPUS/TARGET BLOCKED**
- merged cells/styles/block cells;
- corpus delta re-run for handle-level;
- target backup/migration, sidecar, index job;
- UAT/release 1.2.0 rebuild;
- DoD: UAT checklist, corpus delta, release SHA.

## 4. Приоритеты

1. Hatch (визуальный дефект).
2. SHX (инженерный текст).
3. CTB UI.
4. Polygon clip.
5. TABLE.
6. Corpus delta/release.

## 5. Метрики качества

```text
unit >= current 1379
smoke >= 102
Rust >= 6
ruff/mypy/lint clean
screenshot regressions: 09,10,13
no viewport outlines in paper screenshots
```

## 6. Риски

- SHX/TTF metrics differ → line breaks; golden tests.
- CTB ACI → true color edge cases.
- Hatch self-intersections → need robust odd-parity.
- Proxy graphics unknown commands → fallback.
- GPL sources (LibreCAD/LibreDWG) — только идеи, не код.


P0 render-model: см. P0-REPORT.md.
