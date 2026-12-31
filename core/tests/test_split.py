import json
import re

import pytest
from fastapi import HTTPException

from forgehub_core.writer import split


def answer(n: int, look="painted") -> str:
    return json.dumps({"look": look, "shots": [{"title": f"{i}", "seconds": 5, "join": "continue", "prompt": f"p{i}"} for i in range(n)]})


def script(scenes: int, rows: int = 12) -> str:
    return "\n".join(f"第{n}场 夜 外\n" + "\n".join(f"第{n}幕里的第{i}句，老周把灯点亮，看着雪落在街上，什么也没有说。" for i in range(rows)) for n in range(1, scenes + 1))


def test_parts_end_where_a_scene_does_and_lose_nothing():
    text = script(20)
    parts = split.parts_of(text)
    assert len(parts) > 2 and "\n".join(parts) == text
    assert all(re.match(r"第\d+场", p) for p in parts) and all(split.weight(p) <= split.PART for p in parts)
    one = "他走了。" * 3000                                                 # a script without a single line break
    assert len(split.parts_of(one)) > 2 and "".join(split.parts_of(one)).replace("\n", "") == one


def test_a_long_script_keeps_every_shot_and_one_look(monkeypatch):
    asked = []
    monkeypatch.setattr(split, "chat", lambda system, user, **k: asked.append(user) or answer(40, "painted" if len(asked) == 1 else "other"))
    got = split.split_script(script(20), count=100)
    n = len(split.parts_of(script(20)))
    assert got["look"] == "painted" and len(got["shots"]) == 40 * n == 40 * len(asked)
    assert all("repeat it as it is: painted" in x for x in asked[1:])
    assert abs(sum(int(re.search(r"exactly (\d+) shots", x)[1]) for x in asked) - 100) <= n
    assert [i for i, s in enumerate(got["shots"]) if s["join"] == "cut"] == [40 * i for i in range(n)]


def test_an_answer_that_was_cut_off_is_asked_for_in_halves(monkeypatch):
    whole = script(4)
    monkeypatch.setattr(split, "chat", lambda system, user, **k: answer(3) if split.weight(user) < split.weight(whole) * 0.8 else answer(3)[:-20])
    assert len(split.split_script(whole)["shots"]) in (6, 9)
    monkeypatch.setattr(split, "chat", lambda *a, **k: "sorry")
    with pytest.raises(HTTPException):
        split.split_script("短短一句")


def test_the_next_episode_knows_the_last_and_keeps_its_style(monkeypatch):
    asked = []
    monkeypatch.setattr(split, "chat", lambda system, user, **k: asked.append(user) or answer(3, "other"))
    got = split.split_script("他回来了。", before="老周「再见」", look="watercolor")
    assert got["look"] == "watercolor" and "老周「再见」" in asked[0] and "watercolor" in asked[0]
