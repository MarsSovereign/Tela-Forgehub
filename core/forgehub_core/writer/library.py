"""Saved prompts, in one JSON file shared by all projects."""
from __future__ import annotations

import secrets
import time
from pathlib import Path

from ..safe_files import read_json, write_json


class PromptLibrary:
    def __init__(self, path: Path):
        self.path = path

    def list(self) -> list[dict]:
        return read_json(self.path, list, [])

    def save(self, text: str, title: str = "", kind: str = "video") -> list[dict]:
        """Newest first; the same text again only moves up (and may get a new title)."""
        text = text.strip()
        rows = self.list()
        old = next((r for r in rows if r["text"] == text and r["kind"] == kind), None)
        row = {"id": old["id"] if old else secrets.token_hex(4), "kind": kind, "text": text, "saved": time.time(),
               "title": title.strip()[:48] or (old or {}).get("title") or " ".join(text.split())[:48]}
        return self._write([row, *(r for r in rows if r is not old)])

    def delete(self, pid: str) -> list[dict]:
        return self._write([r for r in self.list() if r["id"] != pid])

    def _write(self, rows: list[dict]) -> list[dict]:
        write_json(self.path, rows)
        return rows
