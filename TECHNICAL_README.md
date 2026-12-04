# Financial Analyst Skill — Technical Reference

> **Полная техническая документация** для разработчиков, интеграторов и продвинутых пользователей.  
> Пользовательский README — [`README.md`](README.md).

---

## Архитектура

```
skills/financial-analyst/
├── SKILL.md                      # манифест скилла, ограничения, самопроверка
├── references/                   # контракты, схемы, гайды
│   ├── data-dictionary.md        # полные схемы входных таблиц
│   ├── metric-contracts.md       # зерно, числитель/знаменатель, крайние случаи
│   ├── plugins.md                # API плагинной системы
│   └── schemas/                  # JSON Schema для query/audit
├── scripts/
│   ├── analyze.py                # CLI entry point (для прямого запуска)
│   ├── check_skill.py            # самопроверка скилла
│   └── finanalyst/               # ядро
│       ├── __init__.py           # версия, экспорты
│       ├── audit.py              # JSONL audit log
│       ├── cli.py                # argparse, subcommands, query
│       ├── config.py             # Pydantic config + YAML merge
│       ├── core.py               # загрузка, нормализация, KNOWN_TABLES
│       ├── insurance.py          # страховые метрики
│       ├── pension.py            # метрики НПФ
│       ├── metrics/              # чистые функции метрик
│       │   ├── __init__.py       # portfolio, finance, funnel, unit econ
│       │   └── explain.py        # хелпер explanation блоков
│       ├── pipeline/             # стадии пайплайна (22 файла)
│       │   ├── pipeline.py       # _Pipeline state (v1, legacy)
│       │   ├── context.py        # StageContext, StageResult (v2)
│       │   ├── orchestrator.py   # STAGES, run_pipeline (v2)
│       │   ├── utils.py          # хелперы
│       │   └── stages/           # _stage_* (v1) + run_* адаптеры (v2)
│       ├── plugins.py            # реестр плагинов, валидация
│       ├── plugin_loader.py      # загрузка, таймауты, предупреждения
│       ├── pii.py                # обнаружение/псевдонимизация ПДн
│       ├── regulatory.py         # КоФ 101/102, НБКИ, Basel III
│       ├── visuals/              # темы, экспорт, чарты
│       │   ├── themes.py
│       │   ├── export.py
│       │   └── charts.py
│       ├── streamlit_app.py      # веб UI
│       └── ... (adapters, credit_risk, cohorts, bi_integration, comparison, macro, scenario)
├── templates/                    # бриф, постановка задачи, каркас отчёта
└── assets/
    ├── sample/                   # синтетические данные для quickstart
    └── fonts/                    # DejaVuSans.ttf для PDF (опционально)
```

---

### Pipeline v2 (Sprint 5)

Начиная с версии 2.3.0, доступен новый декларативный конвейер v2, активируемый флагом `--use-pipeline-v2`.

**Ключевые компоненты v2:**

| Файл | Назначение |
|------|------------|
| `pipeline/context.py` | `StageContext` (вход), `StageResult` (выход) — типизированные dataclasses |
| `pipeline/orchestrator.py` | `STAGES` — декларативный список стадий, `run_pipeline()` — оркестратор |
| `pipeline/stages/v2_adapters.py` | Адаптеры `run_*`, оборачивающие старые `_stage_*` под новый протокол |
| `pipeline/stages/*.py` | Нативные v2 реализации (pilot: `run_portfolio`, `run_funnel`) |

**Протокол стадии v2:**
```python
def run_stage(ctx: StageContext) -> StageResult:
    ...
```

**StageContext** — неизменяемый контекст: `tables`, `config`, `out_dir`, `charts_dir`, `audit`, `metrics_payload`, `quality`, `headline`, `charts`, `sections`, `warnings`, `assumptions`.

**StageResult** — результат стадии: `name`, `data` (dict/DataFrame для `metrics_payload`), `headline`, `charts`, `warnings`.

**Запуск v2:**
```bash
financial-analyst --data-dir ./data --out ./out --use-pipeline-v2
```

**Обратная совместимость:** Старый путь (v1) остаётся по умолчанию, полная совместимость CLI, `metrics.json`, кодов возврата. Оба пути производят битово идентичный `metrics.json`.

---

## CLI Reference

### Основная команда

```bash
financial-analyst [OPTIONS] --data-dir PATH --out PATH
```

### Группы флагов

| Группа | Ключевые флаги |
|--------|----------------|
| **Источник** | `--source {files,postgres}`, `--pg-*`, `--chunksize` |
| **Пайплайн** | `--forecast-model`, `--ab-test`, `--segment`, `--drivers`, `--credit-risk`, `--scenario-list`, `--config`, `--use-pipeline-v2` |
| **Регуляторка** | `--regulatory`, `--reg-reports`, `--org-*`, `--reporting-date`, `--reg-formats` |
| **BI/Export** | `--bi-export`, `--bi-formats`, `--bi-output-dir`, `--bi-partition-by`, `--dwh`, `--ch-*`, `--dwh-pg-*`, `--bq-*` |
| **Streaming** | `--streaming`, `--chunksize`, `--mem-workers`, `--mem-processes`, `--partition-by-time`, `--partition-by-product`, `--time-freq`, `--skip-heavy-metrics`, `--max-rows-full` |
| **Плагины** | `--plugins-dir` (multi), `--allow-untrusted-plugins` |
| **ПДн** | `--pii-mode {strict,redact,off}`, `--pii-hmac-key` / `FINANALYST_PII_KEY` |
| **Сравнение** | `--compare-dirs BASE TARGET`, `--labels BASE TARGET` |
| **Вывод** | `--format {docx,pdf,xlsx,pptx,rtf,html,all}`, `--title`, `--quiet` |

### Subcommand: query

```bash
financial-analyst query --metric METRIC --data-dir PATH [--json]
```

**Поддерживаемые метрики:** `par_30`, `par_60`, `par_90`, `nim`, `cac`, `arpu`, `ltv_gross`, `ltv_cac`, `loss_ratio`, `frequency`, `severity`, `pension_return`, `tracking_error`, `allocation_drift`

**JSON Schema ответа:** `finanalyst/schemas/query_result.json`

```json
{
  "metric": "par_30",
  "value": 0.042,
  "raw_value": 0.042,
  "formatted": "4.20%",
  "unit": "ratio",
  "status": "ok",
  "explanation": {
    "formula": "sum(balance where dpd >= 30) / sum(balance)",
    "numerator": 4200000,
    "denominator": 100000000,
    "filters": ["dpd >= 30"],
    "source_tables": ["portfolio"],
    "source_columns": ["balance", "dpd"],
    "grain": "snapshot",
    "contract": "references/metric-contracts.md#par-30"
  },
  "warnings": [],
  "chart_path": null
}
```

---

## Входные данные

**Правило:** имя файла = имя таблицы. Поддерживаются CSV (UTF-8-SIG, UTF-8, cp1251), Excel (.xlsx, .xls), ODS, Parquet, Feather и Arrow IPC (.feather, .ipc). Разделитель CSV автоопределяется (`,`, `;`, `\t`, `|`).

Для ODS нужен `odfpy`, для Parquet/Feather — `pyarrow`. Установка: `pip install .[extra-formats]` или `pip install pyarrow odfpy`. В streaming CSV читается чанками, остальные форматы загружаются целиком только в первый чанк.

### Обязательные таблицы (базовый запуск)

| Таблица | Ключевые колонки |
|---------|------------------|
| `portfolio` | `account_id`, `client_id`, `balance`, `dpd`, `product_code` |
| `clients` | `client_id`, `registration_date` (опц.) |
| `products` | `product_code`, `product_type` |
| `finance` | `period`, `product_code`, `revenue`, `interest_income`, `interest_expense` |
| `sales` | `application_id`, `client_id`, `funnel_stage`, `stage_date` |
| `funnel_events` | `stage` |

### Опциональные таблицы (расширенные флаги)

| Таблица | Флаг | Назначение |
|---------|------|------------|
| `insurance_policies` | `--insurance` | Страховые полисы: premium, claim_amount, expense_amount, **reserve_amount**, claim_count, channel, region |
| `insurance_claims` | `--insurance` | Страховые случаи: claim_id, policy_id, claim_amount |
| `pension_portfolio` | `--pension` | НПФ: period, asset_class, market_value, benchmark_return, **contribution**, **withdrawal** |
| `transactions` | базовый | Транзакции для когорт/юнит-экономики |
| `macro_*` | базовый | Рыночные данные ЦБ РФ |
| `regulatory_mapping` | `--regulatory` | Маппинг внутренних кодов на ЦБ/НБКИ |

**Полные схемы:** [`references/data-dictionary.md`](skills/financial-analyst/references/data-dictionary.md)

---

## Выходные артефакты

| Файл | Описание |
|------|----------|
| `financial_analyst_report.docx` | Полный отчёт с таблицами, допущениями, графиками |
| `financial_analyst_report.pdf` | PDF версия (кириллица через DejaVu Sans) |
| `financial_analyst_report.xlsx` | Числа с форматами, листы по разделам |
| `financial_analyst_report.pptx` | Слайды: содержание, таблицы, графики, нумерация |
| `financial_analyst_report.rtf` | Текстовая версия с RTF-экранированием |
| `report.html` | Интерактивный Plotly-дашборд (офлайн) |
| `metrics.json` | Машинный формат: числа + explanation + warnings + QC |
| `metrics.csv` | Плоская таблица для сверки в Excel/BI |
| `audit.jsonl` | JSONL лог прогонов: `run_id`, `ts`, `event`, `details` |
| `regulatory/` | JSON/XLSX форм 101, 102, NBKI, Basel Pillar 3 |
| `bi_export/` | Parquet/CSV/Feather/XLSX/JSONL для BI |

---

## Контроль качества (QC)

Перед расчётом выполняются проверки (режим `--strict` останавливает на провале кодом 2):

- Уникальность ключей (`account_id`, `client_id`, `application_id`)
- Связи между таблицами (FK: portfolio→clients, portfolio→products, sales→clients)
- Отрицательные остатки в портфеле
- Согласованность `dpd` и PAR-бакета
- Дубли периодов в finance/macro
- Строки `ALL` / `TOTAL` в агрегатах
- Неразобранные даты
- Несколько валют без курса
- Нехватка обязательных колонок

**Контракты метрик:** [`references/metric-contracts.md`](skills/financial-analyst/references/metric-contracts.md) — зерно, числитель, знаменатель, краевые случаи для каждой метрики.

---

## Плагинная система

### Создание плагина

```python
# my_plugin.py
from finanalyst.plugins import PluginContext, register_plugin
import pandas as pd

@register_plugin(
    name="my_custom_metrics",
    version="1.0.0",
    api_version="1.0",
)
def my_metric(tables: dict[str, pd.DataFrame], ctx: PluginContext) -> pd.DataFrame:
    portfolio = tables["portfolio"]
    total = portfolio["balance"].sum()
    return pd.DataFrame({"metric": ["total_balance"], "value": [total]})
```

### Запуск

```bash
financial-analyst --data-dir ./data --out ./out --plugins-dir ./my_plugins
```

### Конфигурация в YAML

```yaml
plugins:
  enabled: true
  directories:
    - ./plugins
    - ~/.finanalyst/plugins
  timeout_sec: 30
  params:
    my_param: "value"
```

**Примеры в репозитории:** `examples/plugins/` — `concentration_hhi.py`, `roll_rate.py`, `product_profitability.py`

**Спецификация API:** [`references/plugins.md`](skills/financial-analyst/references/plugins.md)

---

## Регуляторные отчёты

```bash
financial-analyst --data-dir ./data --out ./out --regulatory \
  --reg-reports cof_101 cof_102 nbki basel_pillar3 \
  --org-name "АО «Банк»" --org-bik "" \
  --org-inn "" --org-okpo "" \
  --reporting-date 2026-09-30 \
  --reg-formats json,xlsx
```

| Форма | Описание | Нормативная база |
|-------|----------|------------------|
| `cof_101` | Отчёт о финансовом положении | Приказ 5610-У ЦБ РФ |
| `cof_102` | Отчёт о финансовых результатах | Приказ 5610-У ЦБ РФ |
| `nbki` | Выгрузка сведений о заёмщиках | 135-ФЗ, Приказ 4828-У |
| `basel_pillar3` | Капитал, RWA, LCR, NSFR, концентрация | Basel III, BCBS 309 |

Результаты в `out/regulatory/regulatory_<form>.json` и `.xlsx` (по листу на секцию) + `regulatory_meta.json`.

---

## BI-интеграция

```bash
financial-analyst --data-dir ./data --out ./out \
  --bi-export --bi-formats parquet,csv,jsonl \
  --bi-output-dir ./bi_export --bi-partition-by product_code
```

**Плоские таблицы:** `headline`, `quality_checks`, `section_*`, `summary_*`, `totals_*`, `scenario_summary_*`

**DWH загрузка:**
```bash
# ClickHouse
--dwh clickhouse --ch-host localhost --ch-port 8123 --ch-database finanalyst --ch-user analyst

# PostgreSQL
--dwh postgres --dwh-pg-host localhost --dwh-pg-port 5432 --dwh-pg-database finanalyst

# BigQuery
--dwh bigquery --bq-project my-project --bq-dataset finanalyst --bq-credentials ./sa.json
```

---

## Memory-efficient Streaming

Для выгрузок > доступной RAM:

```bash
financial-analyst --data-dir ./data --out ./out \
  --streaming --chunksize 100000 --mem-workers 4 \
  --partition-by-time --partition-by-product --time-freq M
```

- Инкрементальные агрегаторы: портфель, финансы, воронка, клиенты
- Партиционирование по времени (`M`/`Q`/`W`) и продукту
- Параллельная обработка: потоки (`--mem-workers`) или процессы (`--mem-processes`)
- `--skip-heavy-metrics` отключает: кредитный риск, прогноз, драйверы, сценарии
- `--max-rows-full N` — порог строк для авто-пропуска тяжёлых метрик

---

## PostgreSQL как источник

```bash
financial-analyst --source postgres \
  --pg-host localhost --pg-port 5432 --pg-database finanalyst \
  --pg-user analyst --pg-password "$PGPASSWORD" --pg-schema public \
  --pg-chunksize 10000 --out ./out
```

Или через ENV: `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGSCHEMA`, `PGCHUNKSIZE`.

> **Важно:** `macro_survey` в БД не хранится — положите `macro_survey.csv` в `data-dir` или используйте адаптер `client`.

---

## Сценарный анализ

```bash
# Встроенные пресеты
financial-analyst --data-dir ./data --out ./out --scenario-list standard

# Пресеты: base, stress_rate_up, stress_rate_down, stress_conversion_drop, optimistic, regulatory_stress

# Пользовательские сценарии (YAML)
financial-analyst --data-dir ./data --out ./out --scenario my_scenarios.yaml

# Переопределение параметра
financial-analyst --scenario-list standard --scenario-param finance.forecast_rate_shock=1.02
```

**Результат:** раздел «Сценарии: сравнение» + отклонения от base + `metrics.json → scenarios`.

---

## Streamlit UI

```bash
pip install -e ".[streamlit]"
financial-analyst-streamlit
# или без entry point:
streamlit run skills/financial-analyst/scripts/finanalyst/streamlit_app.py
```

Страницы: загрузка (drag-and-drop, 200МБ/файл, 512МБ суммарно), конфигурация, запуск с прогресс-баром, результаты, сценарии, графики, скачивание отчётов.

---

## ПДн (PII) — режимы

| Режим | Поведение | Код возврата при ПДн |
|-------|-----------|---------------------|
| `strict` (default) | Обнаружение прямых ПДн (email, phone, inn, passport, card) → **остановка** | 2 |
| `redact` | Псевдонимизация через HMAC-SHA256 (нужен `--pii-hmac-key` / `FINANALYST_PII_KEY`, мин. 16 символов). В отчёт попадает только fingerprint ключа (`sha256:...`) | 0 |
| `off` | Проверка отключена | 0 |

---

## Коды возврата CLI

| Код | Значение |
|-----|----------|
| `0` | Успех — всё посчитано, артефакты записаны |
| `2` | Отказ данных/конфига/входа — каталог не найден, файл не читается, провал QC (`--strict`), ПДн в `strict`/`redact` без ключа, невалидный `--chunksize`, неизвестная метрика в `query` |
| `1` | Непредвиденная ошибка — баг/сбой окружения, полный traceback в stderr |

**Важно:** сбой плагина **не меняет код возврата** — пишется в `warnings` (`metrics.json → warnings`), прогон продолжается.

---

## Тестирование и CI

```bash
# Линтеры
ruff check .
mypy skills/financial-analyst/scripts/finanalyst --ignore-missing-imports

# Тесты
pytest -q -k "not postgres"     # 421 тест, ~4 мин
pytest -q                       # + postgres integration (требует БД)

# Самопроверка скилла
python skills/financial-analyst/scripts/check_skill.py
```

**CI:** GitHub Actions → Python 3.10 / 3.12, postgres service, ruff, mypy, pytest.

---

## Версионирование и совместимость

- **SemVer:** MAJOR.MINOR.PATCH
- **Обратная совместимость CLI / `metrics.json` — обязательна** (0 breaking changes в 2.x)
- **CHANGELOG:** только текущая major-серия (2.x) в `CHANGELOG.md`, старые → `CHANGELOG_ARCHIVE.md`
- **Тесты закрепляют контракт:** `test_exit_codes.py`, `test_changelog_archive.py`, `test_unified_data_paths.py`

---

## Расширение (гайд для контрибьюторов)

1. **Новая метрика:** чистая функция в `metrics/__init__.py` → `explanation` через `build_explanation()` → стадия в `pipeline/stages/` → рег. в `cli.py` → тест
2. **Новый отчёт:** функция в `visuals/` или `regulatory.py` → вызов в соответствующей стадии
3. **Новый источник:** адаптер в `adapters/` → регистрация в `core.py` → CLI флаги
4. **Плагин:** `@register_plugin` в отдельном файле → `--plugins-dir`

---

## Лицензия

MIT. См. [LICENSE](../LICENSE).

---

## Связанные репозитории

- **Review & Implementation docs:** [`financial-analyst-review-and-implementation`](https://github.com/DenisZakharov2/financial-analyst-review-and-implementation) — PRODUCT_STRATEGY, CODE_REVIEW, implementation plans
- **Hermes Agent:** [`hermes-agent`](https://github.com/NousResearch/hermes-agent) — платформа для скиллов