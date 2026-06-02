"""JSONL trace logger."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


class Trace:
    def __init__(self, runs_dir: str | Path = "runs"):
        self.task_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.runs_dir / f"{self.task_id}.jsonl"

    def write(self, event: str, data: dict[str, Any] | None = None) -> None:
        record: dict[str, Any] = {"ts": round(time.time(), 3), "task_id": self.task_id, "event": event}
        if data:
            record.update(data)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
