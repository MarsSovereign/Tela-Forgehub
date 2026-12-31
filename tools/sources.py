"""Where things come from, and whether anything changed there.

    python tools/sources.py               what is new at the sources since somebody last looked
    python tools/sources.py --seen [id]   note that it was looked at: all, or one source or model repository
    python tools/sources.py --write       write docs/wiki/sources.md from sources.json

Nothing is downloaded or updated. GitHub allows 60 questions an hour without a token; GITHUB_TOKEN raises that.
"""
import ast
import json
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIKI, CORE = ROOT / "docs" / "wiki", ROOT / "core" / "forgehub_core"
FILE, PAGE = WIKI / "sources.json", WIKI / "sources.md"
KINDS = {"engine": "引擎", "code": "用了代码或文字", "idea": "只借鉴了思路", "program": "单独安装的程序", "plan": "计划借鉴，还没用"}


def ask(url: str, method: str = "GET"):
    head = {"User-Agent": "tela-forgehub-sources"}
    if "api.github.com" in url and (t := os.environ.get("GITHUB_TOKEN")):
        head["Authorization"] = f"Bearer {t}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=head, method=method), timeout=20)


def github(repo: str) -> dict:
    c = json.load(ask(f"https://api.github.com/repos/{repo}/commits?per_page=1"))[0]
    now = {"commit": c["sha"][:10], "date": c["commit"]["committer"]["date"][:10]}
    where = ask(f"https://github.com/{repo}/releases/latest", "HEAD").geturl()             # leads to the newest release, or to the empty list
    return {**now, "release": where.rsplit("/tag/", 1)[1]} if "/tag/" in where else now


def huggingface(repo: str) -> dict:
    m = json.load(ask(f"https://huggingface.co/api/models/{repo}"))
    return {"commit": m["sha"][:10], "date": m["lastModified"][:10]}


def changed(kind: str, old: dict, now: dict) -> bool:
    """Programs are used as released: their daily commits say nothing. Of everything else the commit counts."""
    key = "release" if kind in ("engine", "program") and now.get("release") else "commit"
    return old.get(key) != now.get(key)


def models() -> dict[str, list[str]]:
    """Hugging Face repository -> what the program gets from it, as the program itself has it."""
    out: dict[str, list[str]] = {}
    for x in json.loads((CORE / "assets" / "catalog.json").read_text(encoding="utf-8")):
        if x["hf_repo"]:
            out.setdefault(x["hf_repo"], []).append(x["filename"])
    for node in ast.parse((CORE / "api_face_motion.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in ("WEIGHTS", "PARTS"):
            for v in ast.literal_eval(node.value).values():
                repo, path = v[-3], v[-2]
                out.setdefault(repo, []).append(path.rsplit("/", 1)[-1])
    return dict(sorted(out.items(), key=lambda x: x[0].lower()))


def page(d: dict) -> str:
    out = ["# 来源台账", "", "<!-- 由 tools/sources.py --write 生成，不要直接改。改 sources.json。 -->", "",
           "借了谁、哪个版本、用在哪、要留意什么。许可证原文见 [THIRD_PARTY_NOTICES](../../THIRD_PARTY_NOTICES.md)。", "",
           "```powershell", "python tools\\sources.py", "```", "",
           "会列出上次查看之后有变化的上游，附上对比链接。看完处理好，用 `--seen <编号>` 记下。它不会下载或更新任何东西。", "",
           "加新来源时：在 `sources.json` 里加一条，同时补 THIRD_PARTY_NOTICES，再运行 `--write`。", ""]
    for kind, title in KINDS.items():
        out += [f"## {title}", "", "| 编号 | 来源 | 许可 | 用的版本 | 用了什么 | 在哪 | 留意 |", "|---|---|---|---|---|---|---|"]
        out += [f"| `{s['id']}` | [{s['repo']}](https://github.com/{s['repo']}) | {s['license']} | {s['used']} | {s['what']} | {s['where']} | {s['follow']} |" for s in d["sources"] if s["kind"] == kind] + [""]
    out += ["## 模型", "", "软件里能下载的模型，清单取自 `assets/catalog.json` 和 `api_face_motion.py`。模型各有自己的许可，以它们的页面为准。", "", "| Hugging Face 仓库 | 文件 |", "|---|---|"]
    return "\n".join(out + [f"| [{r}](https://huggingface.co/{r}) | {'<br>'.join(f'`{f}`' for f in fs)} |" for r, fs in models().items()]) + "\n"


def main(args: list[str]) -> int:
    d = json.loads(FILE.read_text(encoding="utf-8"))
    if "--write" in args:
        PAGE.write_text(page(d), encoding="utf-8", newline="\n")
        return 0
    seen = "--seen" in args
    only = next((a for a in args if not a.startswith("--")), "")
    kinds = {s["id"]: s["kind"] for s in d["sources"]}
    todo = [(s["id"], s["repo"], github, s["seen"]) for s in d["sources"]] + [(r, r, huggingface, d["models_seen"].get(r, {})) for r in models()]
    todo = [t for t in todo if only in ("", t[0])]
    if not todo:
        print(f"no such source: {only}")
        return 2

    def one(t):
        try:
            return t, t[2](t[1]), ""
        except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as e:
            return t, {}, str(e)
    new = bad = 0
    with ThreadPoolExecutor(8) as pool:
        for (key, repo, how, old), now, error in pool.map(one, todo):
            if error:
                bad += 1
                print(f"?  {key}: {error}")
            elif seen:
                next((s for s in d["sources"] if how is github and s["id"] == key), {"seen": 0}).update(seen=now) if how is github else d["models_seen"].update({key: now})
            elif changed(kinds.get(key, ""), old, now):
                new += 1
                a, b = (f"{x.get('release') or ''} {x.get('commit', '-')} {x.get('date', '')}".strip() for x in (old, now))
                host = "https://github.com/" if how is github else "https://huggingface.co/"
                print(f"*  {key}: {a}  ->  {b}\n   {host}{repo}" + (f"/compare/{old['commit']}...{now['commit']}" if how is github and old.get("commit") else "" if how is github else "/commits/main"))
    if seen:
        FILE.write_text(re.sub(r"\{\n\s+(\"commit\"[^{}]*?)\n\s+\}", lambda m: "{" + re.sub(r"\s*\n\s*", " ", m[1]) + "}", json.dumps(d, ensure_ascii=False, indent=1)) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(todo)} looked at, " + ("noted" if seen else f"{new} changed") + (f", {bad} could not be asked" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
