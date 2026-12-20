from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from ... import __version__
from ...metrics import build_insights
from ...security_utils import write_csv_safe
from ..pipeline import _Pipeline
from ..utils import flat_values, flatten_metrics, headline_rows, json_ready

logger = logging.getLogger(__name__)


def _hash_file(path: Path) -> str:
    """SHA-256 файла в виде hex-строки."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_dir(data_dir: Path) -> str:
    """SHA-256 по всем файлам в каталоге (рекурсивно, по относительным путям)."""
    h = hashlib.sha256()
    files = sorted(p for p in data_dir.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(data_dir).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(_hash_file(path).encode("utf-8"))
    return h.hexdigest() if files else "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def _config_hash(config) -> str:
    """SHA-256 конфига без секретных полей."""
    d = {}
    for key in ("source", "data_dir", "forecast_horizon", "forecast_band",
                "forecast_model", "strict", "pii_mode", "quality_thresholds",
                "output_formats", "chunksize", "postgres", "presentation", "visuals", "branding"):
        val = getattr(config, key, None)
        if val is not None:
            d[key] = val
    return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()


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

    metrics_text = json.dumps(
        json_ready(p.metrics_payload), ensure_ascii=False, indent=2, allow_nan=False
    )
    (p.out_dir / "metrics.json").write_text(metrics_text, encoding="utf-8")

    # --- run_manifest.json ---
    manifest: dict[str, Any] = {
        "version": __version__,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_files_hash": _hash_dir(p.data_dir) if p.data_dir.exists() else "",
        "config_hash": _config_hash(p.config),
        "metrics_json_hash": hashlib.sha256(metrics_text.encode("utf-8")).hexdigest(),
        "metrics": [],
    }

    # Профиль данных для Data Drift Gate (сравнение с предыдущим прогоном)
    try:
        from ...metrics.drift import capture_data_profile
        manifest["data_profile"] = capture_data_profile(p.tables)
    except Exception:  # noqa: BLE001
        manifest["data_profile"] = {}

    # Собираем metric_id со статусами из sections (формат MetricResult 3.0: секции имеют ключ "metrics")
    for section_name, _, _ in p.sections:
        section = p.metrics_payload.get("sections", {}).get(section_name, {})
        if isinstance(section, dict):
            # Новый формат: список MetricResult под ключом "metrics"
            for metric_entry in section.get("metrics", []):
                if isinstance(metric_entry, dict) and "metric" in metric_entry:
                    manifest["metrics"].append({
                        "metric_id": metric_entry["metric"],
                        "section": section_name,
                        "status": metric_entry.get("status", "ok"),
                    })
            # Старый формат: totals с par*_pct ключами (обратная совместимость)
            totals = section.get("totals", {})
            if totals:
                for key, val in totals.items():
                    if key.endswith("_pct") or key.endswith("_ratio") or key in ("nim", "cac", "arpu", "ltv_gross", "ltv_cac"):
                        metric_id = key.replace("_pct", "").replace("_ratio", "")
                        manifest["metrics"].append({
                            "metric_id": metric_id,
                            "section": section_name,
                            "status": "ok" if val is not None else "insufficient_data",
                        })

    (p.out_dir / "run_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8"
    )

    write_csv_safe(
        pd.DataFrame(metric_rows, columns=["section", "metric", "dimension", "value"]),
        p.out_dir / "metrics.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # --- Data Drift Gate: сравнить с предыдущим run_manifest.json ---
    try:
        from ...metrics.drift import data_drift_gate
        prev_manifest_path = None
        # Ищем самый свежий run_manifest.json в соседних директориях out_dir
        out_parent = p.out_dir.parent
        if out_parent.exists():
            candidates = sorted(
                out_parent.glob("*/run_manifest.json"),
                key=lambda pth: pth.stat().st_mtime,
                reverse=True,
            )
            # Исключаем текущий run_manifest (если уже записан)
            current = p.out_dir / "run_manifest.json"
            candidates = [c for c in candidates if c.resolve() != current.resolve()]
            if candidates:
                prev_manifest_path = candidates[0]
        if prev_manifest_path is not None:
            prev_manifest = json.loads(prev_manifest_path.read_text(encoding="utf-8"))
            drift_result = data_drift_gate(
                p.tables,
                prev_manifest,
                row_change_threshold=getattr(p.args, "drift_row_threshold", 0.20),
                null_change_threshold=getattr(p.args, "drift_null_threshold", 0.10),
            )
            if drift_result["drift_detected"]:
                p.warnings.append(
                    f"DATA DRIFT ({drift_result['drift_level']}): {drift_result['summary'][:200]}"
                )
            p.metrics_payload["data_drift"] = drift_result
    except Exception:  # noqa: BLE001
        logger.debug("Проверка дрейфа данных пропущена из-за ошибки", exc_info=True)
