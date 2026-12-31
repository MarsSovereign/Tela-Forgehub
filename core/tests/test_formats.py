"""Files tela and the window cannot take as they are become ones they can, on their way in."""
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgehub_core.app import create_app

FF = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FF, reason="no ffmpeg")


def make(path, *args):
    subprocess.run([FF, "-v", "error", "-y", *args, str(path)], check=True)


@pytest.fixture
def desk(tmp_path):
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        yield c, c.post("/api/projects", json={"name": "p"}).json()["id"], tmp_path


def test_other_formats_come_in(desk):
    c, pid, tmp = desk
    pic = Image.new("RGB", (31, 21), (9, 99, 200))
    pic.save(tmp / "a.bmp")
    pic.save(tmp / "b.tiff")
    pic.save(tmp / "c.gif")
    pic.save(tmp / "d.gif", save_all=True, append_images=[Image.new("RGB", (31, 21))] * 3)
    make(tmp / "e.avi", "-f", "lavfi", "-i", "testsrc=s=321x181:d=0.3", "-f", "lavfi", "-i", "sine=d=0.3", "-c:v", "mjpeg")
    make(tmp / "f.ts", "-f", "lavfi", "-i", "testsrc=s=320x180:d=0.3", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    make(tmp / "g.opus", "-f", "lavfi", "-i", "sine=d=0.3", "-c:a", "libopus")
    names = ["a.bmp", "b.tiff", "c.gif", "d.gif", "e.avi", "f.ts", "g.opus"]
    got = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp / n) for n in names]})
    assert got.status_code == 200, got.text
    assert [(x["name"], x["kind"], x["file"][-4:]) for x in got.json()] == [
        ("a", "image", ".png"), ("b", "image", ".png"), ("c", "image", ".png"), ("d", "video", ".mp4"), ("e", "video", ".mp4"), ("f", "video", ".mp4"), ("g", "audio", ".wav")]
    up = c.post(f"/api/projects/{pid}/upload?name=x.bmp", content=(tmp / "a.bmp").read_bytes())
    assert up.status_code == 200 and up.json()["file"].endswith("x.png") and up.json()["name"] == "x"
    assert not list((tmp / "data" / "tmp").glob("in_*"))


def test_what_cannot_be_read_leaves_nothing(desk):
    c, pid, tmp = desk
    (tmp / "bad.avi").write_text("no")
    (tmp / "none.png").write_bytes(b"")
    (tmp / "x.exe").write_bytes(b"MZ")
    Image.new("RGB", (8, 8)).save(tmp / "ok.png")
    for bad, word in (("bad.avi", "unsupported"), ("none.png", "empty"), ("x.exe", "unsupported"), ("gone.png", "not found")):
        r = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp / "ok.png"), str(tmp / bad)]})
        assert r.status_code == 400 and word in r.json()["detail"]
        if bad != "gone.png":
            assert c.post(f"/api/projects/{pid}/upload?name={bad}", content=(tmp / bad).read_bytes()).status_code == 400
    p = c.get(f"/api/projects/{pid}").json()
    assert p["assets"] == [] and not [x for x in (tmp / "data" / "projects" / pid / "media").rglob("*") if x.is_file()]


def test_what_the_window_cannot_decode_gets_a_copy_to_play(desk):
    c, pid, tmp = desk
    make(tmp / "cam.mov", "-f", "lavfi", "-i", "testsrc=s=320x180:d=0.3", "-c:v", "prores_ks")
    (tmp / "bad.mp4").write_text("no")
    good, bad = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp / "cam.mov"), str(tmp / "bad.mp4")]}).json()
    at = lambda a: {"path": str(tmp / "data" / "projects" / pid / a["file"]), "play": 1}
    assert good["file"].endswith(".mov")                       # renders take the original
    r = c.get("/media", params=at(good))
    assert r.status_code == 200 and r.content[4:8] == b"ftyp" and b"avc1" in r.content
    assert c.get("/media", params=at(bad)).status_code == 415
