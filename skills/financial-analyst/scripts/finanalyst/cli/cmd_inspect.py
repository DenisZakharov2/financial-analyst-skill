"""Команда inspect: быстрое профилирование каталога данных."""

from __future__ import annotations

import json
from pathlib import Path


def cmd_inspect(args) -> int:
    """Быстрое профилирование каталога данных без запуска полного пайплайна."""
    from ..inspect_cmd import format_inspect_text, inspect_dataset
    from ..pipeline.utils import json_response
    from .cmd_run import _emit_error

    data_dir = Path(args.data_dir)
    if not data_dir.exists() or not data_dir.is_dir():
        return _emit_error(
            f"Каталог не найден: {data_dir}",
            code=2,
            error_code="DATA_DIR_NOT_FOUND",
            as_json=bool(getattr(args, "json", False) or getattr(args, "json_errors", False)),
            remediation="Укажите существующий каталог в --data-dir",
        )
    profile = inspect_dataset(data_dir, sample_rows=args.sample_rows)
    if getattr(args, "json", False):
        print(json.dumps(json_response(profile), ensure_ascii=False, indent=2))
    else:
        print(format_inspect_text(profile))
    return 0
