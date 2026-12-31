"""Files that are there more than once: found by content, and made to share one place on the disk."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


def _digest(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def duplicates(folders: list[Path], smallest: int = 64 << 10) -> list[list[Path]]:
    """Groups of files with the same content that take up space of their own, the oldest first."""
    sizes: dict[int, dict[tuple, Path]] = {}
    for folder in folders:
        for p in folder.rglob("*") if folder.is_dir() else ():
            try:
                st = p.stat()
                if p.is_file() and st.st_size >= smallest:
                    sizes.setdefault(st.st_size, {}).setdefault((st.st_dev, st.st_ino), p)      # already sharing: once
            except OSError:
                continue
    out = []
    for group in sizes.values():
        if len(group) > 1:
            same: dict[tuple, list[Path]] = {}
            for (dev, _), p in group.items():
                try:
                    same.setdefault((dev, _digest(p)), []).append(p)
                except OSError:
                    continue
            out += [sorted(x, key=lambda p: p.stat().st_mtime) for x in same.values() if len(x) > 1]
    return out


def share(groups: list[list[Path]]) -> tuple[int, int]:
    """(files, bytes). Every name stays; all of a group point at the first one's data."""
    n = freed = 0
    for first, *rest in groups:
        for p in rest:
            tmp = p.with_name(p.name + ".link")
            try:
                size = p.stat().st_size
                os.link(first, tmp)
                os.replace(tmp, p)
                n, freed = n + 1, freed + size
            except OSError:                                   # in use, or a disk without links: it stays as it is
                tmp.unlink(missing_ok=True)
    return n, freed
