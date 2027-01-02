"""What was still in the queue when the program ended. A job is a piece of running code and cannot be stored, but the
request that made it can: each job remembers it, and starting it again means sending that request once more."""
from __future__ import annotations

import contextvars
import json
import threading
import time
import uuid
from pathlib import Path

from .safe_files import read_json, write_json

REQUEST: contextvars.ContextVar[dict | None] = contextvars.ContextVar("request", default=None)
MAX_BODY = 4_000_000


def remember(path: str, raw: bytes) -> dict | None:
    """Called for every POST; the jobs it queues point to what this returns."""
    try:
        body = json.loads(raw) if raw else {}
    except ValueError:
        return None
    return {"id": uuid.uuid4().hex[:10], "path": path, "body": body} if isinstance(body, dict) and len(raw) <= MAX_BODY else None


def again(entry: dict) -> dict:
    """The request for what is missing: a batch of eight with three done asks for five."""
    body = {**entry["body"], "confirmed": True}
    for holder in (body, body.get("params"), body.get("overrides")):
        if isinstance(holder, dict) and int(holder.get("batch_count") or 1) > 1:
            holder["batch_count"] = entry["count"]
    if entry.get("shots") and "/routes/" in entry["path"]:
        body["shots"] = entry["shots"]
    if entry.get("parts"):                                   # of a clip made in parts: those that were finished, by shot
        body["parts_done"] = entry["parts"]
    return {"path": entry["path"], "body": body, "title": entry["title"]}


class LeftOver:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._last = ""
        self.left: list[dict] = [x for x in read_json(path, list, []) if isinstance(x, dict) and x.get("path") and isinstance(x.get("body"), dict)]

    def save(self, jobs: list) -> None:
        """`jobs`: those queued or running, in their order."""
        rows: dict[str, dict] = {}
        for j in jobs:
            if not j.request:
                continue
            row = rows.setdefault(j.request["id"], {**j.request, "title": j.title, "kind": j.kind, "count": 0, "shots": [], "time": time.time()})
            row["count"] += 1
            if j.meta.get("shot"):
                row["shots"].append(j.meta["shot"])
                if j.status == "running" and any(j.done):
                    row["parts"] = {j.meta["shot"]: list(j.done)}
        with self._lock:
            now = [*self.left, *rows.values()]
            key = json.dumps([(x["id"], x["count"], [sum(map(bool, v)) for v in (x.get("parts") or {}).values()]) for x in now])
            if key != self._last:
                self._last = key
                write_json(self.path, now, indent=None, backup=False)

    def public(self) -> list[dict]:
        return [{k: x.get(k) for k in ("id", "title", "kind", "count", "time")} for x in self.left]

    def take(self) -> list[dict]:
        """Hands the requests over and forgets them."""
        with self._lock:
            out, self.left, self._last = [again(x) for x in self.left], [], ""
        return out
