# Phase A: shared DWG sidecar + cache — completion

Дата: 2026-12-03  
Статус: **complete**  
Следующая фаза: Phase B (text extraction/correlation)

> Phase B повысил `format_version`/`extractor_version` с 1 до 2 и
> расширил `DwgArtifact` (layouts, effective text units, provenance).
> Историческое описание Phase A ниже относится к v1; актуальный
> контракт — в [PHASE-B-COMPLETE.md](PHASE-B-COMPLETE.md).

## 1. Что входит в Phase A

- Rust sidecar с версионированным JSON contract.
- Python domain contract и Protocol-интерфейсы.
- Application service: SHA, cache, limits, concurrency.
- Infrastructure: subprocess adapter, strict codec, atomic cache.
- Composition root helper.
- ADR-034.
- Unit/contract/integration tests.

Phase A **не** добавляет HTTP endpoints, viewer UI, SQL schema или
effective text traversal — это Phase B/C.

## 2. Артефакты

```text
tools/dwg_extract/
  Cargo.toml
  Cargo.lock
  README.md
  src/lib.rs
  src/main.rs

dds_core/domain/dwg.py
dds_core/application/dwg_extraction_service.py
dds_core/infrastructure/dwg_artifact_codec.py
dds_core/infrastructure/file_dwg_artifact_cache.py
dds_core/infrastructure/subprocess_dwg_extractor.py
dds_web/bootstrap/dwg.py

docs/architecture-decisions/ADR-034-dwg-extraction-sidecar.md
tests/test_dwg_contract.py
tests/test_dwg_cache.py
tests/test_dwg_extraction_service.py
tests/test_dwg_extractor.py
tests/test_dwg_bootstrap.py
tests/dwg/test_sidecar_contract.py
```

## 3. JSON contract

```json
{
  "format_version": 1,
  "extractor_version": 1,
  "status": "OK",
  "file": {
    "path": "...",
    "name": "...",
    "sha256": "...",
    "size_bytes": 123,
    "acad_version": "AC1032"
  },
  "layers": [{"name": "0", "entity_count": 10}],
  "entities": [{"handle": "1", "kind": "TEXT", "layer": "0"}],
  "text_units": [
    {
      "handle": "1",
      "source_type": "TEXT",
      "layer": "0",
      "raw_text": "НАСОС",
      "clean_text": "НАСОС"
    }
  ],
  "diagnostics": [],
  "stats": {
    "entities": 10,
    "text": 1,
    "mtext": 0,
    "attributes": 0,
    "dimensions": 0,
    "tables": 0,
    "inserts": 0,
    "geometry": 9,
    "unknown": 0,
    "nonempty_text": 1,
    "text_chars": 5
  },
  "parse_ms": 12
}
```

Контракт валидируется дважды:

1. Rust формирует поля.
2. Python `DwgArtifact.__post_init__` проверяет:
   - версии;
   - SHA;
   - counts;
   - layer sum;
   - text unit limits;
   - типы коллекций.

## 4. CLI

```bash
dds-dwg-extract \
  --input file.dwg \
  --output artifact.json \
  --max-entities 250000 \
  --max-file-bytes 536870912
```

- `--output` не задан → stdout.
- exit 0: OK/PARTIAL;
- exit 1: read/parse error;
- exit 2: usage;
- exit 3: write/serialize error.
- source DWG только читается.

## 5. Python usage

```python
from dds_web.bootstrap.dwg import create_dwg_components

components = create_dwg_components(config, db_path)
assert components is not None
artifact = components.extraction_service.extract(
    r"C:\DDS\app\...\file.dwg"
)
```

Service:

1. stat/file size;
2. `IHasher` SHA-256;
3. cache lookup by SHA;
4. sidecar on miss;
5. SHA/size validation;
6. atomic cache write;
7. return domain artifact.

Per-SHA lock prevents duplicate extraction in concurrent scan workers.

## 6. Cache

```text
<root>/<sha[:2]>/<sha>/v1.json
```

- content-addressed, no filename path traversal;
- atomic `mkstemp` + `fsync` + `os.replace`;
- corrupt/missing cache = miss;
- extractor version in path and payload;
- source SHA mismatch = miss.

Default:

```text
<db parent>/dwg-cache
```

## 7. Environment

```text
DDS_DWG_ENABLED=1
DDS_DWG_EXTRACTOR_BIN=C:\DDS\app\tools\dwg_extract\dds-dwg-extract.exe
DDS_DWG_CACHE_DIR=C:\DDS\app\dwg-cache
DDS_DWG_MAX_FILE_MB=512
DDS_DWG_MAX_ENTITIES=250000
DDS_DWG_TIMEOUT_SECONDS=120
```

`DDS_DWG_ENABLED=0` → `create_dwg_components` returns None.

## 8. Ограничения Phase A

- `text_units` пока не являются effective text layer:
  - block definitions/inserts не развёрнуты;
  - Table cells не извлечены (только count);
  - DIMENSION text не извлечён;
  - model/paper/layout provenance отсутствует.
- `entities` — плоский список, без geometry/bbox.
- `PARTIAL` при entity cap.
- Windows binary нужно собрать отдельно; Linux build проверен.
- HTTP/UI/DB schema не добавлены.

Эти ограничения — явные задачи Phase B/C, не скрытая деградация.

## 9. Проверки

```text
cargo test (dwg_extract)                 4 passed
Phase A Python tests                    58 passed
DWG dir tests with real sidecar          6 passed
full unit                               1327 passed, 5 skipped
smoke                                    100 passed
ruff                                     clean
mypy                                     clean
lint-imports                            5 contracts kept
targeted coverage                        97%
```

Полный unit/smoke прогон выполнен после последних тестов.

## 10. Финальный прогон

См. вывод после команды:

```bash
.venv/bin/pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q
cargo test --manifest-path tools/dwg_extract/Cargo.toml
ruff check dds_core dds_web tools tests run.py
mypy dds_core dds_web tools
lint-imports
```

## 11. Готовность Phase B

Phase B может:

1. расширять `dds-dwg-extract` (format version bump);
2. использовать `DwgExtractionService`/cache без изменений;
3. добавить effective block/table/dimension traversal;
4. добавить correlation service поверх `DwgTextUnit`;
5. добавить schema32/FTS отдельной миграцией;
6. не трогать source DWG.

Обязательный Gate перед merge Phase B:

- sidecar contract tests;
- cache/service tests;
- source SHA unchanged;
- `lint-imports`;
- полный unit.
