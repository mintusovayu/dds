# Аудит тестов DDS

Дата: 2026-11-29
Статус: тесты актуализированы

## 1. Итог прогона

```text
collected ................ 1167
unit/API ................ 1096 passed
smoke/Playwright ........ 71 passed
skipped ................. 0
warnings ................ 2 (deprecation в зависимостях)
ruff .................... passed
mypy .................... 218 files, strict
```

## 2. Что было устаревшим

### 2.1 Проверки старого статус-бара

После разделения `statusbar-scan` / `statusbar-index` /
`statusbar-job` часть smoke-тестов продолжала читать только
`#statusbar-scan`.

Обновлено:

- `test_statusbar_does_not_auto_refresh_heavy_index` читает
  `#statusbar-index` и проверяет, что `#statusbar-job` скрыт;
- `test_sse_error_settles_to_index_status` сравнивает оба
  элемента;
- `test_hidden_status_items_are_really_hidden` дополнительно
  проверяет видимость `#statusbar-index` и `#statusbar-job`.

### 2.2 CSS-тесты покрывали только base.css

После разделения на `base.css` и `responsive.css` проверки
дубликатов и скобок не видели responsive-слой.

Обновлено:

- `test_braces_are_balanced` параметризован двумя файлами;
- `test_no_exact_duplicate_rules` — двумя файлами;
- добавлена проверка `[hidden]` для статус-бара;
- добавлена проверка, что mobile-слой не остался в base.

### 2.3 Проверка старого shortcut

Ранее тесты ожидали `Ctrl+K`. Теперь:

- `Ctrl+K` проверяется как **не открывающий** палитру;
- `Ctrl+Alt+K` — как рабочий shortcut.

### 2.4 Дублирующий тест

Удалён дублирующий `test_command_palette_density_and_toast`
из `test_p0_ux.py`: он полностью покрыт `test_p2_ux.py`.

### 2.5 E2E scan-worker зависел от внешнего PDF

`test_scan_worker_e2e` пропускался, если не было файла на
`/run/media/...`. Теперь тест сам генерирует синтетический PDF
через PyMuPDF.

Результат:

```text
было: 1 skipped
стало: 0 skipped
```

## 3. Что добавлено

### P2

```text
tests/smoke/test_p2_ux.py
  test_command_palette_opens_filters_and_executes
  test_command_palette_escape_and_focus_search
  test_notifications_success_error_and_close
  test_density_persists_after_reload
  test_settings_density_control
  test_saved_search_user_scope_and_delete
  test_saved_search_restores_filter
```

Проверяют:

- открытие палитры и фокус;
- фильтрацию команд;
- Enter/Escape;
- старый `Ctrl+K` не открывает;
- success/error toast и закрытие;
- density + reload + настройки;
- per-user ключ сохранённых поисков;
- удаление сохранённого поиска;
- восстановление фильтра из сохранённого поиска.

### P1/P0

```text
test_operations_panel_opens_from_index
test_search_loading_supports_cancel
test_active_filter_chips_render
test_hidden_status_items_are_really_hidden
test_start_scan_disabled_while_index_refresh
```

### Backend

```text
test_excluded_files_come_from_primary_scan_after_secondary
test_refreshing_flag_is_set_only_during_calculation
test_start_scan_rejects_during_index_refresh
```

### Статические проверки

- P2-модули присутствуют в core bundle;
- shortcut `Ctrl+Alt+K`;
- per-user ключи сохранённых поисков;
- разметка statusbar/operations/active-filters/save-search.

## 4. Оставшиеся ограничения

- Фронтенд-логика в основном покрыта Playwright; чистых JS-unit
  тестов меньше, чем Python-unit.
- Серверного хранилища сохранённых поисков нет — проверяется
  браузерный per-user сценарий.
- Отдельных per-value facet counts нет.
- Benchmarks не входят в этот прогон.

## 5. Команды

```bash
pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q
pytest tests/smoke/ -q
ruff check dds_core dds_web tests tools run.py
mypy dds_core dds_web tools run.py
```

## 6. Release

Production-код в этом шаге не менялся, кроме тестов.
Актуальный release остаётся:

```text
dist/dds-1.1.32.zip
SHA-256: a4be2a84ac8ac88754169fae678f6db9ef6ca3f4dae314e8692ff0668c603e14
```
