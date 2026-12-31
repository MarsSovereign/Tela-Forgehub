"""Folders of material: moving files keeps every use of them, back through undo and saved states, and in other projects."""
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from forgehub_core import library as L, routes as R
from forgehub_core.app import create_app
from forgehub_core.projects import ProjectError, ProjectStore


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


def put(store, p, *names):
    for n in names:
        f = p.media_dir() / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(n.encode())
    store.scan_library(p.id)
    return {a["file"]: a["id"] for a in p.data["assets"]}


def test_paths_in_all_their_forms():
    one = {"media/a.png": "media/角色/a.png"}
    x = {"r": ["media/a.png", "media/a.png:768:match", "media/a.png2", "xmedia/a.png"], "t": {"media/a.png": [1, 2]}, "f": "media/a.png#1.5+0", "p": "see media/a.png"}
    got = json.loads(L.swap_paths(json.dumps(x, ensure_ascii=False), one))
    assert got == {"r": ["media/角色/a.png", "media/角色/a.png:768:match", "media/a.png2", "xmedia/a.png"], "t": {"media/角色/a.png": [1, 2]}, "f": "media/角色/a.png#1.5+0", "p": "see media/a.png"}


def test_a_move_reaches_every_use_and_versions_stay_up_to_date(store):
    p = store.create("p")
    ids = put(store, p, "a.png", "b.png")
    store.apply(p.id, "add_character", {"name": "Ann", "refs": ["media/a.png"]})
    s = store.apply(p.id, "add_shot", {"params": {"prompt": "@Ann waits", "ref_items": ["media/a.png:768"]}})
    from forgehub_core.characters import marks
    used = R.params_of(p.data, p.route("r1"), s)
    store.apply(p.id, "add_take", {"shot": s, "take": {"file": "takes/1.mp4", "sig": R.signature(used), "who": marks("@Ann waits", p.data["characters"])}}, undoable=False)
    assert R.states(p.data, p.route("r1"))[s] == "ok"
    before = store.revisions(p.id)[0]["id"]
    store.apply(p.id, "update_shot", {"id": s, "params": {"ref_items": ["media/a.png:768", "media/b.png"]}})
    time.sleep(.01)

    assert L.move_assets(store, p.id, [ids["media/a.png"]], "角色/主角") == 1
    assert (p.folder / "media/角色/主角/a.png").read_bytes() == b"a.png" and not (p.folder / "media/a.png").exists()
    assert p.shot(s)["params"]["ref_items"] == ["media/角色/主角/a.png:768", "media/b.png"] and p.data["characters"][0]["refs"] == ["media/角色/主角/a.png"]
    store.undo(p.id)                                              # the edit goes back, the file stays where it is now
    assert p.shot(s)["params"]["ref_items"] == ["media/角色/主角/a.png:768"] and R.states(p.data, p.route("r1"))[s] == "ok"
    store.redo(p.id)
    assert p.shot(s)["params"]["ref_items"][1] == "media/b.png"
    L.move_folder(store, p.id, "角色", "人物")
    store.restore(p.id, before)                                   # from before both moves
    assert p.shot(s)["params"]["ref_items"] == ["media/人物/主角/a.png:768"] and R.states(p.data, p.route("r1"))[s] == "ok"
    fresh = ProjectStore(store.root).get(p.id)
    assert fresh.has("media/人物/主角/a.png") and store.scan_library(p.id)["added"] == 0


def test_folders(store):
    p = store.create("p")
    ids = put(store, p, "a.png", "x/a.png")
    assert L.make_folder(store, p.id, "空 的") == "空 的" and store.scan_library(p.id)["folders"] == ["x", "空 的"]
    for bad in ("空 的", "", "..", "a:b", "con"):
        with pytest.raises(ProjectError):
            L.make_folder(store, p.id, bad)
    L.move_assets(store, p.id, [ids["media/a.png"]], "x")         # a name that is taken
    assert sorted(f.name for f in (p.folder / "media/x").iterdir()) == ["a.png", "a_2.png"]
    for bad in ("空 的", "x/y"):
        with pytest.raises(ProjectError):
            L.move_folder(store, p.id, "x", bad)
    L.move_folder(store, p.id, "x", "X")
    assert [a["file"] for a in p.data["assets"]] == ["media/X/a_2.png", "media/X/a.png"] and "X" in os.listdir(p.folder / "media")
    with pytest.raises(ProjectError, match="folder_full"):
        L.remove_folder(store, p.id, "X")
    L.remove_folder(store, p.id, "空 的")
    with pytest.raises(ProjectError, match="library_busy:a.png"):
        L.move_folder(store, p.id, "X", "Z", [{"command": [str(p.folder / "media" / "X" / "a.png")]}])
    assert (p.folder / "media/X").is_dir()


def test_projects_that_share_a_folder_follow(tmp_path, store):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "a.png").write_bytes(b"x")
    one, two, own = store.create("1", library=str(lib)), store.create("2", library=str(lib)), store.create("3")
    put(store, own, "a.png")
    for p in (one, two, own):
        store.scan_library(p.id)
        store.apply(p.id, "set_defaults", {"ref_items": ["media/a.png"]})
    L.move_assets(store, one.id, [one.data["assets"][0]["id"]], "角色")
    assert one.data["defaults"]["ref_items"] == two.data["defaults"]["ref_items"] == ["media/角色/a.png"] == [a["file"] for a in two.data["assets"]]
    assert own.data["defaults"]["ref_items"] == ["media/a.png"]


def test_labels_become_folders_and_what_was_made_goes_into_the_library(store):
    p = store.create("p")
    (p.folder / "media" / "ann.png").write_bytes(b"x")
    (p.folder / "takes" / "old.png").write_bytes(b"x")
    old = store.apply(p.id, "add_assets", {"items": [{"name": "Ann", "file": "media/ann.png", "bin": "角色"}, {"name": "old", "file": "takes/old.png", "source": "generated", "label": "board"}]})[1]
    got = store.scan_library(p.id)
    assert p.data["assets"][0]["file"] == "media/角色/ann.png" and got["made"] == {old["id"]: "软件生成/分镜图"}
    new = p.takes_dir() / "new.wav"
    new.write_bytes(b"x")
    assert p.rel(L.keep(store, p.id, new, {"kind": "audio"})) == "media/软件生成/声音/new.wav" and not new.exists()
    store.english = lambda: True
    (p.takes_dir() / "e.png").write_bytes(b"x")
    assert p.rel(L.keep(store, p.id, p.takes_dir() / "e.png", {"label": "element"})) == "media/Generated/Extracted/e.png"
    assert L.move_assets(store, p.id, [old["id"]], "") == 1 and p.has("media/old.png")
    assert {L.group_of({"label": "character", "bin": "道具"}), L.group_of({"source": "mask"}), L.group_of({"kind": "video"}), L.group_of({"kind": "image", "label": "standard"})} == {"道具", "蒙版", "视频", "图片"}


def test_over_the_wire(tmp_path):
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
        P = f"/api/projects/{pid}"
        a = c.post(f"{P}/upload?name=a.png&folder=角色", content=b"x").json()
        assert a["file"] == "media/角色/a.png"
        c.post(f"{P}/upload?name=mask.png&source=mask", content=b"m")
        assert c.post(f"{P}/library/folder", json={"path": "场景"}).json() == {"path": "场景"}
        assert c.post(f"{P}/library/move", json={"ids": [a["id"]], "folder": "场景"}).json() == {"moved": 1}
        assert c.post(f"{P}/library/folder", json={"path": "场景", "to": "地点"}).json() == {"path": "地点"}
        assert c.post(f"{P}/library/folder", json={"path": "角色", "remove": True}).status_code == 200
        assert c.post(f"{P}/library/folder", json={"path": "地点", "remove": True}).json()["detail"] == "folder_full"
        got = c.post(f"{P}/library/scan").json()
        assert got["folders"] == ["地点", "软件生成", "软件生成/蒙版"] and got["added"] == 0
        assert sorted(x["file"] for x in c.get(P).json()["assets"]) == ["media/地点/a.png", "media/软件生成/蒙版/mask.png"]
