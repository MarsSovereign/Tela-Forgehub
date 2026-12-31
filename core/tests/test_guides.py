"""What an AI is told, and what it may not do without the user."""
import json
import re
import threading
import time
from types import SimpleNamespace

import pytest

from forgehub_core import guides
from forgehub_core.assistant import MANNERS, SYSTEM, Assistant, manual, parse
from forgehub_core.mcp import Asks
from forgehub_core.tools import TOOLS, ToolError


def test_calls_are_understood_in_the_forms_models_use():
    call = '{"tool": "look", "args": {"shot": 2}}'
    forms = [f"Hm.\n```do\n[{call}]\n```", f"Hm.<tool_call>\n{call}\n```", f"Hm.\n```json\n[{call}]\n```",
             'Hm.\n<tool_call>{"name": "look", "arguments": "{\\"shot\\": 2}"}</tool_call>',
             "Hm.<tool_call>\n<function=look>\n<parameter=shot>\n2\n</parameter>\n</function>\n</tool_call>",
             f"Hm. <tool_call>\n<function=get_project>\n</function>\n</tool_call>\n```do\n[{call}]\n```"]
    for text in forms:
        assert parse(text) == ("Hm.", [{"tool": "look", "args": {"shot": 2}}]), text
    assert parse('An example: ```json\n{"a": 1}\n```')[1] == []
    assert parse("<tool_call> what")[1][0]["error"]


def test_the_skill_names_what_there_is():
    texts = {t: guides.guide(t) for t in guides.topics() if not t.startswith("manual/")}
    assert set(re.findall(r"^\| `([\w-]+)` \|", texts["start"], re.M)) == set(texts) - {"start"}
    assert [t for t in texts if t not in TOOLS["read_guide"].about] == []
    rows = (guides.ROOT / "app/src/i18n/create.txt").read_text(encoding="utf-8").splitlines()
    screen = "\n".join(r.split("|")[2] for r in rows if r.count("|") >= 2)
    known = set(TOOLS) | set(guides.topics()) | {k for t in TOOLS.values() for k in t.args} | {"ref_items", "first_frame"}
    for name, text in texts.items():
        for word in re.findall(r"`([a-z]+_[a-z_]+|manual/[\w/-]+)`", text):
            assert word in known, f"{name}: {word}"
        for path in re.findall(r'"([^"\n]* → [^"\n]*|[A-Z][^"\n]*…)"', text):                  # menus and buttons
            for part in path.split(" → "):
                assert part.strip("⚙… ") in screen, f"{name}: {part}"
    with pytest.raises(LookupError, match="shots"):
        guides.guide("../../LICENSE")


class Desk:
    def __init__(self):
        self.ran = []
        data = {"name": "x", "shots": {}, "routes": [{"id": "r", "name": "r", "ids": []}], "current_route": "r", "assets": []}
        self.projects = SimpleNamespace(get=lambda pid: SimpleNamespace(data=data))

    def run(self, name, args):
        self.ran.append(name)
        return "done"


def talk(tmp_path, answers, manner="plan"):
    desk, seen = Desk(), []

    def ask(text, images):
        seen.append((text, images))
        return answers.pop(0)
    return Assistant(tmp_path, desk, lambda e: None, ask, lambda: manner), desk, seen


def settle(a):
    for _ in range(300):
        if not a.talk("p")["busy"]:
            return a.talk("p")["items"]
        time.sleep(.01)
    raise AssertionError("still busy")


def block(*calls):
    return "```do\n" + json.dumps([{"tool": t, "args": a} for t, a in calls]) + "\n```"


def card(items):
    return next(x for x in reversed(items) if x["role"] == "card")


def test_a_plan_waits_for_the_user(tmp_path):
    a, desk, seen = talk(tmp_path, [block(("propose_plan", {"plan": "four shots"}), ("add_shots", {"shots": [1]})), block(("add_shots", {"shots": [1]})), "Made."])
    a.say("p", "a film about rain", [])
    x = card(settle(a))
    assert x["state"] == "waiting" and desk.ran == []
    a.decide("p", x["id"], True)
    assert settle(a)[-1]["text"] == "Made." and desk.ran == ["add_shots"] and "yes, do it" in seen[1][0]


def test_a_plan_to_be_changed_starts_nothing(tmp_path):
    a, desk, seen = talk(tmp_path, [block(("propose_plan", {"plan": "four shots"})), "Five then."])
    a.say("p", "a film", [])
    a.decide("p", card(settle(a))["id"], False)
    assert len(seen) == 1 and not a.talk("p")["busy"]
    a.say("p", "five shots", [])
    settle(a)
    assert "wants it changed" in seen[1][0] and desk.ran == []


def test_who_wants_to_be_asked_about_everything_is_asked(tmp_path):
    edit = block(("update_shot", {"shot": "1"}))
    a, desk, _ = talk(tmp_path, [edit, block(("propose_plan", {"plan": "darker"})), edit, "Done.", edit, "Sorry."], "ask")
    a.say("p", "darker", [])
    items = settle(a)
    assert desk.ran == [] and "propose_plan" in next(x for x in items if x["role"] == "result")["text"]
    a.decide("p", card(items)["id"], True)
    settle(a)
    assert desk.ran == ["update_shot"]
    a.say("p", "and brighter", [])                                           # a new wish needs a new yes
    settle(a)
    assert desk.ran == ["update_shot"]


def test_all_pictures_of_a_round_are_seen_and_guides_stay(tmp_path):
    a, desk, seen = talk(tmp_path, [block(("read_guide", {"topic": "shots"}), ("look", {"shot": "1"}), ("look", {"shot": "2"})), block(*[("list_jobs", {})] * 14), "ok"])
    desk.run = lambda name, args: {"look": [b"1", b"2"], "read_guide": "G" * 900}.get(name, "done")
    a.say("p", "look", [])
    settle(a)
    assert len(seen[1][1]) == 4 and seen[2][1] == [] and "G" * 900 in seen[2][0]


def test_what_the_assistant_is_told():
    assert set(MANNERS) == {"ask", "plan", "free"} and "```do" in SYSTEM and "propose_plan" in manual()


def test_other_programs_render_only_when_allowed():
    told, ran = [], []
    asks = Asks(lambda: True, told.append, wait=.05)
    assert asks.run("get_project", {}, lambda: "read") == "read"
    with pytest.raises(ToolError, match="not answered"):
        asks.run("render_shots", {"a": 1}, lambda: ran.append(1))
    asks.decide(asks.public()[0]["id"], True)                                # answered late: the next call goes through, once
    asks.run("render_shots", {"a": 1}, lambda: ran.append(1))
    assert ran == [1] and asks.public() == []
    asks.wait = 5
    threading.Timer(.1, lambda: asks.decide(asks.public()[0]["id"], False, always=True)).start()
    with pytest.raises(ToolError, match="said no"):
        asks.run("export_film", {}, lambda: ran.append(2))
    threading.Timer(.1, lambda: asks.decide(asks.public()[0]["id"], True, always=True)).start()
    asks.run("export_film", {}, lambda: ran.append(2))
    asks.run("render_shots", {"b": 1}, lambda: ran.append(3))                # everything is allowed from now on
    assert ran == [1, 2, 3]
    assert Asks(lambda: False, told.append).run("render_shots", {}, lambda: "off") == "off"
