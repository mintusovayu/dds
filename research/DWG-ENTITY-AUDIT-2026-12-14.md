# DDS: аудит объектов acadrust и DWG Viewer

Дата: 2026-12-14  
Документ: `1800-3225-215-DTL-047-0`  
Релиз исправления: **1.4.46**

## 1. Фактическая сцена target

Сцена документа на target (extractor 69, до 1.4.46):

```text
entities: 7756
invalid:   755
unsupported: 0
kinds:
  LINE    6105
  TEXT     675
  HATCH    648
  WIPEOUT  291
  CIRCLE    37
```

Размерные объекты в сцене отсутствуют (`DIMENSION` = 0).
Размеры уже разложены acadrust/СПДС на примитивы:

```text
TS_Размер:
  LINE     754
  HATCH    498
  WIPEOUT  249
TS_Размер_Текст:
  TEXT     249
```

**Вывод:** проблема не в неизвестном типе объекта. Все переданные
типы (`line`, `text`, `fill`, `wipeout`, `circle`) поддерживаются
viewer. Не отображались **белые HATCH-засечки** размеров.

## 2. Причина невидимых засечек

Засечки — это `HATCH` с геометрией `fill`, цвет `#ffffff`, ACI 7.
В paper-режиме клиент принудительно превращал **любой белый fill**
в белый:

```js
if (sourceWhite && state.paperMode &&
    (geom.kind === "fill" || geom.kind === "wipeout")) {
    color = "#ffffff";
}
```

На белом листе белая засечка становилась невидимой. Для ACI 7
правильное поведение — тёмный цвет на белом фоне; белым должен
оставаться только wipeout-фон.

Исправлено в 1.4.46:

- белый fill больше не форсируется в белый;
- wipeout сохраняет белый/тёмный фон;
- добавлен smoke-тест `test_paper_white_hatch_stays_visible`.

## 3. Какие типы acadrust мы отображаем

`acadrust::EntityType` содержит 48 вариантов.

### Поддерживаются как 2D-геометрия

`POINT`, `LINE`, `CIRCLE`, `ARC`, `ELLIPSE`, `POLYLINE`,
`POLYLINE2D`, `POLYLINE3D`, `LWPOLYLINE`, `TEXT`, `MTEXT`,
`SPLINE`, `DIMENSION`, `HATCH`, `SOLID`, `FACE3D`, `INSERT`,
`RAY`, `XLINE`, `VIEWPORT`, `ATTRIB`, `LEADER`, `MULTILEADER`,
`MLINE`, `RASTERIMAGE`, `TABLE`, `TOLERANCE`, `WIPEOUT`, `SHAPE`,
`UNDERLAY`, `OLE2FRAME`, `PROXY` (через proxy graphics).

### Служебные/пропускаемые

`BLOCK`, `BLOCKEND`, `SEQEND` — структура блоков, не рисуются.

### 3D — вне текущей задачи

`HELIX`, `MESH`, `SOLID3D`, `REGION`, `BODY`, `SURFACE`,
`POLYFACEMESH`, `POLYGONMESH`.

### Ограничения, которые остаются

| Тип | Причина |
|---|---|
| `ExtendedEntityData::Format` (`mcsDbObjectFormat`, СПДС) | vendor payload не публичен; acadrust хранит raw bytes |
| `UNKNOWN` | нет геометрии/класса |
| `SECTIONSSYMBOL` | 2D-аннотация, отдельная ветка не реализована |
| `VIEWBORDER` | 2D-рамка вида, отдельная ветка не реализована |
| `LIGHT` | не геометрический объект |

Для текущего документа СПДС-объекты пришли не как `Format`, а как
обычные `LINE/TEXT/HATCH/WIPEOUT`, поэтому viewer получил всё
необходимое. Если в другом DWG встретится `Format`/`UNKNOWN`,
геометрия без vendor-декодера невозможна — это нужно показывать
как явное ограничение, а не молча терять.

## 4. Проверки

```text
pytest:  1911 passed
aspects: 34/34
behavior: 34/34
quality gates: PASS
```

## 5. Release 1.4.46

```text
release:
d2cbd284c67e1134f83c6a76ae3cbd37eba7aa227fdb381a5d1af079524cc968

target bundle:
dist/dds-1.4.46-target-deploy.zip
10693cef5eab99088b8a0917224583d1dd29dcbe65e3b54d61020d1084f37fe5

sidecar:
e8efb213a711197601d633e01705b6922ca0e57a2ff5ede3ed4d2f4f658e2c3c
```

---

## 6. Проверка загруженного DWG и PDF

Загруженный файл:

```text
1800-3225-215-dtl-047-0.dwg
sha256: 250b8d52442532b5270f6375e37faa99b08c7ca94d48a85191757a8d869ee1b9
```

Совпадает с DWG на target. Сравнение PDF и scene:

| Значение | PDF | Scene `Лист1` |
|---|---:|---:|
| `2000` | 43 | 43 |
| `1000` | 21 | 21 |
| `1455` | 16 | 16 |
| `1500` | 16 | 16 |
| `3364` | 1 | 1 |
| `1420` | 3 | 3 |

Все 249 размерных текстов `TS_Размер_Текст` присутствуют в scene.
То есть **данные размеров не теряются**; проблема только в
клиентском отображении/кэше.

Локальный рендер 1.4.46 этого файла показывает размерные цепочки
на `Лист1`. На target сейчас работает **1.4.44**, поэтому для
проверки нужен 1.4.46 и жёсткое обновление страницы.
