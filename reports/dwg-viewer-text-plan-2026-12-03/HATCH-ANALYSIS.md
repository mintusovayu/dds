# Почему штриховка была некорректной

Пример: `1800-0000-220-SDD-001-0_NATIVE.dwg`.

## Коротко

Причин было две, и они складывались:

1. **Pattern hatch заливался сплошным цветом** перед отрисовкой линий
   pattern. Линии рисовались, но были того же цвета, что и заливка,
   поэтому визуально получался серый «solid».
2. **Масштаб страницы выбирался по аномальному VIEWPORT**
   (`[-87..3188] × [-31618..710]`), из-за чего лист сжимался в точку.
   Штриховка при этом физически была, но рассмотреть её было нельзя.

## 1. Pattern hatch → solid fill

В сцене HATCH выглядит так:

```json
{
  "kind": "HATCH",
  "geometry": {"kind": "fill", "points": [...]},
  "fill_pattern": {
    "name": "ANSI37",
    "lines": [
      {"angle": 0.785, "base": [-4106.45, 32617.15], "offset": [-2.245, 2.245], "dashes": []},
      {"angle": 2.356, "base": [-4106.45, 32617.15], "offset": [-2.245, -2.245], "dashes": []}
    ]
  }
}
```

То есть паттерн **есть** и корректно извлечён: `ANSI37`, две линии,
offset, angle.

Проблема была в JS `_drawGeometry`:

```js
ctx.fill("evenodd");                 // сплошная заливка цветом entity
if (fillPattern) _drawHatchPattern(); // линии поверх
```

Для `ANSI37` цвет entity — серый/белый; solid fill закрашивал весь
контур, а линии pattern рисовались тем же цветом. Итог — «серый
solid» вместо крестов.

Исправление:

```js
var hasPattern = !!(fillPattern && fillPattern.lines && fillPattern.lines.length);
if (!hasPattern || fillGradient) ctx.fill("evenodd");
if (hasPattern) _drawHatchPattern(...);
```

Pattern hatch больше не получает непрозрачную подложку; видны линии
`ANSI37` / `FP_1`.

## 2. Phase-shifted dash arrays теряли фазу

У `FP_1`/`FP_2` каждая линия pattern существует в трёх фазовых
вариантах. Фаза кодируется ведущими отрицательными значениями:

```text
[ 3.353, -27.127,  3.353, -27.127, -162.56 ]
[-6.096,   0.335, -5.7607,  0.335, -2.7127, -7.112]
[-15.24,   0.335, -1.6967,  0.335, -4.7447 ]
```

Старый код делал `Math.abs()` для всех dash-значений, поэтому все
три варианта начинались с dash в одной и той же точке. Вместо
непрерывной/плотной штриховки получались редкие точки.

Исправление — `_canvasDash()`:

- ведущие отрицательные значения → leading gap;
- Canvas pattern начинается с `[0, leadingGap, ...]`;
- внутренние dash/gap сохраняют знак через длину;
- масштаб `STATE.view.scale` применяется после восстановления фазы.

Теперь три фазовых слоя перекрываются и дают плотную штриховку.

## 3. Аномальный VIEWPORT ломал fit страницы

`DwgSceneArtifact.for_layout` выбирал самый большой VIEWPORT. В SDD-001
самым большим оказался:

```text
viewport:2  bbox = [-87.9, -31618.5, 0, 3188.9, 710.5, 0]
```

Его aspect ratio ≈ 0.1 — это не лист, а аномальная/модельная рамка.
Из-за неё:

- `extents` страницы становились `3276 × 32329`;
- fit сжимал весь лист до нескольких пикселей;
- казалось, что «штриховка не работает», хотя она была в сцене.

Исправление:

- page VIEWPORT выбирается только при aspect ratio 0.5..2.05;
- `extents` paper layout берутся из выбранной page-рамки, а не из
  всех transformed model entities;
- custom viewport clip отбрасывается, если его точки не лежат внутри
  paper-рамки (clip в model coordinates).

Для SDD-001 выбран корректный лист:

```text
extents = [-1208.46, -31.30, 0, -387.70, 562.70, 0]
```

## 4. FP_1/FP_2 — это stipple, а не line hatch

После phase-fix стало видно ещё одно отличие: PDF рисует верхнюю
изоляцию **точками (stipple)**, а viewer — тремя семействами
диагональных линий.

Причина: `FP_1`/`FP_2` — vendor-паттерны, которые в PDF
растеризуются как **набор точек**, а не как непрерывные штриховые
линии. Мы же соединяли dash-сегменты вдоль каждой pattern line и
получали «сетку».

Добавлен stipple-renderer для `FP_*`:

- каждая pattern line сэмплируется точками;
- шаг зависит от `offset` паттерна;
- фаза зависит от `line.angle`/номера линии;
- точки рисуются `arc(radius=0.5)`;
- `ANSI37` и line-hatch остаются линиями.

Это даёт точечную штриховку, как в PDF, вместо сетки.

## 5. Что это дало

- полный лист снова виден;
- крестовая штриховка `ANSI37` отображается как крестовая, а не
  сплошная;
- `FP_1` и другие pattern hatch рисуются линиями;
- solid hatch без pattern по-прежнему заливается цветом;
- градиентные hatch сохраняют заливку + pattern.

## 6. Проверки

```text
unit              1395 passed, 5 skipped
smoke             108 passed
Rust               8 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8149  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Скриншоты:

- `reports/phase-f-screenshots/23-sdd001-page-hatch.png` — весь лист;
- `reports/phase-f-screenshots/26-sdd001-hatch-fixed-final.png` — SDD-001 крупно;
- `reports/phase-f-screenshots/31-sdd004-hatch-final.png` — SDD-004 после phase-fix;
- `reports/phase-f-screenshots/41-sdd004-stipple-final2.png` — SDD-004 после stipple-fix.

Release:

```text
dist/dds-1.2.10.zip
sha256 1902333f54f8af3ce83061f4e4e07bb77c95941ddfbe5edc7fed8585fda90c40
manifest 50d98bcd826402a81a8a2fc40558de662904521e02f070fbf79c77142dbcb006
```

## 7. Важно

Это исправляет **pattern hatch**, но не делает полноценный CAD hatch
движок: islands/associativity/annotative scale остаются приближёнными.
Если после этого на каком-то конкретном HATCH всё ещё solid — нужен
handle этого HATCH и его `fill_pattern` из `/dwg/scene`.
