# Политика архивации reports/

1. `reports/` — evidence, не runtime.
2. Отчёты старше 90 дней перемещаются в `reports/archive/YYYY/`.
3. Автоматическое перемещение запрещено: сначала проверяются
   Markdown-ссылки и runbook.
4. Отчёты с секретами не создаются; `config.json` и токены
   в evidence не включаются.
5. Индекс и правила: `reports/README.md`.
