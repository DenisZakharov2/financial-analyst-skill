# HANDOFF — замечания независимого аудитора и прогресс доработок

Источник: `review-docs/CODE_REVIEW.md` (независимый аудит кода financial-analyst-skill v2.2.1, 2026-11-28)
Репозиторий: https://github.com/DenisZakharov2/financial-analyst-skill

Порядок работы: после каждой версии (x.y.z) обновлять этот файл — зачёркивать выполненное, переносить оставшееся на следующую версию.
Текущая версия: **2.2.9** (2026-11-30).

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

## P2 — Конфиг и архитектура (сделано в 2.2.6–2.2.8)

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
| 1 | Логирование паролей — проверить `logger` + `password` | `cli.py`, `adapters/postgres.py`, `bi_integration.py` | ⏳ Не начато (grep утечек не нашёл — проверка поверхностная) |
| 2 | Отсутствие rate-limit / resource limits для streaming/memory-режима | `memory_efficient.py`, `cli.py` | ⏳ Не начато |
| 3 | Streamlit: загрузка файлов без лимитов размера/типа, нет аутентификации | `streamlit_app.py:417` | ⏳ Не начато |
| 4 | Шрифт DejaVuSans.ttf не в репозитории (указан в `assets/fonts/README.md`) | `assets/fonts/` | ⏳ Не начато (только README) |
| 5 | Дублирование логики загрузки (CLI + core + memory_efficient) | несколько путей загрузки | ⏳ Не начато |
| 6 | Дубль `_init_metrics_payload` внутри `cli.py` (есть в `pipeline/utils.py`) | `cli.py` | ⏳ Не начато (артефакт рефакторинга P2-2) |

---

## Что делать дальше (кандидаты на 2.3.0)

1. **Закрыть средние замечания** (таблица выше) — дешёвые и снимают вопросы аудита:
   лимиты в Streamlit, убрать дубль `_init_metrics_payload`, положить шрифт в репозиторий.
2. **Свести пути загрузки данных** (core / CLI / memory_efficient) в один —
   единственный оставшийся архитектурный долг после рефакторинга CLI.
3. **Расширить российский контур**: ОСАГО/КАСКО по продуктам, НПФ-бенчмарки
   (сравнение с индексами), отчётность по формам ЦБ.
4. **Черновик релиза v2.2.5 на GitHub** — висит draft, перекрыт 2.2.6–2.2.9;
   решить: удалить или опубликовать как историческую запись.

---

## Как обновлять этот файл после каждой версии

1. Перенести выполненные пункты из «⏳ Не начато» в «✅ Готово» с номером коммита.
2. Добавить новые замечания, если аудитор их обнаружит.
3. Создать версию `x.y.(z+1)` с тегом и GitHub Release.
4. Обновить ссылку на этот файл в `README.md` и `SKILL.md`.

---

## Ссылки

- Аудит: `review-docs/CODE_REVIEW.md`
- План реализации: `review-docs/00_IMPLEMENTATION_INDEX.md`
- JSON Schema контракты: `review-docs/SCHEMAS.md`
- Критерии приёмки графиков: `review-docs/CHARTS_AND_VISUALS.md`
