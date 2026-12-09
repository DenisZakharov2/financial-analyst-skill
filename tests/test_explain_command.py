"""Тесты команды explain."""
from finanalyst.explain import explain_metric, list_metrics


def test_list_metrics_not_empty():
    metrics = list_metrics()
    assert len(metrics) >= 20
    assert "par30" in metrics or "par_30" in metrics


def test_explain_par30_contains_formula():
    text = explain_metric("par30")
    assert "DPD" in text or "просроч" in text.lower()
    assert "формул" in text.lower() or "Формула" in text
