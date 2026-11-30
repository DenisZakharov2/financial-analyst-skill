# HANDOFF — замечания независимого аудитора и прогресс доработок

Источник: `review-docs/CODE_REVIEW.md` (независимый аудит кода financial-analyst-skill v2.2.1, 2026-11-28)
Репозиторий: https://github.com/DenisZakharov2/financial-analyst-skill

Порядок работы: после каждой версии (x.y.z) обновлять этот файл — зачёркивать выполненное, переносить оставшееся на следующую версию.
Текущая версия: **2.2.10** (2026-11-30). Файл рабочий, не продуктовая документация: в README/SKILL он не упоминается и будет удалён из репозитория, когда закрыт весь аудит.

---

## P0 — Безопасность и визуалы (сделано)

| # | Проблема (из аудита) | Место | Статус | Коммит |
|---|----------------------|-------|--------|--------|
| 1 | SQL-инъекция в `SET search_path` (High) | `adapters/postgres.py:91,144` | ✅ Готово | `8f34c39` |
| 2 | Обязательный HMAC-ключ для `pii_mode=redact` (High) | `pii.py` | ✅ Готово | `8f34c39` |
| 3 | Предупреждение при загрузке непроверенных плагинов (Critical/High) | `plugin_loader.py` | ✅ Готово | `8f34c39` |
| 4 | Флаги `--pii-hmac-key`, `--allow-untrusted-plugins` | `cli.py` | ✅ Готово | `8f34c39` |
| 5 | Удалить `.coverage` из отслеживаемых файлов | корень репо | ✅ Готово | `8f34c39` |
| 6 | Темы графиков (banking_light/dark/minimal) | `visuals/themes.py` | ✅ Готово | `84e26f5` |
| 7 | Экспорт графиков 300 DPI + footer источника | `visuals/export.py` | ✅ Готово | `84e26f5` |
| 8 | Waterfall, Migration Matrix, Vintage Curves | `visuals/charts.py` | ✅ Готово | `84e26f5` |

---

## P1 — Качество для агентов и трассируемость (сделано в 2.2.5–2.2.9)

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Explainable metrics — поле `explanation` (formula, numerator, denominator, source_tables, source_columns, contract) | `metrics/explain.py`, `references/metric-contracts.md` | ✅ Готово (v2.2.5) |
| 2 | Команда `query` для агентов (точечный запрос метрики, JSON-вывод) | `cli.py` — subparser `query` | ✅ Готово (v2.2.5) |
| 3 | Audit Log `audit.jsonl` (run_id, события run/stage/metric/chart/report/error) | `finanalyst/audit.py` + вызов в `run()` | ✅ Готово (v2.2.5) |
| 4 | JSON Schema контракты (pipeline-config-2.3, metric-result, plugin-manifest, audit-event) | `references/schemas/` | ✅ Готово (v2.2.5) |
| 5 | Property-based тест: инвариант «сумма после redact == сумма до» | `tests/test_property_redact_invariant.py` | ✅ Готово |
| 6 | Тесты на SQL-инъекцию (schema со спецсимволами) | `tests/test_postgres.py` | ✅ Готово (нужна БД для запуска) |
| 7 | Тесты на отказ плагина по таймауту и side-effects | `tests/test_plugins.py` | ✅ Готово |

---

## P2 — Конфиг и архитектура (сделано в 2.2.6–2.2.10)

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Pydantic-модель конфига с fallback на старый `PipelineConfig` | `config_model.py`, `config.py` | ✅ Готово (v2.2.6) |
| 2 | Рефакторинг `cli.py` на pipeline/stages | `cli.py` → `pipeline/stages/` (22 стадии) | ✅ Готово (v2.2.7–2.2.8) |
| 3 | Жёсткая схема конфига YAML | `config.py` + `references/schemas/pipeline-config-2.3.json` | ✅ Готово (v2.2.6) |

---

## P3 — Российский рынок (сделано в 2.2.9)

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Страховые метрики (Loss Ratio, Combined Ratio) | `finanalyst/insurance.py`, `pipeline/stages/insurance.py`, флаг `--insurance` | ✅ Готово (v2.2.9) |
| 2 | Метрики НПФ / инвестиционных портфелей (доходность, Sharpe) | `finanalyst/pension.py`, `pipeline/stages/pension.py`, флаг `--pension` | ✅ Готово (v2.2.9) |
| 3 | Дополнения в `data-dictionary.md` для страховок и НПФ | `references/data-dictionary.md` (разделы 15–16) | ✅ Готово (v2.2.9) |

Побочно в 2.2.9: таблицы `insurance_policies`, `insurance_claims`,
`pension_portfolio` добавлены в белый список `KNOWN_TABLES` (`core.py`) — без этого
загрузчик молча выбрасывал их; метрики `loss_ratio` и `pension_return` добавлены
в команду `query`.

---

## Средние проблемы (не критичные, но в аудите)

| # | Проблема | Место | Статус |
|---|----------|-------|--------|
| 1 | Логирование паролей | `adapters/postgres.py` | ✅ Готово (v2.2.10): `password` исключён из `repr`; логов с DSN в коде нет |
| 2 | Нет resource limits для chunksize/streaming | `cli.py`, `memory_efficient.py` | ✅ Готово (v2.2.10): границы `--chunksize`/`--pg-chunksize`, отказ вместо OOM |
| 3 | Streamlit: загрузка без лимитов размера/типа | `streamlit_app.py` | ✅ Готово (v2.2.10): 200 МБ на файл, 512 МБ суммарно, формат, имя без путей. Аутентификация — вне области локального CLI (см. ниже) |
| 4 | Шрифт DejaVuSans.ttf не в репозитории | `assets/fonts/` | ✅ Закрыто без правки кода: `resolve_font()` уже ищет assets → matplotlib → систему и падает явно. Закреплено тестом |
| 5 | Дублирование логики загрузки (CLI + core + memory_efficient) | несколько путей загрузки | ⏳ Не начато — единственный оставшийся архитектурный долг |
| 6 | Дубль `_init_metrics_payload` внутри `cli.py` | `cli.py` | ✅ Готово (коммит `a92ec8d`): берётся из `pipeline/utils.py` |

Отдельно найдено при закрытии средних пунктов (в аудит-документе этого нет):

- **Коды возврата расходятся с планом.** `PRODUCT_STRATEGY_v2.md` обещает: 1 — ошибка
  данных/конфига, 2 — Quality gate fail при `--strict`. В коде `main()` возвращает
  **2** и за данные/конфиг (`cli.py`, блок `except (DataLoadError, MetricError, ValueError)`),
  и это поведение закреплено тестами (`tests/test_pipeline.py:46,51`,
  `tests/test_cli_extensions.py:111`). Менять — значит ломать совместимость; править
  надо документ, а не код. Решение за владельцем.
- **Streamlit без аутентификации** — сознательно: UI локальный, запускается на машине
  аналитика. Как только он уедет на общий сервер, нужен внешний слой (reverse-proxy с
  авторизацией), а не самодельный логин в Streamlit.

---

## Что делать дальше (кандидаты на 2.3.0)

1. **Свести пути загрузки данных** (core / CLI / memory_efficient) в один —
   единственный оставшийся архитектурный долг после рефакторинга CLI. Требует
   аккуратности: три потребителя, обратная совместимость обязательна.
2. **Расширить российский контур**: ОСАГО/КАСКО по продуктам, НПФ-бенчмарки
   (сравнение с индексами), отчётность по формам ЦБ.
3. **Архивация CHANGELOG** — файл 60+ КБ, стоит свёртывать версии старше 2.x в архив.
4. **Решить вопрос кодов возврата** (см. выше): поправить `PRODUCT_STRATEGY_v2.md`
   или мигрировать коды с предупреждением в CLI.

---

## Как обновлять этот файл после каждой версии

1. Перенести выполненные пункты из «⏳ Не начато» в «✅ Готово» с номером коммита.
2. Добавить новые замечания, если аудитор их обнаружит.
3. Создать версию `x.y.(z+1)` с тегом и GitHub Release.
4. Ссылки на этот файл в `README.md` и `SKILL.md` не добавлять: файл рабочий.
   Удалить из репозитория, когда закрыт весь аудит.

---

## Ссылки

- Аудит: `review-docs/CODE_REVIEW.md`
- План реализации: `review-docs/00_IMPLEMENTATION_INDEX.md`
- JSON Schema контракты: `review-docs/SCHEMAS.md`
- Критерии приёмки графиков: `review-docs/CHARTS_AND_VISUALS.md`
