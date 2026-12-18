"""Команда validate: проверка каталога метрик и вывод quality JSON."""

from __future__ import annotations

import json


def cmd_validate(args) -> int:
    """Проверить каталог метрик и напечатать quality JSON."""
    from ..builtin_metrics import registry

    metrics = registry.list()
    issues: list[str] = []

    for mid in metrics:
        entry = registry.get(mid)
        if entry is None:
            continue
        func, contract = entry

        # Проверяем обязательные поля контракта
        if not contract.formula:
            issues.append(f"{mid}: пустая formula")
        if not contract.source_tables:
            issues.append(f"{mid}: пустые source_tables")
        if contract.scale == 0:
            issues.append(f"{mid}: scale равен 0")
        if contract.unit not in ("ratio", "currency", "times", "bps", "months", "days", "count", "score"):
            issues.append(f"{mid}: неизвестная единица {contract.unit}")

    quality = {
        "registered_metrics": len(metrics),
        "metrics": metrics,
        "issues": issues,
        "valid": len(issues) == 0,
    }

    if args.json:
        from ..pipeline.utils import json_response
        print(json.dumps(json_response(quality), ensure_ascii=False, indent=2))
    else:
        print(f"Зарегистрировано метрик: {len(metrics)}")
        for mid in metrics:
            print(f"  - {mid}")
        if issues:
            print("Проблемы:")
            for issue in issues:
                print(f"  ⚠ {issue}")
        else:
            print("Все контракты корректны.")
    return 0 if quality["valid"] else 2
