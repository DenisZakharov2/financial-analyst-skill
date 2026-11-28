# HANDOFF — замечания независимого аудитора и прогресс доработок

Источник: `review-docs/CODE_REVIEW.md` (независимый аудит кода financial-analyst-skill v2.2.1, 2026-11-28)
Репозиторий: https://github.com/DenisZakharov2/financial-analyst-skill

Порядок работы: после каждой версии (x.y.z) обновлять этот файл — зачёркивать выполненное, переносить оставшееся на следующую версию.

---

## P0 — Безопасность и визуалы (уже сделано, в main)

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

## P1 — Качество для агентов и трассируемость (следующая версия)

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Explainable metrics — поле `explanation` в ключевые метрики (formula, numerator, denominator, source_tables, source_columns, contract) | `metrics.py`, `references/metric-contracts.md` | ⏳ Не начато |
| 2 | Команда `query` для агентов (точечный запрос метрики, JSON-вывод) | `cli.py` — новый subparser | ⏳ Не начато |
| 3 | Audit Log `audit.jsonl` (JSONL, run_id, события run_start/run_end/stage_start/stage_end/metric_computed/chart_generated/report_generated/error) | `finanalyst/audit.py` + вызов в `run()` | ⏳ Не начато |
| 4 | JSON Schema контракты (pipeline-config-2.3.json, metric-result.json, plugin-manifest.json, audit-event.json) | `references/schemas/` | ⏳ Не начато |
| 5 | Property-based тесты: инvariant «сумма после redact == сумма до» | `tests/` | ⏳ Не начато |
| 6 | Тесты на SQL-инъекцию (schema со спецсимволами) | `tests/` | ⏳ Не начато |
| 7 | Тесты на отказ плагина по таймауту и side-effects | `tests/` | ⏳ Не начато |

---

## P2 — Конфиг и архитектура

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Pydantic-модель конфига с fallback на старый `PipelineConfig` | `config_model.py`, `config.py` | ⏳ Не начато |
| 2 | Рефакторинг `cli.py` (2489 строк, 51 функций) на pipeline/stages | `cli.py` → `pipeline/stages/` | ⏳ Не начато |
| 3 | Жёсткая схема конфига YAML (сейчас `from_dict` просто фильтрует поля) | `config.py` | ⏳ Не начато |

---

## P3 — Российский рынок (опционально)

| # | Проблема (из аудита) | Место | Статус |
|---|----------------------|-------|--------|
| 1 | Страховые метрики (Loss Ratio, Combined Ratio) | `finanalyst/insurance.py` | ⏳ Не начато |
| 2 | Метрики НПФ / инвестиционных портфелей (доходность, Sharpe) | `finanalyst/pension.py` | ⏳ Не начато |
| 3 | Дополнения в `data-dictionary.md` для страховок и НПФ | `references/data-dictionary.md` | ⏳ Не начато |

---

## Средние проблемы (не критичные, но в аудите)

| # | Проблема | Место | Статус |
|---|----------|-------|--------|
| 1 | Логирование паролей — проверить `logger` + `password` | `cli.py`, `adapters/postgres.py`, `bi_integration.py` | ⏳ Не начато |
| 2 | Отсутствие rate-limit / resource limits для streaming/memory-режима | `memory_efficient.py`, `cli.py` | ⏳ Не начато |
| 3 | Streamlit: загрузка файлов без лимитов размера/типа, нет аутентификации | `streamlit_app.py` | ⏳ Не начато |
| 4 | Шрифт DejaVuSans.ttf не в репозитории (указан в `assets/fonts/README.md`) | `assets/fonts/` | ⏳ Не начато |
| 5 | Дублирование логики загрузки (CLI + core + memory_efficient) | несколько путей загрузки | ⏳ Не начато |

---

## Как обновлять этот файл после каждой версии

1. Перенести выполненные пункты из «⏳ Не начато» в «✅ Готово» с номером коммита.
2. Добавить новые замечания, если аудитор их обнаружит.
3. Создать версию `x.y.(z+1)` с тегом и GitHub Release.
4. Обранить ссылку на этот файл в `README.md` и `SKILL.md`.

---

## Ссылки

- Аудит: `review-docs/CODE_REVIEW.md`
- План реализации: `review-docs/00_IMPLEMENTATION_INDEX.md`
- JSON Schema контракты: `review-docs/SCHEMAS.md`
- Критерии приёмки графиков: `review-docs/CHARTS_AND_VISUALS.md`
