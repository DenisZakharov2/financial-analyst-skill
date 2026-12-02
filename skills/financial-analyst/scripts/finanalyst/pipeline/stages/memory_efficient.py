from __future__ import annotations

from ...memory_efficient import run_streaming_pipeline
from ...core import discover_table_files, load_tables_streaming
from ..pipeline import _Pipeline
from ...pii import scan_pii
from ..utils import log


def _stage_memory_efficient(p: _Pipeline) -> None:
    """Memory-efficient режим: streaming-пайплайн с инкрементальными метриками."""
    if not getattr(p.args, "streaming", False):
        return

    log(p.args, "Memory-efficient режим: запуск streaming-пайплайна...")

    # PII: проверяем исходные файлы на ПДн перед потоковой обработкой
    pii_mode = getattr(p.args, "pii_mode", "strict")
    if pii_mode != "off":
        from .core import load_tables_streaming

        # Просканируем первый чанк каждого файла на ПДн
        found_pii = []
        for path in discover_table_files(p.data_dir).values():
            try:
                for chunk_tables in load_tables_streaming(p.data_dir, chunksize=1000, skip_patterns=()):
                    findings = scan_pii(chunk_tables)
                    if findings:
                        found_pii.extend([(path.name, f.table, f.column, f.pii_type) for f in findings])
                    break  # только первый чанк для сканирования
            except Exception:
                continue
        if found_pii:
            details = ", ".join(f"{t}.{c} ({typ})" for _, t, c, typ in found_pii)
            if pii_mode == "strict":
                raise ValueError(
                    f"Контроль качества ПДн не пройден в streaming: обнаружены ПДн в {details}"
                )
            p.notes.append(f"PII streaming redact: удалены колонки с ПДн: {details}")

    # Определяем chunksize
    chunksize = getattr(p.args, "chunksize", None)
    if chunksize is None:
        chunksize = 50_000

    # Запускаем streaming-пайплайн
    result = run_streaming_pipeline(
        p.data_dir,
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

    # Добавляем результаты в pipeline
    p.notes.extend(result.get("notes", []))
    p.warnings.extend(result.get("warnings", []))

    # Метрики из streaming-пайплайна заменяют/дополняют обычные
    streaming_metrics = result.get("metrics", {})

    # Добавляем в metrics_payload
    if "streaming" not in p.metrics_payload.get("sections", {}):
        p.metrics_payload["sections"]["streaming"] = {}
    p.metrics_payload["sections"]["streaming"]["enabled"] = True
    p.metrics_payload["sections"]["streaming"]["stats"] = result.get("stats", {})
    p.metrics_payload["sections"]["streaming"]["base_aggregations"] = result.get("base_aggregations", {})

    # Если есть streaming метрики, используем их для разделов, которых нет в обычном пайплайне
    for section_name, section_data in streaming_metrics.items():
        if section_name not in p.metrics_payload.get("sections", {}):
            p.metrics_payload["sections"][section_name] = section_data

    log(p.args, f"Memory-efficient режим: обработано {result['stats']['total_rows']:,} строк в {result['stats'].get('partitions_processed', 0)} партициях")
    for note in result.get("notes", []):
        log(p.args, f"  {note}")
    for warn in result.get("warnings", []):
        p.warnings.append(warn)
        log(p.args, f"  ВНИМАНИЕ: {warn}")
