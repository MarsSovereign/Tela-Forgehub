"""3D stages: kept in the project, and filmed."""
import io
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgehub_core.app import create_app
from forgehub_core.projects import ProjectError, ProjectStore


def test_a_stage_is_part_of_the_project_and_can_be_undone(tmp_path):
    s = ProjectStore(tmp_path)
    p = s.create("片")
    f = s.apply(p.id, "add_floor", {"items": [{"id": "i1", "kind": "table"}]})
    assert p.floor(f)["name"] and p.floor(f)["cams"] == []
    s.apply(p.id, "update_floor", {"id": f, "seconds": 3.5, "items": []})
    assert p.floor(f)["seconds"] == 3.5 and s.undo(p.id) and p.floor(f)["items"][0]["kind"] == "table"
    for bad in ({"colour": 1}, {"items": "none"}):
        with pytest.raises(ProjectError):
            s.apply(p.id, "update_floor", {"id": f, **bad})
    s.apply(p.id, "delete_floor", {"id": f})
    with pytest.raises(ProjectError):
        p.floor(f)


def test_what_the_stage_wrote_is_renamed_along_with_the_prompt(tmp_path):
    s = ProjectStore(tmp_path)
    p = s.create("片")
    c = s.apply(p.id, "add_character", {"name": "Zhou"})
    shot = s.apply(p.id, "add_shot", {"params": {"prompt": "The blue one is @Zhou : a man.\n\ndusk", "_floor": {"file": "g.mp4", "words": "The blue one is @Zhou : a man."}}})
    s.apply(p.id, "update_character", {"id": c, "name": "Lin"})
    q = p.shot(shot)["params"]
    assert "@Lin" in q["_floor"]["words"] and q["prompt"].startswith(q["_floor"]["words"])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_frames_become_a_video_of_the_project(tmp_path):
    with TestClient(create_app(token="t", data_dir=tmp_path), headers={"X-Forgehub-Token": "t"}) as c:
        pid = c.post("/api/projects", json={"name": "片"}).json()["id"]
        b = io.BytesIO()
        Image.new("RGB", (64, 48), (128, 128, 128)).save(b, "JPEG")
        for i in range(5):
            assert c.post(f"/api/floor/run123/{i}", content=b.getvalue()).json()["ok"]
        assert c.post("/api/floor/run123/6", content=b"no picture").status_code == 400 and c.post("/api/floor/..x/0", content=b.getvalue()).status_code in (400, 404)
        url, body = f"/api/projects/{pid}/floor-video", {"run": "run123", "frames": 5, "name": "面摊 机位 1", "floor": "g1", "cam": "c1"}
        a = c.post(url, json=body).json()
        assert a["kind"] == "video" and a["params"]["floor"] == {"floor": "g1", "cam": "c1"} and "片场" in a["file"]
        assert not (tmp_path / "tmp" / "floor_run123").exists() and c.post(url, json=body).status_code == 400          # its frames are gone


def test_a_wish_becomes_a_plan_in_words(tmp_path, monkeypatch):
    from forgehub_core.writer import stage
    asked = []
    answers = iter(["hm", 'Sure: {"seconds": 6, "people": [{"who": "Ann"}], "cameras": [], "note": "x"}', "no", "no"])
    monkeypatch.setattr(stage, "chat", lambda system, user, **kw: asked.append((system, user, kw["scene"])) or next(answers))
    with TestClient(create_app(token="t", data_dir=tmp_path), headers={"X-Forgehub-Token": "t"}) as c:
        body = {"wish": "sit down", "scene": "chair - left", "people": ["Ann"], "kinds": ["chair", "box"], "seconds": 6, "prompt": "", "now": {"people": []}}
        assert c.post("/api/stage/plan", json=body).json() == {"seconds": 6, "people": [{"who": "Ann"}], "cameras": []}
        system, user, scene = asked[1]
        assert scene == "stage" and "chair, box" in system and "KINDS" not in system and "{{" not in system and "chair - left" in user and "as it is now" in user and "sit down" in user
        assert c.post("/api/stage/plan", json={**body, "now": None}).status_code == 502
        assert c.post("/api/stage/plan", json={"scene": "x"}).status_code == 400


def test_a_program_has_the_window_stage_a_shot(tmp_path, monkeypatch):
    import threading
    from forgehub_core import api_floor
    from forgehub_core.tools import TOOLS
    monkeypatch.setattr(api_floor, "HEARD", .3)
    with TestClient(create_app(token="t", data_dir=tmp_path), headers={"X-Forgehub-Token": "t"}) as c:
        pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
        sid = c.post(f"/api/projects/{pid}/ops", json={"op": "add_shot", "args": {}}).json()["result"]
        ask = lambda **a: c.post(f"/api/projects/{pid}/stage/ask", json={"shot": sid, **a})      # noqa: E731
        assert ask().status_code == 409 and ask(shot="x").status_code == 404                     # nobody at home
        with c.websocket_connect("/api/events?token=t") as ws:
            def window(**answer):
                while (ev := ws.receive_json())["type"] != "stage":
                    pass
                c.post("/api/stage/answer", json={"id": ev["id"]})
                c.post("/api/stage/answer", json={"id": ev["id"], **answer})
                seen.append(ev)
            seen = []
            for answer, film, code in (({"text": "she sits"}, True, 200), ({"error": "no such layout"}, False, 400)):
                t = threading.Thread(target=window, kwargs=answer)
                t.start()
                r = ask(wish="sit", film=film)
                t.join()
                assert r.status_code == code and (r.json().get("text") or r.json()["detail"]) in answer.values()
            assert seen[0]["wish"] == "sit" and seen[0]["film"] and not seen[1]["film"] and seen[0]["project"] == pid
        assert c.post("/api/stage/answer", json={"id": "old"}).json() == {"ok": False}
    assert TOOLS["stage_shot"].kind == "edit" and TOOLS["film_stage"].kind == "heavy"


def test_what_moves_and_the_light_come_back_from_the_model(tmp_path, monkeypatch):
    from forgehub_core.writer import stage
    told = []
    plan = '{"things": [{"what": "car", "do": "move"}], "light": {"from": "left"}, "chatter": 1}'
    monkeypatch.setattr(stage, "chat", lambda system, user, **kw: told.append((system, user)) or plan)
    assert stage.write_plan("a car drives past", "car", people=[], kinds=["box"], moves=["dance \u00b7 1", 'a "b"']) == {"things": [{"what": "car", "do": "move"}], "light": {"from": "left"}}
    system, user = told[0]
    assert '"things": [THING], "light": LIGHT}' in system and '"dance \u00b7 1"; "a \\"b\\""' in user and '{"do": "taken"' in user
    stage.write_plan("x", "car", people=[], kinds=[])
    assert "taken from real videos" not in told[1][1]
    store = ProjectStore(tmp_path)
    pr = store.create("t")
    f = store.apply(pr.id, "add_floor", {"light": {"from": 30, "high": 20}})
    assert store.get(pr.id).floor(f)["light"] == {"from": 30, "high": 20}
