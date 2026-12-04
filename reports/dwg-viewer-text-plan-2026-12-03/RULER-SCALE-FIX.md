# SDD-005: линейка и размер 1800 не совпадали

Дата: 2026-12-04  
Документ: `1800-0000-220-SDD-005-0_NATIVE.dwg`, Layout1.

## Причина

Лист Layout1 — paper space. Основной viewport имеет масштаб **1:50**:

```text
model_units_per_paper = 50
```

Размер `1800` — это **1800 модельных мм**. На бумаге ему соответствует
`1800 / 50 = 36 мм`.

Линейка измеряла **paper-координаты** и показывала `36.00 мм`; она не
знала масштаб viewport'а, в котором находятся её точки.

## Исправление

1. `SceneEntity` для VIEWPORT получил поле
   `model_units_per_paper`.
2. Rust считает его как `view_height / height`:
   - 1:50 → `50.0`;
   - page viewport 1:1 → `1.0`.
3. JS строит `STATE.viewportScales` по bbox viewport'ов.
4. Линейка выбирает **самый маленький viewport**, содержащий середину
   измерения, и умножает paper-distance на его масштаб.
5. Для native paper вне viewport'а fallback — масштаб 1.
6. Формат больших значений: `1800`, а не `1800.0`.

## Результат

Было:

```text
36.00 mm · 0.0°
```

Стало:

```text
1800 mm · 36.00 мм бумаги · 0.0°
```

То есть показание линейки совпадает с размером 1800.

Скриншот: [60-sdd005-ruler-1800-final.png](../phase-f-screenshots/60-sdd005-ruler-1800-final.png)

## Проверки

```text
unit              1396 passed, 5 skipped
smoke             109 passed
Rust               9 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8152  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Release:

```text
dist/dds-1.2.14.zip
sha256 8e3e4fbe317ec40b86ec70db9ac2ac984f14e8e0287e0f830d51d81f12c6dac7
manifest 8ea79a3821268a121851b1cd91f7c1549b7493b9a8ef821ccdf766ed57d1822d
verify ok
```

## Ограничение

Если измерение пересекает **два viewport'а с разными масштабами**,
линейка использует масштаб viewport'а, содержащего середину отрезка.
Для кросс-viewport измерений это приближение; корректнее измерять
модельные расстояния по выбранным точкам с привязкой к viewport'у.
