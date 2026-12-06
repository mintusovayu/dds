# ADR-036: Read-only Canvas2D DWG viewer over scene JSON

| Поле | Значение |
|---|---|
| Дата | 2026-12-03 |
| Автор | lead |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-034, ADR-035 |
| Фаза внедрения | C |

---

## Контекст

DDS уже имеет DWG sidecar/cache/effective text, но пользователю нужен
просмотр чертежа без скачивания и установки CAD: слои, свойства,
fit/zoom/pan, поиск текста, Model/Paper.

Ограничения:

- исходный DWG read-only;
- 39 981 файлов, до 201 MB и 4.5M entities;
- web-слой не должен импортировать infrastructure;
- Canvas2D должен работать без WebGL/GPU;
- Phase D добавит tiles/LOD, поэтому контракт должен быть расширяемым.

## Альтернативы

### Альтернатива 1: встроить UI CadCraft/egui/WASM

Минусы: тяжёлый UI, свой lifecycle, нет стабильного DDS-контракта,
web-сборка без DWG, лишняя связность.

### Альтернатива 2: серверный PNG/SVG на каждый кадр

Минусы: нет hit-test/свойств; высокая нагрузка; SVG sanitization;
плохой pan/zoom.

### Альтернатива 3: scene JSON + Canvas2D в браузере

Плюсы: read-only; слои/свойства/hit-test на клиенте; сервер только
extract/cache; нет GPU-зависимости; расширяемо tiles в Phase D.

Минусы: JSON размер; нужна LOD/tiles для больших файлов; Canvas2D
ограничен.

**Принята.**

## Решение

1. Rust `--scene` выдаёт `SceneArtifact`:
   layers, layouts, entities, primitive geometry, text, bbox, extents.
2. Python domain/cache/service:
   `DwgSceneArtifact`, `IDwgSceneExtractor`, `IDwgSceneCache`,
   `DwgSceneService`; cache по SHA + extractor version.
3. API:
   `GET /api/documents/{doc_id}/dwg/meta`
   `GET /api/documents/{doc_id}/dwg/scene?layout=...`
   используют `resolve_native_file` и `DocumentDeps`.
4. Frontend: modal `DwgViewer` (IIFE), Canvas2D, слои, свойства,
   fit/zoom/pan, поиск текста.
5. Никакой записи DWG; scene не меняет source.
6. Tiles/LOD — Phase D, не ломая scene contract.

## Последствия

Плюсы:

- viewer без CAD и без server render;
- layers/properties/search;
- контракт отделён от UI;
- cache и source SHA переиспользуются.

Минусы:

- scene JSON для 200 MB файла тяжёл;
- Canvas2D без tiling;
- поддерживаются базовые примитивы; hatch/ACIS — placeholder;
- нужен Windows sidecar binary.

## Ссылки

- `reports/dwg-viewer-text-plan-2026-12-03/VIEWER-PLAN.md`
- `reports/dwg-viewer-text-plan-2026-12-03/PHASE-C-COMPLETE.md`
- ADR-034, ADR-035

---

## Amendment 2026-12-07: embedded workspace

Решение 2026-12-03 описывало modal `DwgViewer`. Фактическая архитектура
изменилась без изменения базового принципа Canvas2D/scene JSON:

- основной UI — embedded `DdsDwgPreview` внутри document tab;
- правая панель `DdsDocumentRail` содержит комплект, теги и слои;
- card API отдаёт `dwg` descriptor;
- используются `/dwg/bootstrap` и `/dwg/tiles` в дополнение к
  `meta`/`scene`;
- legacy `DwgViewer` остаётся только как compatibility/test path и не
  вызывается из карточки;
- 3D mesh backend сохраняется по `architecture-rules.md` §16, хотя
  3D-вкладка скрыта;
- stateful icon controls подчиняются §17.

Это amendment, а не отмена ADR-036: scene JSON + Canvas2D остаются
контрактом просмотра.
