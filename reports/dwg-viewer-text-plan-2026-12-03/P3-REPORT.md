# P3 — CAD completeness: отчёт

Дата: 2026-12-04  
Статус: **частично выполнено**; XREF/underlay/full raster — внешне заблокированы.

## 1. Реализовано

### Wipeout inverted

- `WipeoutClipMode::Inside` → geometry kind `wipeout_inverted`;
- JS рисует background-маску **вне** boundary (evenodd full canvas + polygon hole);
- test `test_dwg_inverted_wipeout_masks_inside`.

### Leader

- `EntityType::Leader` → polyline по `leader.vertices`;
- lineweight/color/layer сохраняются.

### Dimension geometry

- `Dimension.base().block_name` разворачивается через
  `doc.entities_in_block`;
- anonymous dimension blocks дают линии/стрелки/текст;
- модель SDD-005 выросла 702 → 812 entities.

### Raster image

- `RasterImage.corners()` → geometry kind `image`;
- bbox + file_path placeholder;
- **не** реальные пиксели: ImageDefinition/file serving не реализованы.

### CTB ByLayer

- `SceneLayer.aci` добавлен;
- JS `_entityAci`: ACI 0/256/None → layer ACI;
- CTB styles теперь работают для ByLayer.

### Plot DPI

- `SceneArtifact.plot_dpi` (default 96);
- `DDS_PLOT_DPI` env для sidecar;
- JS lineweight: `mm * plot_dpi / 25.4`.

### Table

- merged cells/spans/block placeholders — из P0/P1;
- cell backgrounds/borders styles не завершены.

## 2. Не реализовано / невозможно

### XREF

Нет загруженных xref-файлов; DWG содержит только пути. Без доступа к
внешним DWG рендер невозможен.

### PDF underlay

Нужны underlay PDF + page index; в текущем sidecar нет underlay
pipeline.

### Raster Image pixels

Нужна ImageDefinition + безопасная выдача файла; сейчас placeholder.

### Full CTB/STB

- ByLayer — done;
- named STB UI — no;
- true color/plot style per viewport — no.

### Table cell styles/borders

merged cells done; полный CellStyle/background/border — no.

### MultiLeader

Не разворачивается; Leader — да.

## 3. Проверки

```text
unit              1395 passed, 5 skipped
smoke             108 passed
Rust               8 passed
ruff / mypy / lint clean
cargo fmt          clean
bundle             актуален
app                127.0.0.1:8144  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Release:

```text
dist/dds-1.2.7.zip
sha256 cf0dd20151abc219873508acd723139850601f759a1e555b13d9527924fa9090
manifest 5f1dcfb4524c9685672f930abf721cb58e70731452aa2ddddd66012b94bed1e6
verify ok
```

## 4. Вывод

P3 нельзя назвать полным CAD completeness: XREF/underlay/real raster
требуют внешних файлов и отдельного asset pipeline. Всё, что можно
сделать из текущего DWG без внешних ресурсов, реализовано:
inverted wipeout, leader, dimension blocks, layer ACI, plot DPI,
raster placeholder.
