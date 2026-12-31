"""What is taken out of a video: by ffmpeg, by a model that looks at frames, and by the worker that follows people."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_elements as E, api_face_motion as F
from forgehub_core.app import create_app


@pytest.fixture
def desk(tmp_path, monkeypatch):
    clip = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=130x96:r=24:d=3", "-f", "lavfi", "-i", "sine=d=3", "-pix_fmt", "yuv420p", "-shortest", str(clip)], check=True)
    monkeypatch.setattr(F, "libraries", lambda site: "gpu")
    monkeypatch.setattr(F, "part_of", lambda part, roots: Path("model"))
    monkeypatch.setattr(F, "weights_of", lambda roots: Path("weights"))
    app = create_app(tmp_path / "data", "tok")
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        pr = app.state.projects.create("t")
        file = c.post(f"/api/projects/{pr.id}/upload", params={"name": "in.mp4"}, content=clip.read_bytes()).json()["file"]

        def go(path="elements", **body):
            r = c.post(f"/api/projects/{pr.id}/{path}", json={"file": file, **body})
            if r.status_code != 200 or not r.json().get("job"):
                return r
            j = app.state.queue.jobs[r.json()["job"]["id"]]
            for _ in range(200):
                if j.status in ("done", "failed"):
                    break
                time.sleep(.05)
            return j
        yield go, app, pr, clip, monkeypatch, c


def test_lines_greys_clips_sounds_and_stills(desk):
    go, app, pr, *_ = desk
    made = {}
    for what in ("edges", "gray", "clip"):
        j = go(what=what, start=.5, seconds=2)
        assert j.status == "done", j.error
        made[what] = j.meta["result"]
    for what in ("sound", "frame"):
        made[what] = go(what=what, start=.5, seconds=2).json()["asset"]
    info = {k: app.state.renderer.media(str(pr.abs(a["file"]))) if hasattr(app.state, "renderer") else {} for k, a in made.items()}
    assert [made[k]["kind"] for k in ("edges", "clip", "sound", "frame")] == ["video", "video", "audio", "image"]
    assert made["edges"]["params"]["element"] == {"what": "edges", "src": "media/in.mp4", "start": .5, "seconds": 2.0} and "0.5–2.5s" in made["edges"]["name"]
    assert abs(made["clip"]["duration"] - 2) < .1 and abs(made["sound"]["duration"] - 2) < .1 and made["edges"]["size"] == "130x96", info
    assert go(what="edges", start=.5, seconds=2).json()["asset"]["id"] == made["edges"]["id"]                        # not made twice
    assert go(what="edges", start=.5, seconds=2, detail="many").meta["result"]["id"] != made["edges"]["id"]
    assert go(what="frame", start=99).json()["asset"]["kind"] == "image"                                            # the end is the last frame
    assert go(what="smell").status_code >= 400 and go(what="clip", start=99).status_code >= 400


def test_followed_through_all_of_it_and_cut_in_parts(desk):
    go, app, pr, clip, mp, _ = desk
    asked = []

    def worker(job, cmd, **_):
        asked.append(json.loads(Path(cmd[-1]).read_text(encoding="utf-8")))
        for k in ("mesh", "clip"):
            shutil.copy(clip, asked[-1][k])
        return 0
    mp.setattr(app.state.queue, "run_command", worker)
    shape = [[[.1, .1], [.5, .1], [.5, .9]]]
    whole, pick = {"start": .5, "seconds": 2}, {"at": .75, "shapes": [shape]}
    j = go("face/motion", kind="pose", start=1.5, seconds=1, within=whole, pick=pick)
    assert j.status == "done", j.error
    a = asked[0]
    assert (a["start"], a["frames"], a["part"], a["pick"]) == (.5, 48, [24, 48], {"at": 6, "shapes": [shape]}) and a["pose"] == "model" and "sam3d" not in a
    go("face/motion", kind="cut", start=.5, seconds=1, within=whole, pick=pick, **{"as": "mask"})
    assert asked[1]["work"] == a["work"] and asked[1]["part"] == [0, 24] and asked[1]["as"] == "mask"               # the same people, followed once
    got = next(x for x in app.state.projects.get(pr.id).data["assets"] if (x.get("params") or {}).get("element", {}).get("what") == "cut")
    assert "蒙版" in got["name"] and got["params"]["element"]["as"] == "mask"
    go("face/motion", kind="cut", back="pink")
    assert asked[2]["back"] == "green" and asked[2]["part"] is None and asked[2]["who"] == "main"
    assert go("face/motion", kind="pose", start=1.5, seconds=1, pick=pick).status_code >= 400                       # picked outside of it
    go("face/motion", kind="depth", pick=pick)
    assert "pick" not in asked[-1]                                                                                 # the depth of everything goes by nobody


def test_a_picture_gives_pictures(desk):
    go, app, pr, clip, mp, c = desk
    png = clip.with_name("p.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-frames:v", "1", str(png)], check=True)
    pic = c.post(f"/api/projects/{pr.id}/upload", params={"name": "p.png"}, content=png.read_bytes()).json()["file"]
    a = go(file=pic, what="edges").json()["asset"]
    assert a["kind"] == "image" and a["file"].endswith(".png") and a["name"] == "p · 边缘" and go(file=pic, what="clip").status_code >= 400
    asked = []

    def worker(job, cmd, **_):
        asked.append(json.loads(Path(cmd[-1]).read_text(encoding="utf-8")))
        shutil.copy(png, asked[-1]["mesh"])
        return 0
    mp.setattr(app.state.queue, "run_command", worker)
    j = go("face/motion", file=pic, kind="grey", head=True, pick={"at": 0, "shapes": [[[.1, .1], [.5, .1], [.5, .9]]]})
    assert j.status == "done", j.error
    assert asked[0]["frames"] == 1 and asked[0]["mesh"].endswith(".png") and not asked[0]["head"] and asked[0]["pick"]["at"] == 0
    assert app.state.projects.get(pr.id).data["assets"][-1]["kind"] == "image"


def test_the_camera_in_words(desk):
    go, app, pr, clip, mp, c = desk
    asked = []

    class Answer:
        ok, status_code = True, 200

        def json(self):
            return {"choices": [{"message": {"content": "0.0s-2.0s: full shot, eye level, static camera"}}]}
    assert go("elements/camera").status_code == 400                                                                # no model yet
    mp.setattr(E.L, "_llm_configured", lambda cfg: True)
    mp.setattr(E.L, "_post_chat_completion", lambda url, headers, payload, timeout: (asked.append(payload), Answer())[1])
    old = E.L.use
    mp.setattr(E.L, "use", lambda scene: type("U", (), {"cfg": {**old(scene).cfg, "llm_model": "m", "llm_api_base": "http://x/v1"}})())
    mp.setattr(E, "detect_cuts", lambda ffmpeg, src: [1.5, 2.9])
    assert go("elements/camera", start=.5, seconds=2, language="zh").json()["text"].startswith("0.0s")
    said = asked[0]["messages"][1]["content"]
    assert "Chinese" in asked[0]["messages"][0]["content"] and "Cuts at 1.00 s" in said[0]["text"] and sum(x["type"] == "image_url" for x in said) == 4
    assert c.post("/api/elements/name", json={"text": "person in white shirt"}).json()["text"] == "person in white shirt" and len(asked) == 1
    assert c.post("/api/elements/name", json={"text": "穿白衬衫的人"}).status_code == 200 and len(asked) == 2
