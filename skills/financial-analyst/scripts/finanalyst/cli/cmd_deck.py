"""Команды auto-draft колоды и оценка качества deck-plan (ранее в cli.py)."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path


def _grade(score: int) -> str:
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D"


def cmd_draft_deck(args) -> int:
    """Сгенерировать черновик deck-plan.json и выйти (код 0).

    Запускает пайплайн до metrics.json, затем строит ReportData из секций
    и insights, вызывает draft_deck_plan и сохраняет deck-plan-draft.json
    в out_dir. Выводит quality score.
    """
    from ..reporting import ReportData
    from .cmd_run import _prepare_dirs
    from .presentation.draft import draft_deck_plan

    data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config = _prepare_dirs(args)

    # Профиль домена
    profile_key = config.profile or "generic"
    if profile_key != "generic":
        pack_module = f"finanalyst.packs.{profile_key.replace('-', '_')}"
        try:
            importlib.import_module(pack_module)
        except ImportError as exc:
            print(f"Профиль {profile_key!r} не найден: {exc}", file=sys.stderr)
            return 2

    from ..audit import get_audit  # noqa: E402
    from ..pipeline import _Pipeline  # noqa: E402
    from ..pipeline.stages import (  # noqa: E402
        _stage_ab_report,
        _stage_ab_test,
        _stage_bi_export,
        _stage_cohort,
        _stage_comparison,
        _stage_credit_risk,
        _stage_currency,
        _stage_finance,
        _stage_funnel,
        _stage_insurance,
        _stage_load,
        _stage_macro,
        _stage_macro_tables,
        _stage_memory_efficient,
        _stage_metrics,
        _stage_migration,
        _stage_pension,
        _stage_plugins,
        _stage_portfolio,
        _stage_quality,
        _stage_regulatory,
        _stage_scenario,
        _stage_segmentation,
        _stage_vintage,
    )
    from ..pipeline.utils import _init_metrics_payload  # noqa: E402

    audit = get_audit(out_dir)
    audit.log("run_start", source=args.source, pii_mode=args.pii_mode, out_dir=str(out_dir),
              pipeline_version="v1")

    p = _Pipeline(args=args, data_dir=data_dir, out_dir=out_dir,
                  charts_dir=charts_dir, formats=formats, config=config, chunksize=chunksize,
                  chart_formats=chart_formats)
    from ..visuals import apply_visuals_config
    apply_visuals_config(p)
    _stage_load(p)
    _stage_currency(p)
    if getattr(p, "currency_blocked", False) and bool(getattr(config, "strict", False)):
        audit.log("run_end", status="blocked")
        audit.close()
        return 2
    _stage_ab_test(p)
    _stage_quality(p)
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
    p.warnings = list(p.quality.warnings)
    _init_metrics_payload(p)
    _stage_plugins(p)
    _stage_scenario(p)
    _stage_portfolio(p)
    _stage_funnel(p)
    _stage_ab_report(p)
    _stage_segmentation(p)
    _stage_cohort(p)
    _stage_finance(p)
    _stage_macro(p)
    _stage_macro_tables(p)
    _stage_comparison(p)
    _stage_migration(p)
    _stage_vintage(p)
    _stage_credit_risk(p)
    _stage_memory_efficient(p)
    _stage_insurance(p)
    _stage_pension(p)
    _stage_metrics(p)
    _stage_regulatory(p)
    _stage_bi_export(p)

    audit.log("run_end", status="ok")
    audit.close()

    # Читаем metrics.json и строим ReportData для черновика колоды
    metrics_path = out_dir / "metrics.json"
    if not metrics_path.exists():
        print("metrics.json не создан — нечего черновить", file=sys.stderr)
        return 2
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

    sections = []
    for name, section in (metrics.get("sections") or {}).items():
        if isinstance(section, dict) and "rows" in section:
            import pandas as pd
            df = pd.DataFrame(section["rows"])
            sections.append((name, df, section.get("description", "")))
        elif isinstance(section, list):
            import pandas as pd
            df = pd.DataFrame(section)
            sections.append((name, df, ""))

    report = ReportData(
        title=metrics.get("meta", {}).get("title") or args.title or "Финансовый аналитический отчёт",
        subtitle=metrics.get("meta", {}).get("subtitle", ""),
        headline=metrics.get("headline", []),
        assumptions=metrics.get("meta", {}).get("assumptions", []),
        notes=metrics.get("meta", {}).get("notes", []),
        warnings=metrics.get("warnings", []),
        sections=sections,
        quality=None,
        charts={},
        meta=metrics.get("meta", {}),
        insights=metrics.get("insights", []),
    )

    plan = draft_deck_plan(report, mode=args.draft_mode, max_slides=None)
    draft_path = out_dir / "deck-plan-draft.json"
    from ..pipeline.utils import json_response
    draft_path.write_text(json.dumps(json_response(plan), ensure_ascii=False, indent=2), encoding="utf-8")

    score = plan["quality_score"]
    print(f"Черновик колоды сохранён: {draft_path}")
    print(f"Quality score: {score}/100 (оценка: {_grade(score)})")
    return 0


def cmd_score_deck(args) -> int:
    """Оценить существующий deck-plan.json и вывести JSON со quality score."""
    from ..pipeline.utils import json_response
    from .presentation.draft import score_deck_plan

    plan_path = Path(args.score_deck)
    if not plan_path.exists():
        print(f"Файл плана не найден: {plan_path}", file=sys.stderr)
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    result = score_deck_plan(plan)
    print(json.dumps(json_response(result), ensure_ascii=False, indent=2))
    return 0
