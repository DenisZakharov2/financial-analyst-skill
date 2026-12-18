"""Детекция персональных данных (ПДн) и сквозная HMAC-псевдонимизация ключей.

Модуль предназначен для пакета `finanalyst` (skills/financial-analyst/scripts/finanalyst/pii.py).
Не изменяет числовые финансовые показатели (balance, amount, interest_income и др.)
и сохраняет ссылочную целостность внешних ключей (client_id, account_id, application_id)
между всеми таблицами выгрузки.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import re
import secrets
from dataclasses import dataclass

import numpy as np
import pandas as pd

PII_COLUMN_NAMES: frozenset[str] = frozenset(
    {
        "fio",
        "full_name",
        "client_name",
        "first_name",
        "last_name",
        "middle_name",
        "patronymic",
        "passport",
        "passport_number",
        "passport_series",
        "snils",
        "inn",
        "phone",
        "phone_number",
        "mobile",
        "email",
        "e_mail",
        "card_number",
        "pan",
        "address",
        "home_address",
        "birth_date",
        "dob",
    }
)

JOIN_KEY_COLUMNS: frozenset[str] = frozenset(
    {
        "client_id",
        "customer_id",
        "account_id",
        "application_id",
        "deal_id",
        "event_id",
        "transaction_id",
        "txn_id",
        "manager_id",
        "campaign_id",
    }
)

SAFE_CODE_COLUMNS: frozenset[str] = frozenset(
    {
        "product_code",
        "product_name",
        "product_type",
        "industry",
        "indicator",
        "segment",
        "region",
        "acquisition_channel",
        "channel",
        "stage",
        "funnel_stage",
        "status",
        "result",
        "currency",
        "par_bucket",
        "gender",
        "period",
        "open_date",
        "close_date",
        "registration_date",
        "application_date",
        "stage_date",
        "event_date",
    }
)

# Суммовые финансовые поля — это метрики, а не ПДн. scan_pii не должен
# пропускать их через conten-based проверки (карта/ИНН/СНИЛС): случайное
# совпадение контрольной суммы не должно приводить к удалению колонки и
# искажению суммы. Дефект C2 аудитора: ПДн-контроль не должен портить финансы.
FINANCIAL_AMOUNT_COLUMNS: frozenset[str] = frozenset(
    {
        "balance",
        "amount",
        "interest_income",
        "interest_expense",
        "funding_cost",
        "premium",
        "claim_amount",
        "revenue",
        "cost",
        "price",
        "total",
        "notional",
        "principal",
        "exposure",
        "limit",
    }
)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RU_RE = re.compile(
    r"^(?:\+7|7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}$"
)
FIO_RU_RE = re.compile(
    r"^[А-ЯЁ][а-яёА-ЯЁ]+(?:-[А-ЯЁ][а-яёА-ЯЁ]+)?\s+"
    r"[А-ЯЁ][а-яёА-ЯЁ]+\s+"
    r"[А-ЯЁ][а-яёА-ЯЁ]+$"
)
DIGITS_ONLY_RE = re.compile(r"\D+")

# Пороги детекции ПДн по содержимому колонки (доля совпадений в выборке).
PII_CONTENT_THRESHOLD = 0.05
FIO_CONTENT_THRESHOLD = 0.10
SNILS_CONTENT_THRESHOLD = 0.10
CHECKSUM_CONTENT_THRESHOLD = 0.25


def _pii_threshold(sample_size: int) -> int:
    """Порог для колонок с надёжным признаком (email, телефон).

    Совпадение шаблона почти не бывает случайным, поэтому достаточно 5 %
    выборки; на маленькой выборке хватает одного совпадения, на большой
    порог ограничен тремя строками.
    """
    if sample_size <= 0:
        return 1
    return max(1, min(3, int(PII_CONTENT_THRESHOLD * sample_size)))


def _fio_threshold(sample_size: int) -> int:
    """Порог для ФИО: сигнал слабее (три слова могут быть техническим кодом)."""
    if sample_size <= 0:
        return 2
    return max(2, int(FIO_CONTENT_THRESHOLD * sample_size))


def _snils_threshold(sample_size: int) -> int:
    """Порог для СНИЛС: контрольное число проходит примерно 1 % случайных номеров."""
    if sample_size <= 0:
        return 2
    return max(2, min(3, int(SNILS_CONTENT_THRESHOLD * sample_size)))


def _checksum_threshold(sample_size: int) -> int:
    """Порог для карт по Луну и ИНН.

    Контрольные разряды проходят около 10 % случайных чисел, поэтому порог
    5 % здесь давал бы ложные срабатывания на технических идентификаторах
    (16-значные номера операций, 10-значные номера договоров) — колонка была
    бы молча удалена при обезличивании. Порог 25 % надёжно отделяет настоящие
    карты и ИНН от случайно подходящих номеров.
    """
    if sample_size <= 0:
        return 3
    return max(3, math.ceil(CHECKSUM_CONTENT_THRESHOLD * sample_size))


@dataclass(frozen=True)
class PIIFinding:
    """Запись об обнаруженном признаке ПДн без сохранения сырых персональных значений."""

    table: str
    column: str
    pii_type: str
    matched_rows: int
    action: str  # "blocked" | "dropped" | "hmac_pseudonymized"

    def to_dict(self) -> dict[str, str | int]:
        return {
            "table": self.table,
            "column": self.column,
            "pii_type": self.pii_type,
            "matched_rows": int(self.matched_rows),
            "action": self.action,
        }


def is_valid_inn(value: str) -> bool:
    """Проверка ИНН физлица (12 цифр) или юрлица (10 цифр) по контрольным разрядам ФНС."""
    digits = DIGITS_ONLY_RE.sub("", value)
    if len(digits) == 10:
        weights = (2, 4, 10, 3, 5, 9, 4, 6, 8)
        checksum = sum(int(d) * w for d, w in zip(digits[:9], weights)) % 11 % 10
        return checksum == int(digits[9]) and digits != "0000000000"
    if len(digits) == 12:
        w1 = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        w2 = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        c1 = sum(int(d) * w for d, w in zip(digits[:10], w1)) % 11 % 10
        c2 = sum(int(d) * w for d, w in zip(digits[:11], w2)) % 11 % 10
        return c1 == int(digits[10]) and c2 == int(digits[11]) and digits != "000000000000"
    return False


def is_valid_snils(value: str) -> bool:
    """Проверка 11-значного СНИЛС по контрольному числу ПФР/СФР.

    Дополнительно проверяется правило СФР: в первых девяти разрядах номера
    не может быть трёх одинаковых цифр подряд (``111-111-111``). Без этой
    проверки технические 11-значные идентификаторы с корректной контрольной
    суммой проходили бы как СНИЛС.
    """
    digits = DIGITS_ONLY_RE.sub("", value)
    if len(digits) != 11 or digits[:9] <= "001001998":
        return False
    if re.search(r"(\d)\1\1", digits[:9]):
        return False
    total = sum(int(digits[i]) * (9 - i) for i in range(9))
    if total < 100:
        check = total
    elif total in (100, 101):
        check = 0
    else:
        check = total % 101
        if check == 100:
            check = 0
    return check == int(digits[9:11])


def is_valid_luhn_card(value: str) -> bool:
    """Проверка 16-значного номера банковской карты по алгоритму Луна."""
    digits = DIGITS_ONLY_RE.sub("", value)
    if len(digits) != 16 or len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def _detect_series_pii_type(series: pd.Series, col_name: str) -> tuple[str | None, int]:
    """Определить тип ПДн в колонке по имени и содержимому строковых значений."""
    norm_col = col_name.strip().lower()
    non_null = series.dropna().astype(str).str.strip()
    non_null = non_null[non_null != ""]
    if non_null.empty:
        if norm_col in PII_COLUMN_NAMES:
            return f"column_name:{norm_col}", 0
        return None, 0

    if norm_col in PII_COLUMN_NAMES:
        return f"column_name:{norm_col}", int(len(non_null))

    # Суммовые финансовые поля — метрики, а не ПДн. Контрольные суммы
    # (карта/ИНН/СНИЛС) случайно совпадают с частями дробных значений баланса,
    # иначе колонка метрики будет удалена и сумма искажена (дефект C2).
    if norm_col in FINANCIAL_AMOUNT_COLUMNS:
        return None, 0

    # «Безопасное» имя колонки не отменяет сканирование значений.
    # Колонка region, заполненная email, должна быть найдена.
    # Но для таких колонок пропускаем проверки с высоким ложноположительным
    # срабатыванием (ФИО на названиях продуктов и т.п.).
    is_safe_col = norm_col in SAFE_CODE_COLUMNS

    # Сэмпл до 500 значений по всей колонке, а не только голова и хвост:
    # блок ПДн в середине таблицы тоже должен находиться. Сэмпл детерминирован
    # (random_state=0), чтобы повторный прогон давал тот же вердикт.
    sample = non_null
    if len(sample) > 500:
        sample = non_null.sample(500, random_state=0)
    # Порог по содержимому: прежние 30 % (50 % для ИНН) пропускали колонки,
    # где ПДн заполнены у 5–20 % клиентов. Для email и телефона (надёжный
    # шаблон) достаточно 5 % выборки; для ФИО, СНИЛС, карт и ИНН пороги выше —
    # см. функции _pii_threshold, _fio_threshold, _snils_threshold,
    # _checksum_threshold.
    email_hits = int(sum(bool(EMAIL_RE.match(x)) for x in sample))
    if email_hits >= _pii_threshold(len(sample)):
        return "email", email_hits

    phone_hits = int(sum(bool(PHONE_RU_RE.match(x)) for x in sample))
    if phone_hits >= _pii_threshold(len(sample)):
        return "phone_ru", phone_hits

    # ФИО: сигнал слабее (два слова могут быть техническим кодом), поэтому порог
    # выше — 10 % совпадений в выборке.
    if not is_safe_col:
        fio_hits = int(sum(bool(FIO_RU_RE.match(x)) for x in sample))
        if fio_hits >= _fio_threshold(len(sample)):
            return "fio_ru", fio_hits

    card_hits = int(sum(is_valid_luhn_card(x) for x in sample))
    if card_hits >= _checksum_threshold(len(sample)):
        return "bank_card_luhn", card_hits

    snils_hits = int(sum(is_valid_snils(x) for x in sample))
    if snils_hits >= _snils_threshold(len(sample)):
        return "snils_checksum", snils_hits

    inn_hits = int(sum(is_valid_inn(x) for x in sample))
    if inn_hits >= _checksum_threshold(len(sample)):
        return "inn_checksum", inn_hits

    return None, 0


def scan_pii(tables: dict[str, pd.DataFrame]) -> list[PIIFinding]:
    """Просканировать все таблицы на наличие колонок с прямыми ПДн."""
    findings: list[PIIFinding] = []
    for table_name, df in tables.items():
        if df is None or df.empty:
            continue
        for col in df.columns:
            pii_type, matched = _detect_series_pii_type(df[col], str(col))
            if pii_type is not None:
                findings.append(
                    PIIFinding(
                        table=table_name,
                        column=str(col),
                        pii_type=pii_type,
                        matched_rows=matched,
                        action="detected",
                    )
                )
    return findings


def _id_text(value: object) -> str:
    """Одинаковый текст идентификатора для int 1 и float 1.0."""
    if isinstance(value, bool):
        return str(value).strip()
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        return str(int(value))
    text = str(value).strip()
    if re.fullmatch(r"-?\d+\.0+", text):
        return text.split(".", 1)[0]
    return text


def _hmac_token(value: object, key_bytes: bytes, column: str) -> object:
    """Детерминированный HMAC-токен для идентификатора.

    Колонка входит в сообщение, чтобы client_id=1 и account_id=1 давали
    разные токены. Пустые/NaN значения не меняются.
    """
    if pd.isna(value):
        return value
    raw = _id_text(value)
    if not raw:
        return value
    msg = column.encode("utf-8") + b"\x1f" + raw.encode("utf-8")
    digest = hmac.new(key_bytes, msg, hashlib.sha256).hexdigest()
    return "ID-" + digest


def _key_fingerprint(key: str) -> str:
    """Короткий отпечаток ключа для отчёта (не само значение ключа)."""
    import hashlib

    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def sanitize_tables(
    tables: dict[str, pd.DataFrame],
    mode: str = "strict",
    secret_key: str | None = None,
    pseudonymize_keys: bool = True,
) -> tuple[dict[str, pd.DataFrame], dict]:
    """Проверить и обезличить таблицы без искажения финансовых показателей.

    Режимы (`mode`):
    - `strict`: при обнаружении прямых ПДн выбрасывает `ValueError` (для Quality Gate fail).
    - `redact`: удаляет колонки с прямыми ПДн и псевдонимизирует `JOIN_KEY_COLUMNS`
      единым ключом HMAC-SHA256 во всех таблицах (внешние ключи полностью сохраняются).
    - `off`: возвращает таблицы без изменений.
    """
    if mode not in ("strict", "redact", "off"):
        raise ValueError(f"Неизвестный режим обезличивания: {mode}")

    if mode == "off":
        return tables, {
            "mode": "off",
            "pii_found": False,
            "findings": [],
            "pseudonymized_columns": [],
            "assumption": "Проверка и обезличивание ПДн отключены (--pii-mode=off).",
        }

    findings = scan_pii(tables)
    if mode == "strict" and findings:
        details = ", ".join(f"{f.table}.{f.column} ({f.pii_type})" for f in findings)
        raise ValueError(
            f"Контроль качества ПДн не пройден (pii_columns_absent): обнаружены ПДн в {details}"
        )

    key_fingerprint: str | None = None
    if mode == "redact":
        raw_key = secret_key or os.environ.get("FINANALYST_PII_KEY") or os.environ.get("PII_HMAC_KEY")
        if not raw_key or len(raw_key) < 16:
            raise ValueError(
                "Режим pii_mode=redact требует HMAC-ключ длиной не менее 16 символов. "
                "Передайте --pii-hmac-key или установите переменную окружения FINANALYST_PII_KEY. "
                "Рекомендуется: openssl rand -hex 32"
            )
        key_bytes = raw_key.encode("utf-8")
        key_fingerprint = _key_fingerprint(raw_key)
    else:
        raw_key = secret_key or os.environ.get("FINANALYST_PII_KEY") or secrets.token_hex(32)
        key_bytes = raw_key.encode("utf-8")
        key_fingerprint = _key_fingerprint(raw_key) if secret_key else None

    key_ephemeral = mode == "redact" and secret_key is None and not os.environ.get("FINANALYST_PII_KEY") and not os.environ.get("PII_HMAC_KEY")

    sanitized: dict[str, pd.DataFrame] = {}
    applied_findings: list[PIIFinding] = []
    pseudonymized_cols: list[str] = []

    pii_by_table: dict[str, set[str]] = {}
    for item in findings:
        pii_by_table.setdefault(item.table, set()).add(item.column)
        applied_findings.append(
            PIIFinding(
                table=item.table,
                column=item.column,
                pii_type=item.pii_type,
                matched_rows=item.matched_rows,
                action="dropped",
            )
        )

    for table_name, df in tables.items():
        if df is None:
            sanitized[table_name] = df
            continue
        out_df = df.copy()
        drop_cols = [c for c in out_df.columns if str(c) in pii_by_table.get(table_name, set())]
        if drop_cols:
            out_df = out_df.drop(columns=drop_cols)

        if mode == "redact" and pseudonymize_keys:
            for col in out_df.columns:
                norm_col = str(col).strip().lower()
                if norm_col in JOIN_KEY_COLUMNS:
                    out_df[col] = [_hmac_token(v, key_bytes, norm_col) for v in out_df[col]]
                    pseudonymized_cols.append(f"{table_name}.{col}")

        sanitized[table_name] = out_df

    return sanitized, {
        "mode": mode,
        "pii_found": bool(findings),
        "findings": [f.to_dict() for f in applied_findings],
        "pseudonymized_columns": sorted(set(pseudonymized_cols)),
        "key_ephemeral": key_ephemeral,
        "key_fingerprint": key_fingerprint,
        "assumption": (
            "Прямые ПДн удалены на уровне колонок, идентификаторы заменены сквозным HMAC-SHA256 "
            "(16 hex-символов). "
            + (
                "Ключ сгенерирован на один запуск: без FINANALYST_PII_KEY псевдонимы не воспроизводятся. "
                if key_ephemeral else ""
            )
            + "Числовые финансовые поля не изменялись."
            if mode == "redact"
            else "Входной контроль ПДн пройден: запрещённые колонки отсутствуют."
        ),
    }


def _resolve_hmac_key(mode: str, cli_key: str | None) -> str | None:
    """Разрешить HMAC-ключ для режима redact.

    Приоритет: FINANALYST_PII_KEY > PII_HMAC_KEY > CLI-флаг (deprecated).
    Для strict/off ключ не нужен — возвращает None.
    """
    import os
    import warnings

    if mode != "redact":
        return None

    env_key = os.environ.get("FINANALYST_PII_KEY") or os.environ.get("PII_HMAC_KEY")
    if env_key:
        if len(env_key) < 16:
            raise ValueError(
                "FINANALYST_PII_KEY / PII_HMAC_KEY короче 16 символов, минимум 16"
            )
        return env_key

    if cli_key:
        warnings.warn(
            "--pii-hmac-key устарел: используйте переменную окружения FINANALYST_PII_KEY "
            "(или PII_HMAC_KEY). CLI-флаг будет удалён в v3.7.0.",
            DeprecationWarning,
            stacklevel=2,
        )
        if len(cli_key) < 16:
            raise ValueError(
                "--pii-hmac-key короче 16 символов, минимум 16"
            )
        return cli_key

    raise ValueError(
        "pii-mode=redact требует FINANALYST_PII_KEY или PII_HMAC_KEY, минимум 16 символов"
    )
