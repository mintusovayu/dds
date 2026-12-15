# DDS 1.4.56: единая геометрия viewer toolbar

## Итог

- общая рамка перенесена на `.doc-nav-controls`; она охватывает и
  `.doc-nav`, и дополнительные функции PDF `.doc-nav-checks`;
- `.viewer-toolbar` внутри рамки стал прозрачным и без собственной рамки;
- pager/layout всегда слева;
- `.doc-zoom-controls` получил `margin-left: auto` и прижат вправо;
- дополнительные функции (`doc-nav-checks` PDF и `.doc-viewer-tools` DWG)
  остаются внутри общей панели и находятся правее zoom;
- для Office PDF/DOC/XLSX действует та же геометрия; extra-слот пуст;
- удалён дублирующийся блок общих toolbar CSS-правил.

## Аспекты

- `ui_optimization` -> `viewer-toolbar-geometry`;
- `ui_experience` -> `viewer-toolbar-host`;
- `documents_preview` — PDF/Office toolbar;
- `dwg_viewer` — DWG extra-инструменты;
- `test_quality` — геометрические smoke-тесты PDF/DWG/Office.

## Тесты

- `test_toolbar_switches_between_pdf_and_dwg` проверяет:
  - PDF checks внутри общей рамки;
  - PDF zoom справа, checks правее zoom;
  - DWG tools внутри рамки и правее zoom.
- `test_native_archive_entry_uses_libreoffice_pdf` проверяет ту же
  геометрию Office PDF/DOC.
- `test_shared_viewer_toolbar_contract` проверяет единственный CSS-блок
  и правила геометрии.

Полный прогон и релиз — см. итоговый отчёт 1.4.56.

## Проверки 1.4.56

```text
full pytest: 1936 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

## Релиз 1.4.56

```text
release:
192f5cb1e3b4a736d4837f66170923dff48a5d3451891775f1452091eb388fea

target:
dist/dds-1.4.56-target-deploy.zip
02b7fab4a5cc87a672d0fe1eb642d8612d3c9d9a6ad82e36e322dbc32e775c25
```
