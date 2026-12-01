# Scan performance и профили

## Adaptive workers

В `config.json`:

```json
"runtime": {
  "scan_extract_workers": "auto",
  "scan_hash_workers": "auto",
  "scan_executor_max_workers": "auto",
  "api_executor_max_workers": "auto"
}
```

`auto` выбирает значение по числу CPU, не превышая текущий cap:

```text
extract  = min(cap, max(1, cpu - 1))
hash     = min(cap, max(2, cpu * 2))
scan exec= min(cap, max(4, cpu * 4))
api exec = min(cap, max(4, cpu * 4))
```

Числовые значения в `runtime` имеют приоритет.

## Secondary progress

Вторичная фаза сообщает стадии:

```text
metadata_update
document_relations
native_files
modules
```

`document_relations` и `native_files` поддерживают callback
`on_progress(processed, total)`; SSE получает промежуточные
`processed_documents`, а не только 0/100.

## Restart/disaster

При restart:

- незавершённый primary scan сбрасывается через
  `reset_stale_running_scans`;
- secondary запускается повторно, если остались pending-документы;
- SQLite WAL/sidecars должны быть закрыты штатным shutdown.

## Ограничения

- Полный скан 50k не выполнялся; измеренный full scan — 41 395
  документов, 28 мин 51 с.
- Long paths/ACL Windows требуют отдельного smoke.
- Native/relation progress зависит от сервиса; при отсутствии
  callback остаётся stage-level 0/100.
- Queue overflow/disk-full сценарии требуют отдельного soak-теста.
