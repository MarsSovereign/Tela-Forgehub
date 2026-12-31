"""The program and everything it keeps are one folder, to be copied to another place or computer as it is.
Files in it are written down with their whole path here and there; when the folder is somewhere else than
at the last start, those paths are put right before anything reads them."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .safe_files import read_json, write_json, write_text

NOTE = "home.json"
KEPT = ("*.json", "*.jsonl", "assistant/**/*.json", "characters/*/*.json", "projects/*/project.json", "projects/*/revisions/*.json")


def settle(data_dir: Path) -> int:
    """How many files had paths to put right. The program's folder is the one the data folder is in."""
    home = str(data_dir.resolve().parent)
    was = read_json(data_dir / NOTE, dict, {}).get("home") or ""
    n = 0
    if was and was.lower() != home.lower():
        # as it stands in JSON, with either kind of slash, and only as a whole folder name
        ways = [(json.dumps(was, ensure_ascii=False)[1:-1], json.dumps(home, ensure_ascii=False)[1:-1]), (was.replace("\\", "/"), home.replace("\\", "/"))]
        for f in {f for pattern in KEPT for f in data_dir.glob(pattern) if f.name != NOTE}:
            try:
                text = new = f.read_text(encoding="utf-8")
                for a, b in dict(ways).items():
                    new = re.sub(re.escape(a) + r'(?=[\\/"])', lambda _, b=b: b, new, flags=re.I)
                if new != text:
                    write_text(f, new)
                    n += 1
            except (OSError, ValueError):
                continue
    if was != home:
        write_json(data_dir / NOTE, {"home": home}, backup=False)
    return n
