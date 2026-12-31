"""What must survive a crash, a power cut or an impatient click."""
import json
import time

import pytest

from forgehub_core.jobs import Job, JobQueue
from forgehub_core.left_over import LeftOver, again, remember
from forgehub_core.projects import ProjectError, ProjectStore, slug
from forgehub_core.recipes import RecipeStore
from forgehub_core.safe_files import read_json, write_json


def until(ok, s=5.0):
    end = time.time() + s
    while time.time() < end:
        if ok():
            return True
        time.sleep(.02)
    return False


@pytest.mark.parametrize("damage", ["", "{\"name\": \"x\", \"sho", "\x00" * 400, "[]", "{\"shots\": {}, \"routes\": []}"])
def test_a_damaged_project_opens_from_its_last_saved_state(tmp_path, damage):
    store = ProjectStore(tmp_path)
    pid = store.create("p").id
    sid = store.apply(pid, "add_shot", {"name": "kept"})
    (tmp_path / pid / "project.json").write_text(damage, encoding="utf-8")
    again_ = ProjectStore(tmp_path)
    assert pid in [x["id"] for x in again_.list()]
    assert again_.get(pid).shot(sid)["name"] == "kept"
    assert list((tmp_path / pid).glob("project.json.damaged-*"))             # what was there is not thrown away


def test_bad_arguments_never_change_a_project(tmp_path):
    store = ProjectStore(tmp_path)
    pid = store.create("p").id
    before = json.dumps(store.get(pid).data["assets"])
    for op, args in (("rename", {"name": None}), ("add_assets", {"items": "x"}), ("add_assets", {"items": [None]}), ("add_assets", {"items": [{}]})):
        with pytest.raises(ProjectError):
            store.apply(pid, op, args)
    assert json.dumps(store.get(pid).data["assets"]) == before


def test_names_windows_keeps_for_itself():
    assert [slug(x) for x in ("CON", "nul", "com1", "console")] == ["CON_", "nul_", "com1_", "console"]


def test_a_damaged_list_comes_back_from_its_copy(tmp_path):
    f = tmp_path / "x.json"
    write_json(f, [1])
    write_json(f, [1, 2])
    f.write_text("[1, 2", encoding="utf-8")
    assert read_json(f, list, []) == [1]
    r = RecipeStore(tmp_path / "recipes.json")
    r.save_fields("one", {})
    r.save_fields("two", {})
    r.path.write_text("", encoding="utf-8")
    r.save_fields("three", {})
    assert {x["name"] for x in r.list()} == {"one", "three"}


def queue():
    return JobQueue(lambda line: None, lambda job: None)


def test_cancel_while_the_gpu_is_being_freed(tmp_path):
    q, ran = queue(), []
    q.before = lambda job: time.sleep(.4)
    j = q.submit(Job(kind="x", title="a", params={}, env={}, command=[], output=str(tmp_path / "o"), work=lambda job, report: ran.append(1)))
    assert until(lambda: j.status == "running")
    assert q.cancel(j.id)
    assert until(lambda: j.finished > 0)
    assert j.status == "canceled" and not ran
    q.shutdown()


def test_cancel_while_the_command_is_being_made(tmp_path):
    q = queue()
    mark = tmp_path / "ran"

    def build():
        time.sleep(.4)
        return {"command": ["cmd", "/c", f"echo x> {mark}"]}
    j = q.submit(Job(kind="x", title="a", params={}, env={}, command=[], output=str(tmp_path / "o"), build=build))
    assert until(lambda: j.status == "running")
    q.cancel(j.id)
    assert until(lambda: j.finished > 0)
    assert j.status == "canceled" and not mark.exists()
    q.shutdown()


def test_the_queue_is_known_after_a_restart(tmp_path):
    f = tmp_path / "queue.json"
    q, left = queue(), LeftOver(f)
    q.keep = left.save
    q.pause(True)
    r = remember("/api/projects/p/images/render", b'{"params": {"prompt": "x", "batch_count": 3}}')
    jobs = [q.submit(Job(kind="tela", title="x", params={}, env={}, command=[], output="", request=r)) for _ in range(3)]
    q.cancel(jobs[0].id)
    q.shutdown()
    new = LeftOver(f)
    assert [(x["title"], x["count"]) for x in new.public()] == [("x", 2)]
    got = new.take()
    assert got[0]["path"].endswith("/images/render") and got[0]["body"]["params"]["batch_count"] == 2 and got[0]["body"]["confirmed"]
    new.save([])
    assert LeftOver(f).public() == []


def test_a_route_goes_on_with_the_shots_it_has_not_made():
    e = {"id": "1", "path": "/api/projects/p/routes/r1/render", "body": {"which": "all"}, "title": "t", "count": 1, "shots": ["s2"]}
    assert again(e)["body"] == {"which": "all", "confirmed": True, "shots": ["s2"]}


def test_an_engine_left_running_by_a_crash_is_stopped_next_time(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from forgehub_core.audio import programs as P
    calls = []
    monkeypatch.setattr(P, "call", lambda cmd, timeout=60: calls.append(cmd[1:]) or (0, "", ""))
    exe = tmp_path / "v.exe"
    exe.write_bytes(b"")
    s = SimpleNamespace(voice_exe=str(exe), ace_exe=str(exe))
    P.Programs(lambda: s, note=tmp_path / "e.json").ours["voice"] = ()
    assert not calls
    P.Programs(lambda: s, note=tmp_path / "e.json")
    assert until(lambda: ["stop"] in calls)
    assert until(lambda: read_json(tmp_path / "e.json", dict, None) == {})


def test_a_render_ends_with_the_program_even_when_it_is_killed(tmp_path):
    import subprocess
    import sys
    code = ("import subprocess,sys,time\nfrom forgehub_core.tether import tether\n"
            "p = tether(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']))\nprint(p.pid, flush=True)\ntime.sleep(60)")
    outer = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    pid = outer.stdout.readline().strip()
    alive = lambda: pid.encode() in subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/nh"], capture_output=True).stdout      # noqa: E731
    assert alive()
    subprocess.run(["taskkill", "/f", "/pid", str(outer.pid)], capture_output=True)
    outer.wait()
    assert until(lambda: not alive())


def test_a_project_in_use_is_deleted_whole_or_not_at_all(tmp_path, monkeypatch):
    import forgehub_core.projects as P
    monkeypatch.setattr(P.time, "sleep", lambda s: None)
    store = P.ProjectStore(tmp_path / "p")
    pr = store.create("x")
    for i in range(5):
        (pr.folder / f"{i}.bin").write_bytes(b"1")
    held = (pr.folder / "3.bin").open("rb")
    with pytest.raises(P.ProjectError, match="project_in_use"):
        store.delete(pr.id)
    assert len(list(pr.folder.glob("*.bin"))) == 5 and store.get(pr.id)
    held.close()
    store.delete(pr.id)
    assert not pr.folder.exists()


def test_a_damaged_package_leaves_no_half_project(tmp_path):
    import zipfile

    from forgehub_core.projects import ProjectStore
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("project.json", json.dumps({"format": "forgehub-project", "name": "n"}))
        f.writestr("media/a.bin", b"x" * 4000)
    raw = bytearray(z.read_bytes())
    at = raw.index(b"x" * 100)
    raw[at] = 0
    z.write_bytes(raw)
    store = ProjectStore(tmp_path / "p")
    n = len(store.list())
    with pytest.raises(zipfile.BadZipFile):
        store.import_zip(z)
    assert len(store.list()) == n


def test_a_video_has_a_still(tmp_path):
    import shutil
    import subprocess

    from fastapi.testclient import TestClient

    from forgehub_core.app import create_app
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("no ffmpeg")
    app = create_app(tmp_path / "data", "t")
    c = TestClient(app, headers={"X-Forgehub-Token": "t"})
    pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
    folder = app.state.projects.get(pid).folder / "media"
    folder.mkdir(exist_ok=True)
    subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=640x360:r=24", "-frames:v", "2", str(folder / "a.mp4")], check=True)
    (folder / "b.mp4").write_bytes(b"nothing")
    r = c.get("/media", params={"path": str(folder / "a.mp4"), "thumb": 1, "at": 5})
    assert r.status_code == 200 and r.content[8:12] == b"WEBP"
    assert c.get("/media", params={"path": str(folder / "b.mp4"), "thumb": 1}).status_code == 404
