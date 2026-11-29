"""Раздел «Сегментация клиентов» (--segment): RFM + Risk, опционально кластеризация."""

from __future__ import annotations

from ...reporting import column_title
from ...segmentation import segment_clients
from ..pipeline import _Pipeline
from ..utils import headline_row, records



def _segment_report_frame(profiles):
    """Профили сегментов в виде таблицы отчёта."""
    view = profiles.copy()
    view.columns = [column_title(str(column)) for column in view.columns]
    return view


def _stage_segmentation(p: _Pipeline) -> None:
    """Раздел «Сегментация клиентов» (--segment): RFM + Risk, опционально кластеризация."""
    if not getattr(p.args, "segment", False):
        return
    clients_table = p.tables.get("clients")
    portfolio_table = p.tables.get("portfolio")
    if clients_table is None or portfolio_table is None:
        p.warnings.append("Сегментация пропущена: нужны таблицы clients и portfolio.")
        return
    segmentation_result = segment_clients(
        clients_table,
        portfolio_table,
        sales=p.tables.get("sales"),
        enable_clustering=not getattr(p.args, "no_cluster", False),
    )
    if segmentation_result.get("available"):
        p.sections.append(("Клиенты: сегменты RFM + Risk",
                         _segment_report_frame(segmentation_result["profiles"]),
                         segmentation_result["assumption"]))
        p.assumptions.append(segmentation_result["assumption"])
        p.metrics_payload["sections"]["segmentation"] = {
            "profiles": records(segmentation_result["profiles"]),
            "client_assignments": records(segmentation_result["client_assignments"]),
            "optimal_k": segmentation_result["optimal_k"],
            "silhouette_score": segmentation_result["silhouette_score"],
            "assumption": segmentation_result["assumption"],
        }
        top = segmentation_result["profiles"].iloc[0]
        p.headline.append(headline_row(
            f"Крупнейший сегмент: {top['rfm_segment']}",
            top["portfolio_share_pct"], "%", "clients, portfolio"))
    else:
        p.warnings.append(f"Сегментация не рассчитана: {segmentation_result.get('assumption', '')}")
