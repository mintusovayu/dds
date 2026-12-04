# Phase 5 — Polygon clip + plot scale: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 6.

## Задачи фазы

| Задача | Статус |
|---|---|
| `clip_boundary_handle` | done |
| Polygon clip в viewer | done |
| Fallback rect | done |
| Paper units | done |
| Ruler mm/units | done |
| 96 dpi lineweight | done |
| Device DPI | ограничение |

## 1. Polygon clip

Rust:

- `PaperViewport` теперь получает `clip_boundary_handle`;
- `viewport_clip()` поддерживает `LWPOLYLINE`, `POLYLINE2D`, `POLYLINE`, `CIRCLE`;
- clip polygon отдаётся в `VIEWPORT.geometry.points`;
- `for_layout` строит `SceneClip` из этого polygon;
- если boundary нет — fallback на прямоугольник viewport.

Frontend:

```js
scene.clip.points -> ctx.beginPath()/lineTo()/closePath()/clip()
```

Fallback — page extents.

## 2. Plot scale / units

- `paper_unit_mm` (MEASUREMENT);
- `drawing_units` (INSUNITS);
- ruler: drawing units + mm + angle;
- lineweight: mm → px через 96 dpi;
- paper mode white background.

Физический DPI plot device не хранится в DWG; для PDF/plotter нужен
page setup. Это ограничение, не ошибка геометрии.

## 3. Тесты

- `test_scene_custom_viewport_clip_polygon`;
- `test_scene_for_layout_exposes_clip_and_units`;
- paper visual regression;
- layout audit 42/42.

## 4. Проверки

```text
unit              1387 passed, 5 skipped
smoke             106 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
cargo fmt          clean
app                127.0.0.1:8129  ready
```

## 5. Ограничения

- клип выполняется Canvas-путём; точная обрезка линий/полилиний
  на сервере (ClippingPortal) не реализована;
- hit-test/selection вне clip polygon теоретически может выбрать
  невидимую сущность;
- DPI конкретного plot device не учитывается.

## Следующая фаза

Phase 6 — TABLE + corpus delta + release/UAT.

## 6. Дополнительно: SHX signed displacement

Во время проверки обнаружена причина «развалившихся» SHX-глифов:
команды 8/9 используют **signed byte displacement**, а не unsigned.
Исправлено в `shx_font_reader.py`:

```python
disp(value) = value - 256 if value >= 128 else value
```

После фикса `ГОСТ` рендерится целыми штрихами (baseline
`tests/smoke/baselines/dwg-shx.png`).

## 7. Регрессия: шрифты и скорость

Проблема: широкий alias `GOST → azomix.shx` подменял обычный TTF-стиль
`GOST type A` грубыми SHX-штрихами. Это дало «развалившиеся» буквы и
лишнюю работу при каждом открытии.

Исправлено:

- `GOST` больше **не** маппится на SHX по умолчанию;
- SHX применяется только к явным `ISO3098`/`ISOCP`/`SHX`-стилям
  или через `DDS_SHX_FONT_MAP`;
- `ShxFontReader` кэширует разобранный шрифт;
- `ShxTextService` не переобрабатывает уже обогащённую сцену;
- signed displacement команд 8/9 исправлен (см. §6).

Результат на SDD-001:

```text
text_paths: 0 (TTF fallback)
first layout open: ~0.6 s вместо ~11 s
layout audit: 10 docs / 42 layouts / 0 failures
```

## 8. Скрытые объекты / invisible / wipeout

Добавлено:

- `EntityCommon.invisible` → entity не попадает в scene;
- layer `off`/`frozen` → `visible=false`;
- `WIPEOUT` → geometry `kind=wipeout` с clipping boundary в WCS;
- frontend рисует wipeout после текста как mask (paper white / model background);
- wipeout с `USE_CLIPPING_BOUNDARY` и polygonal boundary.

Это устраняет наложение скрытого текста и «пропавшие» маски.

## 9. Обрезанные листы (SDD-004)

Причина: `for_layout` брал **первый** VIEWPORT, а не страничный.
В SDD-004 первым оказался маленький viewport штампа — clip обрезал
почти весь лист.

Исправлено: clip строится по **наибольшему** viewport (по площади).
Добавлен regression test `test_scene_for_layout_clips_to_largest_viewport`.

Проверка SDD-004: clip снова на весь лист, таблица и штамп видны.

## 10. Per-viewport clipping (SDD-005 / SDD-004)

Ранее весь model content каждого viewport выводился на лист без
собственного clip. Из-за этого текст/линии из соседнего viewport
попадали в чужую область и выглядели как «лишние» объекты.

Исправлено:

- VIEWPORT handle теперь `viewport:<id>`;
- transformed entities имеют `vp<id>:` prefix;
- frontend строит `viewportClips` и обрезает каждый entity по его
  viewport rectangle;
- page-level clip остаётся fallback.

Результат:

- SDD-004 снова полный лист;
- SDD-005 дубли вне viewport больше не выводятся.
