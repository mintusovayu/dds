# DDS: размеры DWG не отображались в viewer

Дата: 2026-12-14  
Документ-триггер: `1800-3225-215-DTL-047-0`  
Версия исправления: 1.4.44

## Причина

В `tools/dwg_extract/src/scene.rs` DIMENSION обрабатывался только
через `block_name`:

```rust
if let EntityType::Dimension(dimension) = entity {
    let block_name = dimension.base().block_name.clone();
    if !block_name.is_empty() {
        ... expand block ...
        return;
    }
}
```

Если у DIMENSION нет anonymous-блока (или его handle отсутствует),
код проваливался в `geometry(entity)`, где для `Dimension` нет ветки —
получался `unsupported`, и размеры/текст в scene не попадали.

## Исправление

Если block отсутствует или пуст, dimension разворачивается самим
`acadrust`:

```rust
for part in entity.flatten() {
    collect(doc, &part, ...);
}
```

Это даёт линии размера, выносные линии и `MText` с числом.
Дополнительно:

- `SCENE_EXTRACTOR_VERSION` поднят 68 → 69;
- generated scene contract обновлён;
- `dds-core.bundle.js` пересобран;
- target sidecar пересобран.

## Аспекты

- `dwg_viewer` — invariant `dimension-fallback`;
- `rust_code_quality` — изменён `scene.rs`;
- `aspect_interaction` — ownership/contracts без нарушений.

## Тесты

- Rust:
  `scene::tests::dimension_without_block_is_exploded_to_text_and_lines`;
- Python regression:
  `tests/dwg/test_scene_dimension_fallback.py`;
- обновлены версии scene contract в существующих тестах.

```text
pytest: 1909 passed
Rust:  24 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
```

## Release

```text
1.4.44
release:
0a464834a87210fa13df2fc23f3692a446be2a14872675a76fb40ec7220c2a15

target bundle:
dist/dds-1.4.44-target-deploy.zip
4092f3141ea8249349ece16853bd11c4615c986a7c0e7582f744d27f97030cfc

sidecar:
2c51f3551a64e0c06df27e6b2d4eacfbe5dd1443ec79b6e158dd022e853cb9e3
```
