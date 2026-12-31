"""Where things are kept: projects where the user wants them, all the rest in the program's folder, which can be copied elsewhere."""
import json
import shutil

import pytest

from forgehub_core.moved import settle
from forgehub_core.projects import SCRATCH_ID, ProjectError, ProjectStore
from forgehub_core.settings import SettingsStore


def test_projects_stay_reachable_when_the_folder_for_new_ones_changes(tmp_path):
    at = {"v": ""}
    known = tmp_path / "places.json"
    s = ProjectStore(tmp_path / "own", lambda: at["v"], known)
    a = s.create("one")
    at["v"] = str(tmp_path / "films")
    b = s.create("two")
    c = s.create("three", str(tmp_path / "once"))
    assert [p.folder.parent.name for p in (a, b, c)] == ["own", "films", "once"]
    assert s.create("one").id == "one_2"                       # an id is there once, wherever the projects are
    at["v"] = ""
    fresh = ProjectStore(tmp_path / "own", lambda: at["v"], known)
    assert {x["id"] for x in fresh.list()} == {SCRATCH_ID, "one", "two", "three", "one_2"}
    assert fresh.get("three").folder == tmp_path / "once" / "three"
    gone = fresh.delete("two")
    assert gone.startswith(str(tmp_path / "films" / ".trash"))
    shutil.move(tmp_path / "once", tmp_path / "unplugged")
    assert "three" not in {x["id"] for x in ProjectStore(tmp_path / "own", lambda: "", known).list()}


def test_a_folder_of_the_users_gives_out_only_its_projects(tmp_path):
    s = ProjectStore(tmp_path / "own", lambda: str(tmp_path / "disk"))
    p = s.create("film")
    other = tmp_path / "disk" / "private" / "x.png"
    other.parent.mkdir()
    other.write_bytes(b"x")
    assert s.holds((p.folder / "media" / "a.png").resolve())
    assert not s.holds(other.resolve())
    assert not s.holds((tmp_path / "disk" / "x.png").resolve())


def test_a_place_that_cannot_be_used_is_said(tmp_path):
    s = ProjectStore(tmp_path / "own")
    (tmp_path / "file").write_text("x")
    for bad in (str(tmp_path / "file"), "films"):
        with pytest.raises(ProjectError):
            s.create("x", bad)
    assert [x["id"] for x in s.list()] == [SCRATCH_ID]


def test_the_programs_folder_can_be_copied_elsewhere(tmp_path):
    old, new = tmp_path / "Forge", tmp_path / "other pc" / "Forge 2"
    data = old / "data"
    data.mkdir(parents=True)
    settle(data)
    st = SettingsStore(data)
    st.update({"output_dir": str(data / "outputs"), "tela_exe": str(old / "tela" / "tela.exe"), "ffmpeg": str(tmp_path / "Forge tools" / "ffmpeg.exe")})
    s = ProjectStore(data / "projects")
    p = s.create("雨夜")
    sid = s.apply(p.id, "add_shot", {"name": "a", "params": {"mask": str(data / "masks" / "m.png"), "clip": (data / "a.mp4").as_posix()}})
    shutil.copytree(old, new)
    (new / "tela").mkdir()
    (new / "tela" / "tela.exe").write_text("x")
    assert settle(new / "data") >= 2
    assert settle(new / "data") == 0                           # once
    s2 = SettingsStore(new / "data").settings
    assert s2.output_dir == str(new / "data" / "outputs") and s2.tela_exe == str(new / "tela" / "tela.exe")
    assert s2.ffmpeg == str(tmp_path / "Forge tools" / "ffmpeg.exe")          # a folder that only begins the same
    params = ProjectStore(new / "data" / "projects").get(p.id).shot(sid)["params"]
    assert params == {"mask": str(new / "data" / "masks" / "m.png"), "clip": (new / "data" / "a.mp4").as_posix()}
    assert json.loads((data / "settings.json").read_text(encoding="utf-8"))["output_dir"] == str(data / "outputs")


def test_what_is_downloaded_here_lies_beside_the_program(tmp_path, monkeypatch):
    from forgehub_core import installed
    elsewhere, comfy = tmp_path / "home" / ".tela" / "models", tmp_path / "comfy"
    home = tmp_path / "Forge"
    look = lambda: SettingsStore(home / "data").settings
    assert look().model_roots == [str(home / "models")]
    for d in (elsewhere, comfy):
        d.mkdir(parents=True)
    monkeypatch.setenv("COMFYUI_MODELS", str(comfy))
    assert look().model_roots == [str(home / "models"), str(elsewhere), str(comfy)]      # what is here already is read, not written to
    for p in (tmp_path / "other", home / "tela"):
        exe = p / "bin" / f"tela{installed.EXE}"
        exe.parent.mkdir(parents=True)
        exe.write_text("x")
        monkeypatch.setenv("TELA_INSTALL_DIR", str(tmp_path / "other"))
        assert look().tela_exe == str(exe)
    SettingsStore(home / "data").update({"tela_exe": str(tmp_path / "other" / "bin" / f"tela{installed.EXE}"), "model_roots": [str(comfy)]})
    s = look()
    assert s.model_roots == [str(comfy)] and s.tela_exe.startswith(str(tmp_path / "other"))       # the user's own choice stays
