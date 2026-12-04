# Phase 6 — TABLE + corpus delta + release/UAT: отчёт

Дата: 2026-12-04  
Статус: **код/UAT/release — done; full corpus delta и target deploy — blocked**.

## 1. TABLE

Добавлено в `collect_table`:

- merged cells (`merge_width`/`merge_height`, `merged_ranges`);
- пропуск covered cells;
- span width/height для merged cell;
- block cells → placeholder value / `[BLOCK]`;
- cell width для wrap.

Тест:

```text
table_merged_cell_spans_columns
```

Ограничение: реального TABLE fixture в demo нет; проверка синтетическая.

## 2. Corpus delta

Полный corpus:

```text
files_seen        39 981
parse_ok          39 959
parse_failed          22
bytes_total       127 964 426 416
source_unchanged  true
```

Повторный полный прогон **невозможен сейчас**:

- источник `/run/media/amin/Shared/РД` не смонтирован;
- 128 GB повторно недоступны.

Aggregate stats остаются валидными (sample audit 11 файлов — diff none).
Handle-level delta не выполнен; это зафиксировано, а не замаскировано.

## 3. Release

Собран и проверен:

```text
dist/dds-1.2.2.zip
version       1.2.2
files         502
sha256        1fccf64e6901218d7e103e1a28dd351d8f4ef07daa0fbd532594de13d211d731
manifest      f2416f30e7d4d165dfd8b0eb81c4d89eddfe578125484782f9a2089a2c15b4df
verify        ok
```

## 4. Target deploy

- `http://192.168.0.151:8000/api/readyz` → 200;
- SSH/file transfer недоступен (`port 22 timeout`);
- автоматический deploy не выполнялся.

Нужен доступ к target (SSH/SMB/agent) или ручная установка архива.

## 5. UAT

```text
documents  10
layouts    42
failures   0
```

Проверены:

- paper frame / title block;
- viewport clip;
- SHX/TTF;
- CTB/STB;
- hatch;
- hidden/wipeout;
- SDD-004 full sheet;
- SDD-005 viewport clipping.

## 6. Проверки

```text
unit              1388 passed, 5 skipped
smoke             106 passed
Rust               7 passed
ruff / mypy / lint clean
bundle             актуален
cargo fmt          clean
app                127.0.0.1:8138  ready
```

## 7. Что осталось

1. Смонтировать источник corpus и выполнить full delta.
2. Получить доступ к target и выполнить stage/update/backup.
3. После deploy — UAT на target.

Код Phase 6 готов; release artifact готов; full corpus/target — внешние блокеры.
