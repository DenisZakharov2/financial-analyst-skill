"""Запуск отчёта: подготовка каталогов и конвейер (ранее в cli.py)."""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config import PipelineConfig

MIN_CHUNKSIZE = 100
MAX_CHUNKSIZE = 2_000_000


def _validate_chunksize(value: int | None, flag: str) -> None:
    """Проверить границы chunksize. Отказ с понятным текстом вместо OOM."""
    if value is None:
        return
    if value < MIN_CHUNKSIZE:
        raise ValueError(
            f"{flag}={value}: слишком мало, минимум {MIN_CHUNKSIZE} строк в чанке."
        )
    if value > MAX_CHUNKSIZE:
        est_mb = value * 1000 / 1024 / 1024
        raise ValueError(
            f"{flag}={value}: слишком много, максимум {MAX_CHUNKSIZE} строк "
            f"(оценка памяти на чанк ≈ {est_mb:.0f} МБ)."
        )


def _emit_error(message: str, code: int, error_code: str, as_json: bool, remediation: str | None = None) -> int:
    import json

    from ..pipeline.utils import json_response

    if as_json:
        payload = {
            "status": "error",
            "exit_code": code,
            "error_code": error_code,
            "message": message,
        }
        if remediation:
            payload["remediation"] = remediation
        print(json.dumps(json_response(payload), ensure_ascii=False), file=sys.stderr)
    else:
        print(message, file=sys.stderr)
    return code


def _prepare_dirs(args: argparse.Namespace) -> tuple[Path, Path, Path, list[str], list[str], int | None, PipelineConfig]:
    """Готовит каталоги вывода: создаёт out и charts, удаляет устаревшие файлы.

    Возвращает: data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, merged_config
    """
    from ..config import PipelineConfig, merge_configs  # noqa: E402
    from .main import build_parser  # noqa: E402

    # Загружаем YAML-конфиг если указан
    yaml_config = None
    if args.config:
        yaml_config = PipelineConfig.from_file(args.config)

    # Подготавливаем словарь CLI-аргументов для мерджа
    cli_dict = vars(args).copy()
    # Path объекты приводим к строкам для сериализации
    for key, value in cli_dict.items():
        if isinstance(value, Path):
            cli_dict[key] = str(value)

    # Мерджим конфиги (F: передаём дефолты парсера для explicit CLI only)
    parser = build_parser()
    parser_defaults = getattr(parser, "_finanalyst_defaults", None)
    config = merge_configs(yaml_config, cli_dict, parser_defaults)

    # Определяем data_dir
    if config.source == "files":
        if not config.data_dir:
            raise ValueError("--data-dir обязателен для source=files")
        data_dir = Path(config.data_dir)
    else:
        # Для postgres data_dir не нужен, но может использоваться для macro_survey из файлов
        data_dir = Path(config.data_dir) if config.data_dir else Path(".")

    out_dir: Path = args.out
    formats = [item.strip().lower() for item in args.format.split(",") if item.strip()]
    chart_formats = [item.strip().lower() for item in args.chart_formats.split(",") if item.strip()]
    out_dir.mkdir(parents=True, exist_ok=True)
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(exist_ok=True)
    for stale_chart in charts_dir.glob("*.png"):
        stale_chart.unlink()
    for stale in ("dashboard.html", "financial_analyst_report.html", "report.html"):
        (out_dir / stale).unlink(missing_ok=True)

    # chunksize: приоритет CLI > config > None
    chunksize = args.chunksize if args.chunksize is not None else config.chunksize
    _validate_chunksize(chunksize, "--chunksize")
    _validate_chunksize(getattr(args, "pg_chunksize", None), "--pg-chunksize")

    return data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config


def run(args: argparse.Namespace) -> int:
    from ..audit import get_audit
    from ..builtin_metrics import registry  # noqa: F401
    from ..pipeline import _Pipeline
    from ..pipeline.stages import (
        _stage_ab_report,
        _stage_ab_test,
        _stage_bi_export,
        _stage_cohort,
        _stage_comparison,
        _stage_credit_risk,
        _stage_currency,
        _stage_finance,
        _stage_funnel,
        _stage_insurance,
        _stage_load,
        _stage_macro,
        _stage_macro_tables,
        _stage_memory_efficient,
        _stage_metrics,
        _stage_migration,
        _stage_pension,
        _stage_plugins,
        _stage_portfolio,
        _stage_quality,
        _stage_regulatory,
        _stage_reports,
        _stage_scenario,
        _stage_segmentation,
        _stage_vintage,
    )
    from ..pipeline.utils import _init_metrics_payload
    from ..visuals import apply_visuals_config
    """Конвейер отчёта: подготовка → загрузка → контроль качества → разделы → отчёты.

    Поддерживает два режима:
    - Старый (по умолчанию): последовательный вызов _stage_* функций через _Pipeline
    - Новый (--use-pipeline-v2): декларативный конвейер через StageContext/StageResult
    """
    data_dir, out_dir, charts_dir, formats, chart_formats, chunksize, config = _prepare_dirs(args)

    # Профиль домена: импортируем пакет профиля, чтобы зарегистрировать его метрики.
    # "generic" — базовый (builtin_metrics уже импортирован выше), остальные — подключаются по требованию.
    profile_key = config.profile or "generic"
    if profile_key != "generic":
        pack_module = f"finanalyst.packs.{profile_key.replace('-', '_')}"
        try:
            importlib.import_module(pack_module)
        except ImportError as exc:
            print(f"Профиль {profile_key!r} не найден: {exc}", file=sys.stderr)
            return 2

    # P1-3: audit log
    audit = get_audit(out_dir)
    audit.log("run_start", source=args.source, pii_mode=args.pii_mode, out_dir=str(out_dir),
              pipeline_version="v2" if args.use_pipeline_v2 else "v1")

    if args.use_pipeline_v2:
        # --- Новый путь v2 ---
        from ..pipeline import StageContext, run_pipeline

        ctx = StageContext(
            tables={},
            config=config,
            out_dir=out_dir,
            charts_dir=charts_dir,
            audit=audit,
        )
        # Сохраняем args в конфиге для доступа в адаптерах
        config.cli_args = vars(args)
        # Визуализация: применить тему/DPI/палитру из конфига
        # Для v2 применяем к контексту через общий механизм позже
        # Запускаем новый конвейер
        run_pipeline(ctx)

        # Финальный аудит
        audit.log("run_end", status="ok")
        audit.close()
        return 0

    # --- Старый путь v1 (полная обратная совместимость) ---
    p = _Pipeline(args=args, data_dir=data_dir, out_dir=out_dir,
                  charts_dir=charts_dir, formats=formats, config=config, chunksize=chunksize,
                  chart_formats=chart_formats)
    # Визуализация: применить тему/DPI/палитру из конфига
    apply_visuals_config(p)
    _stage_load(p)
    _stage_currency(p)
    # Валютный гейт: в strict-режиме blocked — exit 2
    if getattr(p, "currency_blocked", False) and bool(getattr(config, "strict", False)):
        audit.log("run_end", status="blocked", reason=getattr(p.currency_check, "reason", None) if p.currency_check else None)
        audit.close()
        return 2
    loaded = [name for name, df in p.tables.items() if df is not None]
    rows = sum(len(df) for df in p.tables.values() if df is not None)
    audit.log("tables_loaded", tables=loaded, rows=rows)
    _stage_ab_test(p)
    _stage_quality(p)
    if p.quality is None:
        raise ValueError("pipeline quality не инициализирован после _stage_quality")
    p.warnings = list(p.quality.warnings)
    _init_metrics_payload(p)
    _stage_plugins(p)
    _stage_scenario(p)
    _stage_portfolio(p)
    _stage_funnel(p)
    _stage_ab_report(p)
    _stage_segmentation(p)
    _stage_cohort(p)
    _stage_finance(p)
    _stage_macro(p)
    _stage_macro_tables(p)
    _stage_comparison(p)
    _stage_migration(p)
    _stage_vintage(p)
    _stage_credit_risk(p)
    _stage_memory_efficient(p)
    _stage_insurance(p)
    _stage_pension(p)
    _stage_metrics(p)
    _stage_regulatory(p)
    _stage_bi_export(p)
    _stage_reports(p)
    audit.log("run_end", status="ok")
    audit.close()
    return 0
