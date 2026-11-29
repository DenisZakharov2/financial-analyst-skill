# Сессионный промт: P1 — Качество для агентов и трассируемость

Проект: financial-analyst-skill
Путь репозитория: /home/anony/Documents/Личное/Проект приложения для аналитика/financial-analyst-skill
Текущая версия: 2.2.4 (тег v2.2.4, main)
Источник требований: ./HANDOFF.md, ./review-docs/CODE_REVIEW.md (независимый аудит)

## Контекст

P0 завершён: безопасность (SQL-инъекция search_path, HMAC-ключ для redact, предупреждение плагинов), визуалы (темы, экспорт 300 DPI, Waterfall/Migration/Vintage), HANDOFF.md, все тесты зелёные (369 passed), CI зелёный.

P1 — следующий блок. Цель: сделать метрики трассируемыми для агентов, добавить точечный запрос `query`, аудит-лог `audit.jsonl`, JSON Schema контракты и закрыть пробелы в тестировании безопасности.

## Задачи P1 (в порядке приоритета)

### 1. Explainable Metrics (приоритет P1-1)
Добавить поле `explanation` в ключевые метрики, возвращаемые скриптом.

Где менять:
- `skills/financial-analyst/scripts/finanalyst/metrics.py` — функция `portfolio_par` и аналогичные (PAR 30/60/90, LTV, CAC, NIM, ARPU, unit-экономика)
- Новый хелпер `skills/financial-analyst/scripts/finanalyst/metrics/explain.py` (создать)

Структура `explanation`:
```python
{
    "formula": "sum(balance where dpd >= 30) / sum(balance)",
    "numerator": 1250000.0,
    "denominator": 50000000.0,
    "filters": [],
    "source_tables": ["portfolio"],
    "source_columns": ["balance", "dpd"],
    "grain": "snapshot",
    "contract": "references/metric-contracts.md#par-30"
}
```

Требование: старое API, которое ожидает просто число, должно продолжать работать — `value` остаётся на верхнем уровне.

Пример формы результата метрики:
```python
{
    "name": "par_30",
    "value": 0.025,
    "formatted_value": "2.50%",
    "unit": "ratio",
    "status": "ok",
    "explanation": { ... }
}
```

### 2. Команда `query` для агентов (приоритет P1-2)
Новая subcommand в CLI для точечного запроса одной метрики (для coding-агентов).

В `skills/financial-analyst/scripts/finanalyst/cli.py`:
- Добавить `sub = parser.add_subparsers(dest="command")` после основного парсера
- `query_p = sub.add_parser("query", help="Точечный запрос метрики (для агентов)")`
- Аргументы: `--metric` (required, например `par_30`, `ltv_cac`, `nim`), `--data-dir` (type=Path), `--filter` (action="append", default=[], key=value), `--json` (action="store_true")
- Обработчик `cmd_query(args) -> int` — минимальная загрузка + расчёт одной метрики, вывод JSON или formatted_value + formula
- В `main()`: `if getattr(args, "command", None) == "query": return cmd_query(args)`, иначе `return run(args)`

Пример вызова:
```
financial-analyst query --metric par_30 --data-dir ./data --json
```

### 3. Audit Log `audit.jsonl` (приоритет P1-3)
Новый модуль `skills/financial-analyst/scripts/finanalyst/audit.py`.

Класс `AuditLogger`:
- `__init__(self, path: Path)` — run_id = uuid4, создание директории
- `log(self, event: str, **details)` — запись JSONL: `ts`, `run_id`, `event`, `details`
- `get_audit(out_dir: Path) -> AuditLogger` — возвращает логгер, пишет в `out_dir / "audit.jsonl"`

В `run()` (cli.py) добавить вызовы:
- `audit.log("run_start", source=..., pii_mode=...)`
- `audit.log("tables_loaded", tables=..., rows=...)`
- `audit.log("stage_start", stage=...)`, `audit.log("stage_end", stage=...)`
- `audit.log("run_end", status="ok")`

### 4. JSON Schema контракты (приоритет P1-4)
Создать `skills/financial-analyst/references/schemas/` с файлами:
- `pipeline-config-2.3.json` — схема конфига (source, data_dir, pii_mode, output_formats, visuals, postgres, modules, forecast_*)
- `metric-result.json` — схема результата метрики (name, value, formatted_value, unit, status, explanation)
- `plugin-manifest.json` — схема манифеста плагина (name, version, api_version, metrics[])
- `audit-event.json` — схема события аудита (ts, run_id, event, details)

### 5. Property-based тесты (приоритет P1-5)
Новый файл `tests/test_property_redact_invariant.py` (или добавить в существующий `test_property.py`).

Инvariant: сумма финансовых показателей после `--pii-mode=redact` должна равняться сумме до redact (PII-редакция не должна искажать финансовые суммы).

Использовать `hypothesis` (уже в зависимостях dev).

### 6. Тесты на SQL-инъекцию (приоритет P1-6)
Добавить в `tests/test_postgres.py` или новый `tests/test_postgres_security.py`:
- Попытка передать schema со спецсимволами (`'; DROP TABLE...`, `public; --`, `1 OR 1=1`) — должно падать с `ValueError` от `_validate_schema`
- Валидные схемы с дефисом (`cli-schema`, `yaml-schema`) — должны проходить

### 7. Тесты на отказ плагина (приоритет P1-7)
Добавить в `tests/test_plugins.py` или новый `tests/test_plugin_security.py`:
- Плагин с таймаутом compute — должен вызывать `PluginTimeoutError`
- Плагин со side-effects (модификация глобального состояния, запись в файл) — обнаружение/предупреждение
- Плагин без `compute` функции — валидация fällt

## Ограничения

- Не пушить в GitHub (только локальная работа, коммит опционально)
- Не ломать обратную совместимость: старый CLI, старые конфиги, старые вызовы `chart_*` должны продолжать работать
- Все изменения сопровождать тестами (правило из HANDOFF.md)
- Версия не увеличивается для P1 (остаётся 2.2.4 до следующего релиза)

## Критерии приёмки (Definition of Done)

- [ ] `portfolio_par` и 3+ otras ключевые метрики возвращают `explanation` с полной структурой
- [ ] `financial-analyst query --metric par_30 --json` работает и возвращает валидный JSON
- [ ] `audit.jsonl` создаётся в `out_dir` после прогона с событиями run_start/tables_loaded/run_end
- [ ] `references/schemas/` содержит 4 JSON Schema файла
- [ ] Property-based тест инварианта redact проходит (hypothesis)
- [ ] Тест SQL-инъекции с `'; DROP TABLE` падает с ValueError
- [ ] Тест таймаута плагина проходит
- [ ] ruff: All checks passed
- [ ] mypy: Success
- [ ] Все 364+ теста проходят (не регрессировали)

## Ссылки

- `HANDOFF.md` — общий чек-лист аудита
- `review-docs/CODE_REVIEW.md` — полный отчёт аудитора
- `review-docs/SCHEMAS.md` — примеры схем
- `review-docs/CHARTS_AND_VISUALS.md` — критерии визуалов (уже сделано в P0)

## Первые шаги

1. Прочитать `HANDOFF.md` и раздел P1
2. Изучить `skills/financial-analyst/scripts/finanalyst/metrics.py` — найти функции возврата метрик
3. Начать с пункта 1 (Explainable Metrics) — базовый хелпер `explain.py`
4. После каждого пункта запускать `ruff check`, `mypy`, `pytest`
