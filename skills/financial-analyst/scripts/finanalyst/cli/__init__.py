"""CLI: загрузка → проверки → метрики → графики → отчёты.

Пакет, заменивший монолитный finanalyst/cli.py. Все имена, которые импортируются
извне, ре-экспортируются отсюда для обратной совместимости:

    from finanalyst.cli import main, build_parser, run, _prepare_dirs
    from finanalyst.cli import cmd_query, cmd_explain, cmd_validate, cmd_inspect
    from finanalyst.cli import cmd_draft_deck, cmd_score_deck
    from finanalyst.cli import _compute_single_metric, _wrap, _emit_error
    from finanalyst.cli import _normalize_metric_name, _grade, _METRIC_ALIASES
    from finanalyst.cli import _stage_plugins  (лениво, из finanalyst.pipeline.stages)

Коды возврата: 0 — успех, 2 — ошибка данных или контроля качества,
1 — непредвиденная ошибка. Ошибки не проглатываются.
"""

from .cmd_deck import (  # noqa: F401
    _grade,
    cmd_draft_deck,
    cmd_score_deck,
)
from .cmd_explain import cmd_explain  # noqa: F401
from .cmd_inspect import cmd_inspect  # noqa: F401
from .cmd_query import (  # noqa: F401
    _compute_single_metric,
    _wrap,
    cmd_query,
)
from .cmd_run import (  # noqa: F401
    _emit_error,
    _prepare_dirs,
    run,
)
from .cmd_validate import cmd_validate  # noqa: F401
from .main import (  # noqa: F401
    _METRIC_ALIASES,
    _normalize_metric_name,
    build_parser,
    main,
)

__all__ = [
    "_METRIC_ALIASES",
    "_compute_single_metric",
    "_emit_error",
    "_grade",
    "_normalize_metric_name",
    "_prepare_dirs",
    "_stage_plugins",
    "_wrap",
    "build_parser",
    "cmd_draft_deck",
    "cmd_explain",
    "cmd_inspect",
    "cmd_query",
    "cmd_validate",
    "main",
    "run",
    "score_deck",
]

import importlib  # noqa: E402

# Имена, определённые вне пакета cli (конвейер, реестр, конфиг, аудит),
# разрешаются лениво, чтобы импорт finanalyst.cli не тащил весь конвейер
# при каждом запуске. Сохранено для обратной совместимости со старыми тестами.
_lazy_names: dict[str, str] = {
    "_Pipeline": "finanalyst.pipeline",
    "_stage_ab_report": "finanalyst.pipeline.stages",
    "_stage_ab_test": "finanalyst.pipeline.stages",
    "_stage_bi_export": "finanalyst.pipeline.stages",
    "_stage_cohort": "finanalyst.pipeline.stages",
    "_stage_comparison": "finanalyst.pipeline.stages",
    "_stage_credit_risk": "finanalyst.pipeline.stages",
    "_stage_currency": "finanalyst.pipeline.stages",
    "_stage_finance": "finanalyst.pipeline.stages",
    "_stage_funnel": "finanalyst.pipeline.stages",
    "_stage_insurance": "finanalyst.pipeline.stages",
    "_stage_load": "finanalyst.pipeline.stages",
    "_stage_macro": "finanalyst.pipeline.stages",
    "_stage_macro_tables": "finanalyst.pipeline.stages",
    "_stage_memory_efficient": "finanalyst.pipeline.stages",
    "_stage_metrics": "finanalyst.pipeline.stages",
    "_stage_migration": "finanalyst.pipeline.stages",
    "_stage_pension": "finanalyst.pipeline.stages",
    "_stage_plugins": "finanalyst.pipeline.stages",
    "_stage_portfolio": "finanalyst.pipeline.stages",
    "_stage_quality": "finanalyst.pipeline.stages",
    "_stage_regulatory": "finanalyst.pipeline.stages",
    "_stage_reports": "finanalyst.pipeline.stages",
    "_stage_scenario": "finanalyst.pipeline.stages",
    "_stage_segmentation": "finanalyst.pipeline.stages",
    "_stage_vintage": "finanalyst.pipeline.stages",
    "_init_metrics_payload": "finanalyst.pipeline.utils",
    "get_audit": "finanalyst.audit",
    "registry": "finanalyst.builtin_metrics",
    "PipelineConfig": "finanalyst.config",
    "merge_configs": "finanalyst.config",
}


def __getattr__(name: str):
    if name in _lazy_names:
        module = importlib.import_module(_lazy_names[name])
        value = getattr(module, name)
        globals()[name] = value  # кэшируем для следующих обращений
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
