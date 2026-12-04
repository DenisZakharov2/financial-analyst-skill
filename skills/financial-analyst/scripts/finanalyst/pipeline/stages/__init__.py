"""Ре-экспорт всех стадий конвейера для обратной совместимости с cli.py и тестами."""

from .ab_report import _stage_ab_report
from .ab_test import _stage_ab_test
from .bi_export import _stage_bi_export
from .cohort import _stage_cohort
from .comparison import _stage_comparison
from .credit_risk import _stage_credit_risk
from .currency import _stage_currency
from .finance import _stage_finance
from .funnel import _stage_funnel
from .insurance import _stage_insurance
from .load import (
    _stage_load,
    _stage_load_files,
    _stage_load_postgres,
    _stage_load_postgres_streaming,
    _stage_load_streaming,
)
from .macro import _stage_macro
from .macro_tables import _stage_macro_tables
from .memory_efficient import _stage_memory_efficient
from .metrics import _stage_metrics
from .migration import _stage_migration
from .pension import _stage_pension
from .plugins import _stage_plugins
from .portfolio import _stage_portfolio
from .quality import _stage_quality
from .regulatory import _stage_regulatory
from .reports import _stage_reports
from .scenario import _stage_scenario
from .segmentation import _stage_segmentation

# v2 адаптеры (новый протокол StageContext -> StageResult)
from .v2_adapters import (
    run_ab_report,
    run_ab_test,
    run_bi_export,
    run_cohort,
    run_comparison,
    run_credit_risk,
    run_finance,
    run_funnel,
    run_insurance,
    run_load,
    run_macro,
    run_macro_tables,
    run_memory_efficient,
    run_metrics,
    run_migration,
    run_pension,
    run_pii,
    run_plugins,
    run_portfolio,
    run_quality,
    run_regulatory,
    run_reports,
    run_scenario,
    run_segmentation,
    run_vintage,
)
from .vintage import _stage_vintage

__all__ = [
    "_stage_ab_test",
    "_stage_ab_report",
    "_stage_bi_export",
    "_stage_cohort",
    "_stage_comparison",
    "_stage_credit_risk",
    "_stage_currency",
    "_stage_finance",
    "_stage_funnel",
    "_stage_insurance",
    "_stage_load",
    "_stage_load_files",
    "_stage_load_postgres",
    "_stage_load_postgres_streaming",
    "_stage_load_streaming",
    "_stage_macro",
    "_stage_macro_tables",
    "_stage_memory_efficient",
    "_stage_metrics",
    "_stage_migration",
    "_stage_pension",
    "_stage_plugins",
    "_stage_portfolio",
    "_stage_quality",
    "_stage_regulatory",
    "_stage_reports",
    "_stage_scenario",
    "_stage_segmentation",
    "_stage_vintage",
    # v2 protocol
    "run_load",
    "run_pii",
    "run_quality",
    "run_plugins",
    "run_scenario",
    "run_portfolio",
    "run_funnel",
    "run_ab_test",
    "run_ab_report",
    "run_segmentation",
    "run_cohort",
    "run_finance",
    "run_macro",
    "run_macro_tables",
    "run_comparison",
    "run_migration",
    "run_vintage",
    "run_credit_risk",
    "run_memory_efficient",
    "run_insurance",
    "run_pension",
    "run_metrics",
    "run_regulatory",
    "run_bi_export",
    "run_reports",
]
