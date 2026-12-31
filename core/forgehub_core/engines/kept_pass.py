"""When the second of two renders fails, what the first one made stays: with other settings for the second, the next render goes straight on from there.

One latent file for each shot (a few MB), with what it was made from beside it. Another prompt, size, model or reference makes another first pass; a seed that is
drawn anew each time does not count, the kept one is taken over.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path

KEEP_DAYS = 30
ASIDE = {"-o", "--preview", "--preview-scale", "--stop-preview", "--seed"}          # says nothing about the clip; the seed is looked at by itself


def signature(cmd: list, pre: list, tmp_dir: Path) -> str:
    def plain(x) -> str:
        x = str(x)
        if x.startswith("@") and Path(x[1:]).is_file():
            return Path(x[1:]).read_text(encoding="utf-8")
        return re.sub(r"_[0-9a-f]{6,8}(?=[._])", "_", x) if str(tmp_dir) in x or tmp_dir.as_posix() in x else x
    said, skip = [], False
    for x in cmd:
        if skip:
            skip = False
        elif x in ASIDE:
            skip = True
        else:
            said.append(plain(x))
    return hashlib.sha1(json.dumps([said, [[plain(y) for y in x] for x in pre if isinstance(x, list)]]).encode()).hexdigest()


def go_on(steps: dict, plan, base: Path, *, tmp_dir: Path, drawn: bool) -> dict:
    """The job fields with the first pass left out where it is there already, and with what keeps it. drawn: the seed was not given."""
    kept, note = base.with_suffix(".safetensors"), base.with_suffix(".json")
    latent, sig = Path(plan.stage2_out), signature(plan.cmd, steps["pre"], tmp_dir)
    seed = plan.cmd[plan.cmd.index("--seed") + 1]
    for f in base.parent.glob("*") if base.parent.is_dir() else ():
        if time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
            f.unlink(missing_ok=True)

    def gone() -> None:
        for f in (kept, note):
            f.unlink(missing_ok=True)

    def keep() -> bool:
        if latent.is_file():
            base.parent.mkdir(parents=True, exist_ok=True)
            gone()
            shutil.move(latent, kept)
            note.write_text(json.dumps({"sig": sig, "seed": seed}), encoding="utf-8")
        return kept.is_file()
    try:
        old = json.loads(note.read_text(encoding="utf-8")) if kept.is_file() else {}
    except (OSError, ValueError):
        old = {}
    steps = {**steps, "keep": keep, "post": [*steps["post"], gone]}
    if old.get("sig") != sig or not drawn and str(old["seed"]) != seed:
        return steps
    cmd = [str(kept) if x == plan.stage2_out else x for x in plan.post_cmd]
    cmd[cmd.index("--seed") + 1] = str(old["seed"])
    return {**steps, "command": cmd, "stage2": [], "params": {**steps["params"], "seed": int(old["seed"])}}
