"""Криптографическая подпись манифестов плагинов (ed25519).

Принцип работы:
- Разработчик плагина подписывает манифест (plugin.json) своим приватным ключом
- Подпись сохраняется в plugin.signature рядом с манифестом
- При загрузке плагина проверяется подпись доверенным публичным ключом
- Без верной подписи плагин не загружается (exit 2 в strict-режиме)

Формат файла подписи: base64(ed25519_sign(sha256(manifest_bytes)))
"""

from __future__ import annotations

import base64
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
    HAS_CRYPTOGRAPHY = True
except ImportError:  # pragma: no cover - cryptography может не быть установлен
    HAS_CRYPTOGRAPHY = False

    class Ed25519PrivateKey:  # type: ignore[no-redef]
        pass

    class Ed25519PublicKey:  # type: ignore[no-redef]
        pass

    class InvalidSignature(Exception):  # type: ignore[no-redef]
        pass


@dataclass(frozen=True)
class PluginSignatureResult:
    ok: bool
    signed: bool  # Есть ли файл подписи
    valid: bool  # Подпись верна
    key_id: str | None  # Идентификатор ключа (первые 16 hex отпечатка)
    reason: str | None  # Причина отказа


def generate_keypair() -> tuple[Ed25519PrivateKey, Ed25519PublicKey]:
    """Сгенерировать новую пару ключей ed25519."""
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("Установите пакет cryptography для работы с подписями плагинов")
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    return private_key, public_key


def private_key_to_pem(private_key: Ed25519PrivateKey, password: bytes | None = None) -> bytes:
    """Сериализовать приватный ключ в PEM (PKCS8)."""
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("cryptography не установлен")
    encryption = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=encryption,
    )


def public_key_to_pem(public_key: Ed25519PublicKey) -> bytes:
    """Сериализовать публичный ключ в PEM (SubjectPublicKeyInfo)."""
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("cryptography не установлен")
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def has_cryptography() -> bool:
    """Проверить доступность библиотеки cryptography."""
    return HAS_CRYPTOGRAPHY


HAS_CRYPTOGRAPHy_check = has_cryptography  # deprecated alias


def public_key_fingerprint(public_key: Ed25519PublicKey) -> str:
    """Короткий отпечаток публичного ключа (первые 16 hex символов sha256)."""
    pem = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return hashlib.sha256(pem).hexdigest()[:16]


def sign_manifest(manifest_bytes: bytes, private_key: Ed25519PrivateKey) -> str:
    """Подписать манифест. Возвращает base64-подпись."""
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("cryptography не установлен")
    digest = hashlib.sha256(manifest_bytes).digest()
    signature = private_key.sign(digest)
    return base64.b64encode(signature).decode("ascii")


def verify_manifest_signature(
    manifest_bytes: bytes,
    signature_b64: str,
    public_key: Ed25519PublicKey,
) -> bool:
    """Проверить подпись манифеста. Возвращает True если подпись верна."""
    if not HAS_CRYPTOGRAPHY:
        return False
    try:
        digest = hashlib.sha256(manifest_bytes).digest()
        signature = base64.b64decode(signature_b64)
        public_key.verify(signature, digest)
        return True
    except (InvalidSignature, ValueError, Exception):
        return False


def load_trusted_keys(keys_dir: Path) -> dict[str, Ed25519PublicKey]:
    """Загрузить доверенные публичные ключи из директории.

    Файлы *.pem в keys_dir — публичные ключи доверенных разработчиков плагинов.
    Возвращает словарь key_id -> public_key.
    """
    keys: dict[str, Ed25519PublicKey] = {}
    if not HAS_CRYPTOGRAPHY or not keys_dir.exists():
        return keys
    for pem_file in sorted(keys_dir.glob("*.pem")):
        try:
            pem_data = pem_file.read_bytes()
            public_key = serialization.load_pem_public_key(pem_data)
            if isinstance(public_key, Ed25519PublicKey):
                key_id = pem_file.stem
                keys[key_id] = public_key
        except Exception as exc:  # pragma: no cover - защита от битых ключей
            logger.warning("Не удалось загрузить ключ %s: %s", pem_file, exc)
    return keys


def check_plugin_signature(
    plugin_path: Path,
    trusted_keys: dict[str, Ed25519PublicKey],
    require_signature: bool = True,
) -> PluginSignatureResult:
    """Проверить криптографическую подпись плагина.

    Args:
        plugin_path: Путь к директории плагина или файлу .py
        trusted_keys: Доверенные публичные ключи
        require_signature: Если True — отсутствие подписи = ошибка

    Returns:
        PluginSignatureResult с результатом проверки.
    """
    if not HAS_CRYPTOGRAPHY:
        if not require_signature:
            return PluginSignatureResult(
                ok=True,
                signed=False,
                valid=False,
                key_id=None,
                reason="Подпись не требуется (cryptography не установлен)",
            )
        return PluginSignatureResult(
            ok=False,
            signed=False,
            valid=False,
            key_id=None,
            reason="cryptography не установлен — подписи плагинов недоступны",
        )

    # Ищем манифест
    manifest_path: Path | None = None
    if plugin_path.is_dir():
        for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
            candidate = plugin_path / name
            if candidate.exists():
                manifest_path = candidate
                break
    else:
        for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
            candidate = plugin_path.parent / name
            if candidate.exists():
                manifest_path = candidate
                break

    if manifest_path is None:
        if require_signature:
            return PluginSignatureResult(
                ok=False,
                signed=False,
                valid=False,
                key_id=None,
                reason="Манифест не найден, подпись невозможна",
            )
        return PluginSignatureResult(
            ok=True,
            signed=False,
            valid=False,
            key_id=None,
            reason="Манифест не найден, подпись не требуется",
        )

    manifest_bytes = manifest_path.read_bytes()

    # Ищем файл подписи
    signature_path = manifest_path.with_suffix(manifest_path.suffix + ".signature")
    if not signature_path.exists():
        # Пробуем plugin.signature рядом с манифестом
        signature_path = manifest_path.parent / (manifest_path.stem + ".signature")

    if not signature_path.exists():
        if require_signature:
            return PluginSignatureResult(
                ok=False,
                signed=False,
                valid=False,
                key_id=None,
                reason="Файл подписи не найден (.signature)",
            )
        return PluginSignatureResult(
            ok=True,
            signed=False,
            valid=False,
            key_id=None,
            reason="Подпись не требуется",
        )

    signature_b64 = signature_path.read_text(encoding="utf-8").strip()

    # Пробуем проверить подпись каждым доверенным ключом
    for key_id, public_key in trusted_keys.items():
        if verify_manifest_signature(manifest_bytes, signature_b64, public_key):
            return PluginSignatureResult(
                ok=True,
                signed=True,
                valid=True,
                key_id=key_id,
                reason=None,
            )

    return PluginSignatureResult(
        ok=False,
        signed=True,
        valid=False,
        key_id=None,
        reason="Подпись не прошла проверку ни одним доверенным ключом",
    )


def sign_plugin_manifest(
    plugin_path: Path,
    private_key: Ed25519PrivateKey,
) -> Path:
    """Подписать манифест плагина приватным ключом и сохранить подпись.

    Возвращает путь к созданному файлу подписи.
    """
    if not HAS_CRYPTOGRAPHY:
        raise RuntimeError("cryptography не установлен")

    # Ищем манифест
    manifest_path: Path | None = None
    if plugin_path.is_dir():
        for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
            candidate = plugin_path / name
            if candidate.exists():
                manifest_path = candidate
                break
    else:
        for name in ("plugin.json", "plugin.yaml", "plugin.yml"):
            candidate = plugin_path.parent / name
            if candidate.exists():
                manifest_path = candidate
                break

    if manifest_path is None:
        raise FileNotFoundError(f"Манифест не найден для {plugin_path}")

    manifest_bytes = manifest_path.read_bytes()
    signature_b64 = sign_manifest(manifest_bytes, private_key)

    signature_path = manifest_path.parent / (manifest_path.stem + ".signature")
    signature_path.write_text(signature_b64, encoding="utf-8")
    return signature_path
