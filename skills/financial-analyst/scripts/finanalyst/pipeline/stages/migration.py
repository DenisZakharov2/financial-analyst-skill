from __future__ import annotations

from pathlib import Path
import secrets

from ...adapters import client_csv
from ...core import load_tables
from ...migration import migration_matrix
from ...pii import sanitize_tables
from ..pipeline import _Pipeline
from ..utils import headline_row, records


def _stage_migration(p: _Pipeline) -> None:
    """Раздел «Матрица миграции PAR-бакетов» (--migration + --compare-dirs)."""
    if not getattr(p.args, "migration", False):
        return
    if not getattr(p.args, "compare_dirs", None):
        p.warnings.append("Миграция пропущена: нужен флаг --compare-dirs для двух срезов.")
        return
    base_dir = Path(p.args.compare_dirs[0])
    target_dir = Path(p.args.compare_dirs[1])
    tables_base = load_tables(base_dir)
    tables_target = load_tables(target_dir)
    tables_base, _ = client_csv.normalize(tables_base)
    tables_target, _ = client_csv.normalize(tables_target)
    if p.pii_mode != "off":
        shared_secret = secrets.token_hex(32)
        tables_base, _ = sanitize_tables(tables_base, mode=p.pii_mode, secret_key=shared_secret)
        tables_target, _ = sanitize_tables(tables_target, mode=p.pii_mode, secret_key=shared_secret)

    port_base = tables_base.get("portfolio")
    if port_base is None:
        port_base = tables_base.get("accounts")
    port_target = tables_target.get("portfolio")
    if port_target is None:
        port_target = tables_target.get("accounts")

    if port_base is None or port_target is None:
        p.warnings.append("Миграция пропущена: нет таблицы portfolio в одной из выгрузок.")
        return

    matrix = migration_matrix(port_base, port_target, mode=p.args.migration_mode)

    if matrix.empty:
        p.warnings.append("Матрица миграции пуста.")
        return

    # Format for report
    frame = matrix.reset_index().rename(columns={"index": "base_bucket"})
    p.sections.append((
        f"Миграция PAR-бакетов ({p.args.labels[0]} → {p.args.labels[1]})",
        frame,
        f"Режим: {p.args.migration_mode}. Строки = базовый срез, столбцы = целевой срез. Сумма по строке = 100%.",
    ))
    p.metrics_payload["sections"]["migration"] = {
        "matrix": records(frame),
        "mode": p.args.migration_mode,
        "labels": p.args.labels,
        "assumption": "Клиент назначается в худший бакет по его счетам. Сумма по строке = 100%.",
    }
