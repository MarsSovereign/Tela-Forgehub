"""Video outpaint and paint-to-remove: geometry, spans, the files made with ffmpeg, and the command."""
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from forgehub_core.app import media_info
from forgehub_core.engines import reframe as RF
from forgehub_core.engines.compile_video import Ctx
from forgehub_core.engines.params import VideoParams
from forgehub_core.engines.shot_render import NotReady, plan_shot
from forgehub_core.settings import Settings

FF = Settings().resolved_ffmpeg()
PROBE = str(Path(FF).with_name(Path(FF).name.replace("ffmpeg", "ffprobe")))
probe = lambda f: media_info(PROBE, f)  # noqa: E731


def P(**kw):
    return VideoParams(**{"video_submode": "reframe", "checkpoint": "h3.safetensors", "seconds": 1, "seed": 5, "audio_mode": "auto", **kw})


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    f = tmp_path_factory.mktemp("clip") / "a.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=640x360:r=24:d=2", "-f", "lavfi", "-i", "sine=d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return str(f)


def shot(video, n, tmp):
    out = str(tmp / f"f{n}.png")
    subprocess.run([FF, "-v", "error", "-y", "-i", video, "-vf", f"select=eq(n\\,{n})", "-frames:v", "1", out], check=True)
    return np.asarray(Image.open(out).convert("RGB")).astype(int)


def test_where_the_clip_stands():
    g = RF.place(P(rf_aspect="9:16"), 1920, 1080)
    assert (g["W"], g["H"], g["w"], g["x"]) == (768, 1376, 768, 0) and g["y"] == (1376 - g["h"]) // 2 // 2 * 2
    g = RF.place(P(rf_aspect="16:9", rf_x=1), 1080, 1920)
    assert g["x"] + g["w"] == g["W"] and g["h"] == g["H"]
    g = RF.place(P(rf_aspect="9:16", rf_scale=2, rf_x=0), 1920, 1080)
    assert g["w"] == 1536 and g["x"] == 0
    assert RF.place(P(rf_tool="paint"), 1920, 1080)["W"] == 1376


def test_a_stretch_opens_whole_groups_of_frames():
    assert RF.span({}, 124) == (0, 124)
    assert RF.span({"from": 1, "to": 2}, 124) == (22, 51)            # 24..48
    assert RF.span({"from": 0, "to": 99}, 124) == (0, 124)
    assert RF.span({"from": 0.05}, 124) == (1, 124)


def test_outpaint_makes_a_rough_cut(clip, tmp_path):
    p = P(rf_src=clip, rf_aspect="1:1", rf_short=256)
    made = RF.prepare(p, probe=probe, ffmpeg=FF, folder=tmp_path / "r")
    assert made["size"] == "256x256" and made["frames"] == 22 and made["sound"] and made["at"] == 0
    f = shot(made["base"], 3, tmp_path)
    assert abs(f[10, 128] - 128).max() <= 2 and f[128, 128, 0] > 240 and f[128, 128, 1] < 15
    m = np.asarray(Image.open(made["mask"]))
    assert m[0, 0] == 255 and m[128, 128] == 0
    assert set(np.unique(m)) == {0, 255} and (m.reshape(8, 32, 8, 32).max((1, 3)) == m.reshape(8, 32, 8, 32).min((1, 3))).all()      # whole grid cells, no grey
    assert probe(made["base"])["has_audio"] and RF.prepare(p, probe=probe, ffmpeg=FF, folder=tmp_path / "r") == made
    with pytest.raises(RF.ReframeError, match="rf_nothing"):
        RF.prepare(P(rf_src=clip, rf_aspect="16:9", rf_short=256, rf_scale=1.2), probe=probe, ffmpeg=FF, folder=tmp_path / "r")


def test_painted_parts_open_for_their_time_only(clip, tmp_path):
    m = np.zeros((360, 640), np.uint8)
    m[100:200, 100:200] = 255
    Image.fromarray(m).save(tmp_path / "m.png")
    p = P(rf_tool="paint", rf_src=clip, rf_short=256, seconds=1.6, rf_regions=[{"mask": str(tmp_path / "m.png"), "from": 1, "to": None}])
    made = RF.prepare(p, probe=probe, ffmpeg=FF, folder=tmp_path / "r")
    assert made["at"] == 22 and made["mask"].endswith(".mp4") and made["frames"] == 39
    y, x = 256 * 150 // 360, 448 * 150 // 640
    assert shot(made["base"], 21, tmp_path)[y, x, 0] > 240 and abs(shot(made["base"], 22, tmp_path)[y, x] - 128).max() <= 2
    assert shot(made["mask"], 21, tmp_path).max() == 0 and shot(made["mask"], 22, tmp_path)[y, x].min() == 255 and shot(made["mask"], 38, tmp_path)[y, x].min() == 255
    assert shot(made["mask"], 22, tmp_path)[250, 440].max() == 0


def ctx(have=()):
    return Ctx(tela_exe="tela", resolve=lambda kind, name: f"L/{name}" if name in have else "", find=lambda *a: "", preview="off", probe=probe, vram_budget_gb=0, text_quant="auto", ram_flags=[], gpu_device=0, gpu_limit=0)


def test_the_render_is_a_repaint_of_the_rough_cut(clip, tmp_path):
    Image.new("RGB", (256, 256)).save(tmp_path / "first.png")
    raw = {"video_submode": "reframe", "checkpoint": "h3", "seconds": 1, "audio_mode": "auto", "rf_src": clip, "rf_aspect": "1:1", "rf_short": 256, "rf_first": str(tmp_path / "first.png"), "prompt": "a beach"}
    go = lambda have=(), **kw: plan_shot(raw, absolute=lambda x: x, ctx=ctx(have), ffmpeg=FF, tmp_dir=tmp_path / "tmp", out=str(tmp_path / "o.mp4"), **kw)  # noqa: E731
    with pytest.raises(NotReady) as e:
        go()
    assert e.value.reminders == [{"code": "reframe_lora", "file": RF.LORA}]
    job = go(have=(RF.LORA,))
    cmd = job["command"]
    at = lambda k: cmd[cmd.index(k) + 1]  # noqa: E731
    refs = [cmd[i + 1] for i, x in enumerate(cmd) if x == "--ref"]
    assert at("--canvas") in refs and any("first.png" in x for x in refs) and at("--mask").endswith("_mask.png") and at("--denoise") == "1"
    assert any(RF.LORA in x for x in cmd) and job["params"]["video_submode"] == "reframe" and job["params"]["prompt"] == "a beach"
    text = next(Path(f) for f in job["temp_files"] if f.endswith(".txt")).read_text(encoding="utf-8")
    assert "a beach." in text and "<Picture 1> is the finished first frame" in text and text.count(":\n") == 6
    assert (job["params"]["width"], job["params"]["height"]) == (256, 256)
    bare = go(confirmed=True)                       # no LoRA: the grey is not shown to a model that would copy it
    refs = [bare["command"][i + 1] for i, x in enumerate(bare["command"]) if x == "--ref"]
    text = next(Path(f) for f in bare["temp_files"] if f.endswith(".txt")).read_text(encoding="utf-8")
    assert len(refs) == 1 and "first.png" in refs[0] and "--canvas" in bare["command"] and "<Video 1>" not in text and "grey" not in text and "<Picture 1>" in text
    with pytest.raises(NotReady) as e:
        plan_shot({**raw, "rf_tool": "paint"}, absolute=lambda x: x, ctx=ctx(), ffmpeg=FF, tmp_dir=tmp_path / "tmp", out="o.mp4")
    assert e.value.missing == ["rf_regions"]


def test_words():
    p = P(rf_tool="paint", rf_act="replace", prompt="a tall plant", ref_items=["plant.png"], audio_mode="none")
    t = RF.prompt(p, at=24)
    assert "<Subject 2> is what now stands there: a tall plant." in t and "<Picture 1> shows how <Subject 2> looks." in t and "<Audio 1>" not in t
    own = "summary:\nmine"
    assert RF.prompt(P(prompt=own)) == own and "grey" not in RF.still_prompt(P(prompt=own))


def test_only_something_new_has_to_be_described():
    from forgehub_core.engines.compile_video import missing_inputs
    from forgehub_core.engines.params import VideoParams
    need = lambda **k: "prompt" in missing_inputs(VideoParams(checkpoint="m", video_submode="reframe", **k))      # noqa: E731
    assert not need(rf_tool="outpaint") and not need(rf_tool="paint", rf_act="remove") and need(rf_tool="paint", rf_act="replace") and "prompt" in missing_inputs(VideoParams(checkpoint="m"))
