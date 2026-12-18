"""Быстрое профилирование каталога входных данных для AI-агентов (команда inspect)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def inspect_dataset(data_dir: Path, sample_rows: int = 500) -> dict[str, Any]:
    """Профилировать таблицы в каталоге без запуска полного пайплайна.

    Возвращает структурированный словарь: обнаруженные таблицы, колонки, типы,
    валюты, ПДн-флаги, рекомендуемые CLI-флаги и доступные метрики для query.
    """
    from .adapters import client_csv
    from .core import KNOWN_TABLES, _read_table, discover_table_files
    from .pii import scan_pii

    discovered = discover_table_files(data_dir)
    sampled_tables = {}
    tables_info: dict[str, dict[str, Any]] = {}
    unknown_files: list[str] = []

    for table_name, file_path in sorted(discovered.items()):
        if table_name not in KNOWN_TABLES:
            unknown_files.append(file_path.name)
            continue
        try:
            df = _read_table(file_path, nrows=sample_rows)
        except Exception as exc:  # noqa: BLE001
            tables_info[table_name] = {
                "file": file_path.name,
                "size_bytes": file_path.stat().st_size,
                "error": f"{type(exc).__name__}: {exc}",
            }
            continue
        sampled_tables[table_name] = df
        tables_info[table_name] = {
            "file": file_path.name,
            "format": file_path.suffix.lower().lstrip("."),
            "size_bytes": file_path.stat().st_size,
            "sampled_rows": int(len(df)),
            "columns": [str(c) for c in df.columns],
            "dtypes": {str(c): str(dt) for c, dt in df.dtypes.items()},
        }

    normalized_tables, alias_notes = client_csv.normalize(sampled_tables)
    pii_raw = scan_pii(normalized_tables)
    pii_findings = [
        {"table": f.table, "column": f.column, "pii_type": f.pii_type}
        for f in pii_raw
    ]

    currencies: set[str] = set()
    for df in normalized_tables.values():
        if "currency" in df.columns:
            for val in df["currency"].dropna().astype(str).str.strip().str.upper():
                if val:
                    currencies.add(val)

    present = set(normalized_tables.keys())
    recommended_flags: list[str] = []
    if pii_findings:
        recommended_flags.append("--pii-mode=redact")
    if "portfolio" in present:
        port_cols = set(normalized_tables["portfolio"].columns)
        if {"open_date", "client_id"}.issubset(port_cols):
            recommended_flags.append("--cohort")
        if {"account_id", "balance"}.issubset(port_cols):
            recommended_flags.append("--credit-risk")
        if "experiment_group" in port_cols:
            recommended_flags.append("--ab-test")
    if {"insurance_policies", "insurance_claims"} & present:
        recommended_flags.append("--insurance")
    if "pension_portfolio" in present:
        recommended_flags.append("--pension")
    if len(currencies) > 1 and "fx_rates" not in present:
        recommended_flags.append("--profile generic  # или добавьте fx_rates.csv")

    available_metrics: list[str] = []
    if "portfolio" in present:
        available_metrics.extend(["par_30", "par_60", "par_90"])
    if "finance" in present:
        available_metrics.extend(["nim", "cac", "arpu", "ltv_gross", "ltv_cac"])
    if "insurance_policies" in present:
        available_metrics.extend(["written_loss_ratio", "frequency", "severity"])
    if "pension_portfolio" in present:
        available_metrics.extend(["holding_period_return", "tracking_error", "allocation_drift"])

    return {
        "status": "ok",
        "data_dir": str(data_dir),
        "sample_rows": sample_rows,
        "tables_count": len(tables_info),
        "tables": tables_info,
        "unknown_files": unknown_files,
        "alias_notes": alias_notes,
        "currencies": sorted(currencies),
        "multi_currency_warning": len(currencies) > 1 and "fx_rates" not in present,
        "pii_detected": bool(pii_findings),
        "pii_findings": pii_findings,
        "recommended_flags": recommended_flags,
        "available_query_metrics": available_metrics,
    }


def format_inspect_text(profile: dict[str, Any]) -> str:
    """Форматировать результат inspect_dataset для человекочитаемого вывода."""
    lines = [
        f"Каталог: {profile['data_dir']}",
        f"Найдено таблиц: {profile['tables_count']} (сэмпл до {profile['sample_rows']} строк)",
    ]
    for name, info in profile.get("tables", {}).items():
        if "error" in info:
            lines.append(f"  - {name} ({info['file']}): ОШИБКА {info['error']}")
        else:
            lines.append(
                f"  - {name} ({info['file']}, {info['sampled_rows']} стр., "
                f"{len(info['columns'])} кол.): {', '.join(info['columns'][:8])}"
                + ("..." if len(info["columns"]) > 8 else "")
            )
    if profile.get("currencies"):
        lines.append(f"Валюты: {', '.join(profile['currencies'])}")
    if profile.get("pii_detected"):
        pii_str = ", ".join(f"{x['table']}.{x['column']}({x['pii_type']})" for x in profile["pii_findings"])
        lines.append(f"ПДн ОБНАРУЖЕНЫ: {pii_str}")
    else:
        lines.append("ПДн: не обнаружены в сэмпле")
    if profile.get("recommended_flags"):
        lines.append(f"Рекомендуемые флаги: {' '.join(profile['recommended_flags'])}")
    return "\n".join(lines)
