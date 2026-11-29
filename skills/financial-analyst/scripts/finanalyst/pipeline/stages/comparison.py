from __future__ import annotations

import secrets
from pathlib import Path

import pandas as pd

from ...adapters import client_csv
from ...comparison import compare_snapshots
from ...core import load_tables
from ...drivers import par_shift_decomposition, pvm_decomposition
from ...pii import sanitize_tables
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _pvm_input(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame | None, str]:
    """Собрать вход для PVM: объём (число сделок) и выручка по продукту."""
    sales = tables.get("sales")
    if sales is not None and not sales.empty and "amount" in sales.columns:
        segment_col = "product_code" if "product_code" in sales.columns else None
        frame = sales.copy()
        frame["_volume"] = 1.0
        frame["_value"] = pd.to_numeric(frame["amount"], errors="coerce").fillna(0.0)
        if segment_col is None:
            frame["_segment"] = "все продукты"
            segment_col = "_segment"
        grouped = frame.groupby(segment_col, as_index=False).agg(
            volume=("_volume", "sum"), revenue=("_value", "sum")
        )
        return grouped, segment_col
    return None, ""


def _stage_comparison(p: _Pipeline) -> None:
    """Раздел «Сравнение двух выгрузок» (--compare-dirs): схема, Bridge, P&L, PAR."""
    if not getattr(p.args, "compare_dirs", None):
        return
    base_dir = Path(p.args.compare_dirs[0])
    target_dir = Path(p.args.compare_dirs[1])
    label_base, label_target = p.args.labels
    tables_base = load_tables(base_dir)
    tables_target = load_tables(target_dir)
    tables_base, _ = client_csv.normalize(tables_base)
    tables_target, _ = client_csv.normalize(tables_target)
    if p.pii_mode != "off":
        shared_secret = secrets.token_hex(32)
        tables_base, _ = sanitize_tables(tables_base, mode=p.pii_mode, secret_key=shared_secret)
        tables_target, _ = sanitize_tables(tables_target, mode=p.pii_mode, secret_key=shared_secret)
    comparison = compare_snapshots(tables_base, tables_target, label_base, label_target)
    if not comparison.get("available"):
        return
    p.sections.append((f"Сравнение срезов: {label_base} → {label_target}: схема",
                     comparison["schema"]["table_summary"],
                     comparison["assumption"]))
    bridge = comparison["portfolio_bridge"]
    if bridge.get("available"):
        def _pct(value: float | None) -> str:
            return "—" if value is None else f"{float(value):.2f}%"

        p.sections.append(("Сравнение: портфельный Bridge", bridge["bridge_table"],
                         f"Δ портфель: {bridge['balance_delta']:,.2f} ({_pct(bridge['balance_growth_pct'])}), "
                         f"Retention: {_pct(bridge['client_retention_pct'])}, "
                         f"NRR: {_pct(bridge['net_dollar_retention_pct'])}"))
        p.headline.append(headline_row(
            f"Δ Портфель ({label_base}→{label_target})", bridge["balance_delta"], "руб.",
            "portfolio", digits=0
        ))
        p.headline.append(headline_row(
            "Client Retention", bridge["client_retention_pct"], "%",
            "portfolio"
        ))
        p.headline.append(headline_row(
            "Net Dollar Retention", bridge["net_dollar_retention_pct"], "%",
            "portfolio"
        ))
    if not comparison["finance_comparison"].empty:
        p.sections.append(("Сравнение: P&L", comparison["finance_comparison"], ""))

    # --- Факторный разбор отклонений (--drivers) ---
    if getattr(p.args, "drivers", False):
        pvm_base, pvm_segment = _pvm_input(tables_base)
        pvm_target, _ = _pvm_input(tables_target)
        if pvm_base is not None and pvm_target is not None:
            pvm = pvm_decomposition(
                pvm_base, pvm_target,
                segment_col=pvm_segment, volume_col="volume", value_col="revenue",
            )
            if pvm.get("available"):
                effects = pvm["effects"]
                frame = pd.DataFrame([
                    {"Эффект": "Объём", "Вклад": effects["volume_effect"]},
                    {"Эффект": "Продуктовый микс", "Вклад": effects["mix_effect"]},
                    {"Эффект": "Ставка (цена)", "Вклад": effects["rate_effect"]},
                    {"Эффект": "Взаимодействие", "Вклад": effects["interaction_effect"]},
                    {"Эффект": "Итого изменение", "Вклад": pvm["total_delta"]},
                ])
                p.sections.append((f"Факторный разбор PVM ({label_base} → {label_target})",
                                 frame, pvm["assumption"]))
                p.metrics_payload["sections"]["pvm"] = {
                    "effects": pvm["effects"],
                    "total_delta": pvm["total_delta"],
                    "by_segment": records(pvm["by_segment"]),
                    "assumption": pvm["assumption"],
                }
                p.headline.append(headline_row("PVM: вклад объёма", effects["volume_effect"],
                                            "руб.", "sales"))
                p.headline.append(headline_row("PVM: вклад ставки", effects["rate_effect"],
                                            "руб.", "sales"))
        else:
            p.warnings.append("PVM-разбор пропущен: в выгрузках нет таблицы sales с суммой сделки.")

        port_base = tables_base.get("portfolio")
        if port_base is None:
            port_base = tables_base.get("accounts")
        port_target = tables_target.get("portfolio")
        if port_target is None:
            port_target = tables_target.get("accounts")
        if port_base is not None and port_target is not None:
            par_shift = par_shift_decomposition(port_base, port_target)
            if par_shift.get("available"):
                frame = pd.DataFrame([
                    {"Эффект": "Риск внутри продуктов", "Вклад, п.п.": par_shift["within_risk_effect_pp"]},
                    {"Эффект": "Сдвиг структуры портфеля", "Вклад, п.п.": par_shift["structural_mix_effect_pp"]},
                    {"Эффект": "Итого изменение PAR", "Вклад, п.п.": par_shift["delta_par_pp"]},
                ])
                p.sections.append((f"Разложение сдвига PAR ({label_base} → {label_target})",
                                 frame, par_shift["assumption"]))
                p.metrics_payload["sections"]["par_shift"] = {
                    "par_base_pct": par_shift["par_base_pct"],
                    "par_target_pct": par_shift["par_target_pct"],
                    "delta_par_pp": par_shift["delta_par_pp"],
                    "within_risk_effect_pp": par_shift["within_risk_effect_pp"],
                    "structural_mix_effect_pp": par_shift["structural_mix_effect_pp"],
                    "by_segment": records(par_shift["by_segment"]),
                    "assumption": par_shift["assumption"],
                }
                p.headline.append(headline_row("PAR: вклад риска внутри продуктов",
                                            par_shift["within_risk_effect_pp"], "п.п.",
                                            "portfolio.dpd"))

    p.metrics_payload["sections"]["comparison"] = {
        "labels": comparison["labels"],
        "schema": {k: records(v) if hasattr(v, "to_dict") else v
                   for k, v in comparison["schema"].items()},
        "portfolio_bridge": {k: records(v) if hasattr(v, "to_dict") else v
                             for k, v in bridge.items()},
        "finance_comparison": records(comparison["finance_comparison"]),
        "assumption": comparison["assumption"],
    }
