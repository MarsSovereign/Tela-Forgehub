"""What a project's shots share, older projects, and material that lies in a folder of the user's."""
import json
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient

from forgehub_core import routes as R, shared as SH
from forgehub_core.app import create_app
from forgehub_core.projects import ProjectError, ProjectStore


def test_the_style_speaks_to_the_writer_only(tmp_path):
    s = ProjectStore(tmp_path)
    p = s.create("p")
    s.apply(p.id, "set_defaults", {"style": "clay", "avoid": "text", "params": {"steps": 4}, "route": {"seam_color": False}})
    sid = s.apply(p.id, "add_shot", {"params": {"prompt": "a fox", "_shared": True}})
    got = R.params_of(p.data, p.route("r1"), sid)
    assert got["prompt"] == "a fox" and got["steps"] == 4 and "prompt_neg" not in got
    text = SH.brief(p.data, p.data["scenes"][0])
    assert "Visual style: clay" in text and "To be avoided: text" in text and "Also wanted" not in text
    assert SH.brief(s.create("q").data, None) == ""
    s.apply(p.id, "add_scene", {})
    assert p.data["routes"][-1]["settings"] == {"seam_color": False} and SH.of(p.data, p.data["scenes"][-1])["style"] == "clay"
    s.apply(p.id, "set_defaults", {"route_patch": {"exact": True}})
    assert all(r["settings"]["exact"] for r in p.data["routes"])


def _old(folder):
    """A project as version 1 wrote it."""
    shot = lambda i, **p: {"id": i, "scene": "sc1", "name": i, "params": p, "carry": False, "takes": [], "active": ""}      # noqa: E731
    return {"format": "forgehub-project", "version": 1, "id": folder.name, "name": "old", "created": 1, "updated": 1,
            "scenes": [{"id": "sc1", "name": "1", "settings": {"prompt": "Dusk.", "prompt_neg": "blur", "params": {"steps": 6}, "ref_items": ["media/a.png"]}}],
            "routes": [{"id": "r1", "name": "m", "scene": "sc1", "ids": ["a", "b", "c", "d"], "loop": False, "overrides": {}, "settings": {}}, {"id": "r2", "name": "n", "scene": "sc1", "ids": ["a"], "loop": False, "overrides": {"a": {"params": {"prompt": "other"}}}}],
            "current_route": "r1", "assets": [], "characters": [], "bins": [], "stars": [], "defaults": {}, "layout": {},
            "shots": {"a": shot("a", prompt="fox", _shared=True), "b": shot("b", prompt="cat"), "c": shot("c", prompt="", _shared=True), "d": shot("d", prompt="owl", prompt_neg="own", _shared=True)}}


def test_an_older_project_renders_as_before(tmp_path):
    d = tmp_path / "old"
    d.mkdir()
    (d / "project.json").write_text(json.dumps(_old(d)), encoding="utf-8")
    p = ProjectStore(tmp_path).get("old")
    of = lambda i, r="r1": R.params_of(p.data, p.route(r), i)      # noqa: E731
    assert of("a")["prompt"] == "Dusk.\nfox" and of("a")["prompt_neg"] == "blur" and of("a")["ref_items"] == ["media/a.png"] and of("a")["steps"] == 6
    assert of("a", "r2")["prompt"] == "Dusk.\nother"
    assert of("b")["prompt"] == "cat" and "prompt_neg" not in of("b")
    assert of("c")["prompt"] == "" and of("d")["prompt_neg"] == "own"                       # nothing written yet: stays to be written
    assert p.data["defaults"]["style"] == "Dusk." and p.data["scenes"][0]["settings"] == {}
    before = json.dumps(p.data)
    assert json.dumps(SH.upgrade(p.data)) == before                                            # once


def test_the_users_folder_as_library(tmp_path):
    lib = tmp_path / "素材"
    (lib / "角色").mkdir(parents=True)
    for f in ("sky.png", "角色/fox.png", "notes.txt"):
        (lib / f).write_bytes(b"x")
    s = ProjectStore(tmp_path / "own")
    p = s.create("film", library=str(lib))
    assert s.scan_library(p.id) == {"added": 2, "gone": 0, "total": 2, "folders": ["角色"], "made": {}}
    assert {a["file"] for a in p.data["assets"]} == {"media/sky.png", "media/角色/fox.png"}
    assert not (p.folder / "media").exists() and p.abs("media/角色/fox.png") == (lib / "角色" / "fox.png").resolve()
    assert p.rel(lib / "sky.png") == "media/sky.png" and s.holds((lib / "sky.png").resolve()) and not s.holds((lib / "notes.txt").resolve())
    with pytest.raises(ProjectError):
        p.abs("media/../secret.png")

    new = tmp_path / "new.png"
    new.write_bytes(b"y")
    s.import_files(p.id, [str(new)])
    assert (lib / "new.png").is_file() and s.scan_library(p.id)["added"] == 0
    again = s.import_files(p.id, [str(lib / "角色" / "fox.png")])                              # chosen from the library: no second copy
    assert again[0]["file"] == "media/角色/fox.png" and len(p.data["assets"]) == 3 and len(list(lib.rglob("*.png"))) == 3
    # off the list, and the trash emptied: the user's file stays and does not come back
    sky = next(a for a in p.data["assets"] if a["file"] == "media/sky.png")
    s.apply(p.id, "delete_asset", {"id": sky["id"]})
    assert s.trashed_files(p.id) == [] and s.empty_trash(p.id) == 0
    assert (lib / "sky.png").is_file() and s.scan_library(p.id)["added"] == 0
    # gone from the folder: off the list, unless something uses it
    s.apply(p.id, "set_defaults", {"ref_items": ["media/new.png:768"]})
    (lib / "new.png").unlink()
    (lib / "角色" / "fox.png").unlink()
    assert s.scan_library(p.id)["gone"] == 1 and [a["file"] for a in p.data["assets"]] == ["media/new.png"]

    (p.takes_dir() / "a.png").write_bytes(b"t")
    s.apply(p.id, "set_defaults", {"ref_items": ["takes/a.png", "media/sky.png"]})
    z = s.export_zip(p.id, tmp_path / "x.zip")
    assert set(zipfile.ZipFile(z).namelist()) == {"project.json", "takes/a.png"}
    two = s.duplicate(p.id)
    assert two.library == lib and not (two.folder / "media").exists() and s.next_episode(p.id, "2").library == lib
    s.delete(two.id)
    assert (lib / "sky.png").is_file()

    shutil.move(lib, tmp_path / "moved")
    with pytest.raises(ProjectError, match="library_missing"):
        s.import_files(p.id, [str(new)])
    s.apply(p.id, "set_library", {"path": str(tmp_path / "moved")})
    assert p.has("media/sky.png")


def test_a_project_with_material_keeps_it(tmp_path):
    s, lib = ProjectStore(tmp_path / "own"), tmp_path / "lib"
    lib.mkdir()
    p = s.create("p")
    (p.folder / "media" / "a.png").write_bytes(b"x")
    with pytest.raises(ProjectError, match="library_own_material"):
        s.apply(p.id, "set_library", {"path": str(lib)})
    with pytest.raises(ProjectError, match="library_missing"):
        s.create("q", library=str(tmp_path / "nowhere"))
    assert len(s.list()) == 2


def test_over_the_wire(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "a.png").write_bytes(b"x")
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        p = c.post("/api/projects", json={"name": "a", "library": str(lib)}).json()
        assert [a["file"] for a in p["assets"]] == ["media/a.png"]
        c.post(f"/api/projects/{p['id']}/upload?name=mask.png&source=mask", content=b"m")
        c.post(f"/api/projects/{p['id']}/upload?name=mine.png", content=b"m")
        assert c.post(f"/api/projects/{p['id']}/upload?name=mine.png", content=b"m").json()["file"] == "media/mine.png"
        assert sorted(f.relative_to(lib).as_posix() for f in lib.rglob("*.png")) == ["a.png", "mine.png", "软件生成/蒙版/mask.png"]
        assert c.post("/api/projects", json={"name": "b", "library": "C:/none"}).json()["detail"].startswith("library_missing:")
        shutil.rmtree(lib)
        r = c.post(f"/api/projects/{p['id']}/upload?name=z.png", content=b"m")
        assert r.status_code == 400 and r.json()["detail"].startswith("library_missing:")
        rows = c.post("/api/prompts", json={"title": "mine", "text": "ink", "kind": "look"}).json()
        assert [x["title"] for x in rows if x["kind"] == "look"][0] == "mine" and sum(bool(x.get("builtin")) for x in rows) == 8
