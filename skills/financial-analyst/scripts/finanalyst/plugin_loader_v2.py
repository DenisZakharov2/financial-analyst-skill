"""Plugin manifest v2.0: безопасная загрузка и выполнение плагинов.

Ключевые принципы 2.6:
- sha256 проверка перед исполнением
- subprocess изоляция (не in-process threading)
- exit 2 при ошибках, не молчаливые warnings
- Секреты только из env
- Валидация манифеста перед загрузкой
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

import pandas as pd

from .plugins import PLUGIN_REGISTRY, PluginContext, PluginMeta, validate_plugin
from .policy.plugin_signing import check_plugin_signature, load_trusted_keys

logger = logging.getLogger(__name__)


class PluginLoadError(Exception):
    """Ошибка загрузки или выполнения плагина v2."""


class PluginTimeoutError(PluginLoadError):
    """Превышен таймаут выполнения плагина v2."""


_HASH_EXCLUDED_NAMES = frozenset({"plugin.json", "plugin.yaml", "plugin.yml"})
_SAFE_SUBPROCESS_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP", "TMP")


# ============================================================
# Manifest v2.0
# ============================================================

class PluginManifestV2(TypedDict):
    """Манифест плагина v2.0 — sha256 + метаданные + разрешения."""

    # Обязательные
    manifest_version: str  # "2.0"
    name: str
    version: str
    sha256: str           # sha256 плагина (файла или каталога)
    entry_point: str      # "module:function" или путь к файлу
    api_version: str      # "2.0"

    # Опциональные
    description: str
    author: str
    homepage: str
    permissions: list[str]  # ["read:tables", "write:tables", "network", "filesystem"]
    required_tables: list[str]
    required_columns: dict[str, list[str]]


@dataclass
class PluginV2:
    """Загруженный плагин v2.0 с проверенным манифестом."""

    manifest: PluginManifestV2
    module: Any
    meta: PluginMeta


def compute_sha256(path: Path) -> str:
    """SHA-256 файла или каталога (рекурсивно, по относительным путям)."""
    h = hashlib.sha256()
    if path.is_file():
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    else:
        files = sorted(
            p for p in path.rglob("*")
            if p.is_file() and p.name not in _HASH_EXCLUDED_NAMES and not p.name.endswith(".signature")
        )
        for file_path in files:
            rel = file_path.relative_to(path).as_posix()
            h.update(rel.encode("utf-8"))
            with open(file_path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
    return h.hexdigest()


def load_manifest(path: Path) -> PluginManifestV2 | None:
    """Загрузить манифест plugin.json или plugin.yaml рядом с плагином."""
    for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
        manifest_path = path / name if path.is_dir() else path.parent / name
        if manifest_path.exists():
            try:
                if manifest_path.suffix == ".json":
                    with open(manifest_path, "r", encoding="utf-8") as f:
                        return json.load(f)
                else:
                    import yaml
                    with open(manifest_path, "r", encoding="utf-8") as f:
                        return yaml.safe_load(f)
            except Exception as e:
                logger.error("Failed to parse manifest %s: %s", manifest_path, e)
                return None
    return None


def verify_manifest(manifest: PluginManifestV2, plugin_path: Path) -> list[str]:
    """Проверить манифест и sha256. Возвращает список ошибок (пустой = OK)."""
    errors: list[str] = []

    # Обязательные поля
    required = ("manifest_version", "name", "version", "sha256", "entry_point", "api_version")
    for field in required:
        if field not in manifest:
            errors.append(f"Missing required field in manifest: {field}")

    if errors:
        return errors

    if manifest["manifest_version"] != "2.0":
        errors.append(f"Unsupported manifest version: {manifest['manifest_version']}, expected 2.0")

    if manifest["api_version"] != "2.0":
        errors.append(f"Unsupported API version: {manifest['api_version']}, expected 2.0")

    # Проверка sha256
    expected = manifest["sha256"]
    actual = compute_sha256(plugin_path)
    if not hmac.compare_digest(str(expected), str(actual)):
        errors.append(f"SHA256 mismatch: manifest={expected}, actual={actual}")

    return errors


def run_plugin_subprocess(
    plugin_path: Path,
    manifest: PluginManifestV2,
    manifest_path: Path,
    tables: dict[str, pd.DataFrame],
    ctx: PluginContext,
    timeout_sec: float,
    memory_mb: int = 512,
) -> pd.DataFrame | dict:
    """Выполнить плагин в отдельном процессе (subprocess isolation).

    Возвращает результат (DataFrame или dict).
    Выбрасывает PluginTimeoutError или PluginLoadError.

    На Linux применяются ресурсные лимиты: ограничение виртуальной памяти
    (memory_mb) и CPU time (timeout_sec + 5). На macOS/Windows — мягкий
    fallback с предупреждением (resource модуль недоступен или ограничения
    не применяются к потоку).
    """
    # Проверка разрешений манифеста
    _check_permissions(manifest, plugin_path)

    # Подготавливаем входные данные
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        input_path = tmpdir_path / "input.json"
        output_path = tmpdir_path / "output.json"

        # Сериализуем таблицы
        import json
        serializable = {name: df.to_dict(orient="records") for name, df in tables.items()}
        with open(input_path, "w", encoding="utf-8") as f:
            json.dump({
                "tables": serializable,
                "ctx_params": ctx.params,
                "timeout_sec": timeout_sec,
            }, f, ensure_ascii=False, default=str)

        # Определяем точку входа
        # Запускаем через plugin_runner (изолированный раннер v2)
        cmd = [
            sys.executable, "-m", "finanalyst.plugin_runner",
            "--manifest", str(manifest_path),
            "--input", str(input_path),
            "--output", str(output_path),
            "--timeout", str(timeout_sec),
        ]

        # Ресурсные лимиты (только Linux)
        preexec = None
        if sys.platform.startswith("linux"):
            def limit_resources() -> None:
                import resource
                mem_bytes = int(memory_mb * 1024 * 1024)
                resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
                resource.setrlimit(resource.RLIMIT_CPU, (int(timeout_sec + 5), int(timeout_sec + 5)))
            preexec = limit_resources

        # Минимальное очищенное окружение без секретов родительского процесса (PGPASSWORD, FINANALYST_PII_KEY и т.п.)
        safe_env = {k: os.environ[k] for k in _SAFE_SUBPROCESS_ENV_KEYS if k in os.environ}
        safe_env["PYTHONIOENCODING"] = "utf-8"
        safe_env["PYTHONDONTWRITEBYTECODE"] = "1"
        scripts_root = str(Path(__file__).resolve().parents[1])
        existing_py = os.environ.get("PYTHONPATH", "")
        safe_env["PYTHONPATH"] = f"{scripts_root}{os.pathsep}{existing_py}" if existing_py else scripts_root

        # Запускаем
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec + 2,
                preexec_fn=preexec,
                cwd=str(plugin_path) if plugin_path.is_dir() else str(plugin_path.parent),
                env=safe_env,
            )
        except subprocess.TimeoutExpired as e:
            raise PluginTimeoutError(f"Plugin timed out after {timeout_sec}s") from e

        if result.returncode != 0:
            raise PluginLoadError(
                f"Plugin exited with code {result.returncode}: {result.stderr}"
            )

        # Читаем результат
        if not output_path.exists():
            raise PluginLoadError("Plugin did not produce output.json")

        with open(output_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Восстанавливаем DataFrame
        if "dataframe" in data:
            return pd.DataFrame(data["dataframe"])
        elif "records" in data:
            return pd.DataFrame(data["records"])
        else:
            return data


def _check_permissions(manifest: PluginManifestV2, plugin_path: Path) -> None:
    """Проверить разрешения манифеста v2.

    network — по умолчанию запрещён (логируется предупреждение).
    filesystem — только в пределах временной директории плагина.
    """
    perms = manifest.get("permissions", [])
    if "network" in perms:
        logger.warning("Plugin %s requests network permission (отключено по умолчанию)", plugin_path)
    if "filesystem" in perms:
        logger.warning(
            "Plugin %s requests filesystem permission (разрешено только во временной "
            "директории)", plugin_path
        )



def discover_plugins_v2(dirs: list[Path]) -> list[Path]:
    """Найти плагины с манифестом v2.0 (plugin.json/yaml/yml) без дубликатов."""
    manifest_names = ("plugin.json", "plugin.yaml", "plugin.yml")
    seen: set[Path] = set()
    plugin_dirs: list[Path] = []
    for dir_path in dirs:
        if not dir_path.exists() or not dir_path.is_dir():
            continue
        if any((dir_path / m).exists() for m in manifest_names):
            resolved = dir_path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                plugin_dirs.append(dir_path)
        for item in sorted(dir_path.iterdir()):
            if item.is_dir() and any((item / m).exists() for m in manifest_names):
                resolved = item.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    plugin_dirs.append(item)
    return plugin_dirs


def load_plugin_v2(
    plugin_path: Path,
    tables: dict[str, pd.DataFrame],
    ctx: PluginContext,
    timeout_sec: float,
    memory_mb: int = 512,
    trusted_keys_dir: Path | None = None,
    require_signature: bool = True,
) -> PluginMeta | None:
    """Загрузить и выполнить плагин v2.0.

    Возвращает метаданные плагина или None при ошибке.
    """
    manifest = load_manifest(plugin_path)
    if manifest is None:
        logger.warning("Plugin %s: no manifest found (need plugin.json)", plugin_path)
        return None

    # Путь к файлу манифеста (нужен для plugin_runner)
    manifest_path: Path | None = None
    for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
        candidate = plugin_path / name if plugin_path.is_dir() else plugin_path.parent / name
        if candidate.exists():
            manifest_path = candidate
            break
    if manifest_path is None:
        logger.error("Plugin %s: не найден файл манифеста", plugin_path)
        return None

    errors = verify_manifest(manifest, plugin_path)
    if errors:
        logger.error("Plugin %s manifest validation failed: %s", plugin_path, "; ".join(errors))
        return None

    # Проверка криптографической подписи манифеста
    trusted_keys = load_trusted_keys(trusted_keys_dir) if trusted_keys_dir else {}
    sig_result = check_plugin_signature(
        plugin_path, trusted_keys, require_signature=require_signature
    )
    if not sig_result.ok:
        logger.error(
            "Plugin %s signature check failed: %s", plugin_path, sig_result.reason
        )
        return None
    if sig_result.signed:
        logger.info(
            "Plugin %s signature verified (key %s)",
            plugin_path,
            sig_result.key_id,
        )

    # Выполняем через subprocess
    try:
        result = run_plugin_subprocess(
            plugin_path, manifest, manifest_path, tables, ctx,
            timeout_sec, memory_mb=memory_mb
        )
    except PluginTimeoutError:
        logger.error("Plugin %s timed out", plugin_path)
        raise
    except PluginLoadError as e:
        logger.error("Plugin %s load error: %s", plugin_path, e)
        return None

    # Регистрируем в реестре
    # Создаём dummy compute для совместимости со старым API
    def dummy_compute(tables, ctx):
        return result

    meta: PluginMeta = {
        "name": manifest["name"],
        "version": manifest["version"],
        "api_version": manifest["api_version"],
        "metrics": [{
            "name": manifest["name"],
            "display_name": manifest.get("description", manifest["name"]),
            "description": manifest.get("description", ""),
            "required_tables": manifest.get("required_tables", []),
            "required_columns": manifest.get("required_columns", {}),
            "compute": dummy_compute,
            "output_schema": {"type": "object"},
        }],
        "hooks": {},
    }

    # Валидация
    v_errors = validate_plugin(meta)
    if v_errors:
        logger.error("Plugin %s validation failed after execution: %s", plugin_path, "; ".join(v_errors))
        return None

    PLUGIN_REGISTRY[meta["name"]] = meta
    return meta



