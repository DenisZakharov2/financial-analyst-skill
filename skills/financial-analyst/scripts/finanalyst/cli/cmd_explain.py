"""Команда explain: печать контракта метрики из реестра."""

from __future__ import annotations

import json
from pathlib import Path


def cmd_explain(args) -> int:
    """Напечатать контракт метрики из реестра (не считая по данным)."""
    from ..explain import explain_metric, explain_metric_json, list_metrics
    from ..pipeline.utils import json_response
    from .cmd_run import _emit_error

    if getattr(args, "list", False):
        metrics_list = list_metrics()
        if args.json:
            print(json.dumps(json_response({"metrics": metrics_list}), ensure_ascii=False, indent=2))
        else:
            print(f"Доступно метрик: {len(metrics_list)}")
            for m in metrics_list:
                print(f"  - {m}")
        return 0

    if not args.metric:
        return _emit_error(
            "--metric обязателен (или используйте --list для списка метрик)",
            code=2,
            error_code="MISSING_METRIC",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
        )

    metrics_data = None
    if getattr(args, "out", None):
        metrics_path = Path(args.out) / "metrics.json"
        if metrics_path.exists():
            metrics_data = json.loads(metrics_path.read_text(encoding="utf-8"))
    elif getattr(args, "data_dir", None):
        # Пробуем найти metrics.json в data_dir или родительском
        for candidate in [Path(args.data_dir) / "metrics.json", Path(args.data_dir).parent / "metrics.json"]:
            if candidate.exists():
                metrics_data = json.loads(candidate.read_text(encoding="utf-8"))
                break

    if args.json:
        result = explain_metric_json(args.metric, metrics_data)
        print(json.dumps(json_response(result), ensure_ascii=False, indent=2))
    else:
        print(explain_metric(args.metric, metrics_data))
    return 0
