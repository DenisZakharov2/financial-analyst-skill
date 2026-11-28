"""Дedicated unit-тесты для finanalyst.streamlit_app (Streamlit UI v2.2.0).

Проверяют, что модуль импортируется, функции страниц существуют,
и точка входа main() доступна. Не запускают сам Streamlit (нет браузера).
Пропускаются, если streamlit не установлен (опциональная зависимость).
"""

from __future__ import annotations

import pytest

streamlit = pytest.importorskip("streamlit", reason="streamlit не установлен (опциональная зависимость)")

import finanalyst.streamlit_app as app


def test_streamlit_module_imports():
    """Модуль streamlit_app импортируется без ошибок."""
    assert app is not None


def test_streamlit_has_main():
    """Точка входа main()存在."""
    assert hasattr(app, "main")
    assert callable(app.main)


def test_streamlit_page_functions_exist():
    """Все 7 функций страниц определены в модуле."""
    expected_pages = [
        "page_upload",
        "page_config",
        "page_run",
        "page_results",
        "page_scenarios",
        "page_charts",
        "page_reports",
    ]
    for name in expected_pages:
        assert hasattr(app, name), f"Отсутствует функция страницы: {name}"
        assert callable(getattr(app, name)), f"{name} не вызываемая"
