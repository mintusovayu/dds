# DDS: аудит последних пользовательских дефектов

Дата: 2026-12-15  
Версия: 1.4.52  
Проверено по журналу коммитов/отчётов 1.4.43–1.4.51 и текущему запросу.

## Последние 10 изменяющих запросов/итераций

| # | Запрос/дефект | Версия | Что сделано | Регрессионные проверки |
|---|---|---|---|---|
| 1 | Пропала подсветка сниппетов поиска | 1.4.43 | Серверный fallback terms + клиентская безопасная подсветка | `tests/test_snippet_builder.py`, `tests/smoke/test_smoke_playwright.py::test_search_snippet_highlights_query`, `tests/test_query_search_plan.py`; invariant `search_retrieval.snippet-server` |
| 2 | Размеры DWG не отображаются: DIMENSION без anonymous block | 1.4.44 | `entity.flatten()` fallback в Rust | Rust `dimension_without_block_is_exploded_to_text_and_lines`, `tests/dwg/test_scene_dimension_fallback.py`; invariant `dimension-fallback` |
| 3 | Не видны архитектурные косые засечки размеров | 1.4.45 | Учёт `DIMTSZ`/`DIMBLK`/`DIMSCALE` | Rust `dimension_ticks_are_emitted_for_architectural_style`, `tests/dwg/test_scene_dimension_fallback.py` |
| 4 | Белые ACI 7 HATCH/засечки невидимы на листе | 1.4.46 | Белый fill рисуется тёмным, белым остаётся только wipeout | `test_paper_white_hatch_stays_visible` (standalone), `test_embedded_paper_white_hatch_stays_visible` (embedded); invariant `white-aci7-paper` |
| 5 | Сравнение target/PDF и выпуск 1.4.47 | 1.4.47 | Проверка данных, релизный pin; отдельного дефекта нет | Существующие scene/dimension тесты |
| 6 | Текст размеров закрывается wipeout | 1.4.48 | Текст рисуется после wipeout внутри слоя | `test_dimension_text_is_drawn_after_wipeout`, `test_embedded_dimension_text_is_drawn_after_wipeout`; invariant `text-after-wipeout` |
| 7 | Нужен порядок слоёв и drag-and-drop | 1.4.49 | Список = Z-order, drag-handle, индикатор, отмена, live-кэш | `test_dwg_layer_drag_reorders_and_cancels`; invariant `layer-order` |
| 8 | Изменения не видны в incognito/вкладке документа | 1.4.50 | Реализовано в embedded `dwg_preview.js` + `document_rail.js`; исправлен numeric-key порядок | `test_embedded_layer_drag_reorders_z_order`, `test_layer_order_stays_stable_after_visibility_toggle`; invariant `viewer-surface-parity` |
| 9 | Office-файл из 7z открывается не через LibreOffice | 1.4.51 | Archive entry preview → LibreOffice PDF, страницы и PDF | `test_archive_entry_uses_libreoffice_pdf`, `test_archive_entry_page_renders_png`, `test_native_archive_entry_uses_libreoffice_pdf`; invariant `archive-office-libreoffice` |
| 10 | Проверка последних изменений и защита от регрессий | 1.4.52 | Добавлены parity/regression contract-тесты и правила | `tests/test_dwg_viewer_surface_contract.py` |

## Добавленные тесты

- `tests/smoke/test_dwg_viewer.py`:
  - `test_embedded_paper_white_hatch_stays_visible`;
  - `test_embedded_dimension_text_is_drawn_after_wipeout`;
  - `test_embedded_layer_drag_reorders_z_order` — live preview, drop, cancel outside;
  - `test_native_archive_entry_uses_libreoffice_pdf`.
- `tests/test_office_pdf_route.py`:
  - `test_archive_entry_uses_libreoffice_pdf`;
  - `test_archive_entry_page_renders_png`.
- `tests/test_dwg_viewer_surface_contract.py`:
  - обязательные smoke-тесты для обеих поверхностей;
  - обязательные regression-якоря подсветки и размеров;
  - наличие layer-order/draw-order/drag контрактов в standalone и embedded;
  - archive Office не должен обходить `_prepare_office_pdf`.

## Обновлённые правила

- `architecture/behavior/dwg_viewer.yaml`:
  - `layer-order` — обе поверхности;
  - `text-after-wipeout`;
  - `white-aci7-paper`;
  - `viewer-surface-parity`.
- `architecture/behavior/documents_preview.yaml`:
  - `archive-office-libreoffice`.
- `AGENTS.md`:
  - нормативное правило: пользовательские DWG-изменения должны
    быть реализованы и проверены в обоих просмотрщиках;
  - архивные Office-файлы обязаны идти через LibreOffice PDF,
    native HTML/таблица — только fallback.
- `tests/test_dwg_viewer_surface_contract.py` остаётся
  обязательным guardrail-тестом.

## Автоматическая проверка

```sh
pytest tests -q
pytest tests/smoke -v -ra --strict-markers --tb=short
python tools/check_aspects.py --check
python tools/check_behavior.py --check
python tools/check_quality_gates.py
```

Итоговые результаты полного прогона: см. `research/pytest-regression-rules.log`.

## Release 1.4.52

```text
release:
a2c17e0d283b0a4661cde83b54a34323405644a3bd521a295ea1dc738562ef73

target bundle:
253ecdf54e55fe67b2da76ffe20d8d16b5268c9f6879bc1fdbe4b0661ffad9e4
```
