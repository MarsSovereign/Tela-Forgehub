"""Finely made places: the list, the library, and the jobs with a stand-in for Blender. The real one is tried at the end where it is installed."""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


from forgehub_core.app import create_app
from forgehub_core.set3d import blender as BL, library as LB, spec as SP

THINGS = LB.load_things()
KNOWN = {("model", "table_01"), ("tex", "oak"), ("sky", "yard")}


def clean(s):
    c = SP.Cleaner(lambda k, n: (k, n) in KNOWN, lambda t: 1.8, THINGS)
    return c.all(s), c.notes


def test_only_what_exists_and_is_within_reason_gets_through():
    s, notes = clean({"name": "x" * 99, "room": {"w": "4", "d": 900, "h": float("nan"), "wall": "#ffffff", "floor": "oak", "openings": [
        {"kind": "window", "wall": "left", "at": 99, "w": 1.5}, {"kind": "window", "wall": "left", "at": 18, "w": 1.5}, {"kind": "hole", "wall": "left"}, {"kind": "door", "wall": "back"}]},
        "things": [{"id": "My Desk!", "model": "table_01", "x": 1e9, "turn": "90", "run": "import os"}, {"id": "my desk", "shape": "shelf", "fill": "books", "size": [2, "a", .3]}, {"model": "../../etc"}, {"shape": "nothing"}, "junk",
                   {"id": "cup", "shape": "box", "on": "My desk!", "under": .5}, {"id": "lid", "shape": "box", "on": "cup"}, {"id": "pic", "shape": "box", "hang": {"wall": "right", "at": .2, "y": 99}}],
        "light": {"time": "noon", "outside": "yard", "lamps": [{"in": "cup", "power": 9e9, "color": "#ff0000"}, {"in": "gone"}, {"at": [0, 1, 0]}]}, "views": [{"name": "a/b", "pos": [99, 1, 0], "aim": [0, 1, 0]}, {"pos": [0, 0, 0]}]})
    r, t = s["room"], {x["id"]: x for x in s["things"]}
    assert (r["w"], r["d"], r["h"]) == (4, 40, 2.7) and r["wall"]["color"] == [1, 1, 1] and r["floor"] == {"tex": "oak", "scale": 1.8}
    assert [o["kind"] for o in r["openings"]] == ["window", "door"] and r["openings"][0]["at"] < 20          # the second one is where the first is
    assert list(t) == ["my_desk", "my_desk_2", "cup", "lid", "pic"] and t["my_desk"]["x"] == 50 and "run" not in t["my_desk"] and t["my_desk_2"]["size"] == [2, 2.1, .3]
    assert t["cup"]["on"] == "my_desk" and "on" not in t["lid"] and t["pic"]["hang"]["y"] == 12 and len(notes) == 2
    assert s["light"]["time"] == "day" and [x["power"] for x in s["light"]["lamps"]] == [400, 15] and s["light"]["lamps"][0]["color"] == [1, 0, 0]
    assert s["views"][0]["name"] == "ab" and s["views"][0]["pos"][0] == 1.85 and len(s["views"]) == 1
    assert clean(s)[0] == s and SP.mark(s) == SP.mark(json.loads(json.dumps(s)))                            # cleaned twice is the same
    assert set(SP.needs(s)) == {("tex", "oak"), ("model", "table_01"), ("model", LB.BOOKS), ("sky", "yard")}
    for empty in ({}, [], None, {"things": [{"model": "no"}]}):
        with pytest.raises(SP.SpecError):
            clean(empty)


def test_a_change_touches_only_what_it_names():
    s, _ = clean({"room": {"w": 4, "d": 3, "wall": "#808080"}, "things": [{"id": "a", "shape": "table", "x": 1, "mat": "oak"}, {"id": "b", "shape": "box"}, {"id": "c", "shape": "box", "hang": {"wall": "back", "at": 0, "y": 1}}]})
    new, _ = clean(SP.change(s, {"set": [{"id": "A", "x": 2}, {"id": "c", "model": "table_01", "hang": None}, {"id": "d", "shape": "lamp"}], "remove": ["b"], "room": {"w": 5}, "light": {"time": "night"}}))
    t = {x["id"]: x for x in new["things"]}
    assert list(t) == ["a", "c", "d"] and t["a"] == {**s["things"][0], "x": 2} and t["c"]["model"] == "table_01" and "hang" not in t["c"] and "size" not in t["c"]
    assert new["room"] == {**s["room"], "w": 5} and new["light"]["time"] == "night" and s["room"]["w"] == 4


def test_odd_answers_are_read_as_well_as_can_be():
    s, _ = clean({"room": {"w": 1.2, "d": 3, "h": 2, "openings": {"o": {"kind": "window", "wall": "back", "y": 1.2}, "d": {"kind": "door", "wall": "left"}}}, "things": {"desk": {"shape": "desk"}, "junk": 3}, "light": {"lamps": {"a": {"in": "desk"}}}, "views": {"a": 1}})
    assert [t["id"] for t in s["things"]] == ["desk"] and len(s["light"]["lamps"]) == 1 and s["views"] == []
    assert all(o["w"] <= (1.2 if o["wall"] == "back" else 3) - .29 and o["y"] + o["h"] <= 1.9 for o in s["room"]["openings"])                # what was left out fits too
    s, _ = clean({"things": [{"id": "desk", "shape": "desk"}, {"id": "clock", "shape": "box", "hang": {"wall": "back", "at": 0, "y": 1}}, {"id": "cup", "shape": "box", "on": "desk", "under": .9}]})
    got = {x["id"]: x for x in clean(SP.change(s, {"set": [{"id": "clock", "on": "desk"}, {"id": "cup", "on": None, "x": 2}], "ground": "#ffffff"}))[0]["things"]}
    assert "hang" not in got["clock"] and got["clock"]["on"] == "desk" and "on" not in got["cup"] and "under" not in got["cup"] and got["cup"]["x"] == 2
    assert clean(SP.change(s, {"ground": "#ffffff"}))[0]["ground"]["color"] == [1, 1, 1]
    assert SP.says({"remove": ["a"]}) and not any(SP.says(x) for x in ({}, {"id": "desk", "x": 1}, [], None))
    names = [v["name"] for v in clean({"room": {}, "views": [{"name": n, "pos": [0, 1, 0], "aim": [1, 1, 0]} for n in ("Desk", "desk", "plan", "Corner 1", "the door", "the_door")]})[0]["views"]]
    assert names == ["Desk", "the door"]


class Answer:
    def __init__(self, body):
        self.content, self.body = body if isinstance(body, bytes) else b"", body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def test_the_library_takes_only_their_files_and_only_whole_ones(tmp_path, monkeypatch):
    import hashlib
    good, md5 = b"data", hashlib.md5(b"data").hexdigest()
    def f(url, m=md5): return {"url": url, "md5": m, "size": 4}
    files = {"ok": {"gltf": {"2k": {"gltf": {**f(LB.FILES + "ok.gltf"), "include": {"textures/a.jpg": f(LB.FILES + "a.jpg")}}}}},
             "out": {"gltf": {"2k": {"gltf": {**f(LB.FILES + "o.gltf"), "include": {"../../evil.exe": f(LB.FILES + "e")}}}}},
             "else": {"gltf": {"2k": {"gltf": f("https://example.com/x")}}}, "broken": {"gltf": {"2k": {"gltf": f(LB.FILES + "b", "0" * 32)}}}}
    monkeypatch.setattr(LB.time, "sleep", lambda s: None)
    monkeypatch.setattr(LB.requests, "get", lambda url, **k: Answer(files[url.split("/")[-1]]) if "/files/" in url else Answer(good))
    lib = LB.Library(tmp_path / "lib")
    bad = lib.fetch([("model", k) for k in files], lambda p, t: None, lambda: False)
    assert sorted(bad) == ["broken", "else", "out"] and lib.has("model", "ok") and (tmp_path / "lib/ok/textures/a.jpg").is_file() and not (tmp_path.parent / "evil.exe").exists() and not (tmp_path / "evil.exe").exists()
    assert lib.missing([("model", "ok"), ("model", "out")]) == [("model", "out")]


FAKE = '''
import json, sys, pathlib, base64
j = json.load(open(sys.argv[1], encoding="utf-8")); out = pathlib.Path(j["out"])
png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGNgYGD4DwUQBgAz2gf5Q3sVbQAAAABJRU5ErkJggg==")
def say(k, v): print("@@", k, json.dumps(v), flush=True)
if (j.get("spec") or {}).get("name") == "fail": print("ValueError: it broke"); sys.exit(3)
say("progress", [.5, "room"])
if "take" in j["do"]: (out / "source.blend").write_text("s")
if (j.get("spec") or {}).get("file") and not pathlib.Path(j["base"]).is_file(): print("OSError: no source"); sys.exit(3)
if "build" in j["do"]:
    (out / "set.blend").write_text("b"); (out / "set.glb").write_text("g"); (out / "plan.png").write_bytes(png); (out / "corner_1.png").write_bytes(png)
    for v in j.get("cams") or []: (out / (v["name"].replace(" ", "_") + ".png")).write_bytes(png)
    say("views", [{"name": "corner 1", "pos": [1, 1, 1], "aim": [0, 1, 0], "lens": 20}]); say("notes", [{"what": "door", "a": "x"}]); say("things", {"t": [0, 1, 0, 1, 0, 1]})
elif "views" in j["do"]:
    for v in j["views"]: (out / (v.replace(" ", "_") + ".png")).write_bytes(png)
if "walk" in j["do"]:
    from PIL import Image
    for n in range(len(j["walk"]["frames"])): Image.new("RGB", tuple(j["size"]), (90, 90, 90)).save(out / f"{n:05d}.png")
    (out / "empty.png").write_bytes(png)
say("done", "")
'''


@pytest.fixture
def house(tmp_path, monkeypatch):
    (tmp_path / "fake.py").write_text(FAKE, encoding="utf-8")
    monkeypatch.setattr(BL, "command", lambda exe, job: [sys.executable, str(tmp_path / "fake.py"), str(job)])
    monkeypatch.setattr(LB.Library, "listing", lambda self: {"models": {}, "textures": {}})
    with TestClient(create_app(token="t", data_dir=tmp_path / "data"), headers={"X-Forgehub-Token": "t"}) as c:
        c.put("/api/settings", json={"blender": sys.executable})
        c.pid = c.post("/api/projects", json={"name": "片"}).json()["id"]
        yield c


def done(c, job):
    for _ in range(400):
        j = next(x for x in c.get("/api/jobs").json() if x["id"] == job["id"])
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(.05)
    raise AssertionError("still running")


def test_a_place_is_built_changed_and_taken_back(house):
    c, url = house, f"/api/projects/{house.pid}/sets"
    first = lambda: c.get(f"/api/projects/{c.pid}").json()["sets"][0]          # noqa: E731
    assert c.post(url, json={}).status_code == 400
    r = c.post(url, json={"spec": {"name": "书房", "room": {"w": 4, "d": 3}, "things": [{"id": "t", "shape": "table"}]}}).json()
    j = done(c, r["job"])
    assert j["status"] == "done", j["error"]
    s, folder = first(), Path(c.get(f"/api/projects/{c.pid}").json()["folder"])
    assert s["name"] == "书房" and [v["name"] for v in s["views"]] == ["corner 1"] and (folder / s["glb"]).is_file() and s["notes"] == [{"what": "door", "a": "x"}]
    assert done(c, c.post(f"{url}/{s['id']}/change", json={"change": {"room": {"w": 6}}}).json()["job"])["status"] == "done"
    assert first()["spec"]["room"]["w"] == 6 and first()["built"] != s["built"]
    c.post(f"/api/projects/{c.pid}/undo")
    assert first()["spec"]["room"]["w"] == 4 and (folder / first()["blend"]).is_file()                # and its files are still there
    assert done(c, c.post(f"{url}/{s['id']}/change", json={"spec": {"name": "fail", "room": {"w": 4, "d": 3}}}).json()["job"])["error"].endswith("blender_failed:ValueError: it broke")
    assert first()["spec"]["name"] == "书房"                                                         # a failed one changes nothing
    a = done(c, c.post(f"{url}/{s['id']}/photos", json={}).json())
    assert len(a["meta"]["result"]["assets"]) == 1


def test_nothing_is_lost_while_it_is_being_built(house):
    c, url = house, f"/api/projects/{house.pid}/sets"
    assert c.post("/api/queue", json={"pause": True}).json()["paused"]
    r = c.post(url, json={"spec": {"name": "书房", "room": {"w": 4, "d": 3}}}).json()
    ph = c.post(f"{url}/{r['set']}/photos", json={}).json()                                          # asked for before there is anything to take
    c.post(f"/api/projects/{c.pid}/undo")
    assert not c.get(f"/api/projects/{c.pid}").json().get("sets")
    c.post("/api/queue", json={"pause": False})
    assert done(c, r["job"])["status"] == "done" and len(done(c, ph)["meta"]["result"]["assets"]) == 1
    p = c.get(f"/api/projects/{c.pid}").json()
    s = p["sets"][0]
    copy = c.post(f"/api/projects/{c.pid}/duplicate", json={"name": "b"}).json()
    there = c.get(f"/api/projects/{copy['id']}").json()
    assert there["sets"][0]["glb"] == s["glb"] and (Path(there["folder"]) / s["glb"]).is_file()
    for w in (5, 6, 7, 8):
        assert done(c, c.post(f"{url}/{s['id']}/change", json={"change": {"room": {"w": w}}}).json()["job"])["status"] == "done"
    for _ in range(4):
        c.post(f"/api/projects/{c.pid}/undo")
    back = c.get(f"/api/projects/{c.pid}").json()["sets"][0]
    assert back["spec"]["room"]["w"] == 4 and (Path(p["folder"]) / back["glb"]).is_file()           # as far back as one can go
    from forgehub_core.projects import ProjectError, ProjectStore
    st = ProjectStore(Path(p["folder"]).parent)
    st.get(c.pid).data["sets"][0]["id"] = "../../x"
    with pytest.raises(ProjectError):
        st.get(c.pid).set3d("../../x")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_a_walk_becomes_a_video_and_its_first_view(house):
    c, url = house, f"/api/projects/{house.pid}/sets"
    sid = c.post(url, json={"spec": {"room": {"w": 4, "d": 3}}}).json()
    done(c, sid["job"])
    frame = {"pos": [0, 1, 0], "aim": [1, 1, 0], "lens": 24, "people": []}
    for bad in ({}, {"size": "864x480", "walk": {"frames": []}}, {"size": "864x480", "walk": {"frames": [frame], "props": [{"kind": "no"}]}}):
        assert c.post(f"{url}/{sid['set']}/walk", json=bad).status_code == 400
    j = done(c, c.post(f"{url}/{sid['set']}/walk", json={"size": "64x48", "walk": {"frames": [frame] * 5, "people": [], "props": []}, "floor": "g", "cam": "c", "name": "书房 1"}).json())
    assert j["status"] == "done", j["error"]
    kinds = {a["file"]: a["kind"] for a in c.get(f"/api/projects/{c.pid}").json()["assets"]}
    assert kinds[j["meta"]["result"]["video"]] == "video" and kinds[j["meta"]["result"]["empty"]] == "image"


def test_the_assistant_can_ask_for_one(house, monkeypatch):
    from forgehub_core import api_sets
    from forgehub_core.tools import TOOLS, Desk, ToolError
    asked = []
    monkeypatch.setattr(LB.Library, "told", lambda self, here_only=False: "")
    monkeypatch.setattr(api_sets.W, "write", lambda say, pic, shapes, told: asked.append(say) or {"name": "Den", "room": {"w": 4, "d": 3}})
    monkeypatch.setattr(api_sets.W, "rewrite", lambda spec, say, shapes, told, pics: asked.append((say, len(pics))) or {"room": {"h": 3}})
    monkeypatch.setattr(api_sets.W, "check", lambda spec, *a: {})
    projects = type("P", (), {"list": lambda s: [{"id": house.pid, "name": "片"}], "get": lambda s, i: type("Q", (), {"id": i, "data": house.get(f"/api/projects/{i}").json(), "route": lambda q, r: q.data["routes"][0]})()})()
    d = Desk(lambda m, p, b=None: house.request(m, p, json=b).json(), projects, lambda: "")
    run = lambda **a: TOOLS["build_place"].run(d, {"project": "片", **a})          # noqa: E731
    r = run(say="a den")
    assert done(house, {"id": r["jobs"][0]})["status"] == "done"
    assert done(house, {"id": run(say="higher", place="Den")["jobs"][0]})["status"] == "done" and done(house, {"id": run(place="Den", photos=True)["jobs"][0]})["status"] == "done"
    s = house.get(f"/api/projects/{house.pid}").json()["sets"][0]
    assert asked == ["a den", ("higher", 2)] and s["spec"]["room"]["h"] == 3 and s["said"] == ["a den", "higher"]
    for bad in ({"place": "Attic", "say": "x"}, {"photos": True}):
        with pytest.raises(ToolError):
            run(**bad)


def test_a_model_of_ones_own_is_kept_and_sized(house, tmp_path):
    c, url = house, f"/api/projects/{house.pid}/sets"
    assert clean({"file": True, "scale": -5, "turn": 90, "room": {"w": 4}, "things": [{"shape": "table"}]})[0] | {"things": 0} == {"name": "", "room": None, "file": True, "scale": .0001, "turn": 90, "things": 0, "light": {"time": "day", "lamps": []}, "views": []}
    for bad in ("", "no.glb", str(tmp_path / "fake.py")):
        assert c.post(f"{url}/open", json={"path": bad}).status_code == 400
    (tmp_path / "My house.glb").write_bytes(b"x")
    r = c.post(f"{url}/open", json={"path": str(tmp_path / "My house.glb")}).json()
    assert done(c, r["job"])["status"] == "done"
    (tmp_path / "My house.glb").unlink()                                                             # the copy is enough from now on
    assert done(c, c.post(f"{url}/{r['set']}/change", json={"change": {"scale": 2, "turn": 0}}).json()["job"])["status"] == "done"
    p = c.get(f"/api/projects/{c.pid}").json()
    s = p["sets"][0]
    assert s["name"] == "My house" and s["spec"]["scale"] == 2 and s["spec"]["turn"] == 0 and s["spec"]["file"] is True
    import zipfile
    from forgehub_core.projects import ProjectStore
    with zipfile.ZipFile(ProjectStore(Path(p["folder"]).parent).export_zip(c.pid, tmp_path / "p.zip")) as z:
        assert s["source"] in z.namelist() and s["glb"] in z.namelist()                              # the model goes along
    (Path(p["folder"]) / "sets" / s["id"] / "source.blend").unlink()
    (Path(p["folder"]) / s["blend"]).unlink()
    assert done(c, c.post(f"{url}/{s['id']}/photos", json={}).json())["error"].endswith("set_source")


def test_without_blender_it_says_so(house):
    house.put("/api/settings", json={"blender": "no/such/blender.exe"})
    r = house.post(f"/api/projects/{house.pid}/sets", json={"say": "a room"})
    assert r.status_code == 400 and r.json()["detail"] == "no_blender" and "sets" not in house.get(f"/api/projects/{house.pid}").json()


@pytest.mark.skipif(not BL.find(), reason="Blender is not installed")
def test_the_real_one_builds_and_films(tmp_path):
    """A small room without anything from the library, in very small pictures."""
    spec, _ = clean({"room": {"w": 3, "d": 3, "openings": [{"kind": "window", "wall": "left", "curtains": "#aaaaaa"}, {"kind": "door", "wall": "front", "at": .8}]}, "light": {"time": "evening"},
                     "things": [{"id": "desk", "shape": "desk", "x": -9, "turn": 90}, {"id": "cup", "shape": "barrel", "size": [.1, .1, .1], "on": "desk", "x": -1.1}, {"id": "case", "shape": "shelf", "z": -1.3}, {"id": "on the case", "shape": "table", "z": -1.3}, {"id": "plan", "shape": "box", "size": [.2, .01, .2], "on": "desk", "x": -1.1, "z": .4},
                                {"id": "lamp", "shape": "box", "size": [.12, .3, .4], "turn": 45, "hang": {"wall": "right", "at": 9, "y": 9}}, {"id": "bulb", "shape": "ball", "size": [.3, .3, .3], "hang": {"wall": "ceiling", "at": 0}}, {"id": "cupboard", "shape": "cabinet", "size": [1, 2.2, 1], "x": 1, "z": 1}]})
    pose = {"root": [0, 0, 0, 0, 1, 0, 1]}
    walk = {"people": [{"light": [0, 0, 1], "dark": [0, 0, .4], "joints": {"root": ["", [0, 0, 0]]}, "balls": [["root", [0, 1, 0], [.2, .8, .2], False]]}], "props": [{"kind": "stool", "x": .5, "z": 0, "turn": 0, "size": [.4, .4, .4]}],
            "frames": [{"pos": [1, 1.5, 1], "aim": [0, 1, 0], "lens": 20, "people": [pose]}] * 2}
    f = BL.write_job(tmp_path / "job.json", do=["build", "views", "glb"], spec=spec, library=str(tmp_path), out=str(tmp_path), size=[64, 36], samples=1, plan=True, gpu="")
    r = subprocess.run(BL.command(BL.find(), f), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    h = BL.Heard(lambda p, s: None)
    [h.line(x) for x in r.stdout.splitlines()]
    assert r.returncode == 0 and h.done, r.stdout[-1500:] + r.stderr[-800:]
    assert {(n["what"], n["a"]) for n in h.said["notes"]} == {("moved", "desk"), ("overlap", "case"), ("moved", "lamp"), ("door", "cupboard")}
    assert -1.5 <= h.said["things"]["desk"][0] < -1.45 and abs(h.said["things"]["cup"][2] - .75) < .02
    x0, x1, y0, y1, z0, z1 = h.said["things"]["lamp"]
    assert x1 == pytest.approx(1.494, abs=.01) and x1 - x0 == pytest.approx(.4, abs=.01) and z1 <= 1.5 and y1 <= 2.7          # flat on its wall, and inside the room
    assert h.said["things"]["bulb"][3] == pytest.approx(2.7, abs=.01)
    boxes = h.said["things"].values()
    assert h.said["views"] and not any(b[0] < v["pos"][0] < b[1] and b[2] < v["pos"][1] < b[3] and b[4] < v["pos"][2] < b[5] for v in h.said["views"] for b in boxes)          # nobody stands in a cupboard
    assert all((tmp_path / n).stat().st_size > 100 for n in ("set.blend", "set.glb", "plan.png", "corner_1.png"))
    f = BL.write_job(tmp_path / "walk" / "job.json", do=["walk"], blend=str(tmp_path / "set.blend"), spec=spec, library=str(tmp_path), out=str(tmp_path / "walk"), walk=walk, size=[64, 36], samples=1, gpu="")
    r = subprocess.run(BL.command(BL.find(), f), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert r.returncode == 0 and (tmp_path / "walk" / "00001.png").is_file() and (tmp_path / "walk" / "empty.png").is_file(), r.stdout[-1500:]


@pytest.mark.skipif(not BL.find(), reason="Blender is not installed")
def test_the_real_one_takes_a_model(tmp_path):
    """A table as OBJ, far from the middle and ten times too large: it is packed, sized and put in the middle."""
    (tmp_path / "t.obj").write_text("".join(f"v {500 + 20 * x} {300 + 10 * y} {700 + 10 * z}\n" for x in (0, 1) for y in (0, 1) for z in (0, 1)) + "f 1 2 4 3\nf 5 7 8 6\nf 1 5 6 2\nf 3 4 8 7\nf 1 3 7 5\nf 2 6 8 4\n", encoding="utf-8")
    spec, _ = clean({"file": True, "scale": .1, "turn": 90})
    for job in (dict(do=["take"], source=str(tmp_path / "t.obj")), dict(do=["build", "views", "glb"], spec=spec, base=str(tmp_path / "source.blend"), size=[64, 36], samples=1, plan=False)):
        r = subprocess.run(BL.command(BL.find(), BL.write_job(tmp_path / "job.json", library=str(tmp_path), out=str(tmp_path), gpu="", **job)), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        h = BL.Heard(lambda p, s: None)
        [h.line(x) for x in r.stdout.splitlines()]
        assert r.returncode == 0 and h.done, r.stdout[-1500:] + r.stderr[-500:]
    assert h.said["box"] == pytest.approx([1, 1, 2], abs=.01) and h.said["views"] and (tmp_path / "set.glb").stat().st_size > 200


ODD = '''
import bpy, sys
out = sys.argv[-1]; sc = bpy.context.scene; bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
def box(name, x, size, col=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, size[2] / 2)); o = bpy.context.object; o.name, o.scale = name, size
    if col: [c.objects.unlink(o) for c in list(o.users_collection)]; col.objects.link(o)
    return o
lib = box("linked", 7, (2, 2, 2)); bpy.data.libraries.write(out + "/lib.blend", {lib}); bpy.data.objects.remove(lib)
with bpy.data.libraries.load(out + "/lib.blend", link=True) as (a, b): b.objects = ["linked"]
sc.collection.objects.link(b.objects[0])
half = box("half", 11, (2, 2, 3)); m = half.modifiers.new("m", "ARRAY"); m.count = 2; m.relative_offset_displace = (1, 0, 0)
things = bpy.data.collections.new("things"); inst = bpy.data.objects.new("an instance", None); box("chair", 0, (1, 1, 1), things); inst.instance_type = "COLLECTION"; inst.instance_collection = things; inst.location.x = 9; sc.collection.objects.link(inst)
refs = bpy.data.collections.new("refs"); sc.collection.children.link(refs); refs.hide_render = True; box("far away", 90, (1, 1, 1), refs); l = bpy.data.objects.new("off", bpy.data.lights.new("off", "SUN")); refs.objects.link(l)
bpy.ops.mesh.primitive_plane_add(size=900); bpy.context.object.name = "ceiling"
c = bpy.data.objects.new("view: x", bpy.data.cameras.new("c")); sc.collection.objects.link(c); c.location = (0, 0, 50); k = sc.timeline_markers.new("F_01", frame=1); k.camera = c
if hasattr(sc.render.image_settings, "media_type"): sc.render.image_settings.media_type = "VIDEO"
else: sc.render.image_settings.file_format = "FFMPEG"
sc.render.use_border = True; sc.render.border_max_x = .1
bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children["refs"]
bpy.context.view_layer.objects.active = half; half.select_set(True); bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.wm.save_as_mainfile(filepath=out + "/odd.blend")
'''
LOOK = '''
import bpy, json
bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); out = {}
for i in dg.object_instances:
    if i.object.type == "MESH" and i.show_self: p = [i.matrix_world @ __import__("mathutils").Vector(c) for c in i.object.bound_box]; out[i.object.name] = [round(min(v.x for v in p), 2), round(max(v.x for v in p), 2), i.object.hide_render]
print("@@ seen", json.dumps(out))
'''


@pytest.mark.skipif(not BL.find(), reason="Blender is not installed")
def test_the_real_one_is_not_misled_by_a_lived_in_file(tmp_path):
    """Left in edit mode, set to video, with a border, a marker that chooses the camera, linked and instanced things, a hidden collection that is the active one, an endless ground."""
    (tmp_path / "odd.py").write_text(ODD, encoding="utf-8")
    (tmp_path / "look.py").write_text(LOOK, encoding="utf-8")
    run = lambda *a: subprocess.run([BL.find(), "-b", *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)          # noqa: E731
    made = run("--factory-startup", "--python-exit-code", "3", "-P", tmp_path / "odd.py", "--", tmp_path)
    assert made.returncode == 0, made.stdout[-900:] + made.stderr[-900:]
    spec, _ = clean({"file": True})
    frame = {"pos": [0, 1, 4], "aim": [0, 1, 0], "lens": 24, "people": [{"root": [0, 0, 0, 0, 0, 0, 1]}]}
    walk = {"people": [{"light": [0, 0, 1], "dark": [0, 0, .4], "joints": {"root": ["", [0, 0, 0]]}, "balls": [["root", [0, 1, 1.5], [.4, .8, .4], False]]}], "props": [], "frames": [frame]}
    for job in (dict(do=["take"], source=str(tmp_path / "odd.blend")), dict(do=["build", "views", "glb"], spec=spec, base=str(tmp_path / "source.blend"), plan=False), dict(do=["walk"], blend=str(tmp_path / "set.blend"), spec=spec, walk=walk)):
        r = subprocess.run(BL.command(BL.find(), BL.write_job(tmp_path / "job.json", library=str(tmp_path), out=str(tmp_path), gpu="", size=[64, 36], samples=4, **job)), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        h = BL.Heard(lambda p, s: None)
        [h.line(x) for x in r.stdout.splitlines()]
        assert r.returncode == 0 and h.done, r.stdout[-1500:] + r.stderr[-500:]
        if "build" in job["do"]:
            assert h.said["box"] == pytest.approx([8, 3, 2], abs=.05) and h.said["light"][0] > .02                     # from 6 to 14, without the ground and what is hidden; and it was lit
    (tmp_path / "lib.blend").unlink()
    def seen(x): return json.loads(next(y for y in x.stdout.splitlines() if y.startswith("@@ seen"))[8:])
    there = seen(run("--factory-startup", tmp_path / "set.blend", "-P", tmp_path / "look.py"))
    assert there["linked"][:2] == [-4, -2] and there["half"][:2] == [0, 4] and there["chair"][:2] == [-1.5, -.5]
    (tmp_path / "glb.py").write_text("import bpy, sys\nbpy.ops.wm.read_factory_settings(use_empty=True)\nbpy.ops.import_scene.gltf(filepath=sys.argv[-1])\n" + LOOK, encoding="utf-8")
    light = seen(run("--factory-startup", "-P", tmp_path / "glb.py", "--", tmp_path / "set.glb"))
    assert light["half"][:2] == [0, 4] and "far away" not in light
    from PIL import Image
    a, b = Image.open(tmp_path / "00000.png").convert("RGB").getpixel((32, 18)), Image.open(tmp_path / "empty.png").convert("RGB")
    c = b.getpixel((b.width // 2, b.height // 2))
    assert a[2] > a[0] + 30 and not c[2] > c[0] + 30, (a, c)                                                            # the blue figure is in the film, and not in the first view


SPEC = {"room": {"w": 4, "d": 3}, "things": [{"id": "t", "shape": "table"}]}


def test_a_shot_gets_the_sides_of_a_place_it_wants(house):
    """Every set is a place with a name; large pictures of what a shot is given are taken before it is rendered."""
    from forgehub_core import characters as C, places as PL
    c = house
    op = lambda o, **a: c.post(f"/api/projects/{c.pid}/ops", json={"op": o, "args": a}).json()["result"]      # noqa: E731
    home = op("add_character", name="Study", kind="place", desc="an old study")
    made = c.post(f"/api/projects/{c.pid}/sets", json={"spec": SPEC, "place": home}).json()
    done(c, made["job"])
    c.post(f"/api/projects/{c.pid}/sets", json={"spec": SPEC, "name": "My Den"})
    data = c.get(f"/api/projects/{c.pid}").json()
    who = {x["name"]: x for x in data["characters"]}
    assert who["Study"]["set"] == made["set"] and who["Study"]["grade"] == "fine" and who["MyDen"]["kind"] == "place"
    views = [v["name"] for v in next(s for s in data["sets"] if s["id"] == made["set"])["views"]]
    given = lambda picks: [Path(f).stem.replace("_", " ") for f in next(x for x in PL.people(data, picks) if x["id"] == home)["refs"]]      # noqa: E731
    assert given({home: views[:1]}) == views[:1] and given({home: []}) == [] and len(given(None)) == min(3, len([v for v in views if v.startswith("corner")]) or len(views)) and given({home: ["gone"]}) == given(None)[:1]
    assert PL.to_take(data, Path(data["folder"]), {home: views[:1]}, [home]) == {made["set"]: views[:1]}
    job = c.post(f"/api/projects/{c.pid}/sets/{made['set']}/photos", json={"views": views[:1], "quiet": True}).json()
    done(c, job)
    assert PL.to_take(data, Path(data["folder"]), {home: views[:1]}, [home]) == {} and not [a for a in c.get(f"/api/projects/{c.pid}").json()["assets"] if a["kind"] == "image"]
    sid = op("add_shot", params={"prompt": "He reads in @Study", "place_views": {home: views[:1]}})
    text, refs, _ = C.put_in("He reads in @Study", [], [C.brought(x) for x in PL.people(data, {home: views[:1]})], kind=lambda f: "image", absolute=lambda f: PL.large(str(Path(data["folder"]) / f)))
    assert "from the camera position of <Picture 1>" in text and Path(refs[0]).parent.name == "photo"
    # removing the 3D leaves the place; removing the place takes its 3D along
    op("delete_set", id=made["set"])
    now = c.get(f"/api/projects/{c.pid}").json()
    assert next(x for x in now["characters"] if x["id"] == home)["grade"] == "" and sid in now["shots"]
    op("delete_character", id=who["MyDen"]["id"])
    assert c.get(f"/api/projects/{c.pid}").json()["sets"] == []


def test_a_place_goes_to_other_projects_with_its_3d(house):
    c = house
    made = c.post(f"/api/projects/{c.pid}/sets", json={"spec": SPEC, "name": "Den"}).json()
    done(c, made["job"])
    here = c.get(f"/api/projects/{c.pid}").json()
    den = next(x for x in here["characters"] if x["name"] == "Den")
    kept = c.post(f"/api/projects/{c.pid}/characters/{den['id']}/shelve").json()[0]
    assert kept["set"]["views"] and not list(Path(kept["folder"]).rglob("*.blend"))
    other = c.post("/api/projects", json={"name": "two"}).json()["id"]
    for _ in range(2):                                                                                     # the second time it is brought up to date
        c.post(f"/api/projects/{other}/characters/take", json={"id": kept["id"]})
        q = c.get(f"/api/projects/{other}").json()
        assert len(q["sets"]) == 1 and q["characters"][0]["set"] == q["sets"][0]["id"] != made["set"] and q["characters"][0]["grade"] == "fine"
        assert all((Path(q["folder"]) / v["file"]).is_file() and q["sets"][0]["id"] in v["file"] for v in q["sets"][0]["views"])
    done(c, c.post(f"/api/projects/{other}/sets/{q['sets'][0]['id']}/photos", json={}).json())                  # its large file is built again
    from forgehub_core.projects import ProjectStore
    store = ProjectStore(Path(here["folder"]).parent)
    nxt = store.next_episode(c.pid, "three")
    assert [s["id"] for s in nxt.data["sets"]] == [made["set"]] and (nxt.folder / nxt.data["sets"][0]["glb"]).is_file()


def test_a_set_goes_to_the_place_that_asked_for_it(house):
    c, url = house, f"/api/projects/{house.pid}"
    op = lambda o, **a: c.post(f"{url}/ops", json={"op": o, "args": a}).json().get("result")      # noqa: E731
    now = lambda: c.get(url).json()      # noqa: E731
    pause = lambda on: c.post("/api/queue", json={"pause": on})      # noqa: E731
    cafe = op("add_character", name="Cafe", kind="place", desc="a cafe")
    pause(True)
    r = c.post(f"{url}/sets", json={"spec": {**SPEC, "name": "Cafe"}, "place": cafe}).json()
    c.post(f"{url}/undo")                                                                # the set is undone, the place is still there
    pause(False)
    assert done(c, r["job"])["status"] == "done"
    assert [(x["name"], x["set"]) for x in now()["characters"]] == [("Cafe", r["set"])]
    op("update_set", id=r["set"], names={"corner 1": "the window"})
    pause(True)
    j = c.post(f"{url}/sets/{r['set']}/change", json={"change": {"room": {"w": 6}}}).json()["job"]
    op("update_set", id=r["set"], names={"corner 1": "the door"})
    pause(False)
    done(c, j)
    assert now()["sets"][0]["names"] == {"corner 1": "the door"}
    op("update_character", id=cafe, name="Old")                                         # the set keeps its name; the assistant goes by the place
    new = op("add_character", name="Cafe", kind="place", desc="another")
    from forgehub_core.tools import TOOLS
    class Desk:
        pid = staticmethod(lambda a: c.pid)
        asked: list = []
        def data(self, a): return type("P", (), {"id": c.pid, "data": now()}), {}
        def call(self, how, path, body): self.asked.append((path, body)); return {"job": {"id": "j"}, "set": "s"}
    d = Desk()
    TOOLS["build_place"].run(d, {"place": "Cafe"})
    assert d.asked[0][0].endswith("/sets") and d.asked[0][1]["place"] == new
    pause(True)
    a = c.post(f"{url}/sets", json={"spec": SPEC, "place": new}).json()
    b = c.post(f"{url}/sets", json={"spec": SPEC, "place": new}).json()                   # asked for twice: the first is given up
    assert a["set"] not in [s["id"] for s in now()["sets"]]
    op("delete_character", id=new)
    pause(False)
    done(c, b["job"])
    assert [x["name"] for x in now()["characters"]] == ["Old"] and len(now()["sets"]) == 1    # nobody wants it any more


def test_large_pictures_come_before_the_shots_that_wait_for_them():
    from forgehub_core.jobs import Job, JobQueue
    mk = lambda **m: Job(kind="tela", title="x", params={}, command=["x"], env={}, output="", meta={"project": "p", **m})      # noqa: E731
    photo, shot, still, other = mk(set="s", sides=["a"], for_shots=["1"]), mk(shot="1"), mk(board={"shot": "1"}), mk(shot="2")
    assert JobQueue._after(shot, photo) and JobQueue._after(still, photo) and not JobQueue._after(other, photo)


def test_one_walks_in_and_takes_pictures_that_outlive_a_change(house):
    c, url = house, f"/api/projects/{house.pid}/sets"
    op = lambda o, **a: c.post(f"/api/projects/{c.pid}/ops", json={"op": o, "args": a})      # noqa: E731
    sid = c.post(url, json={"spec": {"name": "a", "room": {"w": 4, "d": 3}}}).json()
    done(c, sid["job"])
    sid, now = sid["set"], lambda: c.get(f"/api/projects/{c.pid}").json()["sets"][0]
    eye = {"pos": [1, 1.5, 1], "aim": [0, 1, 0], "lens": 35}
    c.post("/api/queue", json={"pause": True})
    one, two = (c.post(f"{url}/{sid}/shoot", json={**eye, "tall": t}).json() for t in (False, True))
    assert (one["view"], two["view"]) == ("photo 1", "photo 2") and one["job"]["id"] == two["job"]["id"]           # one go for all that wait
    c.post("/api/queue", json={"pause": False})
    assert done(c, one["job"])["status"] == "done"
    assert [v["name"] for v in now()["views"]] == ["corner 1", "photo 1", "photo 2"] and now()["views"][2]["tall"] and now()["views"][1]["pos"] == [1, 1.5, 1]
    for bad in ({}, {**eye, "aim": eye["pos"]}, {**eye, "lens": "x"}, {**eye, "pos": [1, 2]}):
        assert c.post(f"{url}/{sid}/shoot", json=bad).status_code == 400
    assert done(c, c.post(f"{url}/{sid}/change", json={"change": {"room": {"w": 6}}}).json()["job"])["status"] == "done"
    assert [v["name"] for v in now()["views"]] == ["corner 1", "photo 1", "photo 2"] and now()["built"] in now()["views"][1]["file"]
    op("drop_set_cam", id=sid, name="photo 1")
    assert [v["name"] for v in now()["views"]] == ["corner 1", "photo 2"] and op("drop_set_cam", id=sid, name="corner 1").status_code >= 400
    assert c.post(f"{url}/{sid}/shoot", json=eye).json()["view"] == "photo 3"                                     # no number twice


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_chosen_sides_become_photographs_on_one_sheet(house):
    from PIL import Image
    from forgehub_core import places as PL
    c, url, app = house, f"/api/projects/{house.pid}/sets", house.app
    sid = c.post(url, json={"spec": {"name": "a", "room": {"w": 4, "d": 3}}}).json()
    done(c, sid["job"])
    sid, now = sid["set"], lambda: c.get(f"/api/projects/{c.pid}").json()["sets"][0]
    done(c, c.post(f"{url}/{sid}/shoot", json={"pos": [1, 1, 1], "aim": [0, 1, 0], "lens": 30}).json()["job"])
    names = [v["name"] for v in now()["views"]]
    for v in now()["views"]:
        Image.new("RGB", (768, 432)).save(app.state.projects.get(c.pid).abs(v["file"]))
    assert c.post(f"{url}/{sid}/real", json={"views": names}).status_code >= 400 and c.post(f"{url}/{sid}/real", json={"views": ["no"], "image": {"checkpoint": "m"}}).status_code >= 400
    c.post("/api/queue", json={"pause": True})
    r = c.post(f"{url}/{sid}/real", json={"views": names, "look": "an old stall.", "image": {"checkpoint": "h3_image.safetensors", "ref_images": ["x"], "prompt": "no"}}).json()
    assert len(r) == 2 and now()["look"] == "an old stall."                                                       # the large pictures come first
    job = app.state.queue.jobs[r[1]["id"]]
    assert "two pictures in" in job.params["prompt"] and "an old stall" in job.params["prompt"] and job.params["ref_images"] == []
    for n in names:                                                                                              # what the first job would leave
        big = Path(app.state.projects.get(c.pid).abs(now()["views"][0]["file"])).parent / "photo" / f"{n.replace(' ', '_')}.png"
        big.parent.mkdir(exist_ok=True)
        Image.new("RGB", (1344, 768), (200, 0, 0) if n == names[0] else (0, 0, 200)).save(big)
    subprocess.run(job.pre[0], check=True)
    sheet = Path(job.temp_files[-1])
    Path(job.output).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(sheet, job.output)
    job.post[-1]()
    v = now()["views"]
    folder = app.state.projects.get(c.pid)
    red, blue = (Image.open(folder.abs(x["real"])).convert("RGB") for x in v)
    assert red.size == (1344, 768) and red.getpixel((5, 5))[0] > 150 and blue.getpixel((5, 5))[2] > 150 and blue.getpixel((1340, 760))[2] > 150
    assert PL.picture(now(), v[0]) == v[0]["real"] and PL.picture({**now(), "plain": [names[0]]}, v[0]) == v[0]["file"]


def test_sheets_hold_wide_and_upright_ones():
    from forgehub_core.set3d import real as RL
    for tall in ([False], [True], [False] * 2, [False] * 4, [True] * 3, [False, True, True], [False] * 9):
        p = RL.plan(tall)
        assert p["width"] % 32 == p["height"] % 32 == 0 and len(p["boxes"]) == len(tall) and p["cols"] * p["rows"] >= len(tall)
        for (x, y, w, h), t in zip(p["boxes"], tall):
            assert 0 <= x and x + w <= p["width"] and 0 <= y and y + h <= p["height"] and (h > w) == t
    assert (lambda p: (p["cols"], p["rows"]))(RL.plan([False] * 4)) == (2, 2)


def test_here_is_where_one_looks():
    from forgehub_core.writer.set3d import standing
    assert standing("a cup", None) == standing("a cup", {"pos": "x"}) == "a cup"
    said = standing("a figurine here", {"pos": [1, 1.5, 2], "aim": [0, 1, 0], "hit": [0.2, 0.8, 0], "thing": "desk{}"})
    assert said.startswith("a figurine here\n") and "x 0.20, y 0.80, z 0.00, on desk:" in said
