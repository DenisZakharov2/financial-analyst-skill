from __future__ import annotations

from ...reporting import (
    ReportData,
    quality_frame,
    write_html,
    write_reports,
)
from ...visuals import build_full_dashboard
from ..pipeline import _Pipeline
from ..utils import log


def _stage_reports(p: _Pipeline) -> None:
    """Финальные отчёты: DOCX/PDF/XLSX/PPTX/RTF, HTML-версия и итоговый лог."""
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
    presentation = p.config.presentation or {}
    meta = dict(p.metrics_payload["meta"])
    meta["presentation_mode"] = presentation.get("mode", "balanced")
    meta["pptx_template"] = presentation.get("template")
    meta["deck_plan"] = presentation.get("deck_plan")
    meta["presentation"] = presentation
    meta["branding"] = p.config.branding or {}
    report = ReportData(
        title=p.args.title,
        subtitle=f"Источник: {p.data_dir.name}",
        headline=p.headline,
        assumptions=p.assumptions,
        notes=p.notes,
        warnings=p.warnings,
        sections=p.sections,
        quality=quality_frame(p.quality),
        charts=p.charts,
        chart_specs=p.chart_specs,
        meta=meta,
    )
    report.insights = p.metrics_payload.get("insights", []) or []
    created = write_reports(report, p.out_dir, [f for f in p.formats if f != "html"])

    if "html" in p.formats:
        dashboard_path = p.out_dir / "dashboard.html"
        html_path = p.out_dir / "report.html"
        full_dashboard_path = p.out_dir / "report.html"
        has_client_sections = any(
            k in p.metrics_payload["sections"] for k in ("portfolio", "funnel", "finance", "comparison")
        )
        if dashboard_path.exists() and not has_client_sections:
            dashboard_path.replace(html_path)
        else:
            write_html(report, html_path)
        # Build comprehensive interactive dashboard
        build_full_dashboard(p.metrics_payload, p.charts, full_dashboard_path, title=p.args.title)
        created["html"] = full_dashboard_path
        if dashboard_path != html_path and dashboard_path.exists():
            created["dashboard"] = dashboard_path

    log(p.args, "")
    log(p.args, "Готово:")
    for name, path in created.items():
        log(p.args, f"  {name:5s} {path}")
    log(p.args, f"  json  {p.out_dir / 'metrics.json'}")
    log(p.args, f"  csv   {p.out_dir / 'metrics.csv'}")
    if p.warnings:
        log(p.args, f"Предупреждений: {len(p.warnings)} (см. metrics.json → warnings)")
