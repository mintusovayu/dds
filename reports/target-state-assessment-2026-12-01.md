# Оценка целевой системы после обновления

Дата: 2026-12-01
Target: `192.168.0.151:8000`
Версия target: **1.1.72**
Схема: **27**
Документов: **154 311**

## 1. Короткий вывод

Миграция target прошла успешно:

- schema27;
- tag-индекс заполнен;
- `/api/tags/search` работает;
- `/api/tags/{tag}` работает;
- группа «Теги» в подсказках работает.

Но в 1.1.72 есть **frontend-регрессия**: во время обычного поиска
скрывается глобальная полоса загрузки `#search-loading`.

Это не проблема БД, миграции или tag-индекса.

## 2. Причина

При каждом обычном поиске `performSearch()` вызывал:

```js
window.TagSearchModule.hide();
```

Реализация `TagSearchModule.hide()` в 1.1.72 скрывала **не только**
таблицу тегов, но и общий `#search-loading`:

```js
var loading = document.getElementById("search-loading");
if (loading) loading.classList.add("hidden");
```

Последовательность:

```text
SearchRenderer.showLoading()
  → #search-loading.classList.remove("hidden")
TagSearchModule.hide()
  → #search-loading.classList.add("hidden")
```

Поэтому анимация `dds-search-pulse` не успевала отрисоваться.

Дополнительно первый поиск запускался при скрытом
`#search-results-container`: даже без второго hide полоса находилась
в hidden-родителе.

## 3. Исправление 1.1.77

1. `TagSearchModule.hide()` больше не трогает глобальный
   `#search-loading`, а скрывает только таблицу тегов.
2. `SearchRenderer.showLoading()` показывает
   `#search-results-container` перед первым поиском.
3. Полоса загрузки остаётся видимой минимум **260 мс**, чтобы
   анимация успела отрисоваться даже при быстром ответе.
4. В режиме «Только теги» загрузка скрывается принудительно,
   чтобы не перекрывать таблицу тегов.

## 4. Проверка исправления

На копии:

```text
loading hidden = false
class = search-loading
animation = dds-search-pulse
rect = 942×3 px
```

Через 260+ мс:

```text
loading hidden = true
```

## 5. Состояние tag-функций target

Проверено на 1.1.72:

```text
GET /api/readyz                200, schema 27
GET /api/tags/search?q=1550    200, total 379
GET /api/tags/1550-XV-0008     200
GET /api/search/suggest?q=1550 200, kind=tag
```

То есть карточки, автодополнение и tag-индекс на target уже
работают.

## 6. Что делать

1. Развернуть `dist/dds-1.1.77.zip` на target.
2. Перезапустить DDS.
3. Открыть UI с cache-busting `1.1.77`.
4. Проверить:
   - первый поиск показывает полосу/скелетон;
   - поиск с предыдущими результатами показывает полосу;
   - режим «Только теги» по-прежнему работает.

## 7. Release

```text
dist/dds-1.1.77.zip
SHA-256: c44da5ec6882ae456bfa9d0ec38f830c2e39ef0be504972c65faf772091e29ac
files: 235
verify: OK
```

Релиз загружен в SMB-target. На target ещё не активирован;
требуется deploy/restart.
