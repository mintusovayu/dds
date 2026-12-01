# Почему у части клиентов не менялась тема

Дата: 2026-11-24

## 1. Симптом

У части клиентов любая выбранная тема выглядела как базовая,
а после перезагрузки снова включалась тёмная/базовая.

## 2. Найденные причины

### T1. Устаревшее имя темы `coffe`

В старой версии тема Coffee сохранялась в localStorage как:

```text
dds-theme = "coffe"
```

Файл был переименован в `theme-coffee.css`, но inline-скрипт в
`base.html` проверял только синтаксис имени. Он подставлял:

```text
/static/css/theme-coffe.css
```

Файл отсутствует → загружается только `base.css`, поэтому клиент
видит базовую тему. Комментарий в CSS обещал миграцию `coffe`, но
фактической миграции в коде не было.

### T2. Неудачный `/api/themes` кэшировался навсегда

При временной ошибке `/api/themes` ThemeManager устанавливал:

```text
_cachedThemes = [dark]
```

и больше не повторял запрос. В настройках оставался только Dark.

### T3. localStorage мог быть недоступен

В приватном режиме/при политике браузера запись темы не сохранялась.
После перезагрузки клиент снова получал базовую тему.

### T4. Ошибки в CSS отдельных тем

У `nord` и `sunset` был невалидный цвет:

```css
--bg-badge-muted: #4C566A 33;
```

Исправлено на `#4C566A33` / `#7A6E6033` и аналогичные значения.

## 3. Исправления

- inline-скрипт проверяет имя темы по списку известных тем;
- `coffe` мигрирует в `coffee` с сохранением выбора;
- неизвестное значение откатывается на `dark`, а не на 404;
- добавлен cookie-fallback `dds-theme` для клиентов без localStorage;
- начальный href темы получил `?v=<buildHash>`;
- при ошибке загрузки CSS тема откатывается на `dark`;
- ThemeManager не кэширует неудачный ответ `/api/themes`;
- при повторном открытии настроек список тем запрашивается снова;
- исправлены невалидные цвета тем.

## 4. Проверки

Smoke tests:

```text
test_theme_stale_alias_and_unknown_fallbacks
test_theme_uses_cookie_when_local_storage_is_empty
test_theme_api_failure_is_retried
test_theme_switch_changes_visual_palette
test_theme_switch_changes_stylesheet
test_theme_switch_adds_cache_busting
```

Полный smoke:

```text
52 passed
```

Проверяется не только изменение `href`, но и разные вычисленные
цвета `body` для dark/coffee/purple/forest.
