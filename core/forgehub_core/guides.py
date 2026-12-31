"""What an AI should know before it works here: the skill in skills/tela-forgehub, and the user manual for questions about the program.
The assistant and programs on the MCP interface read the same files, one topic at a time."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]                           # the repository, or the packed program
SKILL, MANUAL = ROOT / "skills" / "tela-forgehub", ROOT / "docs" / "manual"


def topics() -> list[str]:
    return ["start", *sorted(p.stem for p in (SKILL / "references").glob("*.md")), *(f"manual/{p.stem}" for p in sorted(MANUAL.glob("*.md"))), *(f"manual/en/{p.stem}" for p in sorted(MANUAL.glob("en/*.md")))]


def guide(topic: str) -> str:
    """The text of a topic; of an unknown one, what there is."""
    want = topic.strip().removesuffix(".md").strip("/")
    name = next((t for t in topics() if t.lower() == want.lower()), "")
    if not name:
        raise LookupError(f"no such topic: {topic}. There are: {', '.join(topics())}")
    if name == "start":
        return re.sub(r"\A---\n.*?\n---\n", "", (SKILL / "SKILL.md").read_text(encoding="utf-8"), flags=re.S).strip()
    return (MANUAL / f"{name[7:]}.md" if name.startswith("manual/") else SKILL / "references" / f"{name}.md").read_text(encoding="utf-8").strip()
