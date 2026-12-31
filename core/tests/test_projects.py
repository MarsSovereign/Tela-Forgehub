import json
import sys
import time
import zipfile
from pathlib import Path

import pytest

from forgehub_core.projects import SCRATCH_ID, ProjectError, ProjectStore
from test_core import _client, fake_safetensors, roots  # noqa: F401  (shared fixture and helpers)


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


def test_scratch_project_always_exists_and_cannot_be_deleted(store):
    assert store.list()[0]["id"] == SCRATCH_ID
    with pytest.raises(ProjectError):
        store.delete(SCRATCH_ID)


def test_shots_routes_and_undo_redo(store):
    p = store.create("雨夜重逢")
    a = store.apply(p.id, "add_shot", {"name": "开场", "params": {"prompt": "rain"}})
    b = store.apply(p.id, "add_shot", {"name": "回头"})
    assert store.get(p.id).route("r1")["ids"] == [a, b]
    store.apply(p.id, "update_shot", {"id": a, "params": {"seconds": 3}})
    assert store.get(p.id).shot(a)["params"] == {"prompt": "rain", "seconds": 3}

    assert store.undo(p.id)
    assert store.get(p.id).shot(a)["params"] == {"prompt": "rain"}
    assert store.redo(p.id)
    assert store.get(p.id).shot(a)["params"]["seconds"] == 3

    # a new edit after undo drops the redo branch
    store.undo(p.id)
    store.apply(p.id, "update_shot", {"id": a, "name": "开场 2"})
    assert not store.redo(p.id)

    # saved to disk at once, and reopened the same
    fresh = ProjectStore(store.root)
    assert fresh.get(p.id).shot(a)["name"] == "开场 2"


def test_failed_op_leaves_the_project_untouched(store):
    p = store.create("x")
    before = json.dumps(store.get(p.id).data, sort_keys=True)
    with pytest.raises(ProjectError):
        store.apply(p.id, "set_active", {"shot": "nope", "take": "t"})
    with pytest.raises(ProjectError):
        store.apply(p.id, "add_shot", {"bogus": 1})
    assert json.dumps(store.get(p.id).data, sort_keys=True) == before
    assert not store.get(p.id).undo


def test_takes_stars_delete_and_restore(store):
    p = store.create("x")
    s = store.apply(p.id, "add_shot", {})
    t1 = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/a.mp4", "kind": "video"}})
    t2 = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/b.mp4", "kind": "video"}})
    shot = store.get(p.id).shot(s)
    assert [t["no"] for t in shot["takes"]] == [1, 2] and shot["active"] == t2
    store.apply(p.id, "star", {"take": t2})
    store.apply(p.id, "delete_take", {"shot": s, "id": t2})
    pr = store.get(p.id)
    assert pr.shot(s)["active"] == t1 and t2 not in pr.data["stars"]
    store.apply(p.id, "restore", {"kind": "take", "id": t2})
    assert [t["id"] for t in store.get(p.id).shot(s)["takes"]] == [t1, t2]

    store.apply(p.id, "delete_shot", {"id": s})
    assert s not in store.get(p.id).data["shots"] and store.get(p.id).route("r1")["ids"] == []
    store.apply(p.id, "restore", {"kind": "shot", "id": s})
    assert store.get(p.id).route("r1")["ids"] == [s]


def test_routes_share_shots_and_keep_one_per_scene(store):
    p = store.create("x")
    a = store.apply(p.id, "add_shot", {})
    b = store.apply(p.id, "add_shot", {})
    r2 = store.apply(p.id, "add_route", {"name": "分支 2", "ids": [a]})
    assert store.get(p.id).data["current_route"] == r2
    c = store.apply(p.id, "add_shot", {"name": "分支上的新镜头"})
    assert store.get(p.id).route(r2)["ids"] == [a, c]
    assert store.get(p.id).route("r1")["ids"] == [a, b]          # main route untouched
    store.apply(p.id, "delete_route", {"id": r2})
    assert store.get(p.id).data["current_route"] == "r1"
    with pytest.raises(ProjectError):
        store.apply(p.id, "delete_route", {"id": "r1"})


def test_import_export_zip_and_zip_slip(store, tmp_path):
    p = store.create("x")
    src = tmp_path / "face.png"
    src.write_bytes(b"img")
    made = store.import_files(p.id, [str(src), str(src)], bin="角色")
    assert [a["file"] for a in made] == ["media/face.png", "media/face_2.png"]
    s = store.apply(p.id, "add_shot", {})
    (p.folder / "takes").mkdir(exist_ok=True)
    for name in ("old.mp4", "cur.mp4"):
        (p.folder / "takes" / name).write_bytes(b"v")
        store.apply(p.id, "add_take", {"shot": s, "take": {"file": f"takes/{name}", "kind": "video"}})

    used = store.export_zip(p.id, tmp_path / "out" / "used.zip", mode="used")
    names = zipfile.ZipFile(used).namelist()
    assert "takes/cur.mp4" in names and "takes/old.mp4" not in names and "media/face.png" in names

    q = store.import_zip(used)
    assert q.data["name"] == p.data["name"] + " 2"
    assert q.id != p.id and (q.folder / "takes" / "cur.mp4").read_bytes() == b"v"
    assert len(q.shot(s)["takes"]) == 1

    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("project.json", json.dumps({"format": "forgehub-project", "name": "evil"}))
        z.writestr("../../escaped.txt", "x")
    store.import_zip(evil)
    assert not (tmp_path / "escaped.txt").exists()


def test_delete_project_goes_to_trash(store):
    p = store.create("x")
    moved = store.delete(p.id)
    assert Path(moved).is_dir() and p.id not in [x["id"] for x in store.list()]


def test_render_lands_in_the_project_as_a_new_version(tmp_path, roots, monkeypatch):
    monkeypatch.setattr("forgehub_core.app.opens", lambda *a: True)          # what the stand-in writes is no video
    fake = tmp_path / "fake_tela.py"
    fake.write_text("import sys\nout = sys.argv[sys.argv.index('-o') + 1]\nopen(out, 'wb').write(b'mp4')\n")
    c = _client(tmp_path, roots)
    import forgehub_core.engines.shot_render as t
    orig = t.compile_video

    def fake_compile(*a, **kw):
        plan = orig(*a, **kw)
        plan.cmd = [sys.executable, str(fake), *plan.cmd[2:]]
        return plan
    t.compile_video = fake_compile
    try:
        pid = c.post("/api/projects", json={"name": "测试"}).json()["id"]
        r = c.post(f"/api/projects/{pid}/ops", json={"op": "add_shot", "args": {
            "name": "狐狸", "params": {"prompt": "fox", "checkpoint": "H3/ckpt.safetensors"}}}).json()
        sid = r["result"]
        url = f"/api/projects/{pid}/shots/{sid}/render"
        r = c.post(url, json={"overrides": {"checkpoint": ""}})
        assert r.status_code == 422 and r.json()["detail"]["missing"] == ["checkpoint"]
        r = c.post(url, json={"overrides": {"seconds": 40}})
        assert r.status_code == 409 and r.json()["detail"]["reminders"][0]["code"] == "too_long"
        job = c.post(url, json={"stage": "draft"}).json()
        assert "/takes/" in job["output"].replace("\\", "/")
        for _ in range(100):
            j = next(x for x in c.get("/api/jobs").json() if x["id"] == job["id"])
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
    finally:
        t.compile_video = orig
    assert j["status"] == "done", j
    proj = c.get(f"/api/projects/{pid}").json()
    take = proj["shots"][sid]["takes"][0]
    assert take["file"].startswith("takes/") and take["stage"] == "draft" and take["seed"] >= 1
    assert proj["shots"][sid]["active"] == take["id"]
    # the new version is not an undo step: Ctrl+Z must not throw a render away.
    # Undoing the shot's creation moves the shot, with its version, to the trash list.
    after = c.post(f"/api/projects/{pid}/undo").json()["project"]
    assert sid not in after["shots"] and after["trashed_shots"][0]["takes"][0]["id"] == take["id"]
    back = c.post(f"/api/projects/{pid}/redo").json()["project"]
    assert back["shots"][sid]["takes"][0]["id"] == take["id"]
    assert c.get("/media", params={"path": str(Path(proj["folder"]) / take["file"])}).content == b"mp4"


def test_old_history_moves_into_the_scratch_project(tmp_path, roots):
    data = tmp_path / "data"
    out = tmp_path / "outputs" / "a.mp4"
    out.parent.mkdir(parents=True)
    out.write_bytes(b"old")
    data.mkdir()
    (data / "history.jsonl").write_text(json.dumps({"id": "j1", "title": "旧的狐狸", "output": str(out),
                                                     "params": {"prompt": "fox", "seed": 5}, "seconds": 3}) + "\n",
                                        encoding="utf-8")
    c = _client(tmp_path, roots)
    proj = c.get(f"/api/projects/{SCRATCH_ID}").json()
    shot = next(iter(proj["shots"].values()))
    assert shot["name"] == "旧的狐狸" and shot["takes"][0]["seed"] == 5
    # only once
    c2 = _client(tmp_path, roots)
    assert len(c2.get(f"/api/projects/{SCRATCH_ID}").json()["shots"]) == 1


def test_undo_keeps_versions_rendered_after_the_edit(store):
    p = store.create("x")
    s = store.apply(p.id, "add_shot", {"params": {"prompt": "a"}})
    store.apply(p.id, "update_shot", {"id": s, "params": {"prompt": "b"}})
    store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/x.mp4"}}, undoable=False)
    store.undo(p.id)                       # the prompt goes back, the render stays
    shot = store.get(p.id).shot(s)
    assert shot["params"]["prompt"] == "a" and len(shot["takes"]) == 1 and shot["active"]


def test_a_script_leaves_the_shots_that_are_there_as_they_are(store):
    from forgehub_core import routes as R
    pid = store.create("p").id

    def used(sid):
        d = store.get(pid)
        return R.params_of(d.data, d.route("r1"), sid)

    first = store.apply(pid, "apply_script", {"look": "dusk", "shots": [{"prompt": "a"}]})[0]
    assert used(first)["prompt"] == "dusk\na" and store.get(pid).data["defaults"]["style"] == "dusk"
    store.apply(pid, "set_defaults", {"params": {"size": "320x576"}, "follow": True})
    new = store.apply(pid, "apply_script", {"look": "dawn", "shots": [{"prompt": "b"}, {"prompt": "c"}], "like": first})
    assert used(first)["prompt"] == "dusk\na" and [used(x)["prompt"] for x in new] == ["dawn\nb", "dawn\nc"]
    assert used(new[0])["size"] == "320x576"


def test_back_to_an_earlier_state(store, monkeypatch):
    p = store.create("p")
    a = store.apply(p.id, "add_shot", {"name": "one"})
    then = store.revisions(p.id)[0]["id"]
    time.sleep(0.01)
    store.apply(p.id, "rename", {"name": "other"})
    store.apply(p.id, "delete_shot", {"id": a})
    assert store.revisions(p.id)[0]["changed"][-1] == "one"
    store.restore(p.id, then)
    assert store.get(p.id).data["name"] == "p" and a in store.get(p.id).data["shots"]
    assert store.undo(p.id) and store.get(p.id).data["name"] == "other"
    with pytest.raises(ProjectError):
        store.restore(p.id, "../project")
    monkeypatch.setattr("forgehub_core.projects.MAX_REVISIONS", 2)
    rev = store.get(p.id).folder / "revisions"
    for f in rev.glob("*.json"):
        f.unlink()
    for ms in (3_600_000, 3_600_500, 7_200_000, 7_300_000):          # two hours, two states each
        (rev / f"{ms}.json").write_text("{}", encoding="utf-8")
    store.apply(p.id, "rename", {"name": "z"})
    assert {"3600500.json", "7300000.json"} <= {f.name for f in rev.glob("*.json")} and not (rev / "3600000.json").exists()


def test_first_shots_of_a_script_use_the_scene_as_it_is_set(tmp_path):
    from forgehub_core import routes as R
    s = ProjectStore(tmp_path)
    pr = s.create("p")
    sc = pr.data["scenes"][0]["id"]
    s.apply(pr.id, "update_scene", {"id": sc, "settings": {"params": {"checkpoint": "m", "size": "640x352", "_recipe": "r"}}})
    shots = [{"title": "a", "prompt": "x"}, {"title": "b", "prompt": "y", "join": "continue"}]
    of = lambda i: R.params_of(pr.data, pr.route(pr.data["current_route"]), i)      # noqa: E731
    for look in ("", "warm"):
        for i in s.apply(pr.id, "apply_script", {"look": look, "shots": shots}):
            assert of(i)["checkpoint"] == "m" and of(i)["size"] == "640x352"


def test_redoing_a_delete_deletes_again(store):
    p = store.create("redo")
    s = store.apply(p.id, "add_shot", {"name": "a"})
    one = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/1.mp4"}}, undoable=False)
    two = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/2.mp4"}}, undoable=False)
    store.apply(p.id, "delete_take", {"shot": s, "id": two})
    store.undo(p.id)
    assert [t["id"] for t in p.data["shots"][s]["takes"]] == [one, two]
    store.redo(p.id)
    assert [t["id"] for t in p.data["shots"][s]["takes"]] == [one] and [t["id"] for t in p.data["trashed_takes"]] == [two]


def test_a_version_back_from_the_trash_has_its_own_number(store):
    p = store.create("no")
    s = store.apply(p.id, "add_shot", {"name": "a"})
    t = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/1.mp4"}})
    store.apply(p.id, "delete_take", {"shot": s, "id": t})
    store.apply(p.id, "restore", {"kind": "take", "id": t})
    assert p.data["shots"][s]["active"] == t                    # the only one is the one shown
    store.apply(p.id, "delete_take", {"shot": s, "id": t})
    store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/2.mp4"}})
    store.apply(p.id, "restore", {"kind": "take", "id": t})
    assert sorted(x["no"] for x in p.data["shots"][s]["takes"]) == [1, 2]


def test_a_new_shot_never_takes_a_used_name(store):
    p = store.create("names")
    a, _, _ = (store.apply(p.id, "add_shot", {}) for _ in range(3))
    store.apply(p.id, "delete_shot", {"id": a})
    store.apply(p.id, "add_shot", {})
    names = [x["name"] for x in p.data["shots"].values()]
    assert len(set(names)) == 3
    with pytest.raises(ProjectError):
        store.apply(p.id, "add_shot", {"scene": "gone"})
    with pytest.raises(ProjectError, match="not on this route"):
        store.apply(p.id, "retake", {"route": p.data["routes"][0]["id"], "shot": a})


@pytest.mark.parametrize("back", ["undo", "restore"])
def test_a_shot_deleted_while_rendering_brings_its_version_back(store, back):
    p = store.create("late")
    s = store.apply(p.id, "add_shot", {"name": "a"})
    store.apply(p.id, "delete_shot", {"id": s})
    t = store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/1.mp4"}}, undoable=False)
    assert s not in p.data["shots"]
    if back == "undo":
        store.undo(p.id)
    else:
        store.apply(p.id, "restore", {"kind": "shot", "id": s})
    assert [x["id"] for x in p.data["shots"][s]["takes"]] == [t] and p.data["shots"][s]["active"] == t
    if back == "undo":
        store.redo(p.id)
        assert s not in p.data["shots"] and [len(x["takes"]) for x in p.data["trashed_shots"]] == [1]


def test_a_still_becomes_the_first_frame_or_is_pinned_next_to_the_characters(store):
    p = store.create("boards")
    a, b, c = (store.apply(p.id, "add_shot", {"params": {"prompt": x}}) for x in ("a door", "@Ann waits", "goes on"))
    store.apply(p.id, "add_character", {"name": "Ann", "refs": ["media/ann.png"]})
    rid = p.data["current_route"]
    store.apply(p.id, "set_join", {"route": rid, "shot": c, "head": 22})
    for s in (a, b, c):
        store.apply(p.id, "set_board", {"shot": s, "file": f"takes/{s}.png"}, undoable=False)
    store.undo(p.id)
    store.redo(p.id)
    q = {s: p.data["shots"][s] for s in (a, b, c)}
    assert all(q[s]["board"] == f"takes/{s}.png" for s in q)                   # drawn pictures outlive undo
    assert store.apply(p.id, "use_boards", {"route": rid}) == 2
    q = {s: p.data["shots"][s]["params"] for s in (a, b, c)}
    assert q[a]["first_frame"] == f"takes/{a}.png" and "mid_frames" not in q[a]
    assert q[b]["mid_frames"] == [{"file": f"takes/{b}.png", "at": 0}] and "first_frame" not in q[b]
    assert "first_frame" not in q[c] and "mid_frames" not in q[c]              # it starts with the last frames of the one before
    store.apply(p.id, "set_board", {"shot": b, "file": "takes/new.png"})
    assert p.data["shots"][b]["params"]["mid_frames"] == [{"file": "takes/new.png", "at": 0}]
    store.apply(p.id, "use_boards", {"route": rid, "on": False})
    assert not any(k in p.data["shots"][s]["params"] for s in (a, b) for k in ("first_frame", "mid_frames"))
    store.apply(p.id, "set_board", {"shot": a})
    store.undo(p.id)
    store.redo(p.id)
    assert p.data["shots"][a]["board"] == ""


def test_a_zip_has_what_is_used_even_when_it_left_the_library(store, tmp_path):
    p = store.create("x")
    src = tmp_path / "hum.wav"
    src.write_bytes(b"s")
    (p.folder / "secret.txt").write_text("x")
    a, b = store.import_files(p.id, [str(src), str(src)])
    store.apply(p.id, "update_route", {"id": p.data["routes"][0]["id"], "sounds": [{"id": "m1", "track": "music", "file": a["file"], "name": "n", "start": 0}]})
    for x in (a, b):
        store.apply(p.id, "delete_asset", {"id": x["id"]})
    store.apply(p.id, "add_shot", {"params": {"prompt": "../../secret.txt and/or C:/Windows/win.ini"}})
    names = lambda mode: set(zipfile.ZipFile(store.export_zip(p.id, tmp_path / f"{mode}.zip", mode=mode)).namelist())      # noqa: E731
    assert names("used") == {"project.json", a["file"]} and names("all") == {"project.json", a["file"], b["file"]}
    assert not list(tmp_path.glob("*.part"))


def test_emptying_the_trash_leaves_what_is_used(store, tmp_path, monkeypatch):
    p = store.create("x")
    src = tmp_path / "hum.wav"
    src.write_bytes(b"12345")
    used, gone, busy, here = store.import_files(p.id, [str(src)] * 4)
    store.apply(p.id, "update_route", {"id": p.data["routes"][0]["id"], "sounds": [{"id": "m1", "track": "music", "file": used["file"], "name": "n", "start": 0}]})
    for x in (used, gone, busy):
        store.apply(p.id, "delete_asset", {"id": x["id"]})
    thrown = []
    monkeypatch.setattr("forgehub_core.projects.recycle", thrown.extend)
    assert store.empty_trash(p.id, [{"src": str(p.folder / busy["file"])}]) == 5
    assert [f.name for f in thrown] == [Path(gone["file"]).name]
    assert not p.data.get("trashed_assets") and [a["id"] for a in p.data["assets"]] == [here["id"]] and not store.undo(p.id)


def test_next_episode_brings_the_cast_and_the_look_but_no_shots(store):
    p = store.create("ep 1")
    for n in ("face.png", "style.png", "other.png"):
        (p.folder / "media" / n).write_bytes(n.encode())
        store.apply(p.id, "add_assets", {"items": [{"name": n, "file": f"media/{n}", "kind": "image"}]})
    p.data["characters"].append({"id": "c1", "name": "Fox", "desc": "a fox", "refs": ["media/face.png"], "voice": ""})
    p.data["defaults"] = {"style": "watercolor", "ref_items": ["media/style.png"]}
    store.apply(p.id, "add_shot", {"name": "one", "params": {"prompt": "@Fox (S1) says: <d>[English] Wait!</d>"}})
    q = store.next_episode(p.id, "ep 2")
    assert q.id != p.id and not q.data["shots"] and q.data["routes"][0]["ids"] == []
    assert q.data["characters"] == p.data["characters"] and q.data["characters"] is not p.data["characters"]
    assert q.data["defaults"]["style"] == "watercolor"
    assert q.data["before"] == "1. one Fox「Wait!」"
    made = store.apply(q.id, "apply_script", {"look": "watercolor", "shots": [{"title": "a", "prompt": "x"}]})
    assert store.get(q.id).data["shots"][made[0]]["params"] == {"prompt": "watercolor\nx", "seconds": 5, "_shared": True}
    store.undo(q.id)
    assert sorted(a["name"] for a in q.data["assets"]) == ["face.png", "style.png"]
    assert (q.folder / "media" / "face.png").read_bytes() == b"face.png" and not (q.folder / "media" / "other.png").exists()
    assert store.get(q.id).data["characters"][0]["name"] == "Fox"


def test_a_scene_can_go_and_its_shots_come_back(tmp_path):
    import pytest

    from forgehub_core.projects import ProjectError, ProjectStore
    s = ProjectStore(tmp_path)
    pid = s.create("p").id
    op, d = (lambda what, **a: s.apply(pid, what, a)), s.get(pid)
    first = d.data["scenes"][0]["id"]
    with pytest.raises(ProjectError):
        op("delete_scene", id=first)
    two = op("add_scene", name="two")
    rid = next(r["id"] for r in d.data["routes"] if r["scene"] == two)
    op("switch_route", id=rid)
    sid = op("add_shot", name="x")
    assert d.data["shots"][sid]["scene"] == two
    op("delete_scene", id=two)
    assert [x["id"] for x in d.data["scenes"]] == [first] and sid not in d.data["shots"] and all(r["scene"] == first for r in d.data["routes"])
    assert any(r["id"] == d.data["current_route"] for r in d.data["routes"])
    op("restore", kind="shot", id=sid)
    assert d.data["shots"][sid]["scene"] == first
    s.undo(pid), s.undo(pid)
    assert len(d.data["scenes"]) == 2 and d.data["shots"][sid]["scene"] == two


def test_a_new_route_starts_empty(tmp_path):
    from forgehub_core.projects import ProjectStore
    s = ProjectStore(tmp_path)
    pid = s.create("p").id
    rid = s.apply(pid, "add_route", {"name": "B", "scene": s.get(pid).data["scenes"][0]["id"]})       # as the story tree asks for it
    r = s.get(pid).route(rid)
    assert r["ids"] == [] and s.get(pid).data["current_route"] == rid
    sid = s.apply(pid, "add_shot", {"name": "x"})
    assert s.get(pid).route(rid)["ids"] == [sid]


def test_a_retake_locks_what_the_version_shown_hangs_on(tmp_path):
    from forgehub_core.projects import ProjectStore
    s = ProjectStore(tmp_path)
    pid = s.create("p").id
    op, d = (lambda what, **a: s.apply(pid, what, a)), s.get(pid)
    a, b = op("add_shot", name="a"), op("add_shot", name="b")
    ta = op("add_take", shot=a, take={"file": "a.mp4", "kind": "video", "frames": 124})
    op("add_take", shot=b, take={"file": "b.mp4", "kind": "video", "frames": 124, "srcs": [{"shot": a, "take": ta, "dir": "prev", "at": 124, "ctx": 22}]})
    rid = d.data["current_route"]
    op("set_join", route=rid, shot=b, head=0)                       # the next render is to be a cut; the one shown is not
    new = op("retake", route=rid, shot=b)
    assert d.route(new["route"])["overrides"][new["shot"]]["join"]["head"] == 22
