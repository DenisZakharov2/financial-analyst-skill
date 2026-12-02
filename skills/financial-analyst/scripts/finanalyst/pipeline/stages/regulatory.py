from __future__ import annotations

from datetime import date

from ...regulatory import (
    RegulatoryConfig,
    generate_regulatory_reports,
    save_regulatory_reports,
)
from ..pipeline import _Pipeline
from ..utils import log


def _stage_regulatory(p: _Pipeline) -> None:
    """Регуляторные отчёты: КоФ 101, 102, НБКИ, Базель III Пилар 3."""
    if not getattr(p.args, "regulatory", False):
        return

    log(p.args, "Регуляторная отчётность: генерация...")

    # Проверка реквизитов организации: нет значений по умолчанию, Сбер запрещён
    inn = (getattr(p.args, "org_inn", None) or "").strip()
    bik = (getattr(p.args, "org_bik", None) or "").strip()
    if not inn or not bik:
        raise ValueError("для --regulatory нужны --org-inn и --org-bik; значений по умолчанию нет")
    if inn == "7707083893" or bik == "044525225":
        raise ValueError("эти реквизиты нельзя использовать как пример")

    # Формируем конфиг
    reporting_date = getattr(p.args, "reporting_date", None)
    if reporting_date is None:
        reporting_date = date.today()

    reg_config = RegulatoryConfig(
        org_name=getattr(p.args, "org_name", None),
        org_bik=bik,
        org_inn=inn,
        org_okpo=getattr(p.args, "org_okpo", None),
        reporting_date=reporting_date,
    )

    # Определяем список отчётов
    reg_reports = getattr(p.args, "reg_reports", None)
    if reg_reports is None:
        reg_reports = ["cof_101", "cof_102", "nbki", "basel_pillar3"]

    # Генерируем отчёты
    reports = generate_regulatory_reports(
        tables=p.tables,
        config=reg_config,
        include=reg_reports,
    )

    # Сохраняем
    reg_formats = getattr(p.args, "reg_formats", "json,xlsx").split(",")
    reg_out_dir = p.out_dir / "regulatory"
    saved = save_regulatory_reports(reports, reg_out_dir, formats=reg_formats)

    # Добавляем в metrics_payload
    if "regulatory" not in p.metrics_payload.get("sections", {}):
        p.metrics_payload["sections"]["regulatory"] = {}
    p.metrics_payload["sections"]["regulatory"]["generated"] = list(saved.keys())
    p.metrics_payload["sections"]["regulatory"]["output_dir"] = str(reg_out_dir)

    log(p.args, f"Регуляторные отчёты сохранены в {reg_out_dir}")
    for name, path in saved.items():
        log(p.args, f"  {name}: {path.name}")
