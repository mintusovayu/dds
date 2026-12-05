# DDS · цветовые схемы основных тем

Дата: 2026-12-02  
Статус: **дизайн-спецификация; код приложения не изменялся.**

![Пять тем DDS](renders/themes.png)

## 1. Состав

| Тема | Характер | Роль |
|---|---|---|
| **Dark** | нейтральный графит, холодный голубой | по умолчанию |
| **Coffee** | эспрессо, карамель, янтарь | тёплая, вечерняя |
| **Green** | хвойная глубина, мята | спокойная, природная |
| **Nord** | полярная ночь, лёд, низкая насыщенность | сдержанная |
| **Ocean** | глубина, бирюза | фирменная DDS |

Все темы — тёмные. Меняются **только цветовые токены**;
геометрия, размеры, порядок элементов и функциональность общие.

---

## 2. Палитры

### Dark

| Роль | Цвет |
|---|---|
| bg | `#0D1015` |
| panel | `#12161D` |
| surface | `#181E27` |
| line | `#29313D` |
| text | `#E6EDF3` |
| muted | `#93A1B1` |
| accent | `#6CB6FF` |
| button | `#2563A8` |
| selected | `#1B3A5C` |
| success / warning / danger | `#7EE787` / `#E3B341` / `#FF7B72` |
| code | `#79C0FF` |

### Coffee

| Роль | Цвет |
|---|---|
| bg | `#14100D` |
| panel | `#1D1713` |
| surface | `#261E18` |
| line | `#3B2E24` |
| text | `#F2E7DC` |
| muted | `#B9A696` |
| accent | `#E0A45E` |
| button | `#8A5A2B` |
| selected | `#4A3322` |
| success / warning / danger | `#A8C69F` / `#E8B86A` / `#E07A5F` |
| code | `#E6B980` |

### Green

| Роль | Цвет |
|---|---|
| bg | `#08120E` |
| panel | `#0F1D16` |
| surface | `#15271E` |
| line | `#244434` |
| text | `#E3F5E9` |
| muted | `#98B9A6` |
| accent | `#68D391` |
| button | `#2F7D55` |
| selected | `#184D34` |
| success / warning / danger | `#86EFAC` / `#FBBF24` / `#FB7185` |
| code | `#6EE7B7` |

### Nord

| Роль | Цвет |
|---|---|
| bg | `#12151B` |
| panel | `#191E25` |
| surface | `#222831` |
| line | `#252D37` |
| text | `#ECEFF4` |
| muted | `#A3AEC2` |
| accent | `#88C0D0` |
| button | `#4C6A92` |
| selected | `#303B49` |
| success / warning / danger | `#A3BE8C` / `#EBCB8B` / `#E39A9F` |
| code | `#8FBCBB` |

### Ocean — уже есть

| Роль | Цвет |
|---|---|
| bg | `#06131C` |
| panel | `#0A1D2A` |
| surface | `#102B3A` |
| line | `#1D4656` |
| text | `#E6F7FA` |
| muted | `#8FB6C1` |
| accent | `#2DD4BF` |
| button | `#0F766E` |
| selected | `#0F4C5C` |
| success / warning / danger | `#5EEAD4` / `#FBBF24` / `#FB7185` |
| code | `#67E8F9` |

---

## 3. Контраст

| Тема | text / bg | muted / panel | accent / bg | button / белый текст |
|---|---:|---:|---:|---:|
| Dark | 16.1 | 6.9 | 8.9 | 6.1 |
| Coffee | 15.5 | 7.6 | 8.7 | 5.9 |
| Green | 16.8 | 8.1 | 10.3 | 5.0 |
| Nord | 15.9 | 7.5 | 9.1 | 5.6 |
| Ocean | 17.0 | 7.9 | 10.1 | 5.5 |

Все значения — не ниже **AA**; основной текст — с большим запасом.
Для Nord отдельно: danger-текст `#E39A9F` (6.5), danger-кнопка
`#8F3F47` (7.1) — не использовать приглушённый `#BF616A` для
мелкого текста.

---

## 4. Семантические роли

| Роль | Где используется |
|---|---|
| `bg` | canvas, editor |
| `panel` | sidebar, tabbar, status |
| `surface` | inputs, chips, tabs, cards |
| `raised` | hover, popover, secondary surface |
| `line` / `lineStrong` | границы, разделители |
| `text` / `secondary` / `muted` | три уровня текста |
| `accent` | ссылки, активные иконки, фокус |
| `button` / `buttonHover` | primary action |
| `selected` | выбранная строка, активная тема |
| `success` / `warning` / `danger` | статусы |
| `code` | коды документов, mono |
| `accentSoft` | chips, badges, mark |

Один акцент на тему. Второй яркий цвет не добавляется.

---

## 5. Компонентные правила

- **Primary**: `button` + белый текст; hover — `buttonHover`.
- **Обычная кнопка**: `surface` + `line` + `text`.
- **Поле**: `surface`, граница `line`, focus — `focus`.
- **Активная строка**: `selected` + левый акцент `accent`.
- **Чип**: `accentSoft` + `accent` + граница `lineStrong`.
- **Код документа**: `code`, mono.
- **Статус-бар**: `status` + `statusText`, точки `success`/`warning`/`danger`.
- **Границы**: 1 px; без тяжёлых теней.
- **Focus**: 1 px `focus` + мягкое свечение.

---

## 6. Реализация

Готовые значения:

- [theme-tokens.json](theme-tokens.json) — полный набор ролей.
- [theme-tokens.css](theme-tokens.css) — CSS-блоки для справки.

Сопоставление с существующими файлами:

| UI-тема | Файл | Действие |
|---|---|---|
| Dark | `theme-dark.css` | заменить токены |
| Coffee | `theme-coffee.css` | заменить токены |
| Green | `theme-forest.css` | display name `Green`; filename сохранить для совместимости |
| Nord | `theme-nord.css` | заменить токены |
| Ocean | `theme-ocean.css` | привести к принятой океанской схеме |

`Purple` и `Sunset` не входят в основные пять; остаются
legacy-темами.

### Важно

- `theme-tokens.css` — **design reference**, не подключён к приложению.
- В существующей системе каждая тема — отдельный файл с `:root`.
- Не менять `base.css` и DOM.
- После внедрения проверить все пять тем на 1440/768/390,
  контраст и focus.

## 7. Ограничение

Схемы подготовлены как дизайн-спецификация. В `theme-*.css`
приложения они пока не внесены. **Код DDS не изменялся.**
