"""Контроль качества входных данных и проверки A/B-теста (SRM, пересечение групп)."""

from __future__ import annotations

from ...core import assert_no_blocking_failures, validate_inputs
from ..pipeline import _Pipeline
from ..utils import headline_row, records, log



def _stage_quality(p: _Pipeline) -> None:
    """Контроль качества входных данных и проверки A/B-теста (SRM, пересечение групп)."""
    quality = validate_inputs(p.tables)
    if p.ab_result is not None and p.ab_result.get("available"):
        srm = p.ab_result.get("srm_check", {})
        srm_ok = bool(srm.get("srm_ok"))
        overlap = int(p.ab_result.get("assignment_overlap_clients", 0))
        if srm_ok:
            srm_detail = f"SRM пройден: p={srm.get('p_value')}"
        elif srm.get("status") == "unavailable":
            srm_detail = f"SRM не проверен: {srm.get('assumption', '')}"
        else:
            srm_detail = f"Нарушен SRM: p={srm.get('p_value')} < 0.001 — результат теста недействителен"
        quality.add("ab_srm_check", srm_ok, srm_detail)
        quality.add(
            "ab_assignment_overlap",
            overlap == 0,
            (f"Клиентов в обеих группах: {overlap} — такие единицы исключены, "
             "результат теста помечен недействительным"
             if overlap else "Каждый клиент принадлежит одной группе"),
        )
    p.quality = quality
    log(p.args, f"Контроль качества: {len(quality.checks)} проверок, "
              f"{len(quality.failed)} fail, {len(quality.warned)} warn")
    for check in quality.failed + quality.warned:
        log(p.args, f"  [{check.status}] {check.check_id}: {check.detail}")

    if p.args.strict:
        assert_no_blocking_failures(quality)
