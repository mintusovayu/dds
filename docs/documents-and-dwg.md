# Документы, preview и DWG

## Карточка документа

`GET /api/documents/{id}/card` собирает:

- документ и native/editable files;
- family members (official/AS/FD/TQR);
- relations base/affected/unresolved;
- document set и related tags;
- TQR resolutions;
- diagnostics (`built`/`not_built`, indexing);
- DWG descriptor.

Карточка кэшируется (TTL 30s, 128 entries) и инвалидируется после
сканирования/изменений. Native/editable maps читаются batch-методами.

## Preview

| Формат | Путь |
|---|---|
| PDF | PyMuPDF page render/text |
| DOC/DOCX/XLS/XLSX | native/LibreOffice headless → PDF → render |
| DWG | read-only Canvas2D viewer |
| TQR | registry/resolutions |

Preview не изменяет source. При отсутствии LibreOffice — явный fallback
или ошибка, не пустая страница. Preview-ошибки классифицируются.

## DWG

### Sidecar

`tools/dwg_extract` (Rust) собирается под `x86_64-pc-windows-gnu`:
`dds-dwg-extract.exe`, `dds-dwg-probe`; SHA фиксируется в
`tools/target_prepare_windows.ps1`.

### Scene contract

`DwgSceneArtifact` содержит layouts/layers/entities/underlays/color_gray,
stats, clip, extents. Валидация до отдачи клиенту.
`color_gray` выровнен с entities после filter/layout.
Unsupported/truncated помечаются явно.

### Viewer

- read-only Canvas2D;
- scene/bootstrap/tiles эндпоинты;
- payload cache по `(sha, layout, bbox, limit, min_span)`;
- content-addressed disk cache + extractor version;
- underlay pixel budget проверяется до rasterization;
- sidecar payload ограничен 512 MiB;
- truncation показывается в hint;
- SHX enrichment применяется и на disk-cache hit;
- 3D/mesh backend сохраняется, даже если вкладка скрыта.

### Кэш

- server: scene/tiles payload + disk;
- client: doc/layout/extractor key; force/inflight;
- cache invalidation — по hash/версии и после изменений.

## Ошибки

- DWG missing/too large/timeout/unsupported — разные API errors;
- preview unsupported — fallback/скачивание;
- scene contract violation — 500 + event, не частичная отдача;
- sidecar invalid JSON/oversized — контролируемая ошибка.

## Проверки

`tests/test_dwg*.py`, `tests/dwg/**`, `tests/smoke/test_dwg_viewer.py`,
`tests/js/dwg_contract.test.mjs`.
