from __future__ import annotations

import tempfile
from pathlib import Path

from ...core import load_tables, load_tables_streaming
from ...memory_efficient import run_streaming_pipeline
from ...pii import _resolve_hmac_key, sanitize_tables, scan_pii
from ..pipeline import _Pipeline
from ..utils import log


def _stage_memory_efficient(p: _Pipeline) -> None:
    """Memory-efficient режим: streaming-пайплайн с инкрементальными метриками и реальной защитой ПДн."""
    if not getattr(p.args, "streaming", False):
        return

    log(p.args, "Memory-efficient режим: запуск streaming-пайплайна...")

    pii_mode = getattr(p.args, "pii_mode", "strict")
    effective_data_dir: Path = p.data_dir
    temp_ctx: tempfile.TemporaryDirectory | None = None

    try:
        if pii_mode != "off":
            # Однократный проход по первому чанку всех таблиц (O(N), без квадратичного дублирования)
            found_pii: list[tuple[str, str, str]] = []
            for chunk_tables in load_tables_streaming(p.data_dir, chunksize=5000, skip_patterns=()):
                for finding in scan_pii(chunk_tables):
                    item = (finding.table, finding.column, finding.pii_type)
                    if item not in found_pii:
                        found_pii.append(item)
                break

            if found_pii:
                details = ", ".join(f"{t}.{c} ({typ})" for t, c, typ in found_pii)
                if pii_mode == "strict":
                    raise ValueError(
                        f"Контроль качества ПДн не пройден в streaming: обнаружены ПДн в {details}"
                    )
                # Режим redact: реально удаляем ПДн-колонки и псевдонимизируем ключи во временный каталог
                hmac_key = _resolve_hmac_key(pii_mode, getattr(p.args, "pii_hmac_key", None))
                temp_ctx = tempfile.TemporaryDirectory(prefix="finanalyst_streaming_redacted_")
                effective_data_dir = Path(temp_ctx.name)
                raw_tables = load_tables(p.data_dir)
                clean_tables, _ = sanitize_tables(raw_tables, mode="redact", secret_key=hmac_key)
                for table_name, df in clean_tables.items():
                    df.to_csv(effective_data_dir / f"{table_name}.csv", index=False)
                p.notes.append(f"PII streaming redact: удалены колонки с ПДн и псевдонимизированы ключи ({details})")

        chunksize = getattr(p.args, "chunksize", None)
        if chunksize is None:
            chunksize = 50_000

        result = run_streaming_pipeline(
            effective_data_dir,
            chunksize=chunksize,
            n_workers=getattr(p.args, "mem_workers", None),
            use_processes=getattr(p.args, "mem_processes", False),
            partition_by_time=getattr(p.args, "partition_by_time", True),
            partition_by_product=getattr(p.args, "partition_by_product", False),
            enable_credit_risk=getattr(p.args, "credit_risk", False) and not getattr(p.args, "skip_heavy_metrics", False),
            enable_forecast=getattr(p.args, "forecast_h", 0) > 0 and not getattr(p.args, "skip_heavy_metrics", False),
            enable_drivers=getattr(p.args, "drivers", False) and not getattr(p.args, "skip_heavy_metrics", False),
            enable_scenario=getattr(p.args, "scenario_list", None) is not None and not getattr(p.args, "skip_heavy_metrics", False),
        )
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()

    p.notes.extend(result.get("notes", []))
    warnings_list = result.get("warnings", [])
    p.warnings.extend(warnings_list)

    streaming_metrics = result.get("metrics", {})
    if "streaming" not in p.metrics_payload.get("sections", {}):
        p.metrics_payload["sections"]["streaming"] = {}
    p.metrics_payload["sections"]["streaming"]["enabled"] = True
    p.metrics_payload["sections"]["streaming"]["stats"] = result.get("stats", {})
    p.metrics_payload["sections"]["streaming"]["base_aggregations"] = result.get("base_aggregations", {})

    for section_name, section_data in streaming_metrics.items():
        if section_name not in p.metrics_payload.get("sections", {}):
            p.metrics_payload["sections"][section_name] = section_data

    log(
        p.args,
        f"Memory-efficient режим: обработано {result['stats']['total_rows']:,} строк "
        f"в {result['stats'].get('partitions_processed', 0)} партициях",
    )
    for note in result.get("notes", []):
        log(p.args, f"  {note}")
    for warn in warnings_list:
        log(p.args, f"  ВНИМАНИЕ: {warn}")
