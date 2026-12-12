# DDS documentation

Документация DDS организована по **аспектам**, а не по датам и не по
историческим аудитам. Один файл — один аспект; файл самодостаточен и
не требует чтения остальных, кроме этой навигации.

## Состав

| Файл | Аспект |
|---|---|
| [product-and-usage.md](product-and-usage.md) | назначение, роли, пользовательские и административные сценарии, UI-правила |
| [architecture.md](architecture.md) | слои, DI, интерфейсы, модели, события, жизненный цикл, аспекты |
| [data-and-search.md](data-and-search.md) | схема БД, миграции, FTS5, поиск, фильтры, теги, TQR/RB-данные |
| [scanning.md](scanning.md) | сканирование, индексация, state machine, lease, отмена, ошибки |
| [documents-and-dwg.md](documents-and-dwg.md) | карточка документа, native/editable, Office/PDF preview, DWG reader/viewer |
| [web-and-network.md](web-and-network.md) | FastAPI, routers, static/UI, HTTP/SSE, таймауты, обратная связь |
| [security.md](security.md) | аутентификация, авторизация, supervisor, заголовки, секреты, пути |
| [operations.md](operations.md) | конфиг, запуск, backup/restore, supervisor, observability, runbook |
| [deployment.md](deployment.md) | release, Windows/Linux deploy, target, nginx/systemd, параметры |
| [development.md](development.md) | тесты, quality gates, Aspect Agent Protocol, ADR-процесс, правила кода |
| [decisions.md](decisions.md) | сводный журнал архитектурных решений ADR-001…ADR-041 |

## Правила

- Нормативное содержание — только в этих файлах.
- Исторические аудиты, дневные отчёты и одноразовые планы в `docs/`
  не хранятся; evidence — в `reports/`.
- Изменение поведения синхронизируется с behavior contract и тестами.
- Runtime-данные `default_references.json` и
  `equipment-type-dictionary.json` остаются в `docs/` как ресурсы,
  а не как документация.
