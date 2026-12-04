# Phase 2 — SHX integration: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 3.

## Задачи фазы

| Задача | Статус |
|---|---|
| Порт SHX-парсера | done |
| Коллекция инженерных SHX | done |
| style → font map | done |
| `text_paths` в scene | done |
| glyph cache | done |
| TTF fallback | done |
| golden screenshot | done |

## 1. SHX-парсер

Добавлен прямой порт бинарного SHX-парсера в
`dds_core/infrastructure/shx_font_reader.py`:

- `shapes 1.0` / `unifont 1.0` record table;
- shape 0 (font header);
- pen program: move/draw/up/down, nested shapes, octant arcs;
- glyphs → полилинии;
- нормализация по высоте текста.

Проверка:

```text
tests/test_shx_font_reader.py   2 passed
```

## 2. Коллекция

```text
assets/fonts/shx/
  iso3098.shx
  azomix.shx
  azomix_i.shx
  kst32b.shx
  README.md
  LICENSE_KST32B_v2.txt
```

Источник: `ezdxf/fonts/strokefonts` (free/public-domain-based;
KST32B freeware).

## 3. Style → font map

`dds_web/bootstrap/dwg.py`:

- `ISO3098`, `ISOCP`, `ISO`, `GOST` → `iso3098.shx`;
- `GOST` → `azomix.shx` (Cyrillic shapes);
- `KST` → `kst32b.shx`;
- `DDS_SHX_FONT_MAP` — JSON override;
- `DDS_SHX_FONT_DIR` — каталог шрифтов.

## 4. Scene enrichment

`ShxTextService`:

- ищет стиль текста;
- режет glyphs на отдельные stroke paths;
- трансформирует в world coordinates (anchor + rotation);
- LRU-кэш по `(font, text, height)`;
- лимит 20k points;
- fallback → `text_paths=None` (TTF).

`DwgSceneService` обогащает сцену перед записью в cache; старые
cache-записи также обогащаются при чтении.

## 5. Frontend

`dwg_viewer.js`:

- если `entity.text_paths` есть — рисует полилинии, не fillText;
- иначе TTF fallback;
- цвет/lineweight сохраняются.

## 6. Демо-проверка

На `SDD-001-0 / Layout1`:

```text
370 текстовых entity с text_paths
style: GOST type A
19 440 points
```

## 7. Проверки

```text
unit              1386 passed, 5 skipped
smoke             104 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
golden baselines   dwg-paper.png, dwg-shx.png
app                127.0.0.1:8126  ready
```

## 8. Ограничения

- визуальная точность отдельных SHX-глифов неполная:
  baseline `dwg-shx.png` показывает stroke paths, но часть
  контуров/перьев интерпретируется неполно;
- MTEXT с несколькими строками/align пока не раскладывается;
- style mapping эвристический;
- SHX glyph cache не персистентный (только процесс).

## Следующая фаза

Phase 3 — Hatch engine: odd-parity, islands, pattern families,
gradient primitives, golden logo.
