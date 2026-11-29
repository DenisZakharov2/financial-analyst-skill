from __future__ import annotations

import pandas as pd

from ...metrics import build_insights
from ..pipeline import _Pipeline
from ..utils import flatten_metrics, headline_rows, flat_values, json_ready, records
import json


def _stage_metrics(p: _Pipeline) -> None:
    """Плоские метрики: metrics.json и metrics.csv для сверки значений."""
    # metrics.csv — плоский список чисел для сверки: разделы, ключевые
    # показатели (raw, а не отформатированная строка) и юнит-экономика.
    metric_rows = flatten_metrics(p.sections)
    metric_rows += headline_rows(p.headline)
    metric_rows += flat_values("Юнит-экономика", p.unit)
    p.metrics_payload["metrics"] = metric_rows
    p.metrics_payload["headline"] = p.headline
    p.metrics_payload["notes"] = p.notes
    p.metrics_payload["insights"] = build_insights(p.metrics_payload["sections"])
    (p.out_dir / "metrics.json").write_text(
        json.dumps(json_ready(p.metrics_payload), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8"
    )
    pd.DataFrame(metric_rows, columns=["section", "metric", "dimension", "value"]).to_csv(
        p.out_dir / "metrics.csv", index=False, encoding="utf-8-sig"
    )
