"""Минимальный раннер для плагинов v2 (entry point: python -m finanalyst.plugin_runner).

Используется plugin_loader_v2 для изолированного выполнения плагинов в subprocess.
Читает входные данные из input-файла (переданного как аргумент), выполняет
плагин и пишет результат в output-файл.

Использование:
    python -m finanalyst.plugin_runner --manifest /path/to/plugin.json \
        --input /tmp/input.json --output /tmp/output.json --timeout 30
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import threading
from pathlib import Path

import pandas as pd


def _load_manifest(manifest_path: Path) -> dict:
    if manifest_path.suffix == ".json":
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)
    else:
        import yaml
        with open(manifest_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)


def _resolve_entry(manifest: dict, plugin_path: Path):
    entry_point = manifest.get("entry_point", "")
    module_name = f"finanalyst_plugin_runner_{plugin_path.name}"

    plugin_root = plugin_path.resolve()
    if entry_point.endswith(".py"):
        script_path = (plugin_root / entry_point).resolve()
        if not script_path.is_relative_to(plugin_root):
            raise ValueError(f"Path traversal запрещён в entry_point: {entry_point!r}")
        if not script_path.exists():
            raise FileNotFoundError(f"Файл плагина не найден внутри каталога плагина: {script_path}")
        spec = importlib.util.spec_from_file_location(module_name, script_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Не удалось загрузить модуль {script_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        compute_fn = getattr(module, "compute", None) or getattr(module, "main", None)
    elif ":" in entry_point:
        mod_name, func_name = entry_point.split(":", 1)
        try:
            module = importlib.import_module(mod_name)
        except ImportError:
            spec = importlib.util.spec_from_file_location(
                mod_name, plugin_path / f"{mod_name}.py"
            )
            if spec is None or spec.loader is None:
                raise ImportError(f"Не удалось импортировать модуль {mod_name}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
        compute_fn = getattr(module, func_name, None)
    else:
        raise ValueError(f"Неподдерживаемый entry_point: {entry_point}")

    if compute_fn is None or not callable(compute_fn):
        raise ValueError("В плагине не найдена compute функция")
    return compute_fn


def main() -> int:
    parser = argparse.ArgumentParser(description="Раннер плагинов finanalyst v2")
    parser.add_argument("--manifest", type=Path, required=True,
                        help="Путь к plugin.json или plugin.yaml")
    parser.add_argument("--input", type=Path, required=True,
                        help="Путь к input.json с таблицами и параметрами")
    parser.add_argument("--output", type=Path, required=True,
                        help="Путь для записи output.json с результатом")
    parser.add_argument("--timeout", type=float, default=30.0,
                        help="Таймаут выполнения в секундах")
    args = parser.parse_args()

    manifest_path = args.manifest
    if not manifest_path.exists():
        print(f"Манифест не найден: {manifest_path}", file=sys.stderr)
        return 1

    try:
        manifest = _load_manifest(manifest_path)
    except Exception as e:  # noqa: BLE001
        print(f"Не удалось загрузить манифест: {e}", file=sys.stderr)
        return 1

    plugin_path = manifest_path.parent

    # Читаем входные данные
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Не удалось прочитать input: {e}", file=sys.stderr)
        return 1

    tables_raw = payload.get("tables", {})
    tables: dict[str, pd.DataFrame] = {}
    for name, records in tables_raw.items():
        tables[name] = pd.DataFrame(records)

    # Загружаем плагин
    try:
        compute_fn = _resolve_entry(manifest, plugin_path)
    except Exception as e:  # noqa: BLE001
        print(f"Не удалось загрузить плагин: {e}", file=sys.stderr)
        return 1

    # Контекст плагина
    import logging

    from .plugins import PluginContext
    ctx = PluginContext(
        config=payload.get("config", {}),
        params=payload.get("ctx_params", {}),
        logger=logging.getLogger("finanalyst.plugin_runner"),
        cancel_token=threading.Event(),
    )

    # Выполняем с таймаутом через поток (subprocess уже ограничен по времени)
    result_container: dict[str, object] = {"value": None, "error": None}
    done = threading.Event()

    def target() -> None:
        try:
            result_container["value"] = compute_fn(tables, ctx)
        except Exception as e:  # noqa: BLE001
            result_container["error"] = e
        finally:
            done.set()

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    if not done.wait(timeout=args.timeout):
        print(f"Плагин превысил таймаут {args.timeout}s", file=sys.stderr)
        return 1

    if result_container["error"] is not None:
        print(f"Ошибка выполнения плагина: {result_container['error']}", file=sys.stderr)
        return 1

    result = result_container["value"]

    # Пишем результат
    try:
        if isinstance(result, pd.DataFrame):
            data = {"records": result.to_dict(orient="records")}
        elif isinstance(result, dict):
            data = result
        else:
            data = {"value": result}
        args.output.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError as e:
        print(f"Не удалось записать output: {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
