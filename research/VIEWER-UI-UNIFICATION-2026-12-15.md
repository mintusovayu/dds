# DDS: унификация toolbar PDF / DWG / Office

Версия: 1.4.54

## Что сделано

- Общий host toolbar — `.doc-nav` в `.doc-nav-controls`; проверки
  PDF-режима (`.doc-nav-checks`) скрываются только в DWG/native.
- Единый набор классов/подписей: `viewer-toolbar`, `doc-pager`,
  `doc-zoom-controls`, `doc-nav-btn`, `doc-page-jump`, `doc-zoom-value`,
  `doc-zoom-fit`.
- PDF сохранил существующие wheel zoom, drag-pan, fit-width/page,
  page navigation, reading mode и подсветку; его toolbar обёрнут в
  общий `viewer-toolbar` и восстанавливается после выхода из DWG.
- DWG:
  - toolbar перенесён в `.doc-nav`;
  - layout select, zoom label, zoom `−/+`, reset, fit-width/page,
    gray, overlay — в общей панели;
  - глобальный fullscreen используется вместо дублирующей кнопки;
  - слои, wheel/pan, keyboard, tile-кэш и Z-order сохранены;
  - старый вертикальный toolbar скрыт.
- Полноэкранный `DwgViewer` не изменён: `select`, `pan`, `ruler`, `fit`,
  `clear`, `calibrate`, `reset calibration`, plot style, layout, search,
  слои/opacity и свойства сохранены.
- Office PDF:
  - панель перенесена в `.doc-nav`;
  - одна страница, page pager, zoom/reset/fit;
  - wheel zoom, drag-pan, keyboard, high-DPI запрос страницы;
  - direct и archive используют один путь;
  - заголовочный счётчик страниц показывает Office-файл.
- В fullscreen toolbar остаётся доступным; `.doc-nav` больше не
  скрывается в полноэкранном режиме.
- Обновлены behavior/aspects и `AGENTS.md`; добавлены статические
  guardrails и smoke-тесты.

## Проверки

```text
full pytest: 1933 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

Тесты:
- `tests/smoke/test_dwg_viewer.py` — shared toolbar, layout/zoom/fit,
  gray/overlay, layers, wheel/pan, PDF↔DWG switch, Office wheel/pan,
  high-DPI, fullscreen tool list;
- `tests/test_dwg_viewer_surface_contract.py` — mandatory markers/tests;
- existing PDF interaction/reading tests — 112 passed in smoke run.

## Release 1.4.54

```text
release:
1430ae9f04b7d98d7e0fe35962a6295571da365d5ecadf07472e139b80586870

target bundle:
c0d2b7b6fa4cbc9bba35de97e1bf07081af049aeadc3c8210d5c9a3e2ca238da
```
