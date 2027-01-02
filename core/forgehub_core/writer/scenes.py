"""What the language model is used for: every use can have its own service, model and skills.

A skill is a text file, or a folder with a SKILL.md and further text files. Only text is read, and it is read anew for every
request, so an edited file counts at once. Nothing in a skill is ever run.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

CLAUDE = "http://claude-code.local"
SCENES = {"video": "写视频提示词", "image": "写图片提示词", "swap": "换人写词", "describe": "看图填写", "split": "剧本拆镜",
          "cast": "写角色", "boards": "画分镜图", "film": "音乐与故事成片", "lyrics": "写歌词", "translate": "配音和字幕翻译", "publish": "写发布文案", "set3d": "搭 3D 场景", "stage": "片场排戏", "assistant": "助手"}
TEXT = (".md", ".markdown", ".txt")
MAIN = "SKILL.md"
SKIP = {"node_modules", "__pycache__", "venv", "dist", "build"}
MAX_FOLDERS, MAX_FILES, DEPTH = 4000, 400, 4


ENGLISH = "Write the prompts in English unless the skills ask for another language; spoken lines keep their own."      # what the models read best


class Service(BaseModel):
    id: str
    name: str = ""
    base: str = ""
    key: str = ""
    model: str = ""


class SkillRef(BaseModel):
    path: str
    files: list[str] = Field(default_factory=list)      # of a folder: which texts go along, relative to it
    on: bool = True


class Scene(BaseModel):
    on: bool = True
    service: str = ""                                   # empty: the default one
    model: str = ""                                     # empty: the service's own
    mode: Literal["add", "replace"] = "add"             # with the built-in guidance, or instead of it
    skills: list[SkillRef] = Field(default_factory=list)


# ---- skills ---------------------------------------------------------------------------------------
def read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc).replace("\r\n", "\n").strip()
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace").strip()


def _front(text: str) -> tuple[dict[str, str], str]:
    """(name and description of the header, the text without it)"""
    m = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.S)
    if not m:
        return {}, text
    head: dict[str, str] = {}
    last = ""
    for line in m[1].splitlines():
        if k := re.match(r"([\w-]+):\s*(.*)$", line):
            last = k[1]
            head[last] = "" if re.fullmatch(r"[>|][+-]?", k[2].strip()) else k[2].strip().strip("\"'")
        elif last and line.strip():
            head[last] = f"{head[last]} {line.strip()}".strip()
    return head, text[m.end():].strip()


def _walk(root: Path) -> list[tuple[Path, list[str]]]:
    out: list[tuple[Path, list[str]]] = []
    for at, dirs, files in os.walk(root):
        here = Path(at)
        deep = len(here.relative_to(root).parts)
        dirs[:] = [] if deep >= DEPTH else sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP)
        out.append((here, sorted(files)))
        if len(out) >= MAX_FOLDERS:
            break
    return out


def _main(files: list[str]) -> str:
    return next((f for f in files if f.lower() == MAIN.lower()), "")


def _size(p: Path) -> int:
    try:
        return len(read_text(p))
    except OSError:
        return 0


def look(path: str) -> dict[str, Any]:
    """What stands at a path. kind: file | skill (with its files) | shelf (a folder of skills) | none."""
    p = Path(path)
    none = {"path": path, "kind": "none", "name": p.name or path, "about": ""}
    try:
        if p.is_file():
            if p.suffix.lower() not in TEXT:
                return none
            head, body = _front(read_text(p))
            return {"path": path, "kind": "file", "name": head.get("name") or p.name, "about": head.get("description", ""), "chars": len(body)}
        if not p.is_dir():
            return none
        rows = _walk(p)
        main = _main(rows[0][1]) if rows else ""
        homes = [(at, _main(files)) for at, files in rows[1:] if _main(files)]
        if not main and homes:
            shelf = []
            for at, name in homes:
                head, body = _front(read_text(at / name))
                shelf.append({"path": str(at), "name": head.get("name") or at.name, "about": head.get("description", ""), "chars": len(body)})
            return {"path": path, "kind": "shelf", "name": p.name, "about": "", "skills": shelf}
        texts = [(at / f).relative_to(p).as_posix() for at, files in rows for f in files if f.lower().endswith(TEXT) and f != main][:MAX_FILES]
        head, body = _front(read_text(p / main)) if main else ({}, "")
        if not main and not texts:
            return none
        # which files are ticked at first: those SKILL.md speaks of; without one, those lying at the top
        named = lambda f: f in body or f.rsplit("/", 1)[-1] in body if main else "/" not in f      # noqa: E731
        files = ([{"file": main, "chars": len(body), "first": True}] if main else []) + [{"file": f, "chars": _size(p / f), "first": bool(named(f))} for f in texts]
        return {"path": path, "kind": "skill", "name": head.get("name") or p.name, "about": head.get("description", ""), "files": files}
    except OSError:
        return none


def skill_text(ref: SkillRef) -> str:
    p = Path(ref.path)
    if p.is_dir():
        if not ref.files:
            raise HTTPException(400, f"这个 skill 一个文件都没勾：{ref.path}")
        parts = [(f, p / f) for f in ref.files]
        name = p.name
    else:
        parts, name = [("", p)], p.name
    out = []
    for rel, f in parts:
        try:
            text = _front(read_text(f))[1]
        except OSError:
            raise HTTPException(400, f"读不到 skill 文件：{f}。请到『设置 · LLM』里重新选择或移除。") from None
        out.append(f"[{name}{'/' + rel if rel else ''}]\n{text}")
    return "\n\n".join(out)


# ---- one use --------------------------------------------------------------------------------------
def connection(raw: dict[str, Any], service: str = "", model: str = "") -> dict[str, str]:
    """Address, key and model of a service; an unknown or empty id means the default one."""
    all_ = raw.get("llm_services") or []
    s = next((x for x in all_ if x["id"] == service), None) or next((x for x in all_ if x["id"] == raw.get("llm_default")), None) or (all_[0] if all_ else {})
    return {"llm_api_base": s.get("base") or "", "llm_api_key": s.get("key") or "", "llm_model": model or s.get("model") or ""}


class Use:
    """The settings of one scene, taken at the start of a request."""

    def __init__(self, scene: str, raw: dict[str, Any]):
        s = Scene(**((raw.get("llm_scenes") or {}).get(scene) or {}))
        if not s.on:
            raise HTTPException(400, f"“{SCENES[scene]}”在『设置 · LLM』里是关着的。")
        self.cfg = connection(raw, s.service, s.model)
        self.skills = "\n\n".join(skill_text(x) for x in s.skills if x.on)
        self.replace = bool(self.skills) and s.mode == "replace"

    def system(self, builtin: str, fixed: str) -> str:
        """The system prompt. fixed: what the program needs whatever the skill says, such as the shape of the answer."""
        if not self.skills:
            return builtin
        if self.replace:
            return (f"Work the way these skills describe:\n\n{self.skills}\n\n=== THIS REQUEST ===\n"
                    f"These points are fixed by the program and win over the skills:\n{fixed.strip()}")
        return (f"{builtin}\n\n=== SKILLS CHOSEN BY THE USER ===\nFollow them as well. Where they differ from the guidance above, they win; "
                f"the form of the answer demanded above stays as it is. Answer directly, without asking back.\n\n{self.skills}")
