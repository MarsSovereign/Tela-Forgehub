"""The user manual inside the program: the pages of docs/manual that came with it."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

DOCS = Path(__file__).resolve().parents[2] / "docs"                  # beside core/, in the repository as in the packed program


def add_manual_routes(app: FastAPI, docs: Path = DOCS) -> None:
    def there(name: str, folder: str, pattern: str) -> Path:
        f = docs / folder / name
        if not re.fullmatch(pattern, name) or not f.is_file():
            raise HTTPException(404, "not found")
        return f

    @app.get("/api/manual/{page}")
    def manual(page: str, lang: str = ""):
        """Chinese lies in docs/manual, the others in a folder each, with the same pages and chapters."""
        return {"page": page, "text": there(f"{page}.md", "manual/en" if lang.startswith("en") else "manual", r"[\w-]+\.md").read_text(encoding="utf-8")}

    @app.get("/api/manual-image/{name}")
    def picture(name: str):
        return FileResponse(there(name, "images", r"[\w-]+\.(webp|png|gif)"))
