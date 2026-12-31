"""A clip made in parts: where it is cut, what each part gets, and that the parts come back as one whole clip."""
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from forgehub_core.engines import segments as SEG
from forgehub_core.engines.params import SwapParams
from forgehub_core.jobs import Job, JobQueue

CLIP = {"duration": 362 / 24, "width": 96, "height": 160, "fps": 24, "has_audio": True}


def P(**kw):
    return SwapParams(**{"checkpoint": "m.safetensors", "guide_video": "c.mp4", "role_image": "r.png", "duration_mode": "full", **kw})


def edges(p, info=CLIP):
    return [(x["a"], x["b"], x["ctx"], x["hard"]) for x in SEG.spans(p, info)]


def test_where_a_clip_is_cut():
    assert edges(P()) == [(0, 362, 0, False)] and not SEG.on(P())
    assert edges(P(seg_mode="fixed")) == [(0, 124, 0, False), (124, 226, 22, False), (226, 328, 22, False), (328, 362, 22, False)]
    assert [x["frames"] for x in SEG.spans(P(seg_mode="fixed"), CLIP)][:3] == [124, 124, 124]              # every pass as long as was asked
    assert edges(P(seg_mode="fixed", seg_seconds=5.9)) == [(0, 141, 0, False), (141, 260, 22, False), (260, 362, 22, False)]
    assert [x[2] for x in edges(P(seg_mode="fixed", seg_carry=39))] == [0, 39, 39, 39]
    assert [x[2] for x in edges(P(seg_mode="fixed", seg_carry=40))][1] == 39 and [x[2] for x in edges(P(seg_mode="fixed", seg_carry=0))][1] == 0
    # a crumb at the end is shared out
    assert edges(P(seg_mode="fixed", guide_out=130 / 24)) == [(0, 65, 0, False), (65, 130, 22, False)]
    # scene cuts start afresh; what is too long between them is divided evenly
    got = edges(P(seg_mode="cuts", seg_scenes=[2, 14], seg_seconds=5))
    assert got[0] == (0, 48, 0, False) and got[1][:1] == (48,) and got[1][2:] == (0, True) and got[-1][2:] == (0, True)
    assert all(x["frames"] <= 124 for x in SEG.spans(P(seg_mode="cuts", seg_scenes=[2, 14], seg_seconds=5), CLIP))
    # by hand, in seconds of the source, also when only a part of it is used
    assert edges(P(seg_mode="manual", guide_in=1, seg_cuts=[{"at": 5}, {"at": 9, "hard": True}, {"at": 0.5}])) == [(0, 96, 0, False), (96, 192, 22, False), (192, 338, 0, True)]
    assert edges(P(seg_mode="manual", seg_cuts=[{"at": 1}, {"at": 1.5}]))[2][2] == 5                  # only 12 frames to take over from
    assert len(edges(P(seg_mode="fixed", duration_mode="preview_5s"))) == 1                           # the quick look is one pass
    assert SEG.shown(P(seg_mode="fixed", guide_in=2), CLIP)["segs"][0]["from"] == 2


def test_a_painted_frame_is_pinned_where_it_belongs():
    p = P(seg_mode="fixed", swap_engine="viggle_edit", extra_ref_images=["bg.png", "k0.png", "k130.png"], extra_ref_roles=["bg", "keyframe:0", "keyframe:130"], custom_prompt="one\n||\ntwo")
    a, b, c, _ = (SEG.part_params(p, x, k) for k, x in enumerate(SEG.spans(p, CLIP)))
    assert (a.pins, a.custom_prompt) == ("none,none,0,none", "one")
    assert (b.pins, b.custom_prompt, b.extra_ref_roles) == ("none,none,none,28", "two", ["bg", "other", "keyframe:28"])
    assert (c.pins, c.custom_prompt) == ("none,none,none,none", "two") and len(c.extra_ref_images) == 3


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_the_parts_become_one_clip_and_one_can_be_made_again(tmp_path):
    src = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=96x160:r=24:d=8", "-f", "lavfi", "-i", "sine=440:d=8", "-pix_fmt", "yuv420p", str(src)], check=True)
    seen = []

    def part(q, made, guide, audio, media, *_):                                   # stands in for tela: gives the guide back
        seen.append((audio.rsplit("/", 1)[-1], bool(media), q.custom_prompt))
        return SimpleNamespace(cmd=[sys.executable, "-c", "import shutil, sys; shutil.copy(sys.argv[1], sys.argv[3])", guide, "-o", made], post_cmd=[], stage2_out=""), []
    p = P(guide_video=str(src), seg_mode="fixed", seg_seconds=3)
    info = {**CLIP, "duration": 8.0}
    steps = SEG.plan_segments(p, info=info, size="96x160", ffmpeg="ffmpeg", tmp_dir=tmp_path, out=str(tmp_path / "out.mp4"), compile_part=part)
    q = JobQueue(lambda l: None, lambda j: None)
    job = Job(kind="tela", title="t", params={}, env={}, output=str(tmp_path / "out.mp4"), command=[], pre=steps["pre"], chain=steps["chain"], of=steps["of"], post=steps["post"], temp_files=steps["temp_files"], done=steps["done"])
    q.submit(job)
    for _ in range(300):
        if job.status in ("done", "failed"):
            break
        time.sleep(.1)
    assert job.status == "done", (job.error, list(job.log)[-5:])
    n = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", job.output], capture_output=True, text=True).stdout.strip()
    assert n == "192" and [x[1] for x in seen] == [False, True, True, True] and seen[0][0] == "forced" and seen[1][0].endswith("ms")
    assert all((tmp_path / x["file"]).is_file() for x in job.done)
    # what was shown is the clip itself, frame by frame
    psnr = subprocess.run(["ffmpeg", "-i", job.output, "-i", str(src), "-lavfi", "psnr", "-f", "null", "-"], capture_output=True, text=True).stderr
    assert float(psnr.split("average:")[-1].split()[0]) > 25, psnr[-300:]
    seen.clear()
    again = SEG.plan_segments(p, info=info, size="96x160", ffmpeg="ffmpeg", tmp_dir=tmp_path, out=str(tmp_path / "b.mp4"), compile_part=part, kept=[x if i != 1 else None for i, x in enumerate(job.done)])
    assert [k for *_, k in again["chain"]] == [1] and again["of"] == 4
    other = SEG.plan_segments(p, info=info, size="128x160", ffmpeg="ffmpeg", tmp_dir=tmp_path, out=str(tmp_path / "b.mp4"), compile_part=part, kept=job.done)
    assert len(other["chain"]) == 4                                           # another size: nothing of the old one fits


def test_a_new_place_with_an_ordinary_model_keeps_nothing_of_the_old_one():
    from forgehub_core.engines.swap_prompt import swap_prompt
    way = dict(swap_engine="ref2va", extra_ref_images=["bg.png"], extra_ref_roles=["bg"], keep_bg=False)
    six = swap_prompt(P(prompt_style="h3_6section", **way), True)
    assert "<Subject 2> is the place in <Picture 2>" in six and "stay exactly as in <Video 1>" not in six
    assert "Nothing of the original location in <Video 1> is seen" in swap_prompt(P(**way), True)
    kept = swap_prompt(P(prompt_style="h3_6section", **{**way, "keep_bg": True}), True)
    assert "stay exactly as in <Video 1>" in kept                                       # the clip's own background was asked for


def _run(steps, out):
    q = JobQueue(lambda l: None, lambda j: None)
    job = Job(kind="tela", title="t", params={}, env={}, output=str(out), command=[], **{k: v for k, v in steps.items() if k in ("pre", "chain", "of", "post", "temp_files", "done")})
    q.submit(job)
    for _ in range(300):
        if job.status in ("done", "failed"):
            break
        time.sleep(.1)
    assert job.status == "done", (job.error, list(job.log)[-5:])
    return job


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_a_repaint_in_parts_goes_on_from_the_part_before(tmp_path):
    from forgehub_core.app import media_info
    from forgehub_core.engines.params import VideoParams
    src, hole = tmp_path / "c.mp4", tmp_path / "m.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=gray:s=128x96:r=24:d=6", "-f", "lavfi", "-i", "sine=440:d=6", "-pix_fmt", "yuv420p", str(src)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=128x96", "-frames:v", "1", str(hole)], check=True)
    info, seen = media_info(shutil.which("ffprobe"), str(src)), []
    p = VideoParams(video_submode="inpaint", canvas_path=str(src), mask_path=str(hole), guide_in=1, seg_mode="fixed", seg_seconds=3)
    assert [(x["a"], x["b"], x["ctx"]) for x in SEG.spans(p, info)] == [(0, 73, 0), (73, 120, 22)]

    def pixels(f, vf="null"):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"{vf},format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return [sum(raw[i:i + 128 * 96]) / (128 * 96) for i in range(0, len(raw), 128 * 96)]

    def part(k, x, canvas, mask, made):                    # "tela" paints everything lighter
        seen.append((pixels(canvas), pixels(mask)))
        return {"command": [sys.executable, "-c", "import subprocess, sys; subprocess.run(['ffmpeg','-v','error','-y','-i',sys.argv[1],'-vf','eq=brightness=0.3',sys.argv[3]], check=True)", canvas, "-o", made]}
    job = _run(SEG.plan_edit(p, info=info, canvas=str(src), mask=str(hole), start=24, ffmpeg="ffmpeg", tmp_dir=tmp_path, out=str(tmp_path / "o.mp4"), part=part, audio="own", crf=16), tmp_path / "o.mp4")
    (c0, m0), (c1, m1) = seen
    assert len(c0) == 73 and min(m0) > 200 and len(c1) == 47 + 22
    assert max(m1[:22]) < 30 and min(m1[22:]) > 200                          # the frames taken over are held
    assert c1[10] > c0[10] + 30 and abs(c1[40] - c0[40]) < 3               # they are the finished ones, behind them comes the clip itself
    made = media_info(shutil.which("ffprobe"), job.output)
    assert clip_len(made) == 120 and made["has_audio"]


def clip_len(info):
    from forgehub_core.engines.continuity import clip_frames
    return clip_frames(info)
