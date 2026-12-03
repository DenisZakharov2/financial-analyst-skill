"""Audit-лог: пишет события прогона в JSONL (out_dir / audit.jsonl).

Каждая строка — отдельный JSON-объект с полями ts, run_id, event, details, prev_hash.
run_id генерируется один раз при создании логгера и склеивает события одного прогона.
prev_hash — SHA256 предыдущей строки для цепочки хешей (tamper-evident).
Файл создаётся с режимом 0o600.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path


class AuditLogger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = str(uuid.uuid4())
        self._prev_hash = "0" * 64  # genesis hash

        # Открываем с режимом 0o600 (только владелец читает/пишет)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self._fh = os.fdopen(fd, "a", encoding="utf-8")

    def log(self, event: str, **details) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "event": event,
            "details": details,
            "prev_hash": self._prev_hash,
        }
        # Вычисляем хеш текущей строки для следующей
        line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        self._prev_hash = hashlib.sha256(line.encode("utf-8")).hexdigest()

        self._fh.write(line + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def get_audit(out_dir: Path) -> AuditLogger:
    """Вернуть логгер, пишущий в out_dir / audit.jsonl."""
    return AuditLogger(out_dir / "audit.jsonl")
