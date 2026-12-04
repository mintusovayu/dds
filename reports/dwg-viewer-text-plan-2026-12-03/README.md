# DDS DWG: viewer + text layer — общий план

Дата: 2026-12-03  
Основание: полный прогон 39 981 DWG / 127.96 GB, `acadrust 0.6.9`,
parse success 99.945%.

Документы:

- [VIEWER-PLAN.md](VIEWER-PLAN.md) — просмотрщик DWG в DDS.
- [TEXT-EXTRACTION-PLAN.md](TEXT-EXTRACTION-PLAN.md) — извлечение,
  корреляция и выбор текстового слоя.

## 1. Общая архитектура

Обе задачи используют один Rust-sidecar и один кэш разбора:

```text
DWG (native file)
  │
  ▼
dds-dwg-extract.exe (Rust + acadrust)
  ├─ scene.json / scene.bin     → viewer
  ├─ entities.json              → свойства, слои, hit-test
  ├─ text.json                  → text units + provenance
  └─ diagnostics.json           → качество/ошибки
  │
  ▼
DDS application service
  ├─ dwg cache (files)          → tiles/scene
  ├─ SQLite dwg_* tables        → metadata/properties/issues
  ├─ FTS5 dwg_text_fts          → поиск
  └─ correlation service        → PDF/DB ↔ DWG
```

Нельзя делать два независимых парсера: viewer и text extraction должны
читать один и тот же **canonical extraction** с одной версией.

## 2. Границы

- только чтение DWG; запись/repair — отдельный проект;
- native file остаётся неизменным;
- SVG/PNG export — вторичная функция viewer;
- OCR — только fallback для PDF/растров, не для DWG;
- Unknown/proxy/ACIS — диагностика, не обещание полной геометрии.

## 3. Общий sidecar

### 3.1. Версии

```text
extractor_version = 1
scene_format      = 1
text_format       = 1
acadrust          = 0.6.9
```

Кэш ключуется:

```text
sha256(file) + extractor_version + scene_format/text_format
```

### 3.2. Команды

Phase A (реализовано):

```bash
dds-dwg-extract --input file.dwg --output artifact.json \
  --max-entities 250000 --max-file-bytes 536870912
```

Phase B/C (план):

```text
dds-dwg-extract text   --input file.dwg --out text.json
dds-dwg-extract scene  --input file.dwg --out scene.bin --format fbs
dds-dwg-extract props  --input file.dwg --handle 2A1
```

Один процесс на файл; лимиты `--max-file-bytes`, `--max-entities`,
timeout задаётся Python adapter'ом.

### 3.3. Общие правила

- block definitions не выдавать как самостоятельный текст;
- INSERT разворачивать с transform и effective attributes;
- DIMENSION text брать из dimension, не из anonymous block;
- TABLE cells — как отдельные text units;
- model/paper/layout — обязательный provenance;
- raw и normalized text хранить отдельно;
- все handle/owner/BBox — для выделения и свойств.

## 4. Порядок реализации

```text
Phase A  sidecar extraction contract + cache          COMPLETE
          см. PHASE-A-COMPLETE.md
Phase B  text extraction/correlation (Task 2)          COMPLETE (code)
          см. PHASE-B-COMPLETE.md
Phase C  viewer MVP (Task 1)                           COMPLETE (code)
          см. PHASE-C-COMPLETE.md
Phase D  viewer performance/layers/properties          COMPLETE (code)
          см. PHASE-D-COMPLETE.md
Phase E  FTS/UI integration + UAT                      COMPLETE (code)
          см. PHASE-E-COMPLETE.md
Phase F  production/UAT rollout                        KIT READY
          см. PHASE-F-COMPLETE.md
```

Почему text раньше viewer: text units дают метрики качества и
проверяют корректность block/table traversal, которые нужны viewer.
Viewer MVP можно начать параллельно после Phase A.

## 5. Общие контракты ошибок

```text
OK
PARTIAL          — часть entities/таблиц не разобрана
UNSUPPORTED      — версия/объект
CORRUPT          — truncation/section map
LIMIT            — timeout/RSS/entities
```

`PARTIAL` не должен выглядеть как полный документ; UI показывает badge.

## 6. Общие риски

| Риск | Мера |
|---|---|
| 4.5 млн entities в одном DWG | tiles/LOD, limits |
| block/insert дубли текста | effective traversal + dedupe metrics |
| SHX/шрифты | text value + font diagnostic, не OCR |
| Proxy/Unknown | raw + diagnostic, не silent drop |
| 128 GB корпус | локальный sidecar, не SMB |
| WebGL/Canvas | Canvas2D MVP, WebGL later |
| PDF text layer неполный | provenance/confidence, не слепой merge |

## 7. Definition of Done

- viewer: открыть DWG, слои, свойства, поиск, 60 fps на типовом файле;
- text: все 39 981 DWG извлечены, correlation report, выбранный
  алгоритм и FTS;
- 0 source mutations;
- feature flags и rollback;
- тесты и скриншоты.

- [VISUAL-FIDELITY-ANALYSIS.md](VISUAL-FIDELITY-ANALYSIS.md)

- [CADCRAFT-STUDY.md](CADCRAFT-STUDY.md)

- [CORPUS-COMPLETE.md](CORPUS-COMPLETE.md)

- [REMAINING-LIMITS.md](REMAINING-LIMITS.md)
