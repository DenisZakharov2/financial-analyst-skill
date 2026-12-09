"""Тесты контраста палитры презентации (WCAG 2.x).

Проверяют:
- три цвета основного текста проходят порог 4.5:1 на белом
- акцентные цвета для текста не годятся и заменены текстовыми вариантами
- отчёт palette_issues перечисляет негодные цвета
"""

from __future__ import annotations

import pytest
from finanalyst.deck import (
    TEXT_SAFE_COLORS,
    audit_palette,
    contrast_ratio,
    palette_issues,
    parse_hex,
)

TEXT_COLORS = {
    "primary": "#1F2937",
    "secondary": "#374151",
    "muted": "#6B7280",
}

ACCENT_COLORS = {
    "positive": "#10B981",
    "negative": "#EF4444",
    "warning": "#F59E0B",
    "data": "#3B82F6",
}


class TestContrast:
    def test_text_colors_pass_aa(self):
        for role, value in TEXT_COLORS.items():
            assert contrast_ratio(value, "#FFFFFF") >= 4.5, role

    def test_accent_colors_fail_for_text(self):
        for role, value in ACCENT_COLORS.items():
            assert contrast_ratio(value, "#FFFFFF") < 4.5, role

    def test_text_safe_variants_pass_aa(self):
        for role, value in TEXT_SAFE_COLORS.items():
            assert contrast_ratio(value, "#FFFFFF") >= 4.5, role

    def test_audit_palette_shape(self):
        rows = audit_palette(TEXT_COLORS)
        assert {row["role"] for row in rows} == set(TEXT_COLORS)
        assert all(row["aa_text"] for row in rows)
        assert all(row["ratio"] >= 4.5 for row in rows)

    def test_palette_issues_lists_bad_colors(self):
        issues = palette_issues(ACCENT_COLORS)
        assert len(issues) == len(ACCENT_COLORS)
        assert all(item.startswith("ERROR") for item in issues)

    def test_palette_issues_empty_for_good_colors(self):
        assert palette_issues(TEXT_COLORS) == []

    def test_parse_hex_variants(self):
        assert parse_hex("#1F2937") == (31, 41, 55)
        assert parse_hex("1f2937") == (31, 41, 55)
        assert parse_hex("#fff") == (255, 255, 255)

    def test_parse_hex_rejects_garbage(self):
        with pytest.raises(ValueError):
            parse_hex("#ZZZ")
