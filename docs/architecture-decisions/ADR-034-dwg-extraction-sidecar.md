# ADR-034: DWG extraction sidecar and content-addressed cache

| Поле | Значение |
|---|---|
| Дата | 2026-12-03 |
| Автор | lead |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-004, ADR-008, ADR-027, ADR-030 |
| Фаза внедрения | Phase A |

---

## Контекст

DDS уже ассоциирует PDF с редактируемыми DWG (`document_native_files`),
но не читает содержимое DWG. Полный исследовательский прогон показал
39 981 доступный DWG (127.96 GB), 99.945% успешного чтения через
`acadrust 0.6.9`, 57.9 млн непустых текстовых сущностей и 84 357 таблиц.

Нужен воспроизводимый слой для Phase B (text extraction/correlation) и
Phase C (viewer), но:

- Python-процесс DDS не должен зависеть от Rust ABI/PyO3;
- недоверенный DWG не должен ронять web-процесс;
- повторный парсинг одного файла при каждом запросе недопустим;
- артефакт должен иметь версию и строгий контракт;
- исходный DWG нельзя изменять;
- большие файлы и hostile input требуют лимитов.

## Альтернативы

### Альтернатива 1: PyO3 / прямой Rust extension

**Описание.** Собрать acadrust как Python extension и вызывать из
application-процесса.

**Плюсы.** Нет копирования JSON; минимальный overhead.

**Минусы.** ABI/сборка под Windows и Linux; падение парсера роняет
web-процесс; сложно ограничить RSS/CPU; GIL/потоки; тяжёлый CI.

**Итог.** Отклонена для Phase A.

### Альтернатива 2: CadCraft UI/control channel

**Описание.** Запускать CadCraft и управлять им через JSON control/MCP.

**Плюсы.** Готовый редактор и renderer.

**Минусы.** UI-приложение, а не extraction service; лишний lifecycle,
GPU/egui, большой surface; CadCraft сам использует acadrust; нет
стабильного batch-контракта под DDS.

**Итог.** Отклонена.

### Альтернатива 3: subprocess sidecar + JSON + filesystem cache

**Описание.** `dds-dwg-extract` читает один DWG, печатает версионированный
JSON, Python adapter проверяет контракт и кладёт артефакт в
content-addressed cache по SHA.

**Плюсы.** Process isolation; точные лимиты; один контракт для viewer/text;
кэш по SHA; нет ABI; легко тестировать; Windows/Linux binary.

**Минусы.** JSON overhead; нужно собирать/доставлять binary; два языка.

**Итог.** Принята.

## Решение

1. Rust crate `tools/dwg_extract` с `format_version=1`,
   `extractor_version=1` и CLI:
   `--input`, `--output`, `--max-entities`, `--max-file-bytes`.
2. JSON artifact содержит `file`, `layers`, `entities`, `text_units`,
   `diagnostics`, `stats`, `parse_ms`, `status`.
3. Python domain contract `dds_core.domain.dwg`; protocol
   `IDwgExtractor`/`IDwgArtifactCache`; application
   `DwgExtractionService`; infrastructure subprocess/cache/codec.
4. Cache path:
   `<root>/<sha[:2]>/<sha>/v1.json`, atomic replace.
5. Source hash computed with existing `IHasher`; artifact SHA must match.
6. Sidecar never writes source; Python never trusts unvalidated JSON.
7. Phase A intentionally does **not** add HTTP/UI/SQL schema.
8. Limits: file bytes, entities, timeout; `PARTIAL` status when capped.

## Последствия

Плюсы:

- Rust parser изолирован и ограничен;
- повторный парсинг исключён;
- один контракт для Phase B (text) и Phase C (viewer);
- тестируемые границы и никакого PyO3.

Минусы/ограничения:

- JSON overhead и копия файла на входе;
- Windows binary нужно собирать и доставлять;
- Phase A text units ещё не являются effective text layer
  (block/insert/table extraction — Phase B);
- entity cap может дать `PARTIAL`;
- cache нужно чистить/LRU в эксплуатации.

## Ссылки

- Исследование: `reports/dwg-cadcraft-research-2026-12-03/README.md`
- План: `reports/dwg-viewer-text-plan-2026-12-03/README.md`
- Phase A отчёт: `reports/dwg-viewer-text-plan-2026-12-03/PHASE-A-COMPLETE.md`
- acadrust: <https://github.com/hakanaktt/acadrust>
