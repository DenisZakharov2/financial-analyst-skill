# Changelog

Формат: что изменилось для пользователя, новые версии сверху.
Правило размера: здесь живёт только последняя major-серия (сейчас 2.x).
Когда выходит 3.0.0, устаревшая серия переезжает в CHANGELOG_ARCHIVE.md —
файл не растёт бесконечно.

Полная история до 2.0.0 — в CHANGELOG_ARCHIVE.md.

## 3.5.17 — 2026-12-20 (лингвистика и тихие исключения)

- **Лингвистика:** исправлена смешанная кириллица/латиница (`dоля` → `доля` в `builtin_metrics.py`, `иPAR-бакетам` → `и PAR-бакетам` в `concentration_hhi.py`, `Дedicated` → `Отдельные` в 4 тест-файлах, `Инvariant` → `Инвариант` в `test_property_redact_invariant.py`); полностью вычищена опечатка «сценарийный» → «сценарный» в коде, UI, тестах и документации; унифицирован термин `фолбэк`.
- **Качество кода:** 5 тихих блоков `except Exception: pass` (`deck.py`, `reporting.py`, `pipeline/stages/metrics.py`) заменены на `logger.debug(..., exc_info=True)`.

## 3.5.16 — 2026-12-20 (P: исправления аудита и уборка)

Исправления из post-fix аудита CodereviewFA v3.5.0:
- `mcp_server.py`: заменены неверные относительные импорты `..pipeline.stages.load` на `_load_cached_tables` (инструменты `run_scenario`, `explain_variance`)
- `metrics/bridge.py`: хардкод `value_plan`/`value_fact` заменён на динамические имена из `value_col` (поддержка любой метрики, не только `value`)
- `pipeline/stages/cohort.py`: проверка наличия колонки `close_date` перед `to_datetime`
- CLI `inspect`/`explain`/`query`: JSON-ответы обёрнуты в `json_response` с `schema_version`, ошибки через `_emit_error` с `error_code` и поддержкой `--json/--json-errors`
- Убраны иероглифы/иностранные вставки из русскоязычных строк (`не假яет` → `не меняет`, `main()存在` → `main()`, `通过查找` → `через поиск`)

Прочее:
- `ruff check --fix`: приведён порядок импортов (isort) в тестах
- Версия синхронизирована во всех манифестах: `pyproject.toml`, `SKILL.md`, `finanalyst/__init__.py`

## 3.5.15 — 2026-12-18 (N: декомпозиция монолитов)

Разбиты монолитные модули на пакеты с подмодулями (все ≤ 900 строк на файл):
- `finanalyst/cli.py` (1036 строк) → `finanalyst/cli/` (main, cmd_run, cmd_query, cmd_explain, cmd_validate, cmd_deck, cmd_inspect, __init__ с ре-экспортами)
- `finanalyst/visuals/__init__.py` (977 строк) → `finanalyst/visuals/` (config.py, charts.py, dashboard.py + существующий charts.py/export.py/themes.py)
- `finanalyst/streamlit_app.py` (1083 строк) → `finanalyst/streamlit_app/` (state, uploads, config, pipeline, components, pages, app + __init__)

Обратная совместимость сохранена: все тесты импортируют из старых путей (`finanalyst.cli.main`, `finanalyst.visuals.build_dashboard`, `finanalyst.streamlit_app`), ре-экспорты работают.

## 3.5.14 — 2026-12-18 (M: schema_version во всех JSON-ответах)

Все stdout-JSON ответы CLI (`--json`, `--explain --json`, `--validate --json`,
`--json-errors`) и все MCP-инструменты (`tool_inspect_dataset`, `tool_explain_metric`,
`tool_query_metric`, `tool_run_analysis`, `tool_score_deck_plan`, `tool_run_scenario`,
`tool_explain_variance`, ресурсы `resource_metric_explain`, `resource_metric_contracts`)
теперь оборачиваются в единую схему через `json_response()` с полем `schema_version = "1.0"`.
Ошибки тоже получают `schema_version`. Единый импорт из `pipeline.utils`.

## 3.5.13 — 2026-12-18 (K: новые MCP-инструменты run_scenario, explain_variance)

В `mcp_server.py` добавлены два инструмента:
- `tool_run_scenario(data_dir, key_rate_change_bp, inflation_change_pct, unemployment_change_pct)`
  — быстрый what-if расчёт кредитного риска под макрошоком (без полного пайплайна)
- `tool_explain_variance(data_dir, metric, period_a, period_b)`
  — декомпозиция изменения метрики между периодами через Bridge (объём/цена/микс)

Оба зарегистрированы в `build_mcp_server()`.

## 3.5.12 — 2026-12-18 (J: Data Drift Gate)

Новый модуль `metrics/drift.py`:
- `capture_data_profile(tables)` — профиль таблиц (строки, колонки, доли пропусков)
- `compare_profiles(prev, curr, ...)` — сравнение с предыдущим прогоном
- `data_drift_gate(...)` — полный цикл с порогами изменения строк и пропусков

`_stage_metrics` теперь:
- пишет `data_profile` в `run_manifest.json`
- при запуске ищет предыдущий `run_manifest.json` в соседних директориях
- при обнаружении дрифта добавляет предупреждение в `p.warnings`
- CLI-флаги `--drift-row-threshold` (по умолчанию 0.20) и `--drift-null-threshold` (по умолчанию 0.10)

## 3.5.11 — 2026-12-18 (I: стресс-тестирование с макросвязкой)

Новые функции в `credit_risk.py`:
- `MacroShockConfig` — параметры макрошока (ключевая ставка ЦБ, инфляция, безработица)
  с настраиваемыми мультипликаторами на PD/LGD
- `stress_test_credit_risk()` — базовый vs стресс-сценарий с расчётом
  дельты EL, RWA, требования к капиталу, влияния на NIM

## 3.5.10 — 2026-12-18 (H: Bridge/Waterfall декомпозиция отклонений)

Новый модуль `metrics/bridge.py` с функциями:
- `bridge_plan_fact(plan, fact, value_col, ...)` — декомпозиция Факта vs Плана
  на эффекты объёма, цены и микса (+ unexplained остаток)
- `period_vs_period(current, prior, ...)` — сравнение периода с предыдущим
- `bridge_waterfall_series(periods, values)` — данные для Waterfall-диаграммы

## 3.5.9 — 2026-12-18 (D: удалён CLI-флаг --pii-hmac-key)

`--pii-hmac-key` полностью удалён из CLI (был deprecated в v3.5.3).
- `_resolve_hmac_key()` принимает только env-переменные `FINANALYST_PII_KEY` / `PII_HMAC_KEY`
- Все вызовы в `cli.py`, `load.py`, `memory_efficient.py` передают `None` вместо `args.pii_hmac_key`
- Сообщения об ошибках больше не ссылаются на `--pii-hmac-key`

## 3.5.8 — 2026-12-18 (F, G: кэш SARIMAX, --fast-forecast)

- `_sarimax_cache_key` + `_SARIMAX_CACHE`: кэш результатов SARIMAX по хэшу
  (ряд, горизонт, сезонность, экзогены). Повторные запросы с теми же данными
  не пересчитывают модель.
- CLI-флаг `--fast-forecast`: только linear/ets модели, без SARIMAX и ARX.
  Для интерактивного режима и MCP-агентов.
- `forecast_advanced` accepts `fast_forecast` parameter; `finance.py` passes
  `getattr(args, "fast_forecast", False)`.

## 3.5.7 — 2026-12-18 (E: streaming — колонки с downcast вместо полных строк)

`_stage_load_streaming` теперь accumulating только нужные колонки (`_KEEP_COLS`) с
downcast int64→int32, что снижает пиковую память с 2–3× до ~1.5× размера датасета.
Схема таблиц не меняется — метрики (PAR/NPL, воронка, выручка, юнит-экономика)
считаются идентично обычному режиму.

## 3.5.6 — 2026-12-18 (A, B, C: когорты, as_of-date, metric-explain.json проверка)

- CLI-флаг `--as-of-date` для переопределения даты среза когорт (правое цензурирование)
- `_stage_cohort` использует `--as-of-date` с фолбэком на автоматический расчёт
- Регрессионный тест `test_cohort_as_of_date_right_censoring` в `test_cli_extensions.py`
- `check_skill.py`: проверка побайтового совпадения `metric-explain.json` между
  `skills/financial-analyst/references/` и `scripts/finanalyst/references/`

## 3.5.5 — 2026-12-18 (MCP-тесты в CI)

- `tests/test_mcp_server.py` — 14 тестов для всех 5 MCP-инструментов:
  `tool_inspect_dataset`, `tool_explain_metric`, `tool_query_metric`,
  `tool_run_analysis`, `tool_score_deck_plan`
- `.github/workflows/ci.yml`: установка `.[mcp]` и отдельный шаг
  `pytest -q tests/test_mcp_server.py` после основных тестов

## 3.5.4 — 2026-12-18 (SARIMAX: лимит кандидатов и ранняя остановка)

`_fit_predict_sarimax` оптимизирован:
- `max_candidates=24` — жёсткий лимит на число комбинаций порядков в grid search (было до 96)
- Порядки отсортированы по простоте: `(1,1,1)` и простые модели проверяются первыми
- `maxiter=100` для grid search (было 200), `maxiter=500` только для финальной модели
- Ранняя остановка при 8 подряд неудачных подборов (`consecutive_failures`)
- FOLLBACK на линейный тренд при любом сбое SARIMAX остался

## 3.5.3 — 2026-12-18 (PII: env-ключ вместо CLI-флага)

`--pii-hmac-key` помечен как deprecated:
- Приоритет ключа: `FINANALYST_PII_KEY` > `PII_HMAC_KEY` > `--pii-hmac-key` (deprecated, warning)
- `_resolve_hmac_key()` сначала проверяет env, CLI-флаг только как fallback с `DeprecationWarning`
- `load.py` stages: оба вызова `sanitize_tables` теперь через `_resolve_hmac_key()` (был прямой `args.pii_hmac_key`)
- help-text обоих `--pii-hmac-key` обновлён с пометкой DEPRECATED
- CLI-флаг будет удалён в v3.7.0

## 3.5.2 — 2026-12-18 (замена production assert на явные проверки)

Все 23 production `assert` заменены на `if x is None: raise ValueError(...)`:
- `comparison.py` — 4 assert после `drop_total_rows`
- `cohorts.py` — 2 удалённых (редундантные, внутри `if x is None: continue`)
- `drivers.py` — 1 после `drop_total_rows`
- `cli.py` — 2 `p.quality` проверок
- `forecast.py` — 4 assert (2 `seasonal_period`, 2 `exog`) с добавлением type-narrowing для mypy
- `pii.py` — 1 удалён (недостижимый, `secrets.token_hex` всегда не None)
- `seasonality_tat.py` — 1 удалён с добавлением `if sales is None: raise ValueError`
- `pipeline/utils.py` — 1 `p.quality` проверка
- `pipeline/stages/reports.py` — 1 `p.quality` проверка
- `pipeline/stages/load.py` — 1 удалён с добавлением `if chunksize is None: raise ValueError`
- `metrics/__init__.py` — 5 assert после `drop_total_rows`

Mypy: 103 файла, 0 ошибок. Ruff: все проверки пройдены.

## 3.5.1 — 2026-12-18 (патч post-fix аудита)

Закрыты все P0/P1/P2 из `CodereviewFA/financial_analyst_v3_5_0_post_fix_audit.md`:

- **P0:** `_stage_cohort` теперь вычисляет `as_of_date` из `max(open_date, close_date)` или `finance.period` и передаёт в `retention_curves` — правое цензурирование работает в основном пайплайне `--cohort`, молодые когорты не получают фиктивное удержание в ненаступивших месяцах.
- **P1:** тройное дублирование `references/` устранено — в `skills/financial-analyst/scripts/finanalyst/references/` оставлено только `metric-explain.json` + `schemas/` (для wheel), каноническая документация в `skills/financial-analyst/references/`, пустой `__init__.py` удалён. `pyproject.toml` package-data сужен до необходимого минимума.
- **P1:** импорт `plotly` в `visuals/__init__.py:921` обёрнут в `try/except ImportError` с понятным сообщением (`pip install 'financial-analyst-skill[streamlit]'`).
- **P2:** `docs/MCP_ARCHITECTURE.md` скопирован из архива патчей в репозиторий.
- **P2:** 122 файла `__pycache__`/`*.pyc` удалены из репозитория, опечатка «сценарийный» дочищена (кроме CHANGELOG, где описывается само исправление).

## 3.5.0 — 2026-12-18 (результаты независимого код-ревью CodereviewFA)

Применены все 5 патчей из архива `CodereviewFA/financial-analyst-skill-patches-v3.5.0/`:

- **Пакет и CI:** `pyproject.toml` (все подпакеты, `schemas/*.json`, extras `security`/`mcp`), ленивые импорты (`start ~45 мс`), подкоманда `inspect`, `--json-errors`, унификация алиасов метрик (`par30`→`par_30`), wheel-тест в CI.
- **Безопасность:** реальная очистка ПДн в streaming-режиме, защита от SQL-инъекций (`bi_integration.py`), allowlist в `SqlWriteGuard`, усиление `ExcelFormulaGuard`/`security_utils`, изоляция `env` и защита от path traversal в плагинах, починка иерархии исключений плагинов, уборка temp-каталогов в `streamlit_app.py`.
- **Финансовая математика:** account-level LGD + maturity adjustment (Basel IRB) + векторизация + защита от `ZeroDivisionError` в `credit_risk.py`, правое цензурирование когорт, `engine.dispose()`/пустые чанки/YAML-переопределение в `postgres.py`, сортировка курсов в `currency.py`, исправление кириллического омоглифа `OVERDUE_90+`, mutable default в `regulatory.py`, фикс `UnboundLocalError` в `explain.py`.
- **Документы:** версия 3.5.0 во всех манифестах, фикс команды установки в `AGENT.md`, опечатки (`сценарийный`→`сценарный`), синхронизация `references/`.
- **MCP сервер:** новые модули `inspect_cmd.py` и `mcp_server.py` (FastMCP + LRU-кеш), регрессионные тесты `tests/test_review_fixes.py` (12 тестов).

## 3.4.3 — 2026-12-09 (закрытие мелочей пакета улучшений)

Доводка до конца пакета `CodereviewFA/improvements-package/`:

- `examples/plugins/plugin_v2_sample/` — первый пример плагина v2.0 с манифестом `plugin.json` (`api_version: "2.0"`, `entry_point: "plugin:compute"`, `permissions: ["read:tables"]`), демонстрирует структуру безопасного плагина v2.
- `tests/test_draft_deck.py`: добавлен `test_draft_respects_mode_limits` — проверка, что `max_slides` ограничивает число слайдов в черновике.
- Полный прогон: 557 passed, 8 skipped (PostgreSQL).

## 3.4.2 — 2026-12-09 (исправления по замечаниям аудита 3.4.1)

Версия 3.4.1 отдельным релизом не публиковалась; 3.4.2 включает её изменения и правки по итогам независимого аудита (`CodereviewFA/concrete-fixes-3.4.1`).

- CHANGELOG (3.4.1): исправлена неточность о размере `reporting.py` — фактически 1086 строк (с 1553), вся PPTX-логика в пакете `presentation/`.
- `SKILL.md`: описаны `--draft-deck` и `--score-deck`, подкоманда `explain`, схема `deck-plan-2.1.json`, каталог `metric-explain.json`, пакет `presentation/` и файл `explain.py`; указано, что `explain` и `--draft-deck` завершаются с кодом 0.
- `references/presentation-narrative.md`: раздел «Авточерновик плана» (`--draft-deck` → доработка → `--deck-plan`).
- `references/plugins.md`: по умолчанию безопасный загрузчик v2; v1 — только с `--allow-untrusted-plugins`.
- Тесты: `test_draft_deck.py`, `test_explain_command.py`, приём версии 2.1 в `test_deck_plan.py`. Полный прогон: 557 passed, 8 skipped (PostgreSQL).

## 3.4.1 — 2026-12-09 (улучшения по код-ревью)

### 01. Рефакторинг reporting.py + пакет presentation/
- Выделен пакет `finanalyst.presentation` из `reporting.py`: `models.py` (SlideRenderSpec, DeckBuildContext), `quality.py` (safe area, лимиты шрифтов/цветов, проверка наложений), `layouts/` (7 макетов: kpi, chart, table, bullets, insights, recommendation, comparison), `native_charts.py`, `builder.py` (DeckBuilder), `writer.py` (write_pptx).
- `reporting.py` сокращён с 1553 до 1086 строк; вся PPTX-специфичная логика вынесена в пакет `presentation/` (обратная совместимость через обёртку `write_pptx`).
- CLI и публичный API `write_reports` / `write_pptx` не изменились (обратная совместимость).

### 02. Auto-draft Deck Plan + Quality Score
- Создана схема `references/schemas/deck-plan-2.1.json` (`$id`, версия 2.1).
- Новый модуль `finanalyst/presentation/draft.py`: `draft_deck_plan()`, `score_deck_plan()`, `validate_deck_plan()` (принимает 2.0 и 2.1).
- CLI флаги: `--draft-deck` (генерирует `deck-plan-draft.json` и выходит с кодом 0), `--score-deck PATH` (выводит JSON со score), `--draft-mode` (executive/keynote/balanced/board).
- `draft_deck_plan` строит черновик из insights: титул, KPI (board/executive), слайды инсайтов, заглушку рекомендаций.
- `score_deck_plan` оценивает план по шкале 0–100 со штрафами за ошибки/предупреждения, отсутствие рекомендаций, графиков/таблиц, ключевой мысли.

### 03. Plugin v2 по умолчанию + усиление изоляции
- По умолчанию плагины загружаются только через безопасный загрузчик v2 (`plugin_loader_v2`).
- CLI флаги: `--plugins-v2-only` (default True), `--no-plugins-v2-only`, `--allow-untrusted-plugins`, `--plugin-timeout` (default 30), `--plugin-memory-mb` (default 512).
- `plugin_loader_v2.py`: ресурсные лимиты на Linux (`RLIMIT_AS` память, `RLIMIT_CPU` CPU time), проверка permissions (network по умолчанию запрещён, filesystem только во временной директории).
- Новый entry point `finanalyst/plugin_runner.py` для изолированного выполнения плагинов v2 в subprocess.
- v1 загрузчик доступен только с `--allow-untrusted-plugins` и с предупреждением.

### 04. Улучшения прогнозирования: доверительные интервалы + автоподбор сезонности
- Новая функция `detect_seasonality()` в `forecast.py` (ACF-based детекция).
- `forecast_advanced()` возвращает `lower_80`/`upper_80`, `lower_95`/`upper_95`, `seasonal_period` (обратно совместимо).
- CLI флаги: `--forecast-intervals` (default True), `--no-forecast-intervals`, `--forecast-seasonality` (auto/none/4/12).
- В режиме `auto` сезонность определяется автоматически и используется в ETS/SARIMAX.

### 05. Команда explain для метрик
- Создан `references/metric-explain.json` с 26 метриками (формула, зерно, числитель, знаменатель, краевые случаи, ссылка на контракт).
- Новый модуль `finanalyst/explain.py`: `explain_metric()`, `explain_metric_json()`, `list_metrics()`.
- CLI subcommand `explain` расширен: `--list`, `--data-dir`, `--out` для подстановки текущих значений из metrics.json.
- `explain --metric par30` работает без данных; с данными подставляет актуальное значение.

## 3.4.0 — 2026-12-08

- PPTX: план презентации (`--deck-plan deck.json`) — агент задаёт повествование, генератор собирает слайды: заголовки-выводы вместо ярлыков, главная мысль на титуле, виды слайдов (график, таблица, KPI, буллеты, выводы, содержание), заметки докладчика, слайды приложения.
- PPTX: валидатор плана (`scripts/finanalyst/deck.py`) — ярлычный заголовок, повтор заголовка, больше пяти буллетов, буллет длиннее пяти слов, превышение бюджета слайдов и пустой заголовок останавливают сборку.
- Контраст (WCAG 2.x): проверка палитры и текстовые варианты акцентов. Акцентные цвета пригодны для заливки, но не для текста на белом.
- Новые справочники: `references/presentation-narrative.md`, `references/schemas/deck-plan-2.0.json`; пример плана — `templates/deck-plan.json`.
- `references/presentation-quality.md` и `references/design-guide.md`: правила повествования, контраста и текстовых вариантов акцентов.
- PPTX: подпись бренда в правом нижнем углу больше не переносится на три строки — блок футера расширен до 2.2 дюйма.
- Без плана поведение прежнее: автоматическая колода собирается как раньше.

## 3.3.0 — 2026-12-06

- PPTX: режим `board` по §4 отчёта аудитора (титул → KPI → инсайты → водопад/миграция → PAR → 1–2 графика → приложение, ≤12 слайдов), нативные графики PowerPoint (`bar`/`column`/`line`/`stacked_column`) вместо PNG, карточки KPI.
- PPTX: источник данных под каждым слайдом с графиком; футер с текстом брендинга.
- DOCX/PDF/RTF: брендинговый текст футера (`branding.footer_text`).
- `visuals/export.py`: `save_presentation_chart` принимает `legend_position`, `data_labels`, `safe_margins`, `footer_text`.
- CLI: `--presentation-mode board`, `--include-kpi-slide/--no-include-kpi-slide`, `--max-slides`, `--chart-legend-position`, `--chart-data-labels`, `--chart-safe-margins`, `--branding-logo/footer/primary-color`.
- Конфиг: разделы `presentation.branding`, `visuals.*`, `branding.*` в YAML и Pydantic-моделях.
- Все 522 теста проходят, ruff и mypy чистые.

## 3.2.2 — 2026-12-06

- PPTX: режим `board` с лимитом слайдов (`--max-slides`), карточки KPI (`--include-kpi-slide` / `--no-include-kpi-slide`), нативные графики PowerPoint (`chart_specs` вместо PNG для подходящих типов).
- PPTX: брендинг — текст футера (`--branding-footer`), логотип (`--branding-logo`), первичный цвет (`--branding-primary-color`).
- PPTX: безопасная вёрстка — футер не накладывается на контент, нативные графики используют safe area.
- CLI: `--presentation-mode board`, `--chart-legend-position`, `--chart-data-labels`, `--chart-safe-margins`.
- Конфиг: разделы `presentation.branding`, `visuals.legend_position/data_labels/safe_margins`, `branding.*` в YAML и Pydantic-модели.
- Все 375 тестов проходят, ruff и mypy чистые.

## 3.2.1 — 2026-12-05

- PPTX: блок `insights` — строка вывода под графиком в режимах `keynote`/`balanced` (`metrics.json → insights`, предпочтение high/medium); в `executive` не показывается.
- DOCX: константы `DOCX_SIZES` / `DOCX_COLORS` — не более трёх размеров и трёх цветов основного текста (Calibri).
- PDF: закреплён набор допустимых размеров шрифтов и три фиксированных цвета (аналогично PPTX/DOCX).
- `references/presentation-quality.md` — жёсткие правила качества слайдов (лимиты шрифтов/цветов, safe area, режимы плотности, insight).

## 3.2.0 — 2026-12-05

- PPTX: гарантии качества вёрстки — safe area, отсутствие наложений, не больше трёх размеров и трёх цветов текста; большие таблицы разбиваются на слайды.
- PPTX: три режима плотности `executive` / `keynote` / `balanced` (`--presentation-mode`).
- PPTX: пользовательский шаблон `.pptx` (`--pptx-template`, `presentation.template` в YAML) — размер слайда, layouts и шрифт темы.
- Новые справочники: `references/presentation-quality.md`, `references/presentation-questionnaire.md`.

## 3.1.0 — 2026-12-04

- Новые входные форматы: ODS (LibreOffice/OpenOffice), Parquet, Feather и Arrow IPC (`.feather`, `.ipc`).
- Опциональная группа `extra-formats`: `pyarrow` и `odfpy`; при отсутствии движка — понятная ошибка с командой установки.
- Streamlit принимает и показывает превью всех новых форматов.
- В streaming CSV по-прежнему читается чанками, остальные форматы загружаются целиком только в первый чанк.

## 3.0.1 — 2026-12-04

- Упаковка: проверка синхронизации `requirements.txt` с `requirements.lock.txt` в CI (оба job'а: test и postgres-integration). Lock file теперь часть gate перед тестами.

## 3.0.0 — 2026-12-04

- Безопасность плагинов: ed25519 криптографическая подпись манифестов (plugin.signature), проверка при загрузке
- SQL write guard: блокировка INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE и др. в параметрах плагинов
- Excel формулы: нейтрализация HYPERLINK, DDE, WEBSERVICE и других dangerous формул при чтении
- policy/ слой: plugin_signing, sql_write_guard, excel_formula_guard

## 2.9.1 — 2026-12-04

- Когорты: `cohort_starts` и `retention_curves` — старт когорты по `portfolio.open_date` / `clients.registration_date`, retention по возрасту в месяцах (CLI: `--cohort`).
- Миграция PAR-бакетов: `migration_matrix` и `vintage_analysis` — матрица переходов бакетов между двумя срезами, винтажный анализ по месяцу открытия (CLI: `--migration`, `--compare-dirs`).
- Оба модуля подключены как стадии pipeline (`_stage_cohort`, `_stage_migration`).

## 2.9.0 — 2026-12-04

- Валютный гейт: таблица `fx_rates(currency, rate_date, rub_per_unit)` либо отказ.
- Профили: `generic` разрешает смешивание валют (с fx_rates), `ru-bank`/`insurance`/`pension` — нет.
- CLI: в `--strict` мультивалютный баланс без курса → exit 2.
- `packs/` и `policy/` вынесены как отдельные слои.

## 2.8.0 — 2026-12-04

- Профили домена: `generic`, `ru-bank`, `insurance`, `pension` (пакет `finanalyst.packs`).
- Флаг `--profile` в CLI и поле `profile` в `PipelineConfig` / YAML-конфиге.
- Каждый профиль при импорте регистрирует свои метрики в общем реестре (`registry`).
- Честные имена метрик: `written_loss_ratio` (не earned), `holding_period_return` (не доходность НПФ).
- Generic не меняет RUB и не использует ₽.

## 2.7.0 — 2026-12-03

- Исправление PostgresConfig: `dsn` и `async_dsn` больше не содержат пароля в plaintext (фикс утечки секрета в строку подключения).
- Упаковка: `security_utils` убран из `packages` — это модуль внутри `finanalyst`, а не отдельный пакет.
- PII: при `--pii-mode=redact` суммовые колонки (`balance`, `amount` и др.) не удаляются как ложное срабатывание ИНН/банковской карты; финансовые суммы не искажаются (дефект C2 аудитора).

## 2.6.0 — 2026-12-03

### 🔒 Безопасность исполнения
- Плагины v2.0: sha256 хеш перед exec, запуск в subprocess, секреты только из env (`FACTORY_PROXY_API_KEY`).
- `URL.create` — безопасное создание URL из пользовательского ввода.
- Хеш-цепочка аудита для отслеживания изменений конфигурации между запусками.
- Нейтрализация формул Excel — защита от инъекций через ячейки.
- Упаковка: `find_packages()` вместо ручного списка, PyYAML в зависимостях.

## 2.5.0 — 2026-12-03

### 💱 Валютный гейт и метрики
- Валютный гейт (blocking) + MetricResult 3.0 в секции portfolio.
- Streaming-PAR = batch PAR — единая формула для обоих режимов.
- Когорта и миграция: исправления багов + тесты.
- Честные имена метрик: `written_loss_ratio`, `holding_period_return`.

## 2.4.0 — 2026-12-03

### 📊 Реестр метрик и валидация
- Реестр метрик, `MetricResult` 3.0, `run_manifest.json`.
- Новые команды CLI: `explain` и `validate`.
- Подготовка к профилям (generic / ru-bank / insurance / pension) в 3.0.

## 2.3.1 — 2026-12-02

### Исправление критического дефекта
- `query --json`: `value` теперь хранит долю (0.092), а `formatted` — проценты ("9.20%"). Предыдущий `formatted` возвращал 920% вместо 9.20% из-за двойного умножения на 100 в `_wrap`. Это дефект, не контракт — кривой `formatted` не сохраняется "для совместимости".

## 2.3.0 — 2026-11-30

**Релиз российского контура + Agent UX + объясняемые метрики + безопасность**

### 🇷🇺 Российский рынок (Спринт 3)
- `insurance.py`: новые метрики страховщика
  - `frequency_severity(policies, claims)` — частота случаев на полис и средняя выплата. Убытки берутся из `insurance_claims` (приоритет) или из колонки `claim_amount` полиса; без данных — честный отказ `available: false`.
  - `reserve_coverage(policies)` — покрытие резервами = sum(reserve_amount) / sum(claim_amount). Требует опциональной колонки `reserve_amount` (расширение словаря §3.2).
- `pension.py`: новые метрики НПФ
  - `volatility(returns)` — аннуализированная волатильность доходностей портфеля.
  - `tracking_error(returns, benchmark_returns)` — аннуализированная волатильность превышения над бенчмарком.
  - `allocation_drift(pension)` — дрейф структуры: максимальное изменение доли класса активов относительно первого периода + оборот портфеля.
- Стадии пайплайна: `pipeline/stages/insurance.py`, `pipeline/stages/pension.py` обновлены — новые метрики попадают в отчёт и `metrics.json`.
- CLI флаги `--insurance`, `--pension` работают без изменений; новые ключи добавляются, старые (`loss_ratio`, `combined_ratio`, `period_return`, `sharpe_ratio`) сохраняются.

### 🤖 Agent UX (Спринт 4)
- Команда `query` расширена: поддерживает метрики `frequency`, `severity`, `tracking_error`, `allocation_drift` (плюс старые `par_30/60/90`, `nim`, `cac`, `arpu`, `ltv_gross`, `ltv_cac`, `loss_ratio`, `pension_return`).
- Ответ `query --json` имеет единый формат с полями: `name`, `value`, `formatted_value`, `unit`, `status` (`ok`/`null`/`error`), `explanation` (formula, numerator, denominator, filters, source_tables, source_columns, grain, contract).
- Audit log: `audit.jsonl` в выходной директории с `run_id`, событиями `run_start`, `tables_loaded`, `run_end`.

### 🔍 Explainability (Спринт 2)
- Все ключевые метрики возвращают блок `explanation` с формулой, числителем/знаменателем, фильтрами, исходными таблицами/колонками, зерном данных и ссылкой на контракт.
- Покрыто: PAR 30/60/90, NIM, CAC, ARPU, LTV (gross/net), insurance (loss_ratio, combined_ratio, frequency, severity, reserve_coverage), pension (period_return, sharpe, volatility, tracking_error, allocation_drift).

### 🔒 Безопасность (Спринт 1)
- `adapters/postgres.py`: SQL injection fix — схема валидируется regex, `SET search_path` использует параметризованный запрос.
- `pii.py`: режим `--pii-mode=redact` требует `--pii-hmac-key` или ENV `FINANALYST_PII_KEY` (мин. 16 символов); в отчёт попадает только fingerprint ключа (sha256:...).
- `plugin_loader.py`: предупреждение при загрузке непроверенных плагинов; флаг `--allow-untrusted-plugins` для явного согласия.

### 📊 Визуализация (Спринт 1)
- `visuals/themes.py`: темы `banking_light`, `banking_dark`, `minimal` + палитры `banking`, `risk`, `sequential`, `diverging`.
- `visuals/export.py`: `save_presentation_chart()` — PNG 300 DPI + SVG, заголовок/подзаголовок, подпись источника и даты, применение темы.
- `visuals/charts.py`: Waterfall (PVM/Bridge), Migration Matrix (тепловая карта), Vintage Curves — все используют единый стиль.

### 🔧 Инфраструктура
- `core.py`: единый обход каталога — `discover_table_files()` + `normalize_table_name()`; убраны 4 дубликата логики загрузки.
- CHANGELOG: 1.x вынесено в `CHANGELOG_ARCHIVE.md`; правило «только текущая major-серия» закреплено в шапке и тестом `tests/test_changelog_archive.py`.
- Коды возврата CLI: документ приведён к факту (0/2/1), таблица в `SKILL.md` + тест `tests/test_exit_codes.py`.
- Тесты: новые `test_unified_data_paths.py`, `test_changelog_archive.py`, `test_exit_codes.py`, `test_russian_contour_23.py` (400+ тестов проходят).

### 📝 Документация
- `references/data-dictionary.md`: разделы 15–16 обновлены под новые опциональные поля.
- `SKILL.md`: раздел «Коды возврата» с таблицей и ссылкой на тест.

**Обратная совместимость:** 0 breaking changes. Старый CLI, конфиги, `metrics.json` продолжают работать. Новые поля только добавляются.

## 2.2.10 — 2026-11-30

**Закрытие средних замечаний аудита: гигиена секретов и ресурсные лимиты**

- `adapters/postgres.py`: поле `password` исключено из `repr` конфига
  (`field(repr=False)`) — пароль больше не может утечь в лог или трассировку
  при печати объекта.
- `cli.py`: `--chunksize` и `--pg-chunksize` проверяются на границы
  (`MIN_CHUNKSIZE=100`, `MAX_CHUNKSIZE=2_000_000`). Бессмысленное значение —
  отказ с текстом и оценкой памяти на чанк вместо OOM.
- `streamlit_app.py`: `validate_uploads()` проверяет размер файла (200 МБ),
  суммарный размер (512 МБ), расширение (`.csv`/`.xlsx`/`.parquet`) и имя без
  путей (`../../etc/passwd.csv` больше не запишется). `save_uploaded_files()`
  отказывает сам, не полагаясь на UI.
- Шрифт отчётов: подтверждено, что `resolve_font()` ищет TTF по цепочке
  assets → matplotlib → системные пути и падает с явной ошибкой, если не нашёл
  (тихого пропуска кириллицы нет). Закрыто тестом, правки кода не потребовалось.
- Тесты: `tests/test_medium_findings.py` — 13 тестов на всё перечисленное.

## 2.2.9 — 2026-11-30

**P3 — Российский рынок: страховые метрики и НПФ**

- `insurance.py`: `loss_ratio(policies, claims=None)` = sum(claim_amount) / sum(premium)
  и `combined_ratio(loss_ratio, expense_ratio)`. Убытки берутся из отдельной
  таблицы `insurance_claims`, если она есть, иначе из колонки `claim_amount`
  полисов. Нет данных — честный отказ (`available: false`), а не нуль.
- `pension.py`: `portfolio_return(values)` = (конец / начало) − 1 и
  `sharpe_ratio(returns, risk_free, periods_per_year)` с аннуализацией.
  Нулевая волатильность — отказ, а не деление на ноль.
- Новые флаги CLI: `--insurance` и `--pension`. Стадии `pipeline/stages/insurance.py`
  и `pipeline/stages/pension.py` добавляют разделы в отчёт и в `metrics.json`.
- `core.py`: таблицы `insurance_policies`, `insurance_claims`, `pension_portfolio`
  добавлены в белый список `KNOWN_TABLES` — иначе загрузчик молча их выбрасывал.
- Команда `query` понимает метрики `loss_ratio` и `pension_return` (для агентов).
- `references/data-dictionary.md`: разделы 15–16 с описанием новых таблиц.
- Обратная совместимость: без флагов поведение не меняется; новых обязательных
  полей и breaking changes в CLI/JSON нет.
- Тесты: `tests/test_russian_market_p3.py` (чистые функции + сквозной прогон CLI).

## 2.2.8 — 2026-11-29

**P2-2 — Доводка рефакторинга до зелёного CI**

- Исправлены все ошибки линтинга (ruff) в `pipeline/stages/*.py`: удалены неиспользуемые импорты (F401), переопределения (F811), неопределённые имена (F821), сортировка импортов (I001).
- Добавлены в `cli.py` явные ре-экспорты всех `_stage_*` из `pipeline.stages` вместо `import *` — устранены F405 предупреждения ruff.
- `pipeline/utils.py`: добавлены недостающие хелперы `_series`, `_pick_industry`, `_correlations` (макро-раздел), `_init_metrics_payload` (инициализация metrics_payload).
- `pipeline/stages/macro.py`: импорты хелперов из `pipeline.utils`, `_run_forecast` из `pipeline.stages.finance`.
- `pipeline/stages/scenario.py`: импорты `_init_metrics_payload` из `pipeline.utils`, стадий — из конкретных модулей (избегает циклических импортов).
- `pipeline/stages/plugins.py`: восстановлена полная реализация загрузки и выполнения плагинов (была обрезана при рефакторинге).
- `credit_risk.py` (модуль, не стадия): исправлен баг на стр. 112-113 — `portfolio.get("balance", 0)` возвращал `int 0`, у которого нет `.fillna()`. Теперь проверка наличия колонки перед вызовом `.fillna()`.
- `pipeline/stages/credit_risk.py`: исправлено добавление разделов — теперь 3-кортежи (name, frame, assumption) вместо 2-кортежей, совместимо с `flatten_metrics`.
- `visuals/__init__.py`: HTML-дашборд (`build_full_dashboard`, `build_dashboard`) подставлял `datetime.now()` в «сформировано», тогда как DOCX/PDF/RTF берут дату из `meta["generated_at"]`. Теперь все форматы используют единый штамп из `meta` (хелпер `_generated_label`) — устранено расхождение дат внутри одного прогона.
- Все 374 теста проходят (8 skipped postgres), ruff и mypy чистые.

## 2.2.7 — 2026-11-29

**P2-2 — Рефакторинг cli.py на pipeline/stages/**

- `pipeline/pipeline.py`: класс `_Pipeline` — общее состояние конвейера.
- `pipeline/utils.py`: вспомогательные функции (log, json_ready, flatten_metrics, headline_rows, flat_values, records, headline_row, short, _safe_chart).
- `pipeline/stages/`: 22 файла по одной стадии каждый (_stage_load, _stage_portfolio, _stage_finance, _stage_funnel, и т.д.).
- `cli.py`: сокращён с ~2600 до ~433 строк, оставлены только build_parser, _prepare_dirs, run, main, _compute_single_metric, _wrap, cmd_query.
- Ре-экспорт всех стадий из cli.py для обратной совместимости со старыми тестами.
- Все импорты в stages/ приведены к рабочему виду (относительные импорты с 3 точками к модулям finanalyst).
- Версия 2.2.7.

## 2.2.6 — 2026-11-29

**P2-1 — Pydantic-модель конфига с жёсткой валидацией YAML**

- `config_model.py`: Pydantic-модель `PipelineConfigModel` со вложенными
  моделями (`PostgresConfig`, `ABTestConfig`, `SegmentationConfig`,
  `CohortConfig`, `MigrationConfig`, `VintageConfig`, `CreditRiskConfig`,
  `DriversConfig`, `ComparisonConfig`, `UnitEconomicsConfig`,
  `PluginsConfig`, `ScenarioConfig`). `extra='forbid'` — неизвестные поля
  в YAML вызывают `ValidationError` (ранее молча игнорировались).
- `config.py`: `PipelineConfig.from_dict(data, strict=True)`,
  `from_file(path, strict=True)` — жёсткая Pydantic-валидация;
  `to_pydantic()` / `from_pydantic()` — конвертация между datacask
  и Pydantic. Старый API (strict=False по умолчанию) не ломается.
- `pyproject.toml`, `requirements.txt`, `requirements.lock.txt`: добавлена
  зависимость `pydantic>=2.0,<3`.
- Все 374 теста пройдены; ruff и mypy чисты.

## 2.2.5 — 2026-11-29

**P1 — Качество для агентов и трассируемость**

- `metrics/` (package): `explain.py` с `build_explanation()` — поле `explanations` в `totals` метрик `par30/60/90`, `nim`, `cac`, `arpu`, `ltv_gross` (formula, numerator, denominator, source_tables, source_columns, contract). Старое API с числами на верхнем уровне не ломается.
- `cli.py`: новая subcommand `query --metric --data-dir --filter --json` для точечного запроса одной метрики coding-агентами.
- `audit.py`: `AuditLogger` пишет `audit.jsonl` (run_id, ts, event, details) в `out_dir`; события `run_start`, `tables_loaded`, `run_end`.
- `references/schemas/`: 4 JSON Schema контракта — `pipeline-config-2.3.json`, `metric-result.json`, `plugin-manifest.json`, `audit-event.json`.
- Тесты: `tests/test_property_redact_invariant.py` (invariant суммы после redact), `test_postgres.py` (SQL-инъекция схемы), `test_plugins.py` (отказ плагина без compute, side-effects).
- Все 374 теста пройдены; ruff и mypy чисты.

## 2.2.4 — 2026-11-28

**Исправление regex имени схемы**

- `adapters/postgres.py`: `_SCHEMA_RE` теперь разрешает дефис в именах схем (`cli-schema`, `yaml-schema`), как ожидают тесты конфига. Имя схемы экранируется двойными кавычками в `SET search_path TO "schema"`.

## 2.2.3 — 2026-11-28

**Исправление безопасности (критично)**

- `adapters/postgres.py`: `SET search_path` больше не использует параметризованный запрос `$1` (PostgreSQL не поддерживает плейсхолдеры в `SET`). Заменена на безопасную интерполяцию после валидации имени схемы regex `^[a-zA-Z_][a-zA-Z0-9_]{0,62}$`. Исправляет падение postgres-integration в CI.

## 2.2.2 — 2026-11-28

**Документация и подготовка к аудиту**

- `HANDOFF.md` — handoff по замечаниям независимого аудитора с чек-листом P0–P3 и порядком обновления после каждой версии
- Версия синхронизирована везде (pyproject.toml, __init__.py, SKILL.md, Streamlit sidebar)

## 2.2.1 — 2026-11-28

**Тестирование и качество**

- `tests/test_regulatory_unit.py` — dedicated unit-тесты регуляторных отчётов (частичные/пустые таблицы, дефолты конфига, Basel Pillar3)
- `tests/test_bi_integration_unit.py` — dedicated unit-тесты BI-экспорта (реестр, экспортеры, пустые данные, экспорт без форматов)
- `tests/test_memory_efficient_unit.py` — dedicated unit-тесты memory-efficient режима (пустые DataFrame, слияние агрегаторов, приоритет синонимов)
- `tests/test_streamlit_app.py` — dedicated unit-тесты Streamlit UI (импорт, точка входа, 7 страниц)
- Все 364 теста пройдены; ruff и mypy чисты

**Исправлено**

- Типизация: `-> None` в `__init__`/`_register_builtins` в `memory_efficient.py` и `bi_integration.py`; `set[str]` вместо bare `set`
- Версия в Streamlit sidebar синхронизирована с пакетом (2.2.1)

## 2.2.0 — 2026-11-28

**Добавлено**

- **Streamlit UI (Priority 1):**
  - Новый модуль `finanalyst/streamlit_app.py` — интерактивный веб-интерфейс
  - 7 страниц: Загрузка данных, Конфигурация, Запуск, Результаты, Сценарии, Графики, Отчёты
  - Drag-and-drop загрузка CSV/Excel/Parquet с валидацией колонок
  - Полная форма конфигурации пайплайна (все модули, параметры прогноза, качество данных)
  - Прогресс-бар с 20 этапами пайплайна в реальном времени
  - Ключевые метрики после завершения: портфель, финансы, юнит-экономика
  - Сценарный анализ: таблица сравнения, бар-чарты отклонений, сводка %
  - Графики: портфель (PAR, баланс), воронка, прогноз, комбинированный дашборд
  - Отчёты: скачивание docx/pdf/xlsx/pptx/rtf/html, просмотр metrics.json
  - Entry point: `financial-analyst-streamlit`

- **Регуляторные отчёты (Priority 2):**
  - Новый модуль `finanalyst/regulatory.py`
  - Форма 101: Отчёт о финансовом положении (КоФ ЦБ РФ, Приказ 5610-У)
  - Форма 102: Отчёт о финансовых результатах (КоФ ЦБ РФ)
  - 135-ФЗ / НБКИ: Выгрузка для БКИ (Приказ 4828-У)
  - Basel III Pillar 3: Капитал (CET1/Tier1/Total), RWA, LCR, NSFR, концентрация
  - CLI флаги: `--regulatory`, `--reg-reports`, `--org-name`, `--org-bik`, `--org-inn`, `--org-okpo`, `--reporting-date`, `--reg-formats`
  - Экспорт в JSON и XLSX (по листам на секции)

- **BI-интеграция (Priority 3):**
  - Новый модуль `finanalyst/bi_integration.py`
  - Файловые экспортеры: Parquet, CSV, Feather (Arrow), XLSX, JSONL
  - DWH коннекторы: ClickHouse (clickhouse-connect/SQLAlchemy), PostgreSQL (SQLAlchemy+psycopg), BigQuery (google-cloud-bigquery)
  - PowerBI: генерация JSON модели для импорта в PBIX
  - Tableau: генерация .hyper файлов (tableauhyperapi)
  - Приведение метрик payload к плоским таблицам для BI
  - Реестр экспортеров/коннекторов для расширения

- **Memory-efficient режим (Priority 4):**
  - Новый модуль `finanalyst/memory_efficient.py`
  - Инкрементальные агрегаторы: Portfolio, Finance, Funnel, Clients
  - PartitionedProcessor: партиционирование по времени (M/Q/W) и/или продукту
  - ParallelChunkProcessor: ThreadPool / ProcessPool с батчами чанков
  - StreamingPipeline: полный streaming-пайплайн с инкрементальными метриками
  - CLI: `--streaming`, `--chunksize`, `--mem-workers`, `--mem-processes`, `--partition-by-time`, `--partition-by-product`, `--time-freq`, `--skip-heavy-metrics`, `--max-rows-full`

- **Тесты:**
  - `tests/test_scenario.py` — 53 теста (unit + integration + property-based)
  - `tests/test_property.py` — 11 property-based тестов (Hypothesis)
  - `tests/test_v220_modules.py` — 17 smoke-тестов regulatory, BI и memory-efficient

- **Исправлено:**
  - BI-экспорт: плоский `summary` секции больше не падает при разборе сценарной сводки
  - Memory-efficient: воронка читается из `funnel_events`/`sales` (раньше раздел был пустым), Excel-таблицы обрабатываются один раз, партиционирование больше не дублирует строки, этапы сортируются по `STAGE_ORDER`, статистика чанков заполняется
  - Streaming-загрузка: Excel-таблицы отдаются только в первом чанке (раньше дублировались в каждом), CLI не перезаписывает нормализованные и очищенные от ПДн таблицы исходными
  - `--mem-processes`: ProcessPoolExecutor получает пиклируемые функции и фабрики (раньше падал с `AttributeError: Can't pickle local object`)
  - SKILL.md: описание уложено в лимит 300 символов
  - mypy: устранены ошибки типизации в `memory_efficient.py`

- **Инфраструктура:**
  - `pyproject.toml`: optional dependency `streamlit`, entry points `financial-analyst-streamlit`, `financial-analyst`
  - SKILL.md description updated (300 chars)
  - README.md: таблица флагов, разделы Streamlit, Regulatory, BI, Memory-efficient
  - Удалены устаревшие handoff/промт-файлы прошлых сессий

## 2.1.9 — 2026-11-26

**Добавлено**

- **Сценарный анализ (what-if / sensitivity analysis):**
  - Новый модуль `finanalyst/scenario.py` — движок сценарного моделирования
  - `ScenarioEngine` — запуск пайплайна с разными наборами параметров
  - Встроенные пресеты сценариев: `base`, `stress_rate_up`, `stress_rate_down`, `stress_conversion_drop`, `optimistic`, `regulatory_stress`
  - CLI флаги: `--scenario-list standard|all`, `--scenario PATH` (YAML файл), `--scenario-param PARAM=VALUE`
  - YAML конфиг секция `scenario:` с поддержкой `enabled`, `preset`, `config_file`, `params`
  - Автоматическое сравнение сценариев: таблица метрик + сводка отклонений от базового
  - Результаты в отчёте: раздел "Сценарии: сравнение", в `metrics.json` секция `scenarios`
  - Sensitivity analysis: `engine.sensitivity_analysis(param_name, values)`
  - 15 тестов в `tests/test_scenario.py` (unit + integration)

**Исправлено**

- Обновлена версия пакета до 2.1.9
- Обновлена документация (SKILL.md, README.md, CHANGELOG.md)
- mypy/ruff clean для новых модулей

## 2.1.8 — 2026-11-25

**Добавлено**

- **Statsmodels/SARIMAX** (опциональная зависимость `statsmodels`):
  - `finanalyst/forecast.py`: `_fit_predict_sarimax()` — SARIMAX с автоматическим подбором порядков (p,d,q)×(P,D,Q,m) через AIC
  - Поддержка экзогенных переменных
  - Фолбэк на линейный тренд, если statsmodels не установлен или ряд короткий (<8 точек)
  - Интеграция в каскад `forecast_advanced`: доступен в `--forecast-model auto` и `--forecast-model sarimax`
  - Зависимость: `statsmodels>=0.14,<1` в extra `statsmodels` в `pyproject.toml`

- **Кредитный риск PD/LGD/EAD (Basel IRB)**:
  - Новый модуль `finanalyst/credit_risk.py`
  - PD: калибровка через логистическую функцию от `score`, `default_flag=1` или `dpd>=90` → PD=1.0
  - LGD: колонка `lgd` или дефолт 45%
  - EAD: `balance + CCF * max(0, limit - balance)` или колонка `ead`
  - Expected Loss = Σ PD × LGD × EAD
  - RWA: формула Basel II/III IRB (Vasicek), ρ=0.24, M=2.5
  - Capital Requirement = 8% × RWA
  - Разбивки по продуктам и PAR-бакетам
  - CLI флаг `--credit-risk`, конфиг секция `credit_risk`
  - 14 тестов в `tests/test_credit_risk.py`
  - Документация: `data-dictionary.md` (колонки score, default_flag, lgd, ead), `playbook.md` (Сценарий 15)

- **Интерактивный HTML-дашборд** (`finanalyst/visuals.py`):
  - `build_full_dashboard()` — 9 вкладок: Обзор, Портфель, Воронка и TAT, Финансы и юнит-экономика, Прогноз, Кредитный риск, Сегментация, Рыночная статистика, Контроль качества
  - Глобальные фильтры в закреплённом заголовке: Продукт, Регион, Сегмент, Период (client-side)
  - Drill-down на карточках (▸) для раскрытия детальных таблиц
  - KPI-сетки на вкладках Обзор, Финансы, Кредитный риск
  - Встроенные PNG-графики (base64) + поддержка Plotly
  - Адаптивный дизайн с липким заголовком, синхронизация легенды с фильтрами
  - `report.html` теперь генерируется через полный дашборд

**Исправлено**

- Циклический импорт: функция `records()` перенесена из `cli.py` в `visuals.py`
- Все тесты проходят (238), ruff/mypy чисто, CI зелёный (Python 3.10/3.12 + postgres интеграция)

## 2.1.7 — 2026-11-24

**Добавлено**

- **YAML-конфигурация пайплайна** (`finanalyst/config.py`):
  - `PipelineConfig` — dataclass со всеми параметрами: source, data_dir, postgres, forecast, quality, output_formats, chunksize, ab_test, segmentation, cohort, migration, vintage, drivers, comparison, unit_economics.
  - `merge_configs()` — мердж конфигов с приоритетом: **CLI > YAML > ENV > defaults**.
  - CLI-флаг `--config` — путь к YAML-файлу.
- **PostgreSQL-адаптер** (`finanalyst/adapters/postgres.py`):
  - `PostgresConfig` — конфигурация подключения (host, port, database, user, password, schema, chunksize).
  - `load_tables_postgres()` — полная загрузка известных таблиц через SQLAlchemy.
  - `load_tables_postgres_streaming()` — итеративное чтение чанками для больших таблиц.
  - `get_postgres_config()` — сбор конфига из приоритетов: CLI (`--pg-*`), YAML (`postgres:`), ENV (PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD, PGSCHEMA, PGCHUNKSIZE), defaults.
  - CLI-флаги: `--source {files,postgres}`, `--pg-host`, `--pg-port`, `--pg-database`, `--pg-user`, `--pg-password`, `--pg-schema`, `--pg-chunksize`.
- **CI/CD для PostgreSQL** (`.github/workflows/ci.yml`):
  - Job `postgres-integration` с PostgreSQL 16 service container.
  - Интеграционные тесты `tests/test_postgres.py` на реальной БД.
- **Зависимости**: `sqlalchemy>=2.0,<3`, `psycopg>=3.1,<4` в `requirements.txt`, `requirements.lock.txt`, optional group `postgres` в `pyproject.toml`.
- `config.yaml.example` — пример конфигурации со всеми параметрами.

**Исправлено**

- Обратная совместимость: запуск без `--config` и с `--source files` работает как раньше.
- Все существующие тесты проходят (224 passed).

## 2.1.6 — 2026-11-24

**Добавлено**

- `finanalyst/migration.py` — новый модуль с функциями `migration_matrix()` (матрица переходов PAR-бакетов между двумя срезами портфеля) и `vintage_analysis()` (винтажный анализ: баланс и доля просрочки по месяцам открытия счёта).
- CLI-флаги:
  - `--migration` + `--compare-dirs` — матрица миграции PAR-бакетов (режим `--migration-mode clients|balance`).
  - `--vintage` — винтажный анализ на текущем срезе.
- `references/migration.md` — соглашения: PAR-бакеты, обработка закрытых счетов, календарь, краевые случаи.
- `references/metric-contracts.md` — новые строки контракта: `migration_matrix_pct`, `vintage_balance`, `vintage_par30_pct`, `vintage_par60_pct`, `vintage_par90_pct`, `vintage_active_rate_pct`.
- Тесты: `tests/test_migration.py` (7 тестов: матрица, сумма строк=100%, режимы clients/balance, пропуск без compare-dirs, без portfolio, отчёты) и `tests/test_vintage.py` (10 тестов: структура, сумма балансов=портфель, диапазоны PAR, монотонность винтажей, контракт par30≥par60≥par90, отчёты).

## 2.1.5 — 2026-11-23

**Добавлено**

- `metrics.json`: блок `insights` — структурные наблюдения
  (`{type, driver, contribution_pct, severity, value}`): высокий PAR 30,
  низкий LTV/CAC, крупнейшая потеря воронки, макро-аномалии.
- CLI-флаг `--cohort` и раздел `cohorts` в `metrics.json`: старт когорты
  (первый продукт из портфеля, иначе registration_date) и retention-кривые
  по возрасту в месяцах по `references/cohorts.md`.

## 2.1.4 — 2026-11-23

По фиксу CI после релиза v2.1.3.

**Исправлено**

- `mypy` под Python 3.10 падал на неявном типе срезов numpy в
  `drivers.py._granger_f_test` (`ndarray[tuple[int, ...], Any]` vs
  ожидаемый `ndarray[tuple[int], dtype[float64]]`): списки `r_cols` /
  `u_cols` явно аннотированы как `list[np.ndarray]`.

## 2.1.3 — 2026-11-23

По аудиту v2.1.2 (`CODE_REVIEW_REPORT.md`).

**Исправлено**

- Устаревшие комментарии про segfault pandas 2.2.3/numpy 2.1.3 удалены из `pii.py`, `cli.py`, `reporting.py`, `core.py`, `metrics.py`, `visuals.py` — на текущих версиях проблема не воспроизводится, комментарии только вводили в заблуждение.

**Добавлено**

- `mypy --ignore-missing-imports` в CI (старых ошибок в коде больше нет, новые блокируют прогон) и в dev-зависимости `pyproject.toml`.
- `finanalyst.core.period_step(kind)` — единственный источник «месяцев на зерно периода» (M=1, Q=3, Y=12, D=1); `PERIOD_MONTHS` убран из `metrics.py`, `_months_in_periods` считается через общую функцию.
- Интеграционные тесты `tests/test_cli_full_combinations.py` на комбинации флагов CLI с проверкой структуры `metrics.json`.
- `finanalyst/cohorts.py` — старт когорты (первый продукт из портфеля, иначе registration_date) и retention-кривые по возрасту в месяцах по соглашениям из `references/cohorts.md`; CLI-флаг — в следующей сессии.

## 2.1.2 — 2026-11-14

Исправления по код-ревью (см. `CODE_REVIEW.md`): надёжность, дублирование и читаемость.

**Исправлено**

- `check_srm` возвращает явный `status` (`passed` / `failed` / `unavailable`); при недоступном scipy или вырожденных данных `p_value` и `chi2` — `null`, а решение A/B-теста принимается по `status`, а не по правдивости `srm_ok`.
- Контроль качества SRM в отчёте различает «пройден», «не проверен (причина)» и «нарушен» вместо единого сообщения о нарушении.
- Порог контрольной суммы ПДн считается через `math.ceil` вместо самодельного `int(-(-x // 1))`; выборка детектора ПДн для длинных колонок — детерминированный `sample(500, random_state=0)` вместо склейки head/tail, которая пропускала середину колонки.
- Пороги шага прогноза (дни → месяцы) вынесены в `_step_months_from_days` — единственный источник порогов вместо двух рассинхронизированных if/elif-цепочек.
- `seasonality_tat` больше не строит словарь продаж через `iterrows()` — переход на `itertuples()` ускоряет обработку больших выгрузок.
- `run()` в CLI разложен на стадии (`_Pipeline` + `_stage_*`) с общим хелпером `_safe_chart` для шести одинаковых try/except-блоков графиков; поведение не изменилось.
- `pyproject.toml`: зависимости переведены с жёстких `==` на диапазоны, верхняя граница Python `,<3.13` соответствует протестированной матрице; в dev-зависимости добавлен `pytest-cov`, убран дублирующий `pypdf`.
- CI: минимальные `permissions`, `concurrency` для отмены устаревших запусков и покрытие (`pytest --cov`).

## 2.1.1 — 2026-11-12

Исправления по ревью: формулы, которые расходились с кодом, и несколько тихих ошибок расчёта.

**Исправлено**

- `km_retention_pct` записывается до применения hazard текущего этапа: на первом этапе удержание 100 %, как в контракте, а не доля перешедших дальше.
- Возврат на более ранний этап воронки считается по времени события. Раньше журнал сортировался по рангу, и `backward_count` не мог стать ненулевым.
- Таблица TAT сортируется по рангу этапа, а не по алфавиту названия. В сводку попадает последний переход воронки, а не случайный.
- Сезонные индексы считаются только по внутренней части центрированного среднего, без линейно достроенных краёв.
- Тест Грейнджера больше не отдаёт в FDR голый минимум p-value по лагам: перед поправкой по парам p-value домножается на число проверенных лагов.
- Рекомендация A/B различает метрики «больше лучше» и «меньше лучше» (`--ab-lower-is-better`).
- Доверительный интервал разности долей — метод Ньюкомба с правильными плечами Уилсона и обрезкой до [-1, 1]. Раньше считался интервал Вальда; первая сборка Ньюкомба меняла плечи местами и выходила за 1.
- Линейный прогноз сортирует периоды через `parse_period`. Шаг горизонта берётся по разобранным датам: парсер `YYYY-MM` схлопывал дневной ряд в один месяц. MAPE при нулевом факте — `null`.
- sMAPE без валидных точек — `null`, а не 0.
- HMAC-токен — 16 hex-символов. `1` и `1.0` дают один токен. Без `FINANALYST_PII_KEY` отчёт говорит, что псевдонимы живут один запуск.
- Сообщение об отсутствии scipy больше не предлагает несуществующий extra `[analysis]`.
- DiD разбирает русские подписи периодов тем же `parse_period`. Если пре-тренды не на чем проверять, флаг не становится «пройдено».
- Окно ARPU/NIM — объединение календарных месяцев: год и месяцы этого года не складываются в 23.
- PVM и сдвиг PAR не суммируют строку `ALL` вместе с продуктами.
- Полугодие в каскадном прогнозе — шаг 6 месяцев, а не квартал. Сезонность ETS на бэктесте совпадает с финальной моделью.
- Bridge не выбрасывает отрицательные остатки. Нулевая база по-прежнему даёт `null`, а не 0 %.
- `stages_skipped` — число пропущенных этапов, а не разрыв рангов.
- Лаги Грейнджера сортируются по разобранной дате, не по строке периода.
- Пропуск в метрике A/B исключается, а не заменяется нулём. Интервал непрерывной метрики — t Уэлча, как и p-value.
- Детектор ПДн смотрит числовые колонки и ключи соединения, не принимает `product_name` за ФИО и не считает голое поле `name` персональным по одному названию.
- `маржа 2024` больше не разбирается как март. Понимаются `15.05.2024 13:45`, `1.5.2024`, `1 кв. 2024`, `2024.0`.
- Имя файла таблицы приводится к нижнему регистру (`Clients.csv`). Сезонность воронки берёт месяц через `period_ym`, а не срез первых семи символов.
- В дашборде `<` в JSON экранируется. В XLSX текст, начинающийся с `=+-@`, не становится формулой.

**Документация**

- Снято противоречие «модуль forecast есть / модуля forecast нет».
- `examples.md` больше не утверждает, что TAT, ETS, A/B и кластеризация не реализованы.
- LTV и отток когорты не смешивают долю и проценты.
- `tax` в словаре — сумма, как в примере, а не ставка 0,20.
- Режим ПДн по умолчанию описан как `strict`.
- В quickstart ожидаемый контроль качества совпадает с прогоном образца: 14 проверок, 0 fail, 1 warn.

## 2.1.0 — 2026-11-10

Перенос модулей `forecast`, `drivers`, `experiments`, `segmentation` из прототипов
в пакет `finanalyst` и подключение их к CLI. Реализованы этапы 2–3 дорожной
карты (`Improvement/improvement_plan.md`).

**Добавлено**

- `finanalyst/forecast.py`: каскад моделей прогноза — линейный тренд, Damped ETS
  (Хольт — Уинтерс с затухающим трендом), ARX с экзогенными драйверами. Модель
  выбирается на скользящем бэктесте по MAE; считаются RMSE, sMAPE и MASE
  (`MAPE` при нулевых фактах не определён и для выбора модели не используется).
  Интервал сценариев расширяется пропорционально `sqrt(h)`.
- `finanalyst/drivers.py`: PVM-декомпозиция (объём, продуктовый микс, ставка,
  взаимодействие) как тождество без остатка; разложение сдвига PAR по Шепли
  (риск внутри продуктов и сдвиг структуры); лаговый F-тест Грейнджера
  с поправкой Бенджамини — Хохберга (FDR) и ограничением лага `floor(T/5)`.
- `finanalyst/experiments.py`: A/B-тест с обязательной проверкой SRM, тестом
  Уэлча и Манна — Уитни, CUPED по доэкспериментальной ковариате, z-тестом
  пропорций и линеаризацией ratio-метрик (Дельта-метод) на уровне `client_id`;
  квази-эксперимент DiD с робастными ошибками HC1 и проверкой параллельности
  пре-трендов.
- `finanalyst/segmentation.py`: детерминированная матрица RFM + Risk
  (шесть бизнес-сегментов) и робастная кластеризация K-Means++ на `log1p`-
  признаках с масштабированием по IQR.
- Новые флаги CLI: `--forecast-model` (`legacy`/`auto`/`linear`/`ets`/`arx`),
  `--ab-test` с настройками (`--ab-metric`, `--ab-metric-type`, `--ab-denominator`,
  `--ab-pre-metric`, `--ab-group-col`), `--segment` и `--no-cluster`, `--drivers`
  и `--drivers-max-lag`.
- Новые проверки качества: `ab_srm_check` (fail) и `ab_assignment_overlap` (fail),
  `funnel_timestamps_monotonic` (warn), `min_series_length_for_seasonality` (warn).
- `scipy` в зависимостях (`requirements.txt`, `requirements.lock.txt`, `pyproject.toml`).
  Без scipy базовый расчёт работает как прежде, расширенные разделы сообщают,
  что модуль недоступен.

**Исправлено**

- A/B-тест: клиент, попавший в обе группы, больше не искажает результат —
  такие единицы исключаются, а результат помечается недействительным
  (`invalid_assignment_overlap`). Раньше разбиение по группам смешивало
  единицы рандомизации.
- A/B-тест считается до контроля качества: нарушение SRM останавливает строгий
  запуск с кодом 2, а не остаётся заметным только в отчёте.
- `core.STAGE_ORDER` перенесён в `core`: контроль качества и расчёт TAT
  используют один порядок этапов (циклического импорта не возникло).
- Разбор периодов в прогнозе идёт через `core.parse_period`, поэтому понимаются
  «2024-05», «1к24» и «январь 2024».

**Документация**

- Описание скилла в `SKILL.md` дополнено возможностями версии 2.1.0 и больше не
  обещает когортный анализ: модуля когорт в пакете нет, `references/cohorts.md` —
  это соглашения (определение когорты, окно, цензурирование), а не расчёт.
- `playbook.md`, `formulas.md`, `metric-contracts.md`, `data-dictionary.md` и
  `quality-gates.md` переведены из режима «дорожная карта» в режим «реализовано»
  с указанием флагов запуска.
- README: таблица возможностей, флаги расширенных расчётов и честный список
  ограничений (интервал ошибки вместо причинной модели, лаговая связь ≠
  причинность, недействительный результат при сломанной рандомизации).

**Тесты**

- `tests/test_advanced_modules.py`: 23 теста на контракты новых модулей —
  тождества разложений, блокирующие состояния пилота, детерминированность
  кластеризации, совместимость формата ответа прогноза.
- `tests/test_cli_extensions.py`: 8 тестов на новые флаги, включая остановку
  строгого запуска при нарушении SRM и неизменность отчёта без новых флагов.

## 2.0.1 — 2026-11-10

Исправления по итогам независимого аудита репозитория (замечания подтверждены
воспроизведением на текущем коде; неподтверждённые замечания не применялись).

**Исправлено**

- `client_csv.normalize()`: канонические таблицы (`portfolio`, `sales`,
  `funnel_events`) больше не вытесняются синонимами (`accounts`, `applications`,
  `funnel`). Раньше `accounts.csv` молча затирал `portfolio.csv` в каждом прогоне.
- `core.load_tables()`: чтение CSV с fallback на `cp1251` (выгрузка 1С/АБС больше
  не роняет прогон) и определение разделителя по заголовку — одноколоночные
  файлы читаются корректно, без порчи шапки (`value` → `alue`).
- Периоды: дневная детализация больше не считается дублями одного месяца
  (`finance_grain_unique` больше не даёт ложный `fail`); `parse_period` одинаково
  трактует «2024-05-01» и `Timestamp("2024-05-01")`; в `MONTHS_RU` добавлены
  сокращения месяцев (`янв`, `фев`, `сен` и др.); `period_labels()` использует
  аргумент `fmt`; `normalize_periods()` добавляет `period_ym` и `period_full`
  и сортирует по полной дате.
- `core.TOTAL_CODES`: итоговые строки распознаются и по `TOTAL`, `ИТОГО`, `ВСЕГО`,
  а не только по `ALL` — двойного счёта больше нет.
- `validate_inputs`: сравнение `dpd` и `par_bucket` нечувствительно к регистру,
  отрицательные `dpd` не попадают в `pd.cut`.
- `core.KNOWN_TABLES` дополнен именем `funnel` — таблица воронки больше не
  попадает в «нераспознанные».
- `comparison.compare_snapshots()`: при нулевой базе и ненулевом целевом значении
  `delta_pct` = `None` с пояснением, а не `0.0` — рост «с нуля» больше не читается
  как отсутствие динамики.
- `pii.py`: порог детекции ПДн по содержимому снижен с 30 % (50 % для ИНН) до 5 %
  для email и телефона — колонка с контактами у 10 % клиентов больше не проходит
  как безопасная. Для номеров карт и ИНН оставлен порог 25 %: контрольные разряды
  проходят около 10 % случайных чисел, и низкий порог приводил бы к удалению
  технических идентификаторов. `is_valid_snils()` отсекает номера с тремя
  одинаковыми цифрами подряд (правило СФР).
- `seasonality_tat.funnel_tat()`: TAT и SLA считаются только по смежным переходам
  между этапами; переходы с пропущенным этапом вынесены в отдельную таблицу
  `skipped_transitions` и больше не искажают норматив этапа. Возвраты на
  предыдущий этап в TAT не входят.
- `seasonality_tat._parse_dates_to_ns()`: векторный разбор дат вместо цикла на
  Python — заметно быстрее на больших воронках.
- `cbr_survey.py`: книга закрывается через контекстный менеджер и не парсится
  заново для каждого листа; дробные числа с запятой («1 234,56») больше не
  превращаются в `NaN` и не теряются; `_dedupe()` не создаёт коллизий заголовков.
- `visuals.py`: фигуры matplotlib закрываются в `finally` — при пакетной
  генерации графиков не остаётся утечек.
- `reporting.py`: текст в ячейках PDF переносится (`Paragraph`), ширины столбцов
  рассчитываются под полосу набора, кегль уменьшается для широких таблиц,
  изображения вставляются с сохранением пропорций.
- Тестовая фикстура `date_strings_daily` считает даты по календарю: числа 29–31
  больше не выпадали, из-за чего «соседние» даты отличались на 4 суток и
  искажались тесты TAT и дневных рядов.

**Документация**

- `description` в `SKILL.md` расширено со 60 до 300 символов и перечисляет
  ключевые сценарии: LLM-роутер теперь видит возможности скилла до активации.
- `check_skill.py`: лимит описания 300 символов, снятие одинарных кавычек из
  frontmatter, проверка текста справочников (`references/`) на опечатки.
- README, `SKILL.md`, `playbook.md`, `formulas.md`, `metric-contracts.md` и
  `data-dictionary.md` приведены в соответствие с реальным кодом: сняты
  обещания ещё не реализованных модулей (`forecast`, `drivers`, `experiments`,
  `segmentation` — они помечены как дорожная карта версии 2.1.0), уточнены
  правила TAT и зерна периодов.

**Добавлено**

- `tests/test_audit_fixes.py`: 33 регресс-теста на каждое подтверждённое
  замечание аудита.
- Тесты на `check_text()` (двойной пробел, смешение алфавитов) и на прохождение
  самопроверки скилла.
- В отчёт добавлен раздел «Воронка: переходы с пропущенным этапом» и колонка
  «Примечание» к дельтам сравнения срезов.

## 2.0.0 — 2026-11-10

Интеграция модулей P0: `pii.py` (детекция ПДн и HMAC-псевдонимизация),
`seasonality_tat.py` (поэтапный TAT, SLA, бэклог, кривая Каплана — Мейера,
сезонные индексы), `comparison.py` (сравнение срезов, портфельный Bridge),
новые CLI-флаги `--pii-mode` и `--compare-dirs`.

