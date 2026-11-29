"""Audit-лог: пишет события прогона в JSONL (out_dir / audit.jsonl).

Каждая строка — отдельный JSON-объект с полями ts, run_id, event, details.
run_id генерируется один раз при создании логгера и склеивает события одного прогона.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


class AuditLogger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = str(uuid.uuid4())
        self._fh = open(self.path, "a", encoding="utf-8")

    def log(self, event: str, **details) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "event": event,
            "details": details,
        }
        self._fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


def get_audit(out_dir: Path) -> AuditLogger:
    """Вернуть логгер, пишущий в out_dir / audit.jsonl."""
    return AuditLogger(out_dir / "audit.jsonl")
