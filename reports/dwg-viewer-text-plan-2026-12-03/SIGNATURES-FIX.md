# SDD-004: почему не хватало подписей

Дата: 2026-12-04  
Документ: `1800-0000-220-SDD-004-0_NATIVE.dwg`

## Причина

Подписи в штампе — это не растровые картинки и не OLE.
Это **SPLINE-сущности** на слое `''МИ_подписи`:

```text
38 × SPLINE
68 × LINE
 4 × ARC
```

В `scene.rs` ветка `EntityType::Spline` отсутствовала, поэтому
`geometry.kind` был `"unsupported"`, `points = None`. JS такие
сущности не рисует — подписи пропадали.

## Исправление

Добавлена геометрия SPLINE:

- если есть `fit_points` ≥ 2 — используются они;
- иначе `control_points`;
- результат — `polyline`;
- `flags.closed` сохраняется;
- color/layer/lineweight/bbox — как у остальных entity.

После фикса в Layout1:

```text
38 splines → polyline
```

Подписи видны в штампе.

## Скриншот

[42-sdd004-signatures-full.png](../phase-f-screenshots/42-sdd004-signatures-full.png)

## Проверки

```text
unit              1395 passed, 5 skipped
smoke             108 passed
Rust               8 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8150  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Release:

```text
dist/dds-1.2.11.zip
sha256 ed54c2c5299d23110962dca8ec103908c04a761faa2871fadb700cc8b1b62ecb
manifest b31a46cb2cc0bb56108d12c4dfd791e866c3b01b29ef2ba49ee45e98ffe47f6f
verify ok
```

## Ограничение

SPLINE аппроксимируется полилинией по fit/control points, а не
полноценным NURBS-рендером. Для подписей и большинства чертежей этого
достаточно; для точных кривых можно добавить NURBS-сэмплирование.
