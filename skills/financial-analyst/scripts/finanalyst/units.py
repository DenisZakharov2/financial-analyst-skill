"""Units and formatting helpers for financial metrics.

This module provides the single source of truth for:
- Formatting metric values for human consumption (formatted field)
- Verifying that explanation.numerator/denominator/scale match the value
"""

from __future__ import annotations


def format_value(value: float | None, unit: str, currency: str | None = None) -> str | None:
    """Format a canonical metric value for human display.

    Args:
        value: The canonical metric value (ratio as 0.1 for 10%, currency in units, etc.)
        unit: One of "ratio", "currency", "count", "months", "days", "times", "bps", "score"
        currency: ISO 4217 currency code for currency units (e.g., "RUB", "USD")

    Returns:
        Formatted string for display, or None if value is None/NaN
    """
    if value is None or (isinstance(value, float) and value != value):  # NaN check
        return None

    if unit == "ratio":
        # 0.1 -> "10.00%"
        return f"{value:.2%}"
    if unit == "currency":
        code = currency or "XXX"
        return f"{value:,.2f} {code}"
    if unit == "times":
        return f"{value:.2f}×"
    if unit == "bps":
        return f"{value:.0f} bps"
    if unit == "months":
        return f"{value:.1f} мес."
    if unit == "days":
        return f"{value:.0f} дн."
    if unit == "count":
        return f"{value:,.0f}"
    if unit == "score":
        return f"{value:.2f}"

    raise ValueError(f"unknown unit {unit}")


def assert_consistent(
    value: float,
    numerator: float | None,
    denominator: float | None,
    scale: float,
) -> None:
    """Verify that value == numerator / denominator * scale within tolerance.

    Args:
        value: The canonical metric value
        numerator: Explanation numerator (can be None)
        denominator: Explanation denominator (can be None or 0)
        scale: Explanation scale factor

    Raises:
        ValueError: If the values don't match within tolerance
    """
    if numerator is None or denominator is None or denominator == 0:
        return

    expected = numerator / denominator * scale
    tol = 1e-6 * max(1.0, abs(value))
    if abs(value - expected) > tol:
        raise ValueError(f"explanation mismatch: value={value} expected={expected}")
