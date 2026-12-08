# Known-inactive code

## DWG effective-text subsystem — removed

Решение принято 2026-12-09: контур DWG effective-text удалён.

Удалено:

- `dds_core/application/dwg_text_*`;
- `dds_core/domain/dwg_text.py`;
- `dds_core/infrastructure/sqlite_dwg_text_repository.py`;
- endpoint `POST /documents/{id}/dwg/index-text`;
- `DDS_DWG_TEXT_INDEXING`;
- таблицы/триггеры `dwg_text_*` (миграция схемы v34);
- tools/tests контура.

ADR-035 и ADR-038 остаются историческим журналом и помечены как
superseded. Активного DWG-text контура больше нет.

## DWG 3D backend

3D backend **не удалять**: endpoint `/dwg/mesh`, Rust mesh, subprocess
обвязки и тесты зарезервированы на будущее.
