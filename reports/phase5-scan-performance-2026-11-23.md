# Этап 5. Scan/performance hardening

Дата: 2026-11-23

## 1. Результат

Реализовано:

- adaptive workers `auto` по числу CPU;
- промежуточный прогресс `document_relations` и `native_files`;
- совместимость с fake-сервисами без callback;
- документация профилей и ограничений;
- тесты прогресса и auto-режима;
- benchmarks.

## 2. Adaptive workers

`runtime` поддерживает:

```json
{
  "scan_extract_workers": "auto",
  "scan_hash_workers": "auto",
  "scan_executor_max_workers": "auto",
  "api_executor_max_workers": "auto"
}
```

Формулы:

```text
extract  min(cap, max(1, cpu-1))
hash     min(cap, max(2, cpu*2))
exec     min(cap, max(4, cpu*4))
```

Текущий сервер (16 CPU) сохраняет прежние значения:

```text
extract 12
hash    16
exec    32
```

На 2 CPU:

```text
extract 1
hash    4
exec    8
```

Это устраняет прежнюю переподписку на слабом железе.

## 3. Secondary progress

`DocumentRelationBuilder.rebuild` и
`NativeFileService.rebuild` принимают:

```python
on_progress(processed, total)
```

`SecondaryScanService` передаёт callback только если сервис его
поддерживает (проверка сигнатуры). Старые fake-сервисы продолжают
работать без изменений.

SSE теперь получает промежуточные значения для:

```text
document_relations
native_files
```

## 4. Измерения

Fast benchmark:

```text
6 passed
```

Slow benchmark (1000 PDF):

```text
mean 17,3817 с
min  17,3463 с
max  17,4239 с
```

Предыдущий ориентир: ~17,6–17,8 с.

## 5. Тесты

Добавлены:

```text
test_secondary_reports_document_level_progress
test_rebuild_reports_progress
test_runtime_auto_workers_scale_to_cpu
test_runtime_auto_validation
```

Результат:

```text
unit/API .................................. 992 passed, 2 warnings
smoke ..................................... 41 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 196 files, strict
```

## 6. Реальная проверка

После изменений DDS перезапущен:

```text
DDS_BUILD_HASH=phase5-scan-2026-11-23
/healthz          200 ready
startup           25,4 с
state             fully_indexed
documents         41 395
duplicates        2 951
search_available  true
```

## 7. Ограничения

- Полный скан 50k не выполнялся. Измеренный full scan:
  41 395 документов, 28 мин 51 с.
- Long paths/ACL Windows требуют отдельного smoke.
- Queue overflow/disk-full soak не выполнялся.
- Native/relation progress зависит от реализации сервиса;
  при отсутствии callback остаётся stage-level.
- Error handling corrupt/encrypted уже покрыт индексатором;
  новые special-case предупреждения не добавлялись.

## 8. Готовность к этапу 6

Этап 5 закрыт:

- adaptive workers есть;
- secondary progress стал промежуточным;
- совместимость сохранена;
- benchmarks и тесты пройдены;
- приложение работает с новым build hash.

**К этапу 6 — security/network — готов.**
