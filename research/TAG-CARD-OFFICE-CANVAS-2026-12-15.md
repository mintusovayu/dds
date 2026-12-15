# DDS 1.4.57: сворачиваемая карточка тега и границы Office canvas

## Панель тегов

- `#tag-card` получила кнопку-заголовок `button.tag-card__header`;
- тело карточки вынесено в `.tag-card__body`;
- в заголовке используются те же SVG-иконка и шеврон, что у панели
  «Влияющие документы»: `M4 6h16M7 12h10M10 18h4` и `M9 18l6-6-6-6`;
- анимация `transform 160ms ease`: левая иконка из `-90deg` в `0`,
  шеврон из `0` в `90deg`;
- `aria-expanded`, `aria-controls`, `DdsControlState.setExpanded`;
- состояние запоминается по каноническому тегу в localStorage
  `dds.tag.card.open.<tag>`; по умолчанию карточка раскрыта;
- заголовок остаётся sticky, тело скрывается через `.tag-card__body`;
- модальная карточка остаётся раскрытой и без кнопки сворачивания.

## Office PDF/DOC/XLSX: границы холста

Причина:

- `.native-office-pdf__viewport` был ограничен `max-width:1100px` и
  `height:calc(100vh - 330px)`;
- `.native-office-pdf` имел padding/margin;
- fit-width дополнительно ограничивался 1100px;
- `.doc-native-surface` имел `overflow:auto`.

Исправлено:

- viewport растянут на весь видимый `.doc-native-surface`:
  `flex:1 1 auto`, `width:100%`, `min-height:0`, `max-width:none`,
  без margin;
- Office surface получил `overflow:hidden` и flex-контейнер;
- fit-width считается от фактической ширины viewport, fit-page — от
  фактической высоты; cap 1100 удалён;
- clipping теперь происходит только по реальному краю холста;
- сохранены transform free-pan, wheel zoom, high-DPI, состояние и
  страничная навигация.

## Аспекты

- `ui_optimization`: `tag-card-collapsible`;
- `ui_experience`: `panel-build-pattern`;
- `visual_design`: `shared-collapse-motion`;
- `documents_preview`: `office-pdf-canvas-boundary`;
- `test_quality`: smoke/static guardrails.

Тесты: `tests/smoke/test_tag_card.py`,
`tests/smoke/test_dwg_viewer.py` (Office canvas), static guardrails в
`tests/test_dwg_viewer_surface_contract.py`.

## Проверки 1.4.57

```text
full pytest: 1939 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

## Релиз 1.4.57

```text
release:
6f4e9bf74bc4ae8bf91454bd5c04ae2200a2701b061948f8cdc1df7e38d13dd0

target:
dist/dds-1.4.57-target-deploy.zip
ee30403cf0c1e00eabd410d85fabc403fa2309c8ebf36065345ee188fdcc1c47
```

## 1.4.58: исправление релизной сборки карточки тега

Причина дефекта 1.4.57: `dds_web/static/css/base.css` с правилами
сворачивания не попал в коммит `8cd9f45`; релиз 1.4.57 был собран из HEAD,
где уже был новый `tag_card.js`, но ещё старый `base.css`. Отсюда:

- кнопка-заголовок получала браузерное оформление;
- `eyebrow` и `tag` оставались inline;
- класс `is-open` переключался, но правило скрытия `.tag-card__body`
  отсутствовало, поэтому клик не давал визуального эффекта.

Исправлено:

- CSS-изменения включены в коммит и релиз;
- добавлен общий `DdsPanelToggle` (`panel_toggle.js`) для иконки,
  шеврона, анимации и синхронизации `aria-expanded`/`hidden`;
- сворачивание больше не зависит от CSS-правила: `body.hidden` и
  `aria-hidden` переключаются JS-ом;
- добавлена компактная сводка `Источники/Связи/Контекст` в свёрнутом
  состоянии;
- release gate `tests/test_release_bundle.py` теперь проверяет, что
  CSS-файлы также закоммичены.

## Проверки 1.4.58

```text
full pytest: 1941 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

## Релиз 1.4.58

```text
release:
c9ec208f73a9be048b0722b730a49b684b0941ce266c75c755cb944efb014c05

target:
dist/dds-1.4.58-target-deploy.zip
a52d1e3248c8e81b640aa6bfa06d5ca1c7d5cb31e17e823ea119eece5cd08362
```
