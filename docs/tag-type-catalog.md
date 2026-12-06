# DDS: аудит и каталог типов тегов

Дата: 2026-12-02

## Полный словарь оборудования

Инструментальный каталог ниже дополнен словарём оборудования:
[`reports/tag-dictionary-2026-12-03/README.md`](../reports/tag-dictionary-2026-12-03/README.md)
и машиночитаемым [`docs/equipment-type-dictionary.json`](equipment-type-dictionary.json).

## Источники

- `docs/` — нормативные документы DDS: полного словаря типов тегов
  нет; роли AS/FD/TQR описаны отдельно.
- `reports/tag_research/tag_types.json` — фактический срез:
  254 кодов инструментов, частоты и наиболее частые
  англоязычные описания из IND-страниц.
- `tag_entity` рабочей БД — 1707 кодов, включая оборудование;
  для большинства equipment-кодов текстового описания нет.

## Решение

Показываем **русское назначение** типа, а не только код.
Приоритет: каноническое описание → curated-код → честный fallback
«Прибор»/«Оборудование». Код типа остаётся вторичной технической
строкой в карточке тега.

Пример: `FIT` + «Flow, Ind Trans, Magnetic» → **Расходомер**.

## Каталог (254 типов)

| Код | Частота | Каноническое описание | Отображение |
|---|---:|---|---|
| `HS` | 2665 | Hand Switch, Open/Close - Soft | **Кнопочный переключатель** |
| `XV` | 1691 | Knife Gate On/Off Valve | **Ножевой затвор** |
| `ZSO` | 1610 | Position Switch, Open | **Концевой выключатель** |
| `ZI` | 1472 | Position, Indication - Soft | **Указатель положения** |
| `XA` | 1462 | Position, Fault - Soft | **Датчик положения** |
| `ZSC` | 1452 | Position Switch, Close | **Концевой выключатель** |
| `TE` | 1404 | Temperature, RTD, 3 Wire | **Датчик температуры** |
| `TI` | 1206 | Temperature, Indication - Soft | **Индикатор температуры** |
| `PG` | 1160 | Pressure, Gauge | **Манометр** |
| `TAH` | 1033 | Temperature, Alarm, High | **Сигнализатор температуры** |
| `TAHH` | 863 | Temperature, Alarm, High High | **Сигнализатор температуры** |
| `XYC` | 780 | Solenoid Valve, Close | **Соленоидный клапан** |
| `XYO` | 770 | Solenoid Valve, Open | **Соленоидный клапан** |
| `XY` | 763 | Solenoid Valve | **Соленоидный клапан** |
| `XS` | 751 | General Fault | **Сигнализатор неисправности** |
| `FAL` | 707 | Flow, Alarm, Low | **Сигнализатор расхода** |
| `FE` | 588 | Flow, Element, Magnetic | **Первичный преобразователь расхода** |
| `FIT` | 585 | Flow, Ind Trans, Magnetic | **Расходомер** |
| `PI` | 562 | Pressure Indication - Soft | **Индикатор давления** |
| `LAL` | 548 | Level, Alarm, Low | **Сигнализатор уровня** |
| `PAH` | 548 | Pressure, Alarm, High | **Сигнализатор давления** |
| `PIT` | 519 | Pressure, Ind Trans, Diaphragm Seal | **Датчик давления** |
| `PAL` | 469 | Pressure, Alarm, Low | **Сигнализатор давления** |
| `XI` | 437 | Remote/Local Indication - Soft | **Прибор** |
| `FY` | 436 | Valve Positioner | **Датчик положения** |
| `FV` | 432 | Flow, Globe Control Valve | **Регулирующий клапан расхода** |
| `ZS` | 424 | Position Switch | **Концевой выключатель** |
| `FIC` | 403 | Flow Ind Controller - Soft | **Регулятор расхода** |
| `TT` | 401 | Temperature, Transmitter | **Датчик температуры** |
| `LAH` | 399 | Level, Alarm, High | **Сигнализатор уровня** |
| `PSV` | 379 | Pressure, Safety Valve | **Предохранительный клапан** |
| `FAH` | 341 | Flow, Alarm, High | **Сигнализатор расхода** |
| `LSL` | 311 | Level, Switch, Low | **Сигнализатор уровня** |
| `PAHH` | 310 | Pressure, Alarm, High High | **Сигнализатор давления** |
| `AE` | 301 | Conductivity Sensor | **Кондуктометр** |
| `TW` | 277 | Temperature, Thermowell | **Гильза термометра** |
| `PCV` | 268 | Pressure, Regulator | **Регулятор давления** |
| `LAHH` | 253 | Level, Alarm, High High | **Сигнализатор уровня** |
| `XL` | 250 | Status Light, Local | **Лампа состояния** |
| `PALL` | 245 | Pressure, Alarm, Low Low | **Сигнализатор давления** |
| `ZL` | 236 | Open/Close Fault, Local | **Сигнализатор неисправности** |
| `LT` | 232 | Level, Transmitter, Radar | **Уровнемер** |
| `FALL` | 228 | Flow, Alarm, Low Low | **Сигнализатор расхода** |
| `LI` | 226 | Level, Indication - Soft | **Индикатор уровня** |
| `AIT` | 221 | Conductivity Transmitter | **Кондуктометр** |
| `ZA` | 216 | Position,Alarm | **Концевой выключатель** |
| `LALL` | 213 | Level, Alarm, Low Low | **Сигнализатор уровня** |
| `ZAH` | 213 | Position, Alarm, High | **Концевой выключатель** |
| `PDAH` | 212 | Differential Pressure, Alarm, High | **Сигнализатор давления** |
| `YA` | 206 | Beacon | **Маяк** |
| `PT` | 182 | Pressure, Transmitter | **Датчик давления** |
| `FI` | 181 | Flow Indication - Soft | **Индикатор расхода** |
| `LSH` | 178 | Level, Switch, Microwave, High | **Сигнализатор уровня** |
| `AI` | 167 | Analyzer, APC Indication | **Анализатор** |
| `HI` | 162 | Hand Switch Indication - Soft | **Кнопочный переключатель** |
| `WE` | 160 | Weight, Element | **Датчик веса** |
| `FQI` | 159 | Flow, Totalization and Indication - Soft | **Счётчик расхода** |
| `XSG` | 159 | Ground Fault | **Сигнализатор замыкания на землю** |
| `TAL` | 157 | Temperature, Alarm, Low | **Сигнализатор температуры** |
| `LSHH` | 157 | Level, Switch, Float, High High | **Сигнализатор уровня** |
| `PDSH` | 154 | Differential Pressure, Switch, High | **Сигнализатор давления** |
| `VT` | 154 | Vibration, Transmitter | **Датчик вибрации** |
| `ZIO` | 138 | Position Open, Indication - Soft | **Указатель положения** |
| `PSL` | 136 | Pressure, Switch, Low | **Сигнализатор давления** |
| `TG` | 133 | Temperature, Gauge | **Термометр** |
| `TIT` | 131 | Temperature, Ind Trans | **Датчик температуры** |
| `SE` | 126 | Speed, Element | **Датчик скорости** |
| `HV` | 122 | Process Solenoid Valve | **Соленоидный клапан** |
| `RO` | 120 | Flow, Restriction Orifice Plate | **Диафрагма** |
| `ZIC` | 110 | Position Closed, Indication - Soft | **Указатель положения** |
| `SAL` | 109 | Speed, Alarm, Low | **Сигнализатор скорости** |
| `VI` | 107 | Vibration, Indication - Soft | **Датчик вибрации** |
| `AY` | 105 | Analyzer, APC Calculation Block | **Анализатор** |
| `VAH` | 104 | Vibration, Alarm, High | **Сигнализатор вибрации** |
| `ZE` | 100 | Position, Element | **Датчик положения** |
| `PIC` | 98 | Pressure Ind Controller | **Датчик давления** |
| `TSH` | 96 | Temperature, Switch, High | **Сигнализатор температуры** |
| `ZSH` | 93 | Position Switch, High | **Концевой выключатель** |
| `FFC` | 88 | Flow Ratio Controller - Soft | **Регулятор соотношения расходов** |
| `FISL` | 88 | Flow, Switch/Rotameter, Low, Indicating | **Сигнализатор расхода** |
| `SI` | 87 | Speed, Indication - Soft | **Датчик скорости** |
| `LG` | 85 | Level, Gauge, Glass | **Уровнемер** |
| `AAH` | 83 | Analyzer, Alarm, High | **Анализатор** |
| `LX` | 82 | Level, Microwave Source | **Уровнемер** |
| `PV` | 79 | Pressure, Ball Control Valve | **Регулирующий клапан давления** |
| `PDIT` | 78 | Differential Pressure, Ind Trans | **Датчик давления** |
| `FSL` | 78 | Flow, Switch, Low | **Сигнализатор расхода** |
| `WT` | 78 | Weigh, Transmitter | **Датчик веса** |
| `PY` | 77 | Valve Positioner | **Датчик положения** |
| `RIO` | 72 | 204 Endress+Hauser PMP75- | **Модуль ввода-вывода** |
| `YS` | 72 | Start Command | **Команда пуска** |
| `SSL` | 71 | Speed, Switch, Low | **Датчик скорости** |
| `TC` | 69 | Temperature Controller - Local | **Регулятор температуры** |
| `TSHH` | 69 | Temperature, Switch, High High | **Сигнализатор температуры** |
| `LIT` | 67 | Level, Ind Trans - Diff Pressure | **Датчик давления** |
| `PSHH` | 65 | Pressure, Switch, High High | **Сигнализатор давления** |
| `PDI` | 64 | Differential Pressure, Indication - Soft | **Индикатор давления** |
| `LIC` | 63 | Level Ind Controller - Soft | **Уровнемер** |
| `ST` | 63 | Speed, Transmitter | **Датчик скорости** |
| `VAHH` | 59 | Vibration, Alarm, High High | **Сигнализатор вибрации** |
| `TSL` | 57 | Temperature, Switch, Low | **Сигнализатор температуры** |
| `YT` | 57 | CCTV, PTZ | **Видеокамера** |
| `DI` | 55 | Density, Indication - Local | **Плотномер** |
| `ZAL` | 52 | Position,Alarm | **Концевой выключатель** |
| `YL` | 51 | Lamp Indication | **Лампа индикации** |
| `LSLL` | 50 | Level, Switch, Low Low | **Сигнализатор уровня** |
| `ZT` | 50 | Position, Laser Sensor | **Датчик положения** |
| `VE` | 50 | Vibration, Element | **Датчик вибрации** |
| `LE` | 49 | Level, Element, Ultrasonic | **Уровнемер** |
| `XC` | 48 | Device PCS Status | **Статус устройства** |
| `DAH` | 48 | Density, Alarm, High | **Плотномер** |
| `DAL` | 48 | Density, Alarm, Low | **Плотномер** |
| `UA` | 47 | Multivariable Status | **Статус по месту** |
| `LY` | 46 | Valve Positioner | **Датчик положения** |
| `PDG` | 46 | Differential Pressure, Gauge | **Манометр** |
| `WI` | 45 | Weight, Indication - Soft | **Датчик веса** |
| `WQ` | 44 | Mass Flow, Totalizer - Soft | **Счётчик расхода** |
| `TCV` | 44 | Temperature, Regulator | **Регулятор температуры** |
| `ZAHH` | 44 | Misalignment Alarm, High High | **Сигнализатор смещения** |
| `WIT` | 43 | Weight, Ind Trans | **Датчик веса** |
| `ZSL` | 42 | Position Switch, Low | **Концевой выключатель** |
| `ZSHH` | 40 | Misalignment Switch, High High | **Сигнализатор смещения** |
| `DT` | 36 | Analyzer, Transmitter, Density | **Анализатор** |
| `DX` | 36 | Analyzer, Radiation Source, Density | **Анализатор** |
| `DY` | 35 | Density, Percent of Soilds - Soft | **Плотномер** |
| `WY` | 34 | Mass Flow, Calculation Block - Soft | **Расходомер** |
| `AAL` | 34 | Analyzer, Alarm, Low | **Анализатор** |
| `PSH` | 34 | Pressure, Switch, High | **Сигнализатор давления** |
| `LV` | 33 | Level, Pinch Control Valve | **Регулирующий клапан уровня** |
| `AIC` | 29 | Analyzer, Ind Controller - Soft | **Анализатор** |
| `DIC` | 29 | Density, Ind Controller - Soft | **Плотномер** |
| `AAHH` | 29 | Analyzer, Alarm, High High | **Анализатор** |
| `FSH` | 29 | Flow, Switch, High | **Сигнализатор расхода** |
| `SDI` | 27 | Speed Difference , Indicator - Soft | **Датчик скорости** |
| `FYC` | 26 | Electric, Close | **Прибор** |
| `FYO` | 26 | Electric, Open | **Прибор** |
| `FCV` | 25 | Flow, Regulator | **Расходомер** |
| `HA` | 25 | Emergency Stop Alarm | **Аварийная остановка** |
| `TS` | 24 | Temperature, Switch | **Сигнализатор температуры** |
| `EE` | 24 | PD Capacitor | **Ёмкостный датчик** |
| `MT` | 24 | Humidity Tansmitter | **Прибор** |
| `EI` | 24 | Capacity, Indication | **Прибор** |
| `MI` | 24 | Humidity Indication - Soft | **Прибор** |
| `MAH` | 24 | Humidity, Alarm High | **Прибор** |
| `MAHH` | 24 | Humidity, Alarm High High | **Прибор** |
| `HSA` | 23 | Pull Cord Switch, Alarm | **Датчик обрыва троса** |
| `HSS` | 23 | Pull Cord Switch | **Датчик обрыва троса** |
| `AV` | 22 | Analyzer, Pinch On/Off Valve | **Клапан** |
| `ASH` | 22 | Burst Bag Detector, Switch,High | **Прибор** |
| `TNK` | 21 | 6646-000005-0000 0 | **Резервуар** |
| `PE` | 20 | Differential Pressure Cell | **Датчик давления** |
| `PS` | 18 | Pressure, Switch | **Сигнализатор давления** |
| `ISH` | 18 | Current, Switch, High | **Прибор** |
| `ISHH` | 18 | Current, Switch, High High | **Прибор** |
| `SIT` | 18 | Speed, Ind Trans | **Датчик скорости** |
| `IAHH` | 18 | Current, Alarm, High High | **Прибор** |
| `IAH` | 18 | Current, Alarm, High 3200-225-PID-007 6-0001-21-00001 3210-I-1578 | **Прибор** |
| `TALL` | 17 | Temperature, Alarm, Low Low | **Сигнализатор температуры** |
| `FT` | 16 | Flow, Transmitter, Magnetic | **Расходомер** |
| `WQI` | 16 | Weight, Totalizer, Indication | **Датчик веса** |
| `BT` | 16 | Bending Transmitter | **Прибор** |
| `SDAH` | 16 | Speed Difference , Alarm, High | **Сигнализатор скорости** |
| `CJB` | 15 | 207 SENSOR/ CEHCOP SENS DN100PN25-NO-HL | **Прибор** |
| `YI` | 15 | Light Indication | **Прибор** |
| `LS` | 14 | Level, Switch | **Сигнализатор уровня** |
| `FG` | 14 | Flow, Gauge | **Расходомер** |
| `FQIC` | 14 | Flow, Ind Controller and Totalization | **Счётчик расхода** |
| `TIC` | 13 | Temperature Ind Controller | **Регулятор температуры** |
| `IJB` | 11 | 207 Endress+Hauser TMT82 | **Прибор** |
| `KC` | 11 | Time Control | **Таймер** |
| `TV` | 10 | Temperature, Ball Control Valve | **Датчик температуры** |
| `ZIT` | 10 | Position, Ind Trans | **Датчик положения** |
| `DIT` | 10 | Density, Ind Trans - DP Cell | **Плотномер** |
| `PDT` | 9 | Differential Pressure, Transmitter | **Датчик давления** |
| `WAH` | 9 | Weight, Alarm, High | **Датчик веса** |
| `WSH` | 9 | Weight Scale, High 3400-225-PID-267 | **Датчик веса** |
| `WSL` | 9 | Weight Scale, Low 3400-225-PID-267 | **Датчик веса** |
| `WAHH` | 8 | Weight, Alarm, High High | **Датчик веса** |
| `KS` | 8 | Time Cycle Switch | **Прибор** |
| `ZX` | 8 | Position, Microwave Source | **Датчик положения** |
| `VSH` | 8 | Vibration, Switch, High | **Датчик вибрации** |
| `OIC` | 8 | Torque, Ind Controller - Local | **Прибор** |
| `OSH` | 8 | Torque, Switch, High | **Прибор** |
| `OSHH` | 8 | Torque, Switch, High High | **Прибор** |
| `OSL` | 8 | Torque, Switch, Low | **Прибор** |
| `OT` | 8 | Torque, Transmitter | **Прибор** |
| `ZAO` | 8 | Position Alarm, Open | **Концевой выключатель** |
| `WIC` | 8 | Weight, Controller | **Датчик веса** |
| `YIC` | 8 | APC Camera Controller | **Прибор** |
| `YIY` | 8 | APC Camera Calculation Block - Soft | **Расчётный блок** |
| `OAHH` | 8 | Torque, Alarm, High High | **Прибор** |
| `OAH` | 8 | Torque, Alarm, High | **Прибор** |
| `OAL` | 8 | Torque, Alarm, Low 3400-225-PID-068 4-0001-32-1-00005 3410-O-1200 | **Прибор** |
| `OI` | 8 | Torque, Indication | **Прибор** |
| `PCC` | 7 | 204 * As Per P&ID REV 2 | **Прибор** |
| `AALL` | 7 | Analyzer, Alarm, Low Low | **Анализатор** |
| `SIC` | 7 | Speed Indication and Control - Soft | **Датчик скорости** |
| `YC` | 7 | Motor Starter | **Прибор** |
| `II` | 7 | Current, Indication - Local | **Прибор** |
| `IT` | 7 | Current, Transmitter | **Прибор** |
| `HY` | 6 | Selector Calculation Block - Soft | **Расчётный блок** |
| `CIT` | 6 | Conductivity Indicating Transmitter | **Прибор** |
| `KV` | 6 | Solenoid Valve | **Соленоидный клапан** |
| `ZC` | 6 | Position, Controller | **Датчик положения** |
| `CI` | 6 | Conductivity, Indication - Soft | **Прибор** |
| `CAHH` | 6 | Conductivity, Alarm, High High | **Прибор** |
| `CAH` | 6 | Conductivity, Alarm, High | **Прибор** |
| `JIC` | 6 | Power Control, Soft | **Прибор** |
| `JII` | 6 | Power, Indication | **Прибор** |
| `SAH` | 5 | Speed, Alarm, High 3300-225-PID-240 | **Сигнализатор скорости** |
| `FSLL` | 5 | Flow, Switch, Low Low | **Сигнализатор расхода** |
| `PVC` | 5 | Hydraulic Proportion Valve | **Клапан** |
| `PHT` | 4 | 204 Supplied By SST 7430 - Pumping and | **Прибор** |
| `AIH` | 4 | Analyzer, Alarm, High pH | **pH-метр** |
| `AIL` | 4 | Analyzer, Alarm, Low pH | **pH-метр** |
| `AILL` | 4 | Analyzer, Alarm, Low Low pH | **pH-метр** |
| `NS` | 4 | Metal Detector, Switch | **Прибор** |
| `NE` | 4 | Metal Detector, Element | **Прибор** |
| `NA` | 4 | Metal Detector, Alarm | **Прибор** |
| `FDI` | 4 | Flow Difference , Indicator - Soft | **Расходомер** |
| `RD` | 4 | Rupture Disk | **Прибор** |
| `YAH` | 4 | Rupture Disk Prsssure, Alarm, High | **Прибор** |
| `YSH` | 4 | Rupture Disk Prsssure, High | **Прибор** |
| `CP` | 4 | Indicator, Local | **Прибор** |
| `XE` | 4 | Belt Rip, Element | **Датчик обрыва ленты** |
| `TY` | 4 | Valve Positioner | **Датчик положения** |
| `LAM` | 4 | Level, Alarm, Mid | **Сигнализатор уровня** |
| `AIHH` | 3 | Analyzer, Alarm, High High pH | **pH-метр** |
| `FF` | 3 | Flow Ratio Controller - Soft | **Регулятор соотношения расходов** |
| `FS` | 2 | Flow, Switch | **Сигнализатор расхода** |
| `PRV` | 2 | Pressure, Regulator | **Регулятор давления** |
| `MCV` | 2 | Filter Valve | **Клапан** |
| `DV` | 2 | Density, Butterfly Control Valve | **Дисковый затвор** |
| `LCV` | 2 | Level, Control Valve | **Регулирующий клапан уровня** |
| `FDAH` | 2 | Flow Difference, Alarm, High | **Сигнализатор расхода** |
| `PLC` | 2 | 204 Endress+Hauser FMR57- | **Прибор** |
| `KAHH` | 2 | Timer, Alarm, High High | **Таймер** |
| `KAH` | 2 | Timer, Alarm, High | **Таймер** |
| `ZALL` | 2 | Position, Alarm, Low Low | **Концевой выключатель** |
| `KY` | 2 | Time Calculation Block | **Расчётный блок** |
| `KIC` | 2 | Time Control and Indication | **Таймер** |
| `WAL` | 2 | Weight, Alarm, Low 3100-225-PID-003 | **Датчик веса** |
| `ZIY` | 2 | APC Calculation Block - Soft | **Расчётный блок** |
| `ZY` | 2 | Position, Signal Controller | **Датчик положения** |
| `SDAL` | 2 | Speed Difference , Alarm, Low | **Сигнализатор скорости** |
| `SDA` | 2 | Speed Difference , Alarm, High | **Сигнализатор скорости** |
| `PDAL` | 1 | Differential Pressure, Alarm, Low | **Сигнализатор давления** |
| `SC` | 1 | Motor Speed Control 3500-225-PID-091 4-0819-00003 3570-S-0147 | **Датчик скорости** |
| `INC` | 1 | K-HT253-21.3-450 As Per P&ID REV 1 Q2 | **Прибор** |
| `PKG` | 1 | 204 * As Per P&ID REV 2H | **Упаковочная машина** |
| `BLO` | 1 | 2 A As Per P&ID REV 0AH | **Прибор** |
| `CHU` | 1 | Pull Cord Switch | **Датчик обрыва троса** |
| `CVB` | 1 | Pull Cord Switch, Alarm 3100-225-PID-003 4-0001-28-1-00006 3120-H-1015 | **Датчик обрыва троса** |
| `SY` | 1 | Speed Ratio, Calculation Block - Soft | **Датчик скорости** |

> Полный машинный каталог: `reports/tag_research/tag_types.json`.
