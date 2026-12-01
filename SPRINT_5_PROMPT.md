# Prompt for Next Session: Sprint 5 — CLI Refactoring

## Context
We have completed Sprints 1-4 of the roadmap (PRODUCT_STRATEGY_v2.md §7). All tests pass (421), ruff/mypy clean, 0 breaking changes. Current version: **2.3.0** (tagged and released).

**Repository:** https://github.com/DenisZakharov2/financial-analyst-skill
**Working dir:** `/home/anony/Documents/Личное/Проект приложения для аналитика/financial-analyst-skill`

---

## Sprint 5 Goal (from PRODUCT_STRATEGY_v2.md §7, §6.1, implementation/08_cli_refactor_plan.md)

**Декомпозиция CLI** — постепенный рефакторинг `cli.py` (577 строк) в структуру `pipeline/` с оркестратором, сохраняя полную обратную совместимость.

### Target Structure
```
finanalyst/
├── cli.py                    # тонкий: parser + вызов pipeline
├── pipeline/
│   ├── __init__.py
│   ├── context.py            # StageContext, StageResult (dataclasses)
│   ├── orchestrator.py       # последовательный запуск стадий
│   └── stages/
│       ├── load.py
│       ├── pii.py
│       ├── quality.py
│       ├── portfolio.py
│       ├── funnel.py
│       ├── finance.py
│       ├── credit_risk.py
│       ├── visuals.py
│       ├── reporting.py
│       ├── insurance.py
│       ├── pension.py
│       ├── migration.py
│       ├── vintage.py
│       ├── macro.py
│       ├── scenario.py
│       ├── segmentation.py
│       ├── cohort.py
│       ├── ab_test.py
│       ├── ab_report.py
│       ├── comparison.py
│       ├── memory_efficient.py
│       ├── plugins.py
│       └── regulatory.py
```

### Key Principles (from 08_cli_refactor_plan.md)
1. **Не переписывать всё сразу** — выносить стадии по одной, оставляя старые функции как обёртки
2. **Переходный период** — флаг `--use-pipeline-v2` для плавного перехода, старый код остаётся
3. **Обратная совместимость** — внешний интерфейс (CLI, metrics.json, конфиги) не меняется

---

## Current State to Leverage

### Already Modularized (good starting point)
- `pipeline/pipeline.py` — `_Pipeline` dataclass (state holder)
- `pipeline/utils.py` — `_init_metrics_payload`, `json_ready`, `headline_row`, `_safe_chart`, etc.
- `pipeline/stages/` — 22 файлов с `_stage_*` функциями (уже вынесены!)
- `cli.py` — уже вызывает `_stage_*` по очереди в `run()`

### What Sprint 5 Adds
1. **`context.py`** — типизированные `StageContext` / `StageResult` вместо loose dicts в `_Pipeline`
2. **`orchestrator.py`** — декларативный список стадий + `run_pipeline()` вместо ручной последовательности в `cli.py`
3. **Единый протокол стадий** — все стадии принимают `StageContext`, возвращают `StageResult`
4. **Флаг `--use-pipeline-v2`** — для A/B тестирования нового конвейера

---

## Implementation Plan (per 08_cli_refactor_plan.md)

### Step 1: `pipeline/context.py`
```python
@dataclass
class StageContext:
    tables: dict[str, pd.DataFrame]
    config: dict
    out_dir: Path
    charts_dir: Path
    warnings: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    audit: Any = None

@dataclass
class StageResult:
    name: str
    data: dict | pd.DataFrame | None = None
    headline: list[dict] = field(default_factory=list)
    charts: list[Path] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
```

### Step 2: Convert one stage as pilot (e.g., `portfolio.py`)
```python
def run_portfolio(ctx: StageContext) -> StageResult:
    portfolio = ctx.tables.get("portfolio")
    if portfolio is None or portfolio.empty:
        return StageResult(name="portfolio", warnings=["Нет таблицы portfolio"])
    summary = portfolio_summary(portfolio)
    return StageResult(
        name="portfolio",
        data={"summary": summary},
        headline=[{"label": "PAR 30", "value": summary.get("par30_pct")}],
    )
```

### Step 3: `pipeline/orchestrator.py`
```python
STAGES = [
    ("load", run_load),
    ("pii", run_pii),
    ("quality", run_quality),
    ("portfolio", run_portfolio),
    # ...
]

def run_pipeline(ctx: StageContext) -> dict:
    results = {}
    for name, func in STAGES:
        if ctx.audit:
            ctx.audit.log("stage_start", stage=name)
        result = func(ctx)
        results[name] = result
        ctx.warnings.extend(result.warnings)
        if ctx.audit:
            ctx.audit.log("stage_end", stage=name)
    return results
```

### Step 4: `cli.py` — dual path
```python
def run(args):
    if getattr(args, "use_pipeline_v2", False):
        from .pipeline.orchestrator import run_pipeline
        ctx = StageContext(...)
        return run_pipeline(ctx)
    # Старый путь — весь существующий код остаётся
    ...
```

---

## Acceptance Criteria

- [ ] `context.py` создан с `StageContext` / `StageResult`
- [ ] `orchestrator.py` создан с `STAGES` списком и `run_pipeline()`
- [ ] Минимум 3 стадии конвертированы в новый протокол (pilot: load, portfolio, funnel)
- [ ] `--use-pipeline-v2` флаг в CLI работает
- [ ] Все 421 тестов проходят **оба** пути (v1 и v2)
- [ ] `metrics.json` битово идентичен между путями
- [ ] Документация обновлена (`TECHNICAL_README.md`)

---

## Files to Touch
- `skills/financial-analyst/scripts/finanalyst/pipeline/context.py` (new)
- `skills/financial-analyst/scripts/finanalyst/pipeline/orchestrator.py` (new)
- `skills/financial-analyst/scripts/finanalyst/pipeline/stages/load.py` (refactor)
- `skills/financial-analyst/scripts/finanalyst/pipeline/stages/portfolio.py` (refactor)
- `skills/financial-analyst/scripts/finanalyst/pipeline/stages/funnel.py` (refactor)
- `skills/financial-analyst/scripts/finanalyst/cli.py` (add flag, dual path)
- `TECHNICAL_README.md` (document new architecture)

---

## Quick Start for Next Session

```bash
cd /home/anony/Documents/Личное/Проект\ приложения\ для\ аналитика/financial-analyst-skill
source .venv/bin/activate

# Verify current state
pytest -q -k "not postgres" --tb=short | tail -5
# Should show: 421 passed, 15 deselected

# Check current cli.py structure
grep -n "_stage_" skills/financial-analyst/scripts/finanalyst/cli.py | head -20
```

---

## Key References
- **Roadmap:** `../financial-analyst-review-and-implementation/review-docs/PRODUCT_STRATEGY_v2.md` §6.1, §7
- **Implementation Plan:** `../financial-analyst-review-and-implementation/review-docs/implementation/08_cli_refactor_plan.md`
- **Current CLI:** `skills/financial-analyst/scripts/finanalyst/cli.py` (run() function, lines 357-400)
- **Existing Stages:** `skills/financial-analyst/scripts/finanalyst/pipeline/stages/*.py`

---

## Notes
- **Do not break existing tests** — the old path must remain fully functional
- **Incremental commits** — one stage at a time, test after each
- **Type hints** — use dataclasses, avoid `Any` where possible
- **Audit log** — preserve `audit.log("stage_start"/"stage_end")` in orchestrator

---

**Ready to start Sprint 5.** First task: create `pipeline/context.py` with `StageContext` / `StageResult`.