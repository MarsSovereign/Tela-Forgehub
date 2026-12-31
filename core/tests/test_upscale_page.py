"""The upscale page: one material, enlarged and then interpolated; and interpolation itself."""
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_images
from forgehub_core.app import create_app
from forgehub_core.engines import seams
from forgehub_core.engines.compile_upscale import RIFE_SCRIPT
from forgehub_core.engines.compile_video import Plan

FF = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FF or sys.platform != "win32", reason="needs ffmpeg and DirectML")


def clip(path, *more, size="320x180", rate=24, seconds=.5):
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:r={rate}:d={seconds}", "-f", "lavfi", "-i", f"sine=d={seconds}", *more, "-pix_fmt", "yuv420p", str(path)], check=True)
    return str(path)


def frames(path, w, h):
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, w * h * 3 // 2)


def draw(src, out, *how):
    return subprocess.run([sys.executable, RIFE_SCRIPT, "--ffmpeg", FF, "--crf", "0", *how, src, str(out)], capture_output=True, text=True, encoding="utf-8")


def test_frames_that_exist_stay_and_the_others_lie_between(tmp_path):
    src = clip(tmp_path / "a.mp4")
    assert draw(src, tmp_path / "b.mp4", "--times", "2").returncode == 0
    a, b = frames(src, 320, 180), frames(tmp_path / "b.mp4", 320, 180)
    assert len(b) == 2 * len(a) - 1 and (a == b[::2]).all()
    assert abs(b[1::2].astype(float).mean() - a.astype(float).mean()) < 1


def test_odd_sizes_and_rates(tmp_path):
    src = clip(tmp_path / "a.mkv", "-c:a", "pcm_s16le", rate=30)
    subprocess.run([FF, "-v", "error", "-y", "-i", src, "-vf", "scale=315:177", "-pix_fmt", "yuv444p", "-c:a", "copy", str(tmp_path / "o.mkv")], check=True)
    assert draw(str(tmp_path / "o.mkv"), tmp_path / "b.mp4", "--fps", "48").returncode == 0
    r = draw(src, tmp_path / "c.mp4", "--fps", "24")
    assert r.returncode and "error:" in r.stderr


def test_seam_bridge(tmp_path):
    src = clip(tmp_path / "a.mp4")
    subprocess.run(seams.bridge_command(FF, src, str(tmp_path / "b.mp4"), [6]), check=True, capture_output=True)
    assert len(frames(tmp_path / "b.mp4", 320, 180)) == 12


@pytest.fixture
def api(tmp_path, monkeypatch):
    real = api_images.compile_upscale

    def fake(p, ctx, out, **kw):                       # tela stands aside: ffmpeg enlarges
        return real(p, ctx, out, **kw) if p.upscaler == "rife" else Plan(cmd=[FF, "-v", "error", "-y", "-i", p.input_path, "-vf", "scale=iw*2:-2", out], prompt="", negative="", size="", output_size="", frames=0)
    monkeypatch.setattr(api_images, "compile_upscale", fake)
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        yield c


def wait(c, url, n):
    for _ in range(300):
        made = [a for a in c.get(url).json()["assets"] if a["source"] == "generated"]
        bad = [j["error"] for j in c.get("/api/jobs").json() if j["status"] == "failed"]
        assert not bad, bad
        if len(made) >= n:
            return made
        time.sleep(.1)
    raise AssertionError("not finished")


def test_enlarged_then_interpolated_in_one_go(api, tmp_path):
    pid = api.post("/api/projects", json={"name": "x"}).json()["id"]
    url = f"/api/projects/{pid}"
    f = api.post(f"{url}/import", json={"paths": [clip(tmp_path / "a.mov")]}).json()[0]["file"]
    body = {"file": f, "params": {"upscaler": "relayvsr", "then_fps": 60, "out_name": "one"}}
    assert len(api.post(f"{url}/upscale/command", json=body).json()["commands"]) == 2
    assert len(api.post(f"{url}/upscale", json=body).json()) == 1
    big, smooth = wait(api, url, 2)
    assert (big["label"], smooth["label"]) == ("upscale", "rife") and smooth["parent"] == big["id"]
    assert big["size"] == smooth["size"] == "640x360" and Path(big["file"]).suffix == ".mp4" and Path(big["file"]).name.startswith("one")
    # a finished one goes on later just as well, and a picture is only enlarged
    api.post(f"{url}/upscale", json={"file": big["file"], "params": {"upscaler": "rife", "interp_fps": 2}})
    assert wait(api, url, 3)[2]["parent"] == big["id"]
    subprocess.run([FF, "-v", "error", "-i", str(tmp_path / "a.mov"), "-frames:v", "1", str(tmp_path / "p.png")], check=True)
    pic = api.post(f"{url}/import", json={"paths": [str(tmp_path / "p.png")]}).json()[0]["file"]
    api.post(f"{url}/upscale", json={"file": pic, "params": {"upscaler": "relayvsr", "then_fps": 60}})
    assert wait(api, url, 4)[3]["kind"] == "image"
    assert api.post(f"{url}/upscale", json={"file": pic, "params": {"upscaler": "rife"}}).status_code == 400
    assert api.post(f"{url}/upscale", json={"file": "", "params": {}}).status_code == 400


def test_a_shots_version_goes_on_too(api, tmp_path, monkeypatch):
    monkeypatch.setattr("forgehub_core.app.compile_upscale", api_images.compile_upscale)
    pid = api.post("/api/projects", json={"name": "x"}).json()["id"]
    url = f"/api/projects/{pid}"
    f = api.post(f"{url}/import", json={"paths": [clip(tmp_path / "a.mp4")]}).json()[0]["file"]
    op = lambda name, **args: api.post(f"{url}/ops", json={"op": name, "args": args}).json()["result"]      # noqa: E731
    sid = op("add_shot")
    sid = sid["id"] if isinstance(sid, dict) else sid
    tid = op("add_take", shot=sid, take={"file": f, "kind": "video"})
    assert api.post(f"{url}/shots/{sid}/upscale", json={"take": tid, "params": {"upscaler": "relayvsr", "then_fps": 48}}).status_code == 200
    for _ in range(200):
        takes = api.get(url).json()["shots"][sid]["takes"]
        if len(takes) == 3:
            break
        time.sleep(.1)
    assert [k.get("label", "") for k in takes] == ["", "relayvsr", "rife"] and takes[2]["parent"] == takes[1]["id"]
