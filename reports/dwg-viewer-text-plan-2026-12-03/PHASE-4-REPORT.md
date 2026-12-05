# Phase 4 — CTB/STB UI: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 5.

## Задачи фазы

| Задача | Статус |
|---|---|
| CTB/STB parser | done (vendored MIT) |
| API `/api/dwg/plotstyles` | done |
| Frontend select | done |
| ACI mapping | done |
| Lineweight mapping | done |
| Grayscale | done |
| Golden screenshot | done |

## 1. Backend

- `dds_core/infrastructure/acadctb.py` — CTB/STB parser (MIT);
- `PlotStyleService` — загрузка ACI/named styles;
- `GET /api/dwg/plotstyles`;
- `DDS_PLOT_STYLE_FILE` — путь к CTB/STB.

Demo:

```json
{
  "available": true,
  "name": "demo.ctb",
  "styles": [{"aci": 1, "color": [0,0,0], "lineweight": 0.25}]
}
```

## 2. Frontend

`dwg_viewer.js`:

- при открытии viewer `GET /api/dwg/plotstyles`;
- если доступно — option `CTB/STB: <file>`;
- `_ctbStyle(aci)` — lookup;
- `_displayColor(..., aci)` — ACI color, grayscale;
- `_plotLineweight(entity)` — CTB lineweight;
- применение к линиям, полилиниям, тексту, hatch, SHX text_paths.

## 3. Golden test

`test_dwg_ctb_plot_style_visual`:

- две линии с ACI 1/2;
- CTB: ACI1 красный 0.5 мм, ACI2 синий 0.2 мм;
- baseline `tests/smoke/baselines/dwg-ctb.png`.

![CTB/STB](tests/smoke/baselines/dwg-ctb.png)

## 4. Проверки

```text
unit              1386 passed, 5 skipped
smoke             106 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8128  ready
```

## 5. Ограничения

- ACI 256 (ByLayer) пока не маппится в CTB — нужен layer ACI;
- named STB styles API читает, UI применяет по ACI;
- plot preview/PDF device DPI — Phase 5/6;
- CTB file должен быть задан через `DDS_PLOT_STYLE_FILE`.

## Следующая фаза

Phase 5 — Polygon clip (`ClippingPortal`) + plot scale.
