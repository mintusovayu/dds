# Дизайн maintenance-интерфейса супервизора

Дата: 2026-11-22
Скриншот: `reports/supervisor-maintenance-preview.png`

## 1. Что было не так

Старая страница запуска была отдельным «островом»:

- свой фон `#1e1e1e`, свои отступы и типографика;
- не использовала `base.css` и темы DDS;
- не была похожа на VS Code-макет основного приложения;
- не показывала этапы, worker, рестарты и причину падения
  в структурированном виде;
- кнопки/поля не имели единого визуального языка с приложением.

## 2. Новый дизайн

Страница построена на тех же принципах, что и основное приложение:

- `base.css` + активная тема (`theme-dark.css` и другие);
- макет VS Code:
  - sidebar;
  - tab bar;
  - editor area;
  - status bar;
- общие компоненты:
  - `.card`;
  - `.btn`, `.btn--primary`, `.btn--ghost`;
  - `.input`;
  - `.alert`;
  - `.badge`-подобные статусы;
  - `.status-bar__dot`;
  - `--font-family`, `--font-mono`, радиусы, тени.

### Sidebar

- логотип DDS;
- название «Deep Doc Search»;
- подпись «Служебный режим запуска»;
- этапы:
  - конфигурация;
  - проверка базы;
  - миграция;
  - компоненты;
  - веб-сервер;
  - готово;
- текущее состояние и supervisor/DB pid.

### Переключатель тем

В sidebar добавлен `#boot-theme`:

- Dark;
- Coffee;
- Forest;
- Nord;
- Ocean;
- Purple;
- Sunset.

Смена темы:

1. меняет `href` у `#theme-stylesheet`;
2. сохраняет выбор в `localStorage` (`dds-theme`);
3. сразу применяет CSS-переменные темы.

### Editor area

- tab «Состояние запуска»;
- hero-блок с заголовком, сообщением и фазой;
- карточка прогресса:
  - progress bar;
  - elapsed;
  - worker;
  - рестарты;
  - следующий повтор;
  - пояснение текущего этапа;
  - причина последнего падения;
- карточка обслуживания:
  - action token;
  - перезапуск worker;
  - перезапуск с миграцией;
  - backup/restore;
  - журнал результата;
- журнал запуска в monospace-блоке;
- нижний status bar:
  - цветной индикатор;
  - текущая фаза;
  - worker pid;
  - supervisor pid.

## 3. Соответствие основному приложению

| Элемент | Основное приложение | Maintenance |
|---|---|---|
| Шрифт | `--font-family` | тот же |
| Моноширинный | `--font-mono` | тот же |
| Фон | `--bg-editor` | тот же |
| Sidebar | `--bg-sidebar` | тот же |
| Акцент | `--bg-button` | те же кнопки |
| Статус-бар | `.status-bar` | тот же компонент |
| Карточки | `.card` | тот же компонент |
| Поля | `.input` | тот же компонент |
| Темы | `theme-*.css` | все темы |
| Иконки | SVG `currentColor` | тот же подход |

## 4. Темы

Supervisor отдаёт только whitelisted CSS:

```text
/static/css/base.css
/static/css/theme-*.css
```

На странице применяется сохранённая тема из `localStorage`
(`dds-theme`), как в основном приложении.

## 5. Адаптивность и доступность

- при ширине < 860 px sidebar скрывается, контент становится
  одноколоночным;
- метрики перестраиваются в 2 колонки;
- поля и кнопки имеют label/placeholder;
- статус передаётся не только цветом, но и текстом;
- кнопки — обычные `<button>`, доступны с клавиатуры;
- журнал — `<pre>` с переносом длинных строк.

## 6. Проверка

Визуальная проверка:

```text
reports/supervisor-maintenance-preview.png
1440×1000
```

Тесты:

```text
test_health_and_maintenance_before_ready
- /static/css/base.css доступен;
- app-container/boot-sidebar/status-bar присутствуют;
- action-token присутствует;
- неразрешённый CSS → 404.

test_maintenance_exposes_all_themes_and_css
- все 7 тем есть в maintenance-селекте;
- каждая theme-*.css отдаётся с --bg-editor.

test_every_theme_can_be_selected (7 параметров)
- каждая тема выбирается в основном приложении;
- href меняется на theme-<name>.css;
- localStorage сохраняет тему;
- CSS-переменная --bg-editor не пустая.
```

Полный прогон:

```text
pytest tests --ignore=tests/benchmarks --ignore=tests/smoke
........................................... 942 passed
smoke ..................................... 38 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 7. Ограничения

- UI остаётся отдельным HTML, генерируемым supervisor'ом,
  а не Jinja-шаблоном приложения: это необходимо, чтобы работать
  до запуска БД/FastAPI.
- Кнопки backup/restore используют API supervisor, а не
  настройки приложения.
- Темы maintenance и основного приложения синхронизируются через
  общий ключ `dds-theme` в `localStorage`.
