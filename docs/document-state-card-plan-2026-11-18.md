# План: состояние документа и связи AS / FD / TQR в карточке DDS

## 1. Цель

Карточка документа должна отвечать на вопрос: **«В каком состоянии
находится этот документ с учётом строительных редакций и технических
запросов?»**

Для базового документа:

- все официальные ревизии;
- все AS-листы (авторский надзор);
- все FD-листы (полевое проектирование);
- все TQR, влияющие на документ.

Для AS/FD:

- ссылка на базовый документ;
- официальная ревизия;
- номер/ревизия строительного листа;
- TQR, влияющие на базовый документ.

Для TQR:

- ссылки на один или несколько затронутых документов;
- неразрешённые ссылки;
- источник связи (реестр/текст) и уверенность.

## 2. Что уже установлено

- 91 500 имён в `dds_file_names.db` — **промежуточный снимок**
  незавершённой индексации (~58 % от ~157 260 файлов);
- отсутствие TQR в этом снимке **не означает** отсутствие TQR в
  проекте: скан ещё не дошёл до `TQR из OT`;
- 2 656 TQR — в локальной `dds_database.db`, не в целевой БД;
- 186 AS/FD-имён;
- TQR — обычный тип в позиции типа:
  `1800-<объект>-<дисциплина>-TQR-<номер>-<ревизия>`;
- AS/FD — пост-ревизионный блок:
  `<базовый>-<ревизия>-<AS|FD><NNN>-<ревизия листа>`;
- связи AS/FD с базой извлекаются из имени;
- TQR не содержит целевой doc_id в имени: нужен текст или реестр;
- в выборке TQR встречаются ссылки на 1–18 документов;
- в пилоте 1 475 TQR имели `page_text`; наивный regex по полному
  коду нашёл ссылки только у 501 TQR, потому что часть кодов записана
  без ревизии, с переносами строк, `rev 3`, `-FD-1` и т. п.
  Это подтверждает: **text-only regex нельзя считать надежным без
  нормализации и проверки**.

## 3. Доменная модель

### 3.1. Семейство документа

`document_family` — это документ без официальной ревизии:

```
family_key = <project>-<object>-<discipline>-<type>-<sequence>
```

Пример:

```
1800-1410-214-DTL-001
  ├─ revision 0  → 1800-1410-214-DTL-001-0
  ├─ revision 3  → 1800-1410-214-DTL-001-3
  ├─ AS001-0     → 1800-1410-214-DTL-001-3-AS001-0
  └─ FD001-0     → ...-FD001-0
```

Для TQR family_key — собственный ключ TQR:
`1800-<object>-<discipline>-TQR-<sequence>`.
TQR не является ревизией базового документа.

### 3.2. Роли

```
official   — официальная ревизия
as         — авторский надзор
fd         — полевое проектирование
tqr        — технический запрос
```

### 3.3. Таблицы (schema v12)

```sql
CREATE TABLE document_families (
    family_id       TEXT PRIMARY KEY,
    family_key      TEXT NOT NULL UNIQUE,
    project_code    TEXT,
    object_code     TEXT,
    discipline_code TEXT,
    document_type   TEXT,
    sequence_code   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE document_family_members (
    doc_id                 TEXT PRIMARY KEY
                           REFERENCES documents(doc_id) ON DELETE CASCADE,
    family_id              TEXT REFERENCES document_families(family_id),
    role                   TEXT NOT NULL
                           CHECK (role IN ('official','as','fd','tqr')),
    official_revision      TEXT,
    construction_kind      TEXT CHECK (construction_kind IN ('AS','FD') OR construction_kind IS NULL),
    construction_number    TEXT,
    construction_revision  TEXT,
    parse_source           TEXT NOT NULL,
    parse_confidence       REAL NOT NULL DEFAULT 1.0
);

CREATE TABLE document_relations (
    relation_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    source_doc_id     TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    target_family_id  TEXT REFERENCES document_families(family_id),
    target_doc_id     TEXT REFERENCES documents(doc_id),
    relation_type     TEXT NOT NULL
                      CHECK (relation_type IN ('tqr_affects','tqr_reference','as_base','fd_base')),
    raw_target_code   TEXT,
    source            TEXT NOT NULL
                      CHECK (source IN ('filename','text','registry','manual')),
    confidence        REAL NOT NULL DEFAULT 0.0,
    evidence          TEXT,
    review_status     TEXT NOT NULL DEFAULT 'auto'
                      CHECK (review_status IN ('auto','confirmed','rejected','unresolved')),
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE(source_doc_id, target_family_id, target_doc_id,
           relation_type, raw_target_code)
);

CREATE INDEX idx_family_members_family
    ON document_family_members(family_id, role);
CREATE INDEX idx_relations_source
    ON document_relations(source_doc_id, relation_type);
CREATE INDEX idx_relations_target_family
    ON document_relations(target_family_id, relation_type);
CREATE INDEX idx_relations_target_doc
    ON document_relations(target_doc_id, relation_type);
```

`family_id` — детерминированный ID (например, SHA-256 от
`family_key`), чтобы пересборка была идемпотентной.

### 3.4. Почему не только колонки в `documents`

- у TQR много целей (many-to-many);
- у AS/FD и TQR разные источники и confidence;
- нужны неразрешённые ссылки;
- нужна история/ручная проверка.

`documents` остаётся read-side источником метаданных; новые таблицы —
отдельный relation-слой.

## 4. Парсинг имён

### 4.1. Официальные документы

Расширить/дополнить `file_name_parser`:

```
1800-<object>-<discipline>-<type>-<sequence>-<revision>[_suffix]
```

Возвращать:

```
family_key, official_revision, role=official,
suffix/status, raw
```

Нормализовать:

- `.PDF/.pdf`;
- пробелы/` - Copy`;
- `_TRANSLATION`, `_SIG`, `_B1/_B2`;
- compound-цепочки;
- буквенные ревизии `V/I/C` — сохранять как `official_revision`,
  но помечать `needs_review`.

### 4.2. AS/FD

```
<base_family>-<official_revision>-<AS|FD><NNN>-<sheet_revision>
```

Результат:

```
family_key, official_revision,
construction_kind, construction_number, construction_revision,
role=as|fd
```

Связь с базой:

- `as_base` / `fd_base` relation на `target_family_id`;
- `target_doc_id` — конкретная официальная ревизия, если она есть.

### 4.3. TQR

Из имени извлекается только:

```
family_key(TQR), sequence, revision, object, discipline
```

Связи с документами из имени **не извлекаются**.

## 5. Исследование TQR: текст или реестр

### 5.1. Цель исследования

Определить, можно ли строить связи TQR→документ по тексту PDF,
или единственным надёжным источником является реестр TQR.

### 5.2. Выборка

Стратифицированная выборка 100–150 TQR:

- по объектам (топ-10 и редкие);
- по дисциплинам;
- по числу ссылок (1, 2–5, >10);
- по ревизиям C/C1/V/0;
- по наличию/отсутствию `page_text`;
- TQR с ссылками на AS/FD и на несколько базовых документов.

Для каждого — ручная разметка:

```
TQR → [family_key, optional specific revision]
```

### 5.3. Извлечение из текста

Использовать не «поиск всех кодов в PDF», а структурированный блок:

```
References / Ссылочная информация
...
Impact on other WBS objects / Влияние на другие объекты WBS
```

Нормализация:

- unicode `、`, `，`, `;`, переносы;
- `rev 3`, `rev.3`, `ревизия 3`;
- коды без ревизии;
- `FD-1`/`FD001-1`;
- `A9PKS300`;
- перенос кода на следующую строку;
- дубликаты.

Кандидаты:

1. полный код с ревизией → конкретный `doc_id`;
2. код без ревизии → `family_key` + все официальные ревизии;
3. AS/FD-код → конкретный sheet;
4. неизвестный код → `unresolved` с raw-текстом.

### 5.4. Фактический анализ реестра TQR

Файл: `Реестр TQR сводный по всем дисциплинам с вкладками.xlsx`
(704 КБ, 11 дисциплинарных листов + `Summary`, `Сводные данные`,
`Примечания`).

Факты:

- **219 строк** в дисциплинарных листах;
- **203 уникальных номера TQR**;
- **14 номеров повторяются** из-за ревизий `(rev. 1/2/3)`;
- **200 строк** соответствуют TQR в БД;
- **186 уникальных TQR** найдены в БД;
- **17 уникальных TQR** есть в реестре, но отсутствуют в БД;
- **2 470 TQR** текущего локального снимка отсутствуют в реестре;
- покрытие реестром текущей (локальной) БД — **7,0 %**;
- это **не финальная цифра для целевой машины**: её нужно пересчитать
  после завершения индексации целевого корпуса.

По дисциплинам (строки): `214` — 77, `215` — 66, `265` — 25,
`210` — 20, `250` — 12, `220` — 11, `240` — 4, `270` — 2,
`225` — 1, `235` — 1.

Колонка `H` называется **«Ссылочная информация»** и есть во всех
219 строках, но:

- только в **202 строках** найдены коды документов;
- 17 строк содержат только текст/приложения (`Attachment 1`, `GDK`,
  `ЕС-420`, протоколы);
- всего **721** вхождение кодов, включая повторы;
- коды часто записаны без ревизии, с `(rev. 1)`, переносами строк,
  `FD-0`, `A9PKS300`, `GDK`, `ЕС-420`;
- часть кодов отсутствует в БД.

Вывод: реестр **авторитетен только для покрытых строк**, но не
является полным описанием текущего локального снимка. Использовать
только реестр нельзя; нужен гибрид:

```
реестр (если строка есть) → primary
текст PDF → fallback для 2 470 TQR и для строк без кодов
filename → только для AS/FD, не для TQR
```

Причины расхождения 2 470 TQR и 17 отсутствующих в БД нужно
подтвердить: исторические TQR, другой контур/период, неполный
экспорт PDF или реестр ведётся только по активным запросам.

Импорт реестра:

- каждая строка сохраняется с `sheet_name`, `excel_row`, `tqr_code`,
  `registry_revision`, `references_raw`;
- при нескольких ревизиях TQR сохраняются все строки, но карточка
  выбирает последнюю по `registry_revision` и показывает историю;
- `H` разбирается в кандидаты, но исходный текст сохраняется
  для аудита;
- реестр не должен перезаписывать ручные подтверждения.

### 5.5. Метрики и решение

Считать:

- precision/recall по family_key;
- точность по конкретной ревизии;
- долю TQR без единой связи;
- долю ложных связей;
- coverage по `page_text`;
- расхождение text vs registry.

Решение:

- **registry-only** невозможен: реестр покрывает 7 % TQR;
- **hybrid** — основной вариант: registry authoritative для покрытых
  строк, text — fallback для остальных;
- **text-only** — только если precision/recall ≥95% и есть
  ручная модерация;
- при худших метриках — не показывать автоматические связи как
  факт, только «предположительные» с review.

## 6. Вторичная обработка

### 6.1. Новый этап

В `ScanOrchestrator.run_secondary_scans()` после
`refresh_document_metadata()` добавить этап:

```
metadata_update
  → document_relations
      → modules
```

Новый сервис `DocumentRelationService`:

1. читает `documents`;
2. парсит имена;
3. upsert `document_families` / `document_family_members`;
4. для TQR:
   - берёт `page_text` (страница 0 и, при необходимости, все страницы);
   - если текста нет — fallback на PyMuPDF;
   - извлекает кандидатов;
   - применяет registry;
   - разрешает family/doc;
5. пишет relations идемпотентно;
6. удаляет устаревшие auto-связи источника;
7. публикует прогресс `ScanSecondaryProgressUpdated`
   (`stage="document_relations"`).

### 6.2. Производительность

- батчи по 500–1000 документов;
- парсинг имён — один раз;
- TQR-текст — только 2 656 документов, не весь корпус;
- использовать `page_text`, не открывать PDF без необходимости;
- registry загружать один раз;
- транзакция на батч;
- полная пересборка — отдельный CLI:

```bash
.venv/bin/python tools/rebuild_document_relations.py \
  --db dds_database.db \
  --rd-directory /run/media/amin/Shared/РД \
  --registry /path/to/tqr_registry.xlsx
```

- инкрементально: при скане обрабатывать изменённые документы,
  но пересобирать семейство, если добавилась новая ревизия/лист.

### 6.3. Ошибки и состояние

- снимок БД может быть **неполным** (индексация ещё идёт);
- карточка должна показывать признак «данные индексируются /
  связи могут быть неполными», а не утверждать «TQR нет»;
- TQR без текста → `unresolved`, карточка показывает причину;
- registry отсутствует → text mode;
- конфликт registry/text → registry + `review_status='auto'`/diff;
- ошибка одного TQR не должна останавливать весь этап;
- повторный запуск не создаёт дубликатов.

## 7. API карточки

Новый endpoint:

```http
GET /api/documents/{doc_id}/card
```

Ответ:

```json
{
  "document": { "doc_id": "...", "file_path": "...", "revision": "3" },
  "role": "official",
  "family": {
    "family_key": "1800-1410-214-DTL-001",
    "official_revisions": [
      {"doc_id": "...", "revision": "0", "file_path": "..."},
      {"doc_id": "...", "revision": "3", "file_path": "..."}
    ],
    "as": [{"doc_id": "...", "number": "001", "sheet_revision": "0"}],
    "fd": [],
    "tqr": [{"doc_id": "...", "number": "003", "revision": "C",
             "relation_source": "registry", "confidence": 0.99}]
  },
  "related": {
    "base": {"family_key": "...", "doc_id": "..."},
    "affected_documents": [],
    "unresolved": [
      {"raw_code": "1800-...-DTL-050", "reason": "not_found"}
    ]
  },
  "diagnostics": {"relation_source": "registry|text", "built_at": "..."}
}
```

Правила:

- для base: `official_revisions` + `as` + `fd` + `tqr`;
- для AS/FD: `related.base` + `official_revisions` + siblings + TQR;
- для TQR: `related.affected_documents` + unresolved;
- unresolved не превращать в битые ссылки;
- не делать N+1: один агрегирующий repository-запрос/несколько
  пакетных запросов;
- существующий `GET /api/documents/{doc_id}` оставить для метаданных.

## 8. UI карточки

Сейчас правый клик по имени открывает вкладку документа с метаданными
и предпросмотром. Нужно расширить её, сохранив открытие по правому
клику.

### 8.1. Общие элементы

- заголовок: код документа + имя файла;
- badge роли:
  - `Официальный документ`;
  - `AS — авторский надзор`;
  - `FD — полевое проектирование`;
  - `TQR — технический запрос`;
- кнопки `Открыть PDF`, `Скачать`;
- блок «Связи»;
- состояния: загрузка, пусто, ошибка, неразрешённые ссылки.

### 8.2. Базовая карточка

```
[Официальный документ] 1800-1410-214-DTL-001
Ревизии (4):  [0] [1] [2] [3*]
Авторский надзор (2): [AS001-0] [AS001-1]
Полевое проектирование (1): [FD001-0]
TQR (3): [TQR-003-C] [TQR-014-C] [TQR-021-C]
```

- ревизии — timeline, текущая/последняя выделена;
- AS/FD — ссылки на карточки;
- TQR — ссылки; показывать номер, ревизию, источник связи.

### 8.3. Карточка AS/FD

```
[AS — авторский надзор]
Базовый документ: 1800-1410-214-DTL-001-3  → открыть
Официальная ревизия: 3
Строительный лист: AS001-0
Другие листы: ...
TQR, влияющие на базовый документ: ...
```

- сверху явная плашка «Несамостоятельный документ»;
- ссылка на базовый документ обязательна;
- переход к официальной ревизии.

### 8.4. Карточка TQR

```
[TQR — технический запрос]
1800-1410-215-TQR-003-C
Объект 1410 · дисциплина 215

Влияет на документы (13):
  • 1800-1411-215-DTL-130  → открыть
  • 1800-1411-215-DTL-128  → открыть
  ...
Не удалось сопоставить:
  • 1800-...-DTL-050 (нет в DDS)

Источник: реестр TQR · уверенность 0.98
```

- ссылки на все затронутые документы;
- сгруппировать по family, если несколько ревизий;
- unresolved — отдельный блок, не ссылки;
- источник и confidence показывать, пока модель не подтверждена.

### 8.5. Поведение

- ссылка открывает карточку целевого документа в новой вкладке;
- сохранять контекст поиска;
- AbortController на загрузку карточки;
- не показывать «пусто» во время загрузки;
- для TQR без связей — честное «связи не найдены» и причина;
- доступность: клавиатура, aria, контраст badge.

## 9. Тесты

### 9.1. Парсер имён

- base/revision;
- AS/FD с разными ревизиями;
- compound;
- TQR;
- `PAS` не считается AS;
- пробелы/регистр/расширение.

### 9.2. Семейства

- все ревизии в одном family;
- AS/FD привязаны к family;
- TQR не попадает в family базового документа;
- повторная сборка идемпотентна.

### 9.3. TQR extraction

- полный код;
- код без ревизии;
- перенос строки;
- `、`/`，`;
- несколько ссылок;
- `A9PKS300`;
- AS/FD-ссылка;
- дубликаты;
- мусор/неизвестный код → unresolved;
- registry override;
- конфликт registry/text.

### 9.4. API/UI

- карточка base/AS/FD/TQR;
- ссылки и unresolved;
- 404;
- пустые связи;
- правый клик и переходы;
- smoke Playwright для трёх ролей;
- отсутствие N+1/лишних запросов.

### 9.5. Производительность

- rebuild на 91k/2.6k;
- карточка p95;
- повторный rebuild не дублирует;
- scan secondary не блокирует поиск.

## 10. Этапы

### Этап 0. Research (блокирующий)

- реестр найден: XLSX, 219 строк / 203 TQR, покрытие 7 %;
- разметить 100–150 TQR, включая 17 отсутствующих в БД и
  TQR, отсутствующие в реестре;
- прогнать text/registry/hybrid;
- зафиксировать метрики и решение;
- ADR о источнике истины.

### Этап 1. Модель и парсеры

- schema v12;
- family/relation repository;
- расширенный filename parser;
- unit-тесты.

### Этап 2. Вторичная обработка

- `DocumentRelationService`;
- TQR extractor + registry adapter;
- rebuild CLI;
- scan secondary integration;
- backfill текущей БД.

### Этап 3. API

- card endpoint;
- агрегирующие запросы;
- тесты.

### Этап 4. UI

- role badges;
- base/AS/FD/TQR layouts;
- links/unresolved;
- smoke.

### Этап 5. Приёмка

- миграция на копии;
- rebuild;
- ручная проверка выборки;
- метрики;
- документация.

## 11. Критерии приёмки

1. Для базового документа видны все официальные ревизии, AS, FD, TQR.
2. Для AS/FD есть рабочая ссылка на базовый документ.
3. Для TQR видны все разрешённые цели и отдельно unresolved.
4. TQR-связи имеют источник и confidence.
5. Повторный rebuild идемпотентен.
6. Карточка не замедляет поиск; данные читаются только при открытии.
7. Тесты покрывают парсер, связи, API и UI.
8. При низкой точности text-only автоматические связи не выдаются
   за подтверждённые.
9. Для незавершённой индексации карточка показывает неполноту данных,
   а отсутствие TQR не трактуется как окончательное.

## 12. Открытые вопросы

1. Где находится и в каком формате реестр TQR?
2. «Ссылка» и «влияние» — это одно и то же? Включать ли
   informational references?
3. TQR может влиять на AS/FD или только на базовый документ?
4. Если TQR указывает код без ревизии — показывать все ревизии
   или последнюю?
5. Нужна ли ручная модерация связей (confirmed/rejected)?
6. Кто имеет право видеть/редактировать связи?
7. Есть ли TQR, относящиеся к нескольким объектам одновременно?
8. Нужно ли хранить историю изменений связей?

## 13. Риски

- TQR-текст неполный/двуязычный, references могут быть неполными;
- PDF может не иметь `page_text`;
- реестр может отсутствовать или быть неполным;
- неверная family-группировка создаст ложные связи;
- массовый rebuild может быть тяжёлым;
- карточка с большим числом TQR может требовать пагинации.

## 14. Артефакты

- ADR: `ADR-0xx-document-family-relations.md`;
- схема: v12;
- CLI: `tools/rebuild_document_relations.py`;
- импорт реестра: `tools/analyze_tqr_registry.py`,
  `reports/tqr_registry_rows.csv`;
- API: `GET /api/documents/{doc_id}/card`;
- UI: расширение `openDocumentTab` / `document.js`;
- тесты: parser, relations, tqr, api, smoke.

---

# 15. Статус реализации (2026-11-18)

Реализовано в рабочей копии:

- расширенный `parse_document_name()` для official/AS/FD/TQR;
- schema v12: `document_families`, `document_family_members`,
  `document_relations`, `tqr_registry_entries`;
- `DocumentRelationService` — семейства, AS/FD-связи, TQR из
  реестра и `page_text`;
- `TqrReferenceExtractor`;
- импорт реестра `tools/import_tqr_registry.py`;
- пересборка `tools/rebuild_document_relations.py`;
- вторичная фаза: `document_relations` после metadata;
- API `GET /api/documents/{doc_id}/card`;
- карточка в UI: base/AS/FD/TQR, ссылки, unresolved, source;
- предупреждение при незавершённой индексации.

Локальная БД (41 395 документов) после backfill:

```
families:  22 158
members:   40 135
official:  37 479
TQR:        2 656
relations:   2 565
  registry:    612
  text:      1 953
  unresolved:  912
```

AS/FD в локальной БД пока нет: они присутствуют в промежуточной
выгрузке имён целевой машины, но ещё не проиндексированы в локальной
БД. После завершения индексации целевой БД нужен повторный rebuild.

Осталось:

- PDF-fallback для TQR, у которых нет `page_text`;
- сравнение registry/text на размеченной выборке;
- AS/FD-проверка на целевой БД после индексации;
- пересчёт покрытия реестра после полной индексации.
