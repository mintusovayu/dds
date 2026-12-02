# DDS: внедрение согласованного дизайна и тем

Дата: 2026-12-02  
Статус: **выполнено, проверки приложены.**

## 1. Что внедрено

- Общий слой `design.css` для типографики, отступов, скруглений,
  кнопок, полей, таблиц, вкладок, статус-бара, карточек и модалок.
- Логотип Depth Lens: split-login и favicon.
- Login: бренд-панель, форма, статистика и theme-aware цвета.
- Пять тем:
  - `Dark`;
  - `Coffee`;
  - `Green`;
  - `Nord`;
  - `Ocean`.
- Удалены темы:
  - `Forest`;
  - `Purple`;
  - `Sunset`.
- Обновлены селекторы тем в настройках, supervisor, тестах и
  документации.
- Старые сохранённые значения:
  - `coffe` → `Coffee` (совместимость сохранена);
  - `forest` → `Green` (совместимость сохранена);
  - `purple` / `sunset` → `Dark`.

## 2. Визуальная проверка

Каждая тема переключена на реальном приложении и снята Playwright.

![Пять тем](renders/theme-grid.png)

Индивидуальные снимки:

- [Dark](renders/theme-dark.png)
- [Coffee](renders/theme-coffee.png)
- [Green](renders/theme-green.png)
- [Nord](renders/theme-nord.png)
- [Ocean](renders/theme-ocean.png)

### Логин — согласованный split-макет

Логин переведён в утверждённую split-композицию:
слева бренд, контекст и статистика, справа форма. Все цвета
берутся из активной темы, поэтому экран выглядит родным в Dark,
Coffee, Green, Nord и Ocean.

![Логин Dark](renders/login-dark.png)

![Логин Ocean](renders/login-ocean.png)

Мобильная версия:

![Логин mobile](renders/login-mobile.png)

Состояния формы, поля, `next`, autofocus и POST `/login`
не менялись; скрыты только декоративные элементы базового
каркаса (sidebar/tabbar/status).

## 3. Изменённые файлы

| Файл | Назначение |
|---|---|
| `dds_web/static/css/design.css` | общий дизайн-слой |
| `dds_web/static/css/theme-dark.css` | палитра Dark |
| `dds_web/static/css/theme-coffee.css` | палитра Coffee |
| `dds_web/static/css/theme-green.css` | новая палитра Green |
| `dds_web/static/css/theme-nord.css` | палитра Nord |
| `dds_web/static/css/theme-ocean.css` | палитра Ocean |
| `dds_web/static/img/logo-depth-lens.svg` | логотип |
| `dds_web/static/img/favicon.svg` | favicon |
| `dds_web/static/img/favicon-16.png` | favicon 16 |
| `dds_web/static/img/favicon-32.png` | favicon 32 |
| `dds_web/templates/base.html` | подключение дизайна/favicon, список тем |
| `dds_web/templates/login.html` | split-login, бренд, форма |
| `dds_web/bootstrap/supervisor_maintenance.py` | 5 тем |
| `dds_web/static/js/theme_manager.js` | алиасы/документация |
| `docs/architecture.md`, `docs/testing-card-relations.md` | актуализация состава тем |

Удалены:

- `dds_web/static/css/theme-forest.css`
- `dds_web/static/css/theme-purple.css`
- `dds_web/static/css/theme-sunset.css`
- `dds_web/static/img/favicon-48.png` (не использовался)

## 4. Аудит мёртвого кода

### Удалено

- Три неактуальные темы и все их runtime-ссылки.
- Unused favicon 48 px.
- Устаревшие упоминания Forest/Purple/Sunset в коде,
  тестах и docs.

### Проверено, но не удалено

- `coffe` и `forest` — **не мёртвый код**, а миграционные
  алиасы для сохранённых настроек пользователей.
- `theme-tokens.css` в `reports/design-themes-...` — design
  reference, не подключается к приложению.
- Vulture при `--min-confidence 80` не нашёл мёртвого Python
  (команда завершилась без вывода).
- Findings на 60% — интерфейсы Protocol/FastAPI-роуты и
  ложные срабатывания; удалять их нельзя без риска для контрактов.
- CSS-классы, используемые динамически из JS, не удалялись.
- Все файлы `dds_web/static/img/*` имеют runtime-ссылку:
  favicon 16/32/svg — в `base.html`, логотип — в `login.html`.

### Результат

В runtime-коде не осталось ссылок на удалённые темы.
Проверка:

```text
rg "forest|purple|sunset" dds_web docs tests
→ только theme-coffee/исторические report-файлы, не runtime
```

## 5. Проверки

| Проверка | Результат |
|---|---|
| Unit-тесты | **1209 passed** |
| Smoke | **93 passed** |
| `ruff check .` | **All checks passed** |
| `mypy dds_core dds_web tools` | **Success: no issues in 253 files** |
| `lint-imports` | **5 kept, 0 broken** |
| SQL guard | **0 findings** |
| Docs consistency | **OK** |
| `node --check` для JS | **OK** |
| `vulture --min-confidence 80` | **без находок** |
| `git diff --check` | **OK** |

## 6. Ограничение

Изменения не коммитились — по правилам проекта коммит выполняется
только по отдельной просьбе.

Функциональность и порядок элементов не менялись. Логотип
добавлен в login и favicon; визуальный слой применяется через
CSS-переменные и общий `design.css`.
