"""Тесты HMAC-псевдонимизации ПДн (режим --pii-mode=redact).

Проверяют:
- ValueError при отсутствии ключа (минимум 16 символов)
- key_fingerprint попадает в отчёт info
- воспроизводимость псевдонимов при одинаковом ключе
- разные ключи дают разные псевдонимы
- ссылочная целостность ключей связки между таблицами
"""

from __future__ import annotations

import os

import pandas as pd
import pytest

from finanalyst.pii import sanitize_tables, _key_fingerprint


TABLES: dict[str, pd.DataFrame] = {
    "portfolio": pd.DataFrame(
        {
            "account_id": ["A001", "A002", "A003"],
            "client_id": ["C001", "C002", "C001"],
            "balance": [1000.0, 2000.0, 1500.0],
            "fio": ["Иванов", "Петров", "Сидоров"],
            "email": ["a@b.c", "d@e.f", "g@h.i"],
        }
    ),
    "clients": pd.DataFrame(
        {
            "client_id": ["C001", "C002"],
            "registration_date": ["2024-01-01", "2024-02-01"],
            "phone": ["+79000000001", "+79000000002"],
        }
    ),
}

VALID_KEY = "test-key-12345678"  # 18 символов, >= 16


def test_redact_without_key_raises():
    """Режим redact без ключа и без env FINANALYST_PII_KEY — ValueError."""
    old_env = os.environ.pop("FINANALYST_PII_KEY", None)
    old_env2 = os.environ.pop("PII_HMAC_KEY", None)
    try:
        with pytest.raises(ValueError, match="требует HMAC-ключ"):
            sanitize_tables(TABLES, mode="redact", secret_key=None)
    finally:
        if old_env is not None:
            os.environ["FINANALYST_PII_KEY"] = old_env
        if old_env2 is not None:
            os.environ["PII_HMAC_KEY"] = old_env2


def test_redact_with_short_key_raises():
    """Ключ короче 16 символов — ValueError."""
    with pytest.raises(ValueError, match="не менее 16 символов"):
        sanitize_tables(TABLES, mode="redact", secret_key="short")


def test_redact_with_valid_key_returns_fingerprint():
    """При валидном ключе info содержит key_fingerprint, key_ephemeral=False."""
    sanitized, info = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    assert info["mode"] == "redact"
    assert info["key_ephemeral"] is False
    assert info["key_fingerprint"] is not None
    assert info["key_fingerprint"].startswith("sha256:")
    assert len(info["key_fingerprint"]) == 23  # "sha256:" (7) + 16 hex


def test_key_fingerprint_format():
    """_key_fingerprint возвращает sha256:<16 hex символов>."""
    fp = _key_fingerprint(VALID_KEY)
    assert fp.startswith("sha256:")
    hex_part = fp.split(":", 1)[1]
    assert len(hex_part) == 16
    assert all(c in "0123456789abcdef" for c in hex_part)


def test_same_key_reproduces_same_pseudonyms():
    """Один и тот же ключ даёт одинаковые псевдонимы между запусками."""
    s1, _ = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    s2, _ = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    pd.testing.assert_frame_equal(s1["portfolio"], s2["portfolio"])
    pd.testing.assert_frame_equal(s1["clients"], s2["clients"])


def test_different_keys_give_different_pseudonyms():
    """Разные ключи дают разные псевдонимы."""
    s1, _ = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    s2, _ = sanitize_tables(TABLES, mode="redact", secret_key="other-key-123456789")
    assert not s1["portfolio"]["client_id"].equals(s2["portfolio"]["client_id"])
    assert not s1["portfolio"]["account_id"].equals(s2["portfolio"]["account_id"])


def test_referential_integrity_preserved_across_tables():
    """client_id в portfolio и clients псевдонимизируются одинаково (одна таблица ключей связки)."""
    sanitized, _ = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    portfolio_client_ids = set(sanitized["portfolio"]["client_id"])
    clients_client_ids = set(sanitized["clients"]["client_id"])
    # Общие клиенты (C001 есть и в portfolio, и в clients) должны иметь одинаковый псевдоним
    assert portfolio_client_ids & clients_client_ids, "общие client_id должны совпадать после псевдонимизации"


def test_pii_columns_dropped():
    """Прямые ПДн-колонки (fio, email, phone) удаляются."""
    sanitized, info = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    assert "fio" not in sanitized["portfolio"].columns
    assert "email" not in sanitized["portfolio"].columns
    assert "phone" not in sanitized["clients"].columns
    assert info["pii_found"] is True


def test_financial_columns_unchanged():
    """Числовые финансовые поля не изменяются после redact."""
    sanitized, _ = sanitize_tables(TABLES, mode="redact", secret_key=VALID_KEY)
    assert sanitized["portfolio"]["balance"].tolist() == [1000.0, 2000.0, 1500.0]


def test_strict_mode_without_key_passes_when_no_pii():
    """Строгий режим без ключа не падает, если ПДн нет."""
    clean = {
        "portfolio": pd.DataFrame(
            {
                "account_id": ["A001", "A002"],
                "client_id": ["C001", "C002"],
                "balance": [1000.0, 2000.0],
            }
        )
    }
    sanitized, info = sanitize_tables(clean, mode="strict", secret_key=None)
    assert info["mode"] == "strict"


def test_env_var_key_used_when_secret_key_none(monkeypatch):
    """Ключ из переменной окружения FINANALYST_PII_KEY используется."""
    monkeypatch.setenv("FINANALYST_PII_KEY", VALID_KEY)
    sanitized, info = sanitize_tables(TABLES, mode="redact", secret_key=None)
    assert info["key_ephemeral"] is False
    assert info["key_fingerprint"] == _key_fingerprint(VALID_KEY)
