# DDS: исследование «что это за тег?» по текстовому слою

Дата: 2026-12-01
Копия: `stage4_db_copy.db`
Режим: только чтение; рабочая БД и копия не изменялись

## 1. Краткий вывод

В текстовом слое есть **несколько независимых цепочек**, которые
позволяют ответить на вопрос «что это?» для тега:

1. **Instrument Index** — самый сильный источник: строка тега содержит
   service name, тип прибора, P&ID, loop, чертёж расположения, datasheet,
   I/O, панель, оборудование, линию, поставщика и модель.
2. **Datasheet** — тип, параметры, производитель, модель, родительский
   тег.
3. **Equipment list / BOM / MTO** — описание оборудования и позиции.
4. **Cable schedule** — марка кабеля, откуда/куда, длина, способ прокладки.
5. **I/O и panel** — к какому контроллеру/панели относится сигнал.
6. **Title block / имя документа** — тег в названии документа.
7. **P&ID, SLD, SCM, LYD, GAD** — схема, шкаф, фидер, помещение.
8. **Building/room co-occurrence** — ближайший строительный тег и WBS.
9. **Parent/child suffix** — `-PAC`, `-M`, `-PDC`, `-A/B`.
10. **Type grammar** — префикс тега (`XV`, `PIT`, `MCC`, `AHU`).
11. **WBS prefix** — верхнеуровневая площадка/объект.
12. **Revision/family** — та же сущность в другой ревизии.
13. **Cross-document graph** — совместная встречаемость тегов.
14. **Local tag context** — `T3(1410-XFP-0016)`, `P-2501`, `XV2505`.

Этого достаточно, чтобы построить **карточку тега** с ответом:
что это, где находится, к чему подключено, откуда данные.

## 2. Корпус

```text
документов                 154 060
страниц                  2 293 577
символов текста      4 514 916 396
страниц с тегами           616 086
уникальных tag-like строк  131 587
```

Типы документов, важные для разбора:

```text
IND Instrument Index         112 документов / 18 222 страницы
DST Datasheet              1 310
LST Equipment list         1 108
BOM Bill of materials         27
MTO Material take-off      1 850
LOG Cable log                469
PID P&ID                   5 074
SLD Single line diagram    3 554
SCM Schematic              9 216
LYD Layout                 7 915
GAD General arrangement    6 907
WRD Wiring                 1 085
```

## 3. Что считается тегом

Основной формат:

```text
WBS-TYPE-SEQ
1550-XV-0008
2310-SWG-0004
3710-AHU-0001
```

Встречаются:

```text
compact:        1410SWG0001
with spaces:    1550-XV   -0008
child suffix:   1550-HTU-0001-PAC
                3610-PUM-1001-M
                3210-AHU-1004-PDC
local tag:      T3, P-2501, XV2505, PG2501
parenthesized:  T3(1410-XFP-0016)
```

Выделено **1 537 type-кодов**, из них основные:

| Type | Кол-во тегов | Пример расшифровки |
|---|---:|---|
| HS | 2 665 | Hand Switch |
| XV | 1 691 | valve |
| ZSO | 1 610 | Position Switch, Open |
| ZI | 1 472 | Position Indication |
| XA | 1 462 | Position Fault |
| ZSC | 1 452 | Position Switch, Close |
| TE | 1 404 | Temperature RTD |
| TI | 1 206 | Temperature Indication |
| PG | 1 160 | Pressure Gauge |
| TAH | 1 033 | Temperature Alarm High |
| TAHH | 863 | Temperature Alarm High High |
| XYC/XYO | 780/770 | Solenoid Close/Open |
| XY | 763 | Solenoid Valve |
| XS | 751 | General Fault |
| FAL | 707 | Flow Alarm Low |
| FE | 588 | Flow Element |
| FIT | 585 | Flow Indicating Transmitter |
| PI | 562 | Pressure Indication |
| LAL | 548 | Level Alarm Low |
| PAH | 548 | Pressure Alarm High |
| PIT | 519 | Pressure Indicating Transmitter |

Полный словарь: [`tag_types.json`](tag_research/tag_types.json).

## 4. Цепочки

### 4.1. Instrument Index — цепочка A

Страницы `IND` содержат таблицу с заголовками:

```text
Revision, Tag, Service, Instrument_Type, PID, Vendor PID, Loop,
Location_Plan_Drawing, Installation_Details, Data_Sheet_No,
Instrument_I_O_Type, System, Panel_Name, Equip, Line,
PO_No, Scope, Installed By, Mfr, Model, Note,
Lowest_Plant_Group
```

Из 112 IND-документов предварительно извлечено:

```text
тегов                       39 672
service                     39 669
instrument type             39 672
PID                         36 597
location drawing            18 044
I/O type                    15 229
panel                       11 444
equipment                   20 981
line                         2 304
```

Пример:

```text
1550-XV-0008
  service:           Mill Operations Fire Water Tank No.1 Raw Water Inlet
  instrument_type:   Butterfly On/Off Valve - Motorized
  PID:               1500-225-PID-145
  location drawing:  A9PKS300-1500-270-LYD-002
  equipment:         1550-TNK-0001
  line:              1510-WFR-11740-C1AL-100ET
  source:            INSTRUMENT INDEX, page 50
```

Это уже полноценный ответ «что это и где».

### 4.2. Datasheet — цепочка B

`DST`-документы содержат:

- тип оборудования;
- параметры;
- производителя/модель;
- родительский тег;
- иногда дочерние теги.

Пример из datasheet трансформатора:

```text
T3(1410-XFP-0016)
Тип: RESIBLOC-2000/6
Мощность: 2000 кВ·А
Напряжение: 6000/400 В
Схема: Д/Ун-11
Документ: 1800-1411-265-DST-007
```

Цепочка:

```text
T3 (локальный тег)
  → 1410-XFP-0016 (глобальный родительский тег)
  → transformer, 2000 кВА, 6/0.4 кВ
  → документация datasheet
```

### 4.3. Equipment list / BOM / MTO — цепочка C

В `LST`, `BOM`, `MTO` тег часто стоит рядом с наименованием и
характеристиками. Пример:

```text
3810-CON-1001
Antiscalant spill container, line 1
Резервуар для разливов ингибитора отложений, линия 1
```

Другой пример:

```text
3540-FAN-0001
ВЕНТИЛЯТОР ТЕХНОЛОГИЧЕСКОЙ ВЕНТИЛЯЦИИ МОЛИБДЕНА №1
```

### 4.4. Cable schedule — цепочка D

`LOG`/`CABLE MARKING` страницы дают маршрут кабеля:

```text
К-1.1
  от:   ШК4-R2
  до:   0001.BIALS.1.4-5
  марка: КПСЭнг(А)-FRLS
  жилы: 1x2x0.75
  длина: 7 м
  прокладка: металлорукав Ø15
```

Это отвечает не только «что это», но и «куда идёт».

Предварительный разбор:

```text
страниц с CABLE MARKING     1 916
извлечённых строк            1 654
уникальных кабелей             187
```

Разбор неполный: часть журналов имеет другую форму/объединённые
ячейки; цифры — нижняя оценка.

### 4.5. I/O и панель — цепочка E

Для приборов IND содержит:

```text
3610-ZSO-1220
  Limit Switch Thickener Rake Drive Pump Suction Valve Open
  I/O: DI
  panel: 3610-CP-1101
  signal: 24 V DC dry contact
```

Это цепочка:

```text
тег → функция → тип сигнала → панель/контроллер → клемма/канал
```

Пример на 15 229 тегов с I/O.

### 4.6. Title block и имя документа — цепочка F

Тег в `doc_title` — сильный, но неполный источник. Найдено:

```text
тегов в заголовках документов: 3 361
```

Примеры:

```text
3120-CVB-1001 COARSE ORE CONVEYING - CONVEYOR ... FOUNDATION
2310-SWG-0004 35KV ... BUS SECTION ... TYPICAL CIRCUIT DIAGRAM
3710-AHU-0001 SCHEMATIC AND WIRING DIAGRAM
```

Имя документа обычно даёт **тип документа и функцию**, но не всегда
полное назначение.

### 4.7. P&ID / SLD / SCM / LYD / GAD — цепочка G

Схемы дают:

- электрическую/технологическую связь;
- родительский шкаф/фидер;
- помещение/строительный тег;
- ссылки на SLD/LYD.

Пример из switchgear:

```text
1410-SWG-0001
  cubicle C6: 1410SWG0001-C6
  panel: 1410-XFP-0001
  room: 1410-ERM-0001
  building: 1410-BLD-001
```

### 4.8. Building/room — цепочка H

Есть 767 `BLD`-тегов и 757 `ERM`-тегов. Примеры:

```text
1410-BLD-001  STORAGE AREA. BUILDING 430-1. STAGE 1
2510-BLD-001  Processing plant operation/maintenance complex
3910-BLD-101  Concentrator building
3440-BLD-001  Bagging plant building
3230-BLD-101  Pebble crushing circuit - Line 1 building
```

Совместная встречаемость на странице даёт кандидатов:

```text
1410-ERM-0001 → 1410-BLD-001 (257 страниц)
3710-AHU-0001 → 3710-BLD-001 (54)
2310-PDP-0002 → 2310-ERM-0002 (1006)
```

Но co-occurrence шумный: на странице могут быть сотни тегов.
Нужен фильтр по WBS/документу/близости.

### 4.9. Parent/child — цепочка I

Дочерние теги:

```text
1550-HTU-0001-PAC
3610-PUM-1001-M
3210-AHU-1004-PDC
2310-SWG-0004-H01
```

Родитель:

```text
1550-HTU-0001
3610-PUM-1001
3210-AHU-1004
2310-SWG-0004
```

Это даёт связь «устройство → его модуль/привод/панель управления».
В Instrument Index прямо написано: accessory/child tags поставляются
вместе с parent tags.

### 4.10. Type grammar — цепочка J

Даже без таблицы префикс даёт гипотезу:

```text
PIT  → pressure indicating transmitter
ZSO  → position switch open
MCC  → motor control center
AHU  → air handling unit
XFP  → transformer
SWG  → switchgear
```

Это не финальный ответ, но тип и класс оборудования.

### 4.11. WBS — цепочка K

Первые 4 цифры тега — WBS:

```text
1550-XV-0008 → WBS 1550
2310-SWG-0004 → WBS 2310
```

WBS даёт площадку/объект, но не конкретное здание. Нужно
дополнительно связывать с `BLD/ERM`.

### 4.12. Revision/family — цепочка L

В БД:

```text
семейств документов        59 277
членов семейств           153 081
```

Один и тот же тег встречается в разных ревизиях/документах.
Это позволяет:

- переносить описание с актуальной ревизии на старые;
- видеть историю изменений;
- не терять тег, если он есть только в старой ревизии.

### 4.13. Cross-document graph — цепочка M

Теги совместно встречаются в:

```text
одном документе;
одной таблице;
одной схеме;
одном кабельном журнале.
```

Это даёт кандидатов:

```text
3610-PUM-1001 ↔ 3610-RIO-1001
3610-ZSO-1220 ↔ 3610-CP-1101
2310-PDP-0002 ↔ 2310-ERM-0002
```

Граф нужно строить с весами и фильтрами по типу страницы, иначе
получается шум.

## 5. Рекомендуемая карточка ответа

```text
TAG: 1550-XV-0008

ЧТО:
  Motorized butterfly on/off valve
  Mill Operations Fire Water Tank No.1 Raw Water Inlet

ГДЕ:
  WBS 1550
  оборудование 1550-TNK-0001
  P&ID 1500-225-PID-145
  план расположения A9PKS300-1500-270-LYD-002
  строка Instrument Index, page 50

СВЯЗИ:
  линия 1510-WFR-11740-C1AL-100ET
  parent/child: —
  I/O: —

ИСТОЧНИКИ:
  INSTRUMENT INDEX - GRINDING - LINE 1
  документ 1800-1500-270-IND-001
```

Для `2310-PDP-0002`:

```text
ЧТО: 400 V POWER DISTRIBUTION PANELBOARD, MAIN SUBSTATION HV E-ROOM SERVICES
ГДЕ: панель 2310-ERM-0002; SLD 1800-6122-865-SLD-014; LYD 2310-265-LYD-002
СВЯЗИ: 400 V, 630 A; TGOOD/NFC
```

## 6. Ранжирование источников

| Уровень | Источник | Доверие | Что даёт |
|---|---|---|---|
| A+ | Instrument Index row | высокое | service, type, PID, panel, equipment |
| A | Datasheet | высокое | параметры, производитель |
| A− | Cable schedule row | высокое | from/to, brand, length |
| B+ | Equipment list/BOM | средне-высокое | описание, позиция |
| B | Title block | среднее | функция/тип документа |
| B− | P&ID/SLD/SCM | среднее | связи, шкаф, фидер |
| C+ | Building/room co-occurrence | ниже | кандидат площадки |
| C | Type/WBS grammar | гипотеза | класс/площадка |
| C− | Cross-document graph | гипотеза | кандидаты связей |

Правило: **источник и страница обязательны**. Ответ без ссылки на
документ/страницу не должен показываться как факт.

## 7. Покрытие и ограничения

- 131 587 tag-like строк — **верхняя оценка**: regex захватывает
  модельные/каталожные номера (`RS485`, `DN100`, `REF615`).
- 39 672 тега имеют строку Instrument Index — это наиболее полный
  слой.
- 3 361 тег встречается в заголовках документов.
- 62 562 тега встречаются на страницах с табличными заголовками.
- 2 368 тегов top-6000 имеют building-кандидата.
- 5 472 тега top-6000 имеют parent-кандидата.
- 1 916 страниц cable marking разобраны предварительно.
- Не все страницы имеют текстовый слой; сканы/OCR не покрыты.
- Таблицы в текстовом слое «плоские»: колонки теряются, поэтому
  строки нужно извлекать по типу документа, а не универсальным regex.
- Локальные теги (`T3`, `P-2501`, `XV2505`) не глобальны; их нужно
  разрешать через документ/оборудование.
- Часть полей IND содержит `---`; отсутствие поля не означает
  отсутствие связи.

## 8. Что делать дальше

1. Утвердить модель `tag_entity` + `tag_evidence` + `tag_relation`.
2. Сделать extractor для `IND` (112 документов) — первый production-
   источник.
3. Добавить `DST`, `LST/BOM/MTO`, `LOG`, `PID/SLD/SCM` extractors.
4. Построить building directory из `BLD`-тегов.
5. Нормализовать локальные и дочерние теги.
6. Сделать API `GET /api/tags/{tag}` и карточку в UI.
7. Показывать confidence и ссылки на источник/страницу.
8. Индексировать при сканировании инкрементально, по document type.

## 9. Артефакты

- [`tag_surface.json`](tag_research/tag_surface.json) — scan всех страниц.
- [`tag_catalog.json`](tag_research/tag_catalog.json) — 131 587 тегов.
- [`tag_titles.json`](tag_research/tag_titles.json) — теги в заголовках.
- [`tag_relations.json`](tag_research/tag_relations.json) — building/parent.
- [`ind_tags.csv`](tag_research/ind_tags.csv) — 39 672 строки IND.
- [`tag_types.json`](tag_research/tag_types.json) — type dictionary.
- [`cable_rows.json`](tag_research/cable_rows.json) — кабельные строки.
- [`tools/tag_lookup.py`](../tools/tag_lookup.py) — прототип ответа по тегу.
- [`tools/ind_extract.py`](../tools/ind_extract.py), [`tools/cable_schedule_extract.py`](../tools/cable_schedule_extract.py) — extractors.

Все исследования выполнены **только на копии** `stage4_db_copy.db`.
Рабочая `stage2_db.db` не изменялась. Коммит не создавался.
