# P2: командная палитра, уведомления, плотность

Дата: 2026-11-29
Статус: P2 полностью выполнен

## 1. Командная палитра Ctrl+Alt+Shift+K

Добавлен модуль `command_palette.js`.

Открытие:

```text
Ctrl+Alt+Shift+K / Cmd+Alt+Shift+K
Дополнительный fallback: `F2`.

Физическая клавиша определяется через `event.code === "KeyK"`,
поэтому сочетание работает и в русской раскладке, где `event.key`
может быть `"л"`.
```

Команды:

```text
Фокус на поиск
Открыть панель операций
Проверить индекс
Проверить БД (admin)
Сбросить фильтры
Открыть настройки
Настройки → Сканирование
Настройки → База данных
Переключить плотность интерфейса
```

Управление:

- ввод — фильтрация;
- `↑` / `↓` — выбор;
- `Enter` — выполнить;
- `Esc` — закрыть;
- клик мимо — закрыть.

Команды используют существующие модули:
`DDSOperations`, `FilterCoordinator`, `SettingsModule`,
`SearchModule`, `DDSDensity`.

Скриншоты:

- `reports/p2-command-palette.png` — полный список;
- `reports/p2-command-palette-filtered.png` — фильтрация по «плот».

## 2. Уведомления о фоновых операциях

Добавлен модуль `notifications.js`.

Источник события:

```js
window.dispatchEvent(new CustomEvent("dds:operation-complete", {
    detail: { type, label, ok, error }
}));
```

Поведение:

- успех:
  ```text
  Проверка индекса: завершено
  ```
- ошибка:
  ```text
  Проверка БД: <причина>
  ```
- уведомление закрывается вручную или через 6 секунд;
- контейнер `#dds-toasts` создаётся динамически;
- `aria-live="polite"`.

Скриншоты:

- `reports/p2-toast-success.png`;
- `reports/p2-toast-error.png`.

## 3. Плотность интерфейса

Добавлен модуль `density.js`.

Хранение:

```text
localStorage["dds_density"] = "compact" | "comfortable"
```

Применение:

```html
<html data-density="compact">
```

CSS:

- уменьшены отступы таблицы;
- компактнее карточки AS/FD/TQR;
- компактнее статус-бар.

Переключение:

1. Настройки → Интерфейс → Плотность;
2. командная палитра → «Переключить плотность интерфейса».

Выбор сохраняется между перезагрузками.

## 4. Сохранение раскладки

Тема уже сохранялась `ThemeManager`; теперь к ней добавлена
плотность. Это два устойчивых параметра раскладки, которые
восстанавливаются при следующем открытии.

## 4.1. Локальный cache-busting

JS/CSS подключаются как:

```text
?v={{ build_hash }}-2
```

Это заставляет FireDragon загрузить новую сборку после изменения
ассетов, не дожидаясь смены build hash.

## 5. Проверки

```text
unit/API .......................... 1097 passed
smoke/Playwright .................. 73 passed
ruff .............................. passed
mypy .............................. 218 files, strict
Markdown links .................... 185 files OK
```

Подробные smoke-тесты:

```text
test_command_palette_opens_filters_and_executes
test_command_palette_escape_and_focus_search
test_notifications_success_error_and_close
test_density_persists_after_reload
test_settings_density_control
test_command_palette_f2_fallback
```

Проверено:

| Что | Результат |
|---|---|
| Ctrl+Alt+Shift+K открывает палитру | OK |
| F2 открывает палитру | OK |
| фокус в поле палитры | OK |
| фильтрация команд | OK |
| Enter выполняет команду | OK |
| Escape закрывает | OK |
| admin видит команду проверки БД | OK |
| success-toast | OK |
| error-toast | OK |
| закрытие toast | OK |
| density compact | OK |
| density сохраняется после reload | OK |
| density в настройках | OK |

## 6. Release

```text
dist/dds-1.1.34.zip
SHA-256: a78fde755cd5e673b60cb85d8ad83584856d0b2194a94db426b3174fe50e35bb
files: 218
verify: OK
```

Release загружен:

```text
D:\doc\DDS_CUTOVER\dds-1.1.34.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production изменится
после ручного deploy.

## 7. Итог P2

P2-пункты закрыты:

- [x] командная палитра `Ctrl+Alt+Shift+K` + `F2` fallback;
- [x] уведомления о завершении фоновых операций;
- [x] настраиваемая плотность;
- [x] сохранение плотности и темы;
- [x] тесты и release.

**P2 полностью выполнен.**
