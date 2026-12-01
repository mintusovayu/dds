# Исправление времени в «Настройки → Сканирование»

Дата: 2026-11-23

## 1. Причина

`SettingsRenderer.updateScanSection()` обновлял элемент:

```javascript
setText("settings-scan-time", timeText);
```

Но в HTML, который создавал `renderScanSection()`, у строки времени
**не было `id="settings-scan-time"`**:

```html
<span class="settings-value">Время: ...</span>
```

Поэтому SSE-обновления меняли прогресс, файл, счётчики, но не время.
Время пересчитывалось только при повторном открытии раздела
(полный `renderScanSection`).

## 2. Исправление

- строка времени получила стабильный `id="settings-scan-time"`;
- строка «Текущий файл» теперь присутствует всегда, даже если
  изначально пуста;
- строка «Этап» также всегда присутствует;
- `updateScanSection` обновляет эти элементы на каждом SSE-событии.

Исправлен файл:

```text
dds_web/static/js/settings_renderer.js
```

Bundle пересобран:

```text
dds_web/static/js/dds-main.bundle.js
```

## 3. Тест

Добавлен smoke-тест:

```text
test_scan_settings_updates_elapsed_time
```

Он:

1. рендерит раздел сканирования с `elapsed_seconds=5`;
2. вызывает `updateScanSection` с `elapsed_seconds=65`;
3. проверяет, что в `#settings-scan-time` появилось `1:05`
   и ETA `осталось`.

## 4. Проверки

```text
unit/API .................................. 951 passed
smoke ..................................... 40 passed
bench_fast ................................ 6 passed
bench_slow (1000 PDFs) .................... 1 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```

## 5. Текущее состояние

```text
http://127.0.0.1:8000/
/healthz → 200 ready
DDS_BUILD_HASH=scan-time-fix-2026-11-23
```

Открытие/закрытие раздела больше не требуется: время обновляется
вместе с остальными параметрами сканирования.
