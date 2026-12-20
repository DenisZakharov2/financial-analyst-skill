"""Тесты для 2.4: реестр метрик, команды explain и validate."""

from __future__ import annotations

from finanalyst.builtin_metrics import registry
from finanalyst.registry import MetricRegistry, MetricResult

# ---------------------------------------------------------------------------
# MetricRegistry
# ---------------------------------------------------------------------------

def test_registry_register_and_get():
    """Реестр регистрирует и возвращает метрику по metric_id."""
    reg = MetricRegistry()

    @reg.register("test_metric", unit="ratio", formula="x / y", scale=1.0)
    def compute(tables: dict) -> MetricResult:
        return MetricResult("test_metric", 0.5, "50.00%", "ratio", "ok", {})

    entry = reg.get("test_metric")
    assert entry is not None
    func, contract = entry
    assert contract.metric_id == "test_metric"
    assert contract.unit == "ratio"
    assert contract.formula == "x / y"
    assert contract.scale == 1.0


def test_registry_list_sorted():
    """list() возвращает отсортированный список metric_id."""
    reg = MetricRegistry()

    @reg.register("zeta", unit="ratio")
    def z(tables: dict) -> MetricResult:
        return MetricResult("zeta", None, None, "ratio", "insufficient_data", {})

    @reg.register("alpha", unit="ratio")
    def a(tables: dict) -> MetricResult:
        return MetricResult("alpha", None, None, "ratio", "insufficient_data", {})

    assert reg.list() == ["alpha", "zeta"]


def test_registry_has():
    """has() возвращает True/False."""
    reg = MetricRegistry()
    assert not reg.has("nonexistent")

    @reg.register("m1", unit="ratio")
    def m1(tables: dict) -> MetricResult:
        return MetricResult("m1", None, None, "ratio", "insufficient_data", {})

    assert reg.has("m1")


# ---------------------------------------------------------------------------
# Встроенные метрики
# ---------------------------------------------------------------------------

def test_builtin_registry_has_core_metrics():
    """Встроенный реестр содержит все основные метрики."""
    expected = {
        "par_30", "par_60", "par_90", "nim",
        "cac", "arpu", "ltv_gross", "ltv_cac",
        "written_loss_ratio", "frequency", "severity",
        "holding_period_return", "tracking_error", "allocation_drift",
    }
    assert expected.issubset(set(registry.list()))


def test_par_30_contract():
    """Контракт par_30 имеет корректные поля."""
    entry = registry.get("par_30")
    assert entry is not None
    func, contract = entry
    assert contract.metric_id == "par_30"
    assert contract.unit == "ratio"
    assert contract.scale == 1.0
    assert "balance" in contract.source_columns
    assert "dpd" in contract.source_columns
    assert "portfolio" in contract.source_tables


def test_cac_contract_has_currency():
    """Контракт cac имеет валюту RUB."""
    entry = registry.get("cac")
    assert entry is not None
    func, contract = entry
    assert contract.unit == "currency"
    assert contract.currency == "RUB"


# ---------------------------------------------------------------------------
# Метрика через поиск с нормализацией имени
# ---------------------------------------------------------------------------

def test_registry_lookup_exact_name():
    """registry.get() делает точное совпадение metric_id."""
    reg = MetricRegistry()

    @reg.register("my_custom_metric", unit="ratio")
    def mcm(tables: dict) -> MetricResult:
        return MetricResult("my_custom_metric", None, None, "ratio", "insufficient_data", {})

    assert reg.get("my_custom_metric") is not None
    assert reg.get("MyCustomMetric") is None  # точное совпадение, регистр важен


def test_compute_single_metric_normalizes_name():
    """_compute_single_metric нормализует имя: регистр, _, -."""
    from pathlib import Path

    from finanalyst.cli import _compute_single_metric

    SAMPLE_DIR = Path("skills/financial-analyst/assets/sample")
    from finanalyst.core import load_tables
    tables = load_tables(SAMPLE_DIR)

    # Все варианты должны найти par_30
    for variant in ("par_30", "par30", "PAR-30", "Par_30"):
        result = _compute_single_metric(variant, tables)
        assert result is not None, f"Вариант {variant!r} не найден"
        assert result["metric"] == "par_30"
