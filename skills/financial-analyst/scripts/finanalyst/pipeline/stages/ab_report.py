"""Раздел «Эксперимент»: отчёт по A/B-тесту."""

from __future__ import annotations
import pandas as pd
from ..pipeline import _Pipeline
from ..utils import headline_row, records
import pandas as pd



from ...reporting import fmt_num



def _ab_report_frame(result: dict):
    """Плоская таблица результатов A/B-теста для отчёта."""
    srm = result.get("srm_check", {})
    ci_low, ci_high = (result.get("ci_95") or (None, None))
    rows = [
        {"Показатель": "Метод", "Значение": result.get("test_used", ""), "Ед.": ""},
        {"Показатель": "Клиентов в контроле", "Значение": fmt_num(result.get("n_control"), 0), "Ед.": "чел."},
        {"Показатель": "Клиентов в тесте", "Значение": fmt_num(result.get("n_treatment"), 0), "Ед.": "чел."},
        {"Показатель": "Среднее в контроле", "Значение": fmt_num(result.get("control_mean"), 2), "Ед.": ""},
        {"Показатель": "Среднее в тесте", "Значение": fmt_num(result.get("treatment_mean"), 2), "Ед.": ""},
        {"Показатель": "Абсолютный эффект", "Значение": fmt_num(result.get("absolute_effect"), 2), "Ед.": ""},
        {"Показатель": "Относительный эффект", "Значение": fmt_num(result.get("relative_uplift_pct"), 2), "Ед.": "%"},
        {"Показатель": "Доверительный интервал 95 %",
         "Значение": f"{fmt_num(ci_low, 2)} … {fmt_num(ci_high, 2)}", "Ед.": ""},
        {"Показатель": "p-value", "Значение": fmt_num(result.get("p_value"), 4), "Ед.": ""},
        {"Показатель": "p-value Манна — Уитни",
         "Значение": fmt_num(result.get("mann_whitney_p_value"), 4), "Ед.": ""},
        {"Показатель": "MDE (минимальный значимый эффект)",
         "Значение": fmt_num(result.get("mde_absolute"), 2), "Ед.": ""},
        {"Показатель": "SRM p-value", "Значение": fmt_num(srm.get("p_value"), 6), "Ед.": ""},
        {"Показатель": "SRM пройден", "Значение": "да" if srm.get("srm_ok") else "нет", "Ед.": ""},
        {"Показатель": "Вывод", "Значение": result.get("recommendation_text", ""), "Ед.": ""},
    ]
    import pandas as pd
    return pd.DataFrame(rows)


def _stage_ab_report(p: _Pipeline) -> None:
    """Раздел «Эксперимент»: отчёт по A/B-тесту."""
    ab_result = p.ab_result
    if ab_result is None:
        return
    if ab_result.get("available"):
        p.sections.append(("Эксперимент: A/B-тест", _ab_report_frame(ab_result),
                         ab_result["assumption"]))
        p.assumptions.append(ab_result["assumption"])
        p.metrics_payload["sections"]["ab_test"] = ab_result
        p.headline.append(headline_row(
            "A/B: абсолютный эффект", ab_result.get("absolute_effect"), "",
            f"{p.ab_source_name}.{p.ab_group_col}"))
        p.headline.append(headline_row(
            "A/B: относительный эффект", ab_result.get("relative_uplift_pct"), "%",
            f"{p.ab_source_name}.{p.ab_group_col}"))
    else:
        p.warnings.append(f"A/B-тест не рассчитан: {ab_result.get('assumption', '')}")
