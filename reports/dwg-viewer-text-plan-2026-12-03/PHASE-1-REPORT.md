# Phase 1 — Scene contract v2: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 2.

## Задачи фазы

| Задача | Статус |
|---|---|
| `aci` | done |
| `font` metadata | done |
| `clip` | done |
| `hatch_loops` | done |
| `text_paths` | contract done (empty until SHX renderer) |
| version/cache invalidation | done |

## Контракт

`SCENE_FORMAT_VERSION = 2`  
`EXTRACTOR_VERSION = 19`

Новые optional-поля:

```text
SceneEntity:
  aci: int | None
  font: {style, family?, file?, kind?}
  hatch_loops: polygon loops
  text_paths: polyline paths

SceneArtifact:
  clip: {points: [[x,y], ...]}
```

`fill_loops` сохранён для backward compatibility; frontend читает
`hatch_loops || fill_loops`.

## Что заполняется

- `aci` — `Color::index()` entity (например 256 = ByLayer);
- `font.style` — TEXT/MTEXT style name;
- `hatch_loops` — loops HATCH (копия fill_loops);
- `clip` — прямоугольник paper VIEWPORT (Python `for_layout`);
- `text_paths` — зарезервировано под SHX (Phase 2).

## Версии и кэш

- Rust: `SCENE_FORMAT_VERSION=2`, `extractor_version=19`;
- Python: `DWG_SCENE_FORMAT_VERSION=2`, `DWG_SCENE_EXTRACTOR_VERSION=19`;
- cache key: `scene-v19.json` (v18 не читается);
- `scene_from_payload` принимает v1 и поднимает до v2/19
  (optional-поля отсутствуют).

## Frontend

- `scene.clip.points` используется как polygon clip в paper mode;
- fallback — extents rect;
- `hatch_loops` поддержан;
- VIEWPORT по-прежнему не рисуется.

## Проверки

```text
unit              1383 passed, 5 skipped
smoke             103 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
API                scene_format_version=2, extractor_version=19
```

## Тесты Phase 1

- `test_scene_v2_optional_fields_roundtrip`;
- `test_scene_v1_payload_migrates_to_v2`;
- `test_scene_cache_invalidates_pre_v2_files`;
- `test_scene_for_layout_exposes_clip_and_units`.

## Ограничения

- `text_paths` пока пуст: заполняется в Phase 2 (SHX renderer);
- `font.file/kind` пока не резолвятся по style;
- ACI не применяется в UI (Phase 4 CTB);
- `clip` — прямоугольник VIEWPORT; polygon boundary — Phase 5.

## Следующая фаза

Phase 2 — SHX integration:
style→font map, `ShxFontReader` → `text_paths`, glyph cache, fallback TTF.
