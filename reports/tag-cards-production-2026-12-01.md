# DDS: production-внедрение карточек тегов

Дата: 2026-12-01
Копия: `stage4_db_copy.db`
Версия: 1.1.77
Схема: 27
ADR: [ADR-024](../docs/architecture-decisions/ADR-024-tag-cards.md), [ADR-025](../docs/architecture-decisions/ADR-025-tag-autocomplete.md)

## 1. Что внедрено

- схема v27: `tag_entity`, `tag_evidence`, `tag_relation`, `tag_alias`;
- extractor Instrument Index;
- извлечение тегов из заголовков документов;
- cable schedule;
- локальные aliases datasheet (`T3 → 1410-XFP-0016`);
- parent/child связи;
- `GET /api/tags/{tag}`;
- карточка тега в поиске;
- фоновая сборка индекса при старте, если он пуст;
- пересборка после успешного сканирования;
- инкрементальная актуализация по `tag_doc_state`;
- fallback-карточки из page_text для всех стандартных тегов;
- клики по тегам внутри сниппетов.

## 2. Схема v26

```text
tag_entity     — карточка тега
tag_evidence   — доказательства (документ, страница, поле, значение)
tag_relation   — monitored_by / installed_on / located_in /
                 cable_from / cable_to / child_of
tag_alias      — локальные теги
```

Индексы:

```text
idx_tag_entity_wbs_type
idx_tag_evidence_tag
idx_tag_relation_source
idx_tag_relation_target
idx_tag_alias_tag
```

## 3. Заполнение на копии

```text
tag_entity         135 996
tag_evidence     1 302 508
tag_relation       181 580
tag_alias               27
tag_doc_state      154 060
```

По классам:

```text
instrument          54 990
equipment           79 996
cable                  259
building               751
```

Сборка индекса:

```text
полная сборка          25,4 с
```

## 4. API

```text
GET /api/tags/{tag}
```

Пример `1550-XV-0008`:

```json
{
  "tag": "1550-XV-0008",
  "kind": "instrument",
  "wbs": "1550",
  "service": "Mill Operations Fire Water Tank No.1 Raw Water Inlet",
  "instrument_type": "Butterfly On/Off Valve - Motorized",
  "equipment": "1550-TNK-0001",
  "pid": "1500-225-PID-145",
  "location_drawing": "A9PKS300-1500-270-LYD-002",
  "datasheet": "1800-1500-270-DST-005",
  "line": "1510-WFR-16476-C1AL-100-ET",
  "confidence": "A"
}
```

Локальный тег:

```text
T3 → 1410-XFP-0016
alias_of = "T3"
```

Кабель:

```text
К-1.1
kind = cable
cable_brand = КПСЭнг(А)-FRLS
```

Производительность:

```text
p50 ≈ 5,7 мс
p95 ≈ 8,0 мс
max ≈ 9,0 мс
```

## 4.1. Теги в автодополнении

Добавлен отдельный источник подсказок `kind="tag"`:

```text
SqliteTagSuggestionRepository
  → prefix lookup по tag_entity
  → группа «Теги» в автодополнении
```

Пример:

```text
1550 → 1550-ARK-001, 1550-BLD-001, ...
К-1 → К-1.0, К-1.1, ...
```

При выборе тега он подставляется в строку поиска, затем
открывается карточка тега. Кэш подсказок инвалидируется после
обновления tag-индекса.

## 4.2. Режим «Только теги»

Добавлен третий переключатель в ряд «Только»:

```text
TQR  FD  AS
[фильтр] [содержание] [# теги]
```

- hash-иконка, `stroke: currentColor`;
- режим передаёт `tags_only=true`;
- поиск ограничивается документами с тегом в тексте;
- взаимоисключение с «Только фильтр» и «Только содержание»;
- размеры всех трёх значков выровнены.

### 4.3. Таблица тегов вместо документов

В режиме «Только теги» результаты — не документы, а теги:

```text
Тег | Что это | Где | Тип | Уверенность
```

Клик по тегу открывает карточку тега; документ не открывается.
Доступна пагинация, поиск идёт через `/api/tags/search`.

## 4.4. Связанные теги в комплекте документа

В дерево комплекта документации добавлен последний узел
«Связанные теги»:

- отображается только при наличии тегов у документа;
- строится из `tag_evidence` по активному `doc_id`;
- клик открывает модальную карточку тега;
- документ при этом не открывается.

[Скриншот дерева и модальной карточки](document-related-tags.png)

Новое поведение в режиме «Только теги»:

![Карточка тега по клику](tags-only-modal-production.png)

## 5. UI

Карточка появляется над результатами при вводе точного тега:

![Карточка тега](tag-card-production.png)

Показывает:

- что это: service, тип, оборудование;
- где: WBS, здание, панель, P&ID, план, datasheet, линия;
- связи: кликабельные чипы;
- источники: документ + страница, открываются во вкладке;
- уверенность A/B/C.

## 6. Автоматизация

При старте:

```text
tag_index_refresh_task
  → если tag_entity пуст → rebuild
```

После сканирования:

```text
ScanOrchestrator
  → tag_index_rebuild (executor)
```

## 7. Проверки

```text
unit/API .......................... 1157 passed
smoke/Playwright .................. 95 passed
ruff .............................. passed
mypy .............................. 240 files, strict
lint-imports ...................... passed
docs consistency .................. OK
```

Добавлены тесты:

- v26 schema;
- сборка `tag_entity`;
- Instrument Index card;
- title tag;
- alias normalization;
- API 200/404;
- JS/template contract.

## 8. Ограничения

- Индекс содержит 43 271 сущность, а не все 131 587 tag-like строк:
  приоритет у IND/title/cable;
- остальные теги пока не имеют карточки;
- парсер IND эвристический;
- co-occurrence зданий ограничен;
- новые сканы обновляются инкрементально по `tag_doc_state`;
- устаревшие evidence удалённых документов не чистятся;
- сканы без текстового слоя не поддержаны.

## 9. Release

```text
dist/dds-1.1.77.zip
SHA-256: c44da5ec6882ae456bfa9d0ec38f830c2e39ef0be504972c65faf772091e29ac
files: 233
verify: OK
```

Копия:

```text
http://127.0.0.1:8013
version 1.1.77
schema 26
```

Release `1.1.77` скопирован в SMB-target:

```text
\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.77.zip
SHA-256: c44da5ec6882ae456bfa9d0ec38f830c2e39ef0be504972c65faf772091e29ac
```

На target релиз ещё не активирован: требуется deploy/restart.

Рабочая `stage2_db.db` не изменялась. Коммит не создавался.
