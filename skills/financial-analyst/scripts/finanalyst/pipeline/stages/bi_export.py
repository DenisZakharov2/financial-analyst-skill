from __future__ import annotations

from ...bi_integration import (
    BIExportConfig,
    BigQueryConfig,
    ClickHouseConfig,
    PostgreSQLConfig,
    run_bi_export,
)
from ..pipeline import _Pipeline
from ..utils import log


def _stage_bi_export(p: _Pipeline) -> None:
    """Экспорт метрик в форматы для BI-систем и загрузка в DWH."""
    if not getattr(p.args, "bi_export", False):
        return

    dwh_target = getattr(p.args, "dwh", None)

    if not getattr(p.args, "bi_export", False) and not dwh_target:
        return

    log(p.args, "BI-интеграция: экспорт метрик...")

    # Подготавливаем конфиг BI экспорта
    from pathlib import Path
    bi_config = BIExportConfig(
        output_dir=Path(getattr(p.args, "bi_output_dir", "./bi_export")),
        file_formats=getattr(p.args, "bi_formats", "parquet,csv").split(","),
        compression=getattr(p.args, "bi_compression", "snappy"),
        partition_cols=getattr(p.args, "bi_partition_by", None),
        partition_date=getattr(p.args, "reporting_date", None),
        clean_output_dir=True,
        file_prefix="finanalyst",
    )

    # Подготавливаем DWH конфиг если нужно
    dwh_config = None
    if dwh_target:
        if dwh_target == "clickhouse":
            ch_config = ClickHouseConfig(
                host=getattr(p.args, "ch_host", "localhost"),
                port=getattr(p.args, "ch_port", 8123),
                database=getattr(p.args, "ch_database", "default"),
                user=getattr(p.args, "ch_user", "default"),
                password=getattr(p.args, "ch_password", ""),
            )
            dwh_config = {
                "connector": "clickhouse",
                "config": ch_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }
        elif dwh_target == "postgresql":
            pg_config = PostgreSQLConfig(
                host=getattr(p.args, "dwh_pg_host", "localhost"),
                port=getattr(p.args, "dwh_pg_port", 5432),
                database=getattr(p.args, "dwh_pg_database", "finanalyst"),
                user=getattr(p.args, "dwh_pg_user", "analyst"),
                password=getattr(p.args, "dwh_pg_password", ""),
                schema=getattr(p.args, "dwh_pg_schema", "finanalyst"),
            )
            dwh_config = {
                "connector": "postgresql",
                "config": pg_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }
        elif dwh_target == "bigquery":
            bq_project = getattr(p.args, "bq_project", None)
            bq_dataset = getattr(p.args, "bq_dataset", None)
            if not bq_project or not bq_dataset:
                raise ValueError("Для BigQuery обязательны --bq-project и --bq-dataset")
            bq_config = BigQueryConfig(
                project_id=bq_project,
                dataset_id=bq_dataset,
                location=getattr(p.args, "bq_location", "US"),
                credentials_path=getattr(p.args, "bq_credentials", None),
            )
            dwh_config = {
                "connector": "bigquery",
                "config": bq_config,
                "if_exists": getattr(p.args, "dwh_if_exists", "append"),
            }

    # Запускаем экспорт
    result = run_bi_export(
        metrics_payload=p.metrics_payload,
        output_dir=bi_config.output_dir,
        formats=bi_config.file_formats,
        dwh=dwh_config,
    )

    # Логируем результаты
    log(p.args, f"BI-экспорт в {bi_config.output_dir}:")
    for name, path in result.get("files", {}).items():
        log(p.args, f"  {name}: {path}")

    if dwh_config:
        log(p.args, f"DWH загрузка ({dwh_target}):")
        for table, rows in result.get("dwh", {}).items():
            log(p.args, f"  {table}: {rows} строк")
