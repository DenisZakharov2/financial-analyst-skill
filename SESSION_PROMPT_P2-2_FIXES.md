# Промпт для следующей сессии: P2-2 доводка до зелёного CI

## Контекст
P2-2 рефакторинг `cli.py` → `pipeline/stages/` выполнен частично:
- ✅ Структура создана: `pipeline/__init__.py`, `pipeline/pipeline.py`, `pipeline/utils.py`, `pipeline/stages/` (20 стадий)
- ✅ Плагины: 24/24 теста проходят (исправлен `plugins.py`)
- ❌ **CI падает на линтинге** (ruff) в `pipeline/stages/*.py`
- ❌ **2 теста сценариев падают** из-за бага в `credit_risk.py:112`

## Задачи для следующей сессии

### 1. Починить линтинг во всех `pipeline/stages/*.py` (ruff)
Ошибки (см. CI run 46302291087):
- **F401** — неиспользуемые импорты (`headline_row`, `records`, `yaml`, `QualityReport`, `Scenario`, `scenario_results_to_dataframe` и др.)
- **F811** — переопределение импортов (двойной импорт `QualityReport`, `Scenario`, `scenario_results_to_dataframe`)
- **F821** — неопределённые имена (`_init_metrics_payload`, `_stage_plugins`, `_stage_portfolio` и др. в `scenario.py`) — стадии не импортированы в `cli.py` для re-export
- **I001** — несортированные импорт-блоки

**Действие**: прогнать `ruff check --fix` и вручную поправить unsafe fix'ы. Добавить в `cli.py` re-export всех `_stage_*` из `pipeline.stages` для обратной совместимости (чтобы тесты видели их).

### 2. Починить баг в `credit_risk.py:112`
```python
# Текущее (сломано):
balance = pd.to_numeric(portfolio.get("balance", 0), errors="coerce").fillna(0.0)
# portfolio.get("balance", 0) возвращает int 0, у которого нет .fillna()

# Исправить — проверить наличие колонки или передать Series с индексом:
if "balance" in portfolio.columns:
    balance = pd.to_numeric(portfolio["balance"], errors="coerce").fillna(0.0)
else:
    balance = pd.Series(0.0, index=portfolio.index)
```
Аналогично для `limit_amount` на строке 113.

### 3. Запустить полный тестовый прогон и убедиться в зелёном CI
```bash
PYTHONPATH=skills/financial-analyst/scripts .venv/bin/python -m pytest tests/ -q -m "not postgres"
```
Ожидаемый результат: **374 passed, 8 skipped** (0 failed).

### 4. Коммит, тег, пуш, верификация CI на GitHub
- Версия: **2.2.8** (текущая в `__init__.py` — 2.2.7, бампнуть)
- CHANGELOG.md обновить
- `git tag v2.2.8 && git push origin main && git push origin v2.2.8`
- Дождаться зелёного CI на GitHub Actions

## Файлы к правке
| Файл | Что поправить |
|------|---------------|
| `skills/financial-analyst/scripts/finanalyst/pipeline/stages/*.py` (все 20) | ruff fix: убрать неиспользуемые импорты, переопределения, сортировка |
| `skills/financial-analyst/scripts/finanalyst/cli.py` | Добавить `from .pipeline.stages import _stage_load, _stage_portfolio, ...` для re-export |
| `skills/financial-analyst/scripts/finanalyst/credit_risk.py` | Строки 112-113: проверка наличия колонок перед `.fillna()` |
| `skills/financial-analyst/scripts/finanalyst/__init__.py` | `__version__ = "2.2.8"` |
| `CHANGELOG.md` | Добавить запись 2.2.8 |

## Приоритет
1. Сначала линтинг (блокирует CI)
2. Потом credit_risk баг (блокирует 2 теста)
3. Полный прогон тестов
4. Релиз

## Команды для старта
```bash
cd /home/anony/Documents/Личное/Проект\ приложения\ для\ аналитика/financial-analyst-skill
PYTHONPATH=skills/financial-analyst/scripts .venv/bin/python -m ruff check skills/financial-analyst/scripts/finanalyst/pipeline/stages/ --fix
PYTHONPATH=skills/financial-analyst/scripts .venv/bin/python -m ruff check skills/financial-analyst/scripts/finanalyst/cli.py --fix
```