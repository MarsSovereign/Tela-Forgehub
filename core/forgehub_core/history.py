"""Generation history: one JSON line per finished render, newest last on disk."""
from __future__ import annotations

import json
import threading
from pathlib import Path


class History:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def add(self, record: dict) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def list(self, limit: int = 200) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        with self._lock:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue  # a torn last line after a crash
        return out[::-1][:limit]
