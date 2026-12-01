# Пример большой аннотации из PDF DDS

Дата: 2026-11-23

## 1. Практически полезный пример

Файл:

```text
Сторонние проекты/Стадия Р для АН/Object 5a MOC Buildings,
Civil & Area Lighting (KGSH)/
1800-1421-235-PLN-002-0_TRANSLATION.pdf
```

Страница: **1** (в DDS — page_number 0)
Тип аннотации: `(4, 'Square')`
Rect: `(3114.0, 545.0, 3545.0, 1184.0)`
Страница: `3574 × 1684`
Длина текста: **2915 символов**
Токенов: 468, уникальных: 202

Это видимая на листе рамка с текстом по отоплению и вентиляции.
На скриншоте она выделена красным.

![Пример аннотации](reports/annotation-examples/pln-002-crop.png)

Полный лист:

![Полный лист](reports/annotation-examples/pln-002-full.png)

### Полный текст аннотации

```text
1. The heat transfer medium used is antifreeze with parameters 95-70,
a two-pipe, dead-end system, with upper routing of lines with the
installation of automatic control system, valves for air release at
the upper points of the system, as well as fittings for the heat
transfer medium drainage from the system at the lower points.

2. The serpentines made of smooth pipes, fan heaters GREERS ЕС-21,
as well as ventilation machines LITENED 100-50 G1.45-3х15 with air
electric heating are provided for as the heating devices.

3. Regulation of the heating system is provided by the thermostatic
head installation on each heating device. Setting parameters are
specified in the drawing.

4. Pipeline elevations shall be accepted as per the installation
place. The main pipelines shall be installed under the ceiling of the
current floor, ensuring lowering directly to the heating device. The
lower elevation of the heating devices shall be at least in 150 mm
from the finished floor level.

5. Attach pipelines in accordance with regulatory documentation.
Pipeline attachments to building structures to be done as per series
4.904-69.

6. The pipelines are insulated with liquid heat insulation
"TSM-Ceramic" 1.7 mm thick.

7. Heating system pipelines are accepted in accordance with
GOST 3262-75.

8. All pipelines are conditionally located at an arbitrary distance
from the walls. The actual reference of pipelines is accepted during
construction and installation on site to make it possible to attach
pipelines to building structures in accordance with regulatory
documentation.

9. Hidden work relating the installation of heating and heat supply
systems shall be inspected with the reports execution for the
completed part of the work. List of types of work:
- pipelines cleaning;
- internal networks laying in building structures;
- hydraulic or pneumatic test of pipelines during their unexposed
  installation before their covering up.

10. References of heating device to the building structures shall be
taken in situ.

11. Air duct elevations are indicated as highest point elevations.

Installation instructions:

1. Air heating system shall be installed in accordance with
SP 73.13300.2016 "Internal sanitary and technical systems".

2. The air heating systems shall be provided with power supply system
in accordance with ventilation system characteristics.

3. Air duct attachments to building structures to be done as per
series 5.904-1.

4. Holes for routing out air ducts or equipment of ventilation
systems to be provided in the building structures. Cross-sections of
the holes to be taken according to the drawing.

5. Ventilation grills to be installed by providing tie-ins of the
respective cross-section.

6. Ens sections of air ducts to be plugged.

7. All pipeline and airduct penetrations to be carefully sealed upon
completion of installation.
```

### Почему это практически полезно

В аннотации есть:

- параметры теплоносителя `95-70`;
- оборудование `GREERS ЕС-21`, `LITENED 100-50 G1.45-3х15`;
- нормативные ссылки `GOST 3262-75`,
  `SP 73.13300.2016`, серии `4.904-69`, `5.904-1`;
- требования к изоляции `TSM-Ceramic 1.7 mm`;
- порядок скрытых работ и испытаний.

Поиск по этим терминам найдёт лист, а подсветка покажет
соответствующий текстовый блок.

## 2. Пример аннотации-комментария

Файл:

```text
Сторонние проекты/Стадия Р для АН/Object 5a MOC Buildings,
Civil & Area Lighting (KGSH)/1800-1414-250-DST-008-4.pdf
```

Страница: 1
Тип: `(4, 'Square')`
Rect: `(525.0, 360.0, 623.0, 582.0)`
Длина: **591 символ**

Текст:

```text
Горизонтальный насос с комплектной системой автоматизации.
Датчики уровней емкостей 1414-TNK-4002.1 и 1414-TNK-4002.2
увязать с комплектной автоматизацией насосов
1414-PUM-4008.1 и 1414-PUM-4008.2.
Предусмотреть возможность вывода аварийных сигналов на верхний
уровень диспетчеризации: работа насосов 1414-PUM-4008.1 и
1414-PUM-4008.2, неисправность насосов 1414-PUM-4008.1 и
1414-PUM-4008.2, аварийный уровень в емкостях
414-TNK-4002.1 и 1414-TNK-4002.2.
```

![Пример аннотации-комментария](reports/annotation-examples/dst-008-crop.png)

Здесь важный нюанс: это **Square-аннотация с popup-содержимым**.
На рендере видна рамка/область, но сам текст может быть не виден
на листе. Подсветка прямоугольника без tooltip/панели будет
малополезна. Нужно показывать содержимое аннотации в панели
или popup.

## 3. Пример «плохой» большой аннотации

Файл:

```text
Сторонние проекты/.../1800-1411-270-CAL-001-1_TRANSLATION1.pdf
```

Длина: **2312 символов**, но:

```text
473 токена
34 уникальных токена
```

Текст многократно повторяет одну и ту же фразу:

```text
The AMCS is to be provided with power supply of reliability
category I ... from 220 V AC mains via a ...
```

Это пример **шумной аннотации**: простая индексация по длине
даст плохой результат. Нужны:

- дедупликация повторяющихся фраз;
- коэффициент уникальности;
- фильтрация boilerplate;
- ограничение максимальной длины вклада одной аннотации.

## 4. Вывод о практическом значении

| Пример | Длина | Уникальность | Практическая ценность |
|---|---:|---:|---|
| PLN-002 | 2915 | 202/468 | **высокая**: нормы, оборудование, монтаж |
| DST-008 | 591 | 35/101 | **средняя**: техническое указание, нужен popup |
| CAL-001 | 2312 | 34/473 | **низкая**: повторяющийся шум |

Аннотации дают реальный технический текст, но качество сильно
различается. Поэтому перед индексацией нужен простой quality gate:

```text
длина >= 50
уникальных токенов >= 20
доля уникальных >= 0.35
нет 3+ повторов одной фразы подряд
```

Для PLN-002 условия выполняются, для CAL-001 — нет.

## 5. Как это связано с поиском/подсветкой

Для PLN-002:

- текст аннотации можно индексировать;
- поиск по `GOST 3262-75`, `TSM-Ceramic`, `SP 73.13300.2016`
  найдёт лист;
- bbox аннотации — это большой видимый текстовый блок;
- подсветка области выглядит естественно.

Для DST-008:

- поиск найдёт лист;
- bbox подсветит область, но текст нужно показать в tooltip/панели;
- иначе пользователь увидит пустую рамку.

Для CAL-001:

- текст лучше не индексировать без очистки;
- иначе поиск будет засорён повторяющейся фразой.
