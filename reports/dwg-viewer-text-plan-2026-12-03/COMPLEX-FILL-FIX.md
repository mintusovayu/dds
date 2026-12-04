# SDD-004: сложные полигоны и заливка логотипа

Дата: 2026-12-04

## Причина

Логотип в штампе — это `HATCH` с **16 вложенными loops**
(внешние окружности + буквы/вырезы) и цветом `#ffffff`
(ACI 256, слой 0).

В `_displayColor` белая заливка в paper mode превращалась в

```text
rgba(30, 41, 59, 0.55)
```

то есть в **серую полупрозрачную заливку**. Из-за этого:

- белые «дырки» и фон логотипа становились серыми;
- loops визуально сливались;
- снаружи появлялись серые полукруги/blobs.

## Исправление

1. Для paper mode белая **fill/wipeout**-заливка сохраняется
   белой (`#ffffff`), а не мапится в серую.
2. Сложные loops по-прежнему рисуются через
   `ctx.fill("evenodd")`, поэтому вложенные контуры работают как holes.
3. `sourceWhite` определяется до CTB/paper-маппинга, чтобы
   true-white fill не терялся.
4. Добавлен regression test:

```text
test_dwg_complex_fill_with_hole
```

Он проверяет donut из двух loops: центр — фон, кольцо — цвет заливки.

## Результат

Логотип в штампе снова читается: белый фон/вырезы, чёрные
окружности и буквы, без серых blobs.

Скриншот: [56-logo-high.png](../phase-f-screenshots/56-logo-high.png)

## Проверки

```text
unit              1395 passed, 5 skipped
smoke             109 passed
Rust               8 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8150  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Release:

```text
dist/dds-1.2.12.zip
sha256 8458d4c9f3b3f746a70618669298705c993392ec3e42548edbf90448f2e5a385
manifest d960e42f5998ff7a16a888636141abdc6202ebe40e03a37de40dc9f04f650772
verify ok
```

## Ограничение

Сложные loops обрабатываются even-odd правилом. Для экзотических
самопересекающихся контуров с ненулевым winding rule может
потребоваться отдельный режим, но для логотипа и типовых HATCH
этого достаточно.
