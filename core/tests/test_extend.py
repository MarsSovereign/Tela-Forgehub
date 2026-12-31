"""Going on from a clip of its own: the commands, and the joined video that comes out (tela itself stands in as a plain clip)."""
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from forgehub_core.app import create_app, media_info

FF = "ffmpeg"


def make(dst: Path, frames: int, size="320x180", color="gray", sound=True, rate=24):
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", f"color={color}:s={size}:r={rate}", *(["-f", "lavfi", "-i", "sine=440:r=32000"] if sound else []), "-frames:v", str(frames),
                    "-t", str(frames / rate), "-c:v", "libx264", "-pix_fmt", "yuv420p", *(["-c:a", "aac"] if sound else []), str(dst)], check=True)
    return dst


@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        yield c


def ask(c, clip, **p):
    pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
    params = {"checkpoint": "m.safetensors", "prompt": "x", "seconds": 2, "mp": "0.25", "aspect": "auto", "_mode": "extend", "extend_clip": str(clip), **p}
    sid = c.post(f"/api/projects/{pid}/ops", json={"op": "add_shot", "args": {"params": params}}).json()["result"]
    r = c.post(f"/api/projects/{pid}/shots/{sid}/command", json={"confirmed": True})
    assert r.status_code == 200, r.text
    cmds = r.json()["commands"]
    return cmds, next(x for x in cmds if "--prompt" in x)


def value(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_the_end_of_the_clip_is_held_and_the_length_is_the_new_part(api, tmp_path):
    cmds, tela = ask(api, make(tmp_path / "a.mp4", 60))
    assert "trim=start_frame=38:end_frame=60" in " ".join(cmds[0])                      # its last 22 frames, not its first
    assert value(tela, "--frames") == "73" and "--canvas" in tela and value(tela, "--audio").endswith(":0s-917ms")
    w, h = map(int, value(tela, "--size").split("x"))
    assert abs(w / h - 16 / 9) < .12
    assert any("join_clip.py" in str(x) for x in cmds[-1] + cmds[-2])


def test_the_webuis_options_reach_tela(api, tmp_path):
    clip = make(tmp_path / "a.mp4", 60)
    cmds, tela = ask(api, clip, extend_frames=39, extend_no_audio=True)
    assert value(tela, "--audio") == "generate" and "start_frame=21:end_frame=60" in " ".join(cmds[0])
    cmds, tela = ask(api, clip, extend_at=-39)                                          # lands on the clip instead
    assert "start_frame=0:end_frame=39" in " ".join(cmds[0]) and "--canvas" in tela and "--before" in " ".join(map(str, sum(cmds, [])))
    cmds, tela = ask(api, clip, extend_soft=True, extend_no_audio=True, extend_join=False)
    assert value(tela, "--extend").endswith(":22:at=0:no-audio:soft") and "--canvas" not in tela
    assert not any("join_clip.py" in str(x) for x in sum(cmds, []))
    _, tela = ask(api, clip, extend_at=17, extend_frames=22, extend_no_audio=True)
    assert value(tela, "--extend") == f"{clip}:22:at=17:no-audio" and value(tela, "--frames") == "56"


def test_a_short_clip_gives_what_it_has(api, tmp_path):
    cmds, _ = ask(api, make(tmp_path / "a.mp4", 12))
    assert "start_frame=7:end_frame=12" in " ".join(cmds[0])


def test_what_another_tab_was_given_stays_out(api, tmp_path):
    clip = make(tmp_path / "a.mp4", 60)
    _, tela = ask(api, clip, _mode="standard", aspect="16:9", dub_video=str(clip))
    assert "--dub" not in tela and "--canvas" not in tela and "--extend" not in tela


@pytest.mark.parametrize("before", [False, True])
def test_clip_and_new_part_become_one_video(tmp_path, before):
    import numpy as np
    import json
    import sys

    from forgehub_core.engines.extend import JOIN_SCRIPT
    clip, new, out = make(tmp_path / "a.mp4", 100, "360x640", rate=30, sound=False), make(tmp_path / "n.mp4", 40, "192x320", color="0x868686"), tmp_path / "o.mp4"
    subprocess.run([sys.executable, JOIN_SCRIPT, "--ffmpeg", FF, "--info", json.dumps({**{k: v for k, v in media_info("ffprobe", str(clip)).items() if k in ("width", "height", "fps")}, "nb_frames": 80}),
                    *(["--before"] if before else []), str(clip), str(new), str(out)], check=True)
    i = media_info("ffprobe", str(out))
    assert (i["width"], i["height"], i["nb_frames"], i["has_audio"]) == (192, 320, 120, True)
    assert sorted(f.name for f in tmp_path.glob("*.mp4")) == ["a.mp4", "n.mp4", "o.mp4"]
    y = np.frombuffer(subprocess.run([FF, "-v", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout, np.uint8).reshape(-1, 192 * 320).mean(1)
    k = 40 if before else 80
    assert abs(y[k] - y[k - 1]) < 1.5


def test_held_frames_and_the_first_pass_have_one_shape(api, tmp_path):
    _, tela = ask(api, make(tmp_path / "a.mp4", 60), mp="0.98", latent_upscaler="up.safetensors", latent_upscaler_ratio=.6, steps=4)
    (a, b), (w, h) = (tuple(map(int, x.split("x"))) for x in (value(tela, "--size"), value(tela, "--latent-upscaler").rsplit("size=", 1)[1].split(":")[0]))
    assert abs(a * h / b / w - 1) < .008
