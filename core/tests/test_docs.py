"""The maintainers' pages: links lead somewhere, the code map knows every file, the ledger is as sources.json has it."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WIKI = ROOT / "docs" / "wiki"
PAGES = [ROOT / "AGENTS.md", *sorted(WIKI.glob("*.md"))]


def heads(p: Path) -> set[str]:
    """The names GitHub gives to headings."""
    found = re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", p.read_text(encoding="utf-8"), flags=re.S), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in found}


def test_links_lead_somewhere():
    for p in PAGES:
        for to in re.findall(r"\]\((?!https?:)([^)\s]+)\)", p.read_text(encoding="utf-8")):
            file, _, part = to.partition("#")
            goal = (p.parent / file).resolve() if file else p
            assert goal.is_file(), f"{p.name}: {to}"
            assert not part or part in heads(goal), f"{p.name}: {to}"


def test_every_page_is_in_the_index():
    index = (WIKI / "README.md").read_text(encoding="utf-8")
    assert [p.name for p in WIKI.glob("*.md") if p.name != "README.md" and f"({p.name})" not in index] == []


def test_code_map_and_code_agree():
    text = (WIKI / "code-map.md").read_text(encoding="utf-8")
    core, app = ROOT / "core" / "forgehub_core", ROOT / "app" / "src"
    files = [f.relative_to(core).as_posix() for f in core.rglob("*.py") if f.name != "__init__.py" and not re.match(r"scripts/(gnm|vision)/", f.relative_to(core).as_posix())]
    files += [f.relative_to(app).as_posix() for f in app.rglob("*.ts*") if not re.match(r"components/|i18n/|__tests__/|vite-env", f.relative_to(app).as_posix()) and ".test." not in f.name]
    assert [f for f in files if f"`{f}`" not in text] == [], "not in the code map"
    named = {n for n in re.findall(r"`([\w/\-]+\.(?:py|tsx?|rs|txt|json))`", text)}
    assert [n for n in sorted(named) if not any((d / n).is_file() for d in (ROOT, core, app, app / "i18n"))] == [], "named, but not there"


def test_ledger_is_written_from_its_source():
    spec = importlib.util.spec_from_file_location("sources", ROOT / "tools" / "sources.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    d = json.loads(tool.FILE.read_text(encoding="utf-8"))
    assert tool.PAGE.read_text(encoding="utf-8") == tool.page(d), "run: python tools/sources.py --write"
    assert all(s["kind"] in tool.KINDS for s in d["sources"]) and len({s["id"] for s in d["sources"]}) == len(d["sources"])
    known = {s["repo"].lower() for s in d["sources"]} | {"comfyanonymous/comfyui"}                # its address before it moved
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert [r for r in re.findall(r"github\.com/([\w.\-]+/[\w.\-]+)", notices) if r.lower().rstrip(".") not in known] == []
    assert tool.changed("engine", {"release": "1", "commit": "a"}, {"release": "1", "commit": "b"}) is False
    assert tool.changed("code", {"release": "1", "commit": "a"}, {"release": "1", "commit": "b"}) is True


def test_nothing_of_somebodys_computer():
    for p in [*PAGES, WIKI / "sources.json"]:
        assert not re.search(r"\b[A-Za-z]:[\\/](?!/)|[\w.]+@[\w]+\.(com|cn|net)\b", p.read_text(encoding="utf-8")), p.name
