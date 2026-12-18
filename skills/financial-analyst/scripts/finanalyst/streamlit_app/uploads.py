"""Загрузка и проверка файлов данных."""
from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path

import pandas as pd

from finanalyst.core import KNOWN_TABLES, _read_table, discover_table_files

MAX_UPLOAD_MB = 200
"""Лимит размера одного загружаемого файла в UI, МБ."""

MAX_TOTAL_UPLOAD_MB = 512
"""Лимит суммарного размера всех загруженных файлов в UI, МБ."""

ALLOWED_UPLOAD_SUFFIXES = (
    ".csv",
    ".xls", ".xlsx", ".ods",
    ".parquet",
    ".feather", ".ipc",
)
"""Разрешённые расширения загружаемых файлов."""

EXPECTED_COLUMNS = {
    "portfolio": [
        "account_id",
        "client_id",
        "product_code",
        "open_date",
        "close_date",
        "limit_amount",
        "balance",
        "currency",
        "status",
        "dpd",
        "par_bucket",
    ],
    "clients": [
        "client_id",
        "segment",
        "region",
        "acquisition_channel",
        "registration_date",
        "age",
        "gender",
    ],
    "finance": [
        "period",
        "product_code",
        "interest_income",
        "interest_expense",
        "fee_income",
        "funding_cost",
        "opex",
        "reserve_expense",
        "tax",
        "marketing_cost",
    ],
    "products": [
        "product_code",
        "product_type",
        "product_name",
        "interest_rate",
        "tariff",
        "cost_of_funds",
        "reserve_rate",
    ],
    "funnel": [
        "period",
        "stage",
        "count",
        "product_code",
    ],
    "sales": [
        "period",
        "product_code",
        "amount",
        "deals",
        "source",
    ],
}


def validate_uploads(uploaded_files: list) -> list[str]:
    """Проверить загруженные файлы: размер, расширение, имя без путей.

    Возвращает список проблем (пустой список = всё в порядке). Вынесено
    отдельной функцией, чтобы правило можно было проверить тестом без UI.
    """
    problems: list[str] = []
    total_bytes = 0
    for uploaded_file in uploaded_files:
        name = str(getattr(uploaded_file, "name", ""))
        size = int(getattr(uploaded_file, "size", 0) or 0)
        total_bytes += size

        if not name:
            problems.append("Загружен файл без имени — пропущен.")
            continue
        if Path(name).name != name or name in {".", ".."}:
            problems.append(f"{name}: имя файла содержит путь — так нельзя.")
            continue
        if Path(name).suffix.lower() not in ALLOWED_UPLOAD_SUFFIXES:
            allowed = ", ".join(ALLOWED_UPLOAD_SUFFIXES)
            problems.append(
                f"{name}: недопустимый формат (нужен один из {allowed})."
            )
            continue
        if size > MAX_UPLOAD_MB * 1024 * 1024:
            size_mb = size / 1024 / 1024
            problems.append(
                f"{name}: {size_mb:.0f} МБ больше лимита {MAX_UPLOAD_MB} МБ на файл."
            )

    if total_bytes > MAX_TOTAL_UPLOAD_MB * 1024 * 1024:
        total_mb = total_bytes / 1024 / 1024
        problems.append(
            f"Суммарный размер загрузки {total_mb:.0f} МБ больше лимита "
            f"{MAX_TOTAL_UPLOAD_MB} МБ — загрузите данные частями."
        )
    return problems


def save_uploaded_files(uploaded_files: list) -> Path:
    """Сохранить загруженные файлы во временную директорию.

    Перед записью проверяет размеры, форматы и имена файлов: отказ лучше,
    чем молчаливо проглотить 2 ГБ или файл с путём в имени.
    """
    problems = validate_uploads(uploaded_files)
    if problems:
        raise ValueError("; ".join(problems))
    temp_dir = Path(tempfile.mkdtemp(prefix="finanalyst_"))

    def _cleanup() -> None:
        shutil.rmtree(temp_dir, ignore_errors=True)

    atexit.register(_cleanup)
    for uploaded_file in uploaded_files:
        file_path = temp_dir / uploaded_file.name
        with open(file_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
    return temp_dir


def load_data_preview(data_dir: Path, nrows: int = 5) -> dict[str, pd.DataFrame]:
    """Загрузить превью данных (первые строки каждой найденной таблицы).

    Обход каталога и чтение — те же, что в конвейере (``core``): имена
    таблиц нормализуются одинаково, CSV читается с автоопределением
    кодировки и разделителя, остальные форматы — своим движком.
    """
    tables: dict[str, pd.DataFrame] = {}
    for table_name, file_path in discover_table_files(data_dir).items():
        if table_name not in KNOWN_TABLES:
            continue
        try:
            tables[table_name] = _read_table(file_path, nrows=nrows)
        except Exception:  # noqa: BLE001 - превью не должно ронять UI; конвейер сообщит ошибку сам
            continue
    return tables


def validate_table_columns(table_name: str, df: pd.DataFrame) -> tuple[bool, list[str]]:
    """Проверить наличие ожидаемых колонок."""
    if table_name not in EXPECTED_COLUMNS:
        return True, []
    expected = EXPECTED_COLUMNS[table_name]
    missing = [col for col in expected if col not in df.columns]
    return len(missing) == 0, missing
