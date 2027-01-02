"""The maintainers' pages: links lead somewhere, the code map knows every file, the ledger is as sources.json has it."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WIKI = ROOT / "docs" / "wiki"
MANUAL = ROOT / "docs" / "manual"
PAGES = [ROOT / "AGENTS.md", *sorted(WIKI.glob("*.md")), *sorted(MANUAL.rglob("*.md"))]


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
    for folder in (WIKI, MANUAL, MANUAL / "en"):
        index = (folder / "README.md").read_text(encoding="utf-8")
        assert [p.name for p in folder.glob("*.md") if p.name != "README.md" and f"({p.name})" not in index] == []


def test_the_manual_names_what_is_on_the_screen():
    """Buttons and menus stand in the manual as they are called in the program: a new name there has to come here too."""
    i18n, core = ROOT / "app" / "src" / "i18n", ROOT / "core" / "forgehub_core"
    rows = [line.split("|") for line in (i18n / "create.txt").read_text(encoding="utf-8").splitlines() if line.count("|") >= 2]
    rest = "".join(f.read_text(encoding="utf-8") for f in (i18n / "index.ts", *core.glob("*.py")))
    others = {"更多信息", "仍要运行", "建立 N 个镜头", "quotes"}                                    # Windows' own, one with a number in it, and the word itself
    for folder, column, quoted in ((MANUAL, 1, r"「([^」]+)」"), (MANUAL / "en", 2, r"“([^”]+)”")):
        screen = "\n".join(r[column] for r in rows) + rest
        for p in folder.glob("*.md"):
            for path in re.findall(quoted, p.read_text(encoding="utf-8")):
                for name in (re.sub(r"^[＋▶⇩✦⚙\s+]+|[▾…\s]+$", "", x.strip()) for x in path.split("→")):
                    assert not name or name in others or name in screen, f"{p.relative_to(MANUAL)}: {name}"


def test_the_manual_is_the_same_in_both_languages():
    """The same pages with the same chapters, tables and pictures: the program finds chapters by counting."""
    shape = lambda p: [(m[1] or m[2] or "|") for m in re.finditer(r"^(?:(#+) |(!)\[|\|-)", p.read_text(encoding="utf-8"), re.M)]  # noqa: E731
    assert {p.name for p in MANUAL.glob("*.md")} == {p.name for p in (MANUAL / "en").glob("*.md")}
    for p in MANUAL.glob("*.md"):
        assert shape(p) == shape(MANUAL / "en" / p.name), p.name


def test_the_manual_comes_through_the_core():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from forgehub_core.api_manual import add_manual_routes
    app = FastAPI()
    add_manual_routes(app)
    c = TestClient(app)
    assert c.get("/api/manual/README").json()["text"].startswith("# 使用手册")
    assert c.get("/api/manual/README?lang=en").json()["text"].startswith("# User manual")
    assert c.get("/api/manual-image/main.webp").status_code == 200
    assert [c.get(f"/api/manual/{x}").status_code for x in ("nope", "..%2FKNOWN_ISSUES", "../KNOWN_ISSUES")] == [404, 404, 404]
    assert c.get("/api/manual-image/..%2F..%2FREADME.md").status_code == 404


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
        assert not re.search(r"\b[A-Za-z]:[\\/](?!/|Program Files)|[\w.]+@[\w]+\.(com|cn|net)\b", p.read_text(encoding="utf-8")), p.name


def test_the_front_page_is_english_and_shows_an_english_window():
    """GitHub shows README.md first. A page in English has pictures of the program in English, a Chinese one in Chinese."""
    front, zh = (ROOT / "README.md").read_text(encoding="utf-8"), (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
    han = lambda s: len(re.findall(r"[\u4e00-\u9fff]", s))                                              # noqa: E731
    assert han(front) < 40 < 2000 < han(zh) and "(README.zh-CN.md)" in front and "(README.md)" in zh
    windows = {"main", "tree", "sheet", "image", "setup", "stage", "manual-export"}
    for page in [ROOT / "README.md", ROOT / "README.zh-CN.md", *MANUAL.rglob("*.md")]:
        english = page.name == "README.md" and page.parent == ROOT or page.parent.name == "en"
        for name in re.findall(r"images/([\w-]+)\.webp", page.read_text(encoding="utf-8")):
            assert (ROOT / "docs" / "images" / f"{name}.webp").is_file(), name
            if name.removesuffix("-en") in windows:
                assert name.endswith("-en") == english, f"{page.name}: {name}"
