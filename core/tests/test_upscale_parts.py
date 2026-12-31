"""RelayVSR in parts: when it happens, what the command is, and that no frame is lost or doubled at the joins."""
import shutil
import subprocess
import sys

import numpy as np
import pytest

from forgehub_core.engines.compile_upscale import PARTS_SCRIPT, compile_upscale
from forgehub_core.engines.compile_video import Ctx
from forgehub_core.engines.params import UpscaleParams
from forgehub_core.engines.tela import part_of
from forgehub_core.scripts.upscale_parts import plan

FF = shutil.which("ffmpeg")


def cmd(version=(0, 5, 26), seconds=60, **kw):
    ctx = Ctx(tela_exe="tela", resolve=lambda k, n: n, probe=lambda f: {"duration": seconds}, tela_version=version)
    return compile_upscale(UpscaleParams(input_path=kw.pop("src", "a.mp4"), **kw), ctx, "o.mp4").cmd


def test_when_a_clip_is_cut():
    whole = cmd()
    assert whole[0] == "tela" and cmd(parts="off") == whole == cmd(version=(0, 5, 24), seconds=40) == cmd(version=(0, 5, 24), parts="off")
    old = cmd(version=(0, 5, 24))
    assert old[1] == PARTS_SCRIPT and old[old.index("--seconds") + 1] == "30"
    own = cmd(parts="custom", part_sec=2, part_overlap=99, crf=20)
    assert (own[own.index("--seconds") + 1], own[own.index("--overlap") + 1], own[own.index("--crf") + 1]) == ("5", "24", "20")
    run = own[own.index("--") + 1:]
    assert run[run.index("-i") + 1] == "{in}" and run[-2:] == ["-o", "{out}"] and own[own.index("--") - 2:own.index("--")] == ["a.mp4", "o.mp4"]
    assert cmd(parts="custom", src="a.png")[0] == cmd(parts="custom", upscaler="seedvr2")[0] == "tela"


def test_the_parts_cover_every_frame_once():
    assert plan(100, 40, 0) == [(0, 40, 0), (40, 80, 0), (80, 100, 0)]
    assert plan(100, 40, 8) == [(0, 40, 0), (32, 80, 8), (72, 100, 8)]
    assert plan(81, 40, 0) == [(0, 40, 0), (40, 81, 0)] and plan(30, 40, 4) == [(0, 30, 0)]
    assert part_of("part 2/3") == (2, 3) and part_of("a part 2/3") is None


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
@pytest.mark.parametrize("overlap", [0, 6])
def test_joined_it_is_the_whole_clip_again(tmp_path, overlap):
    src, out = tmp_path / "a b.mp4", tmp_path / "o.mp4"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=12", "-f", "lavfi", "-i", "sine=d=9", "-pix_fmt", "yuv420p", "-crf", "4", str(src)], check=True)
    big = [FF, "-v", "error", "-y", "-i", "{in}", "-vf", "scale=iw*2:-2:flags=neighbor", "-crf", "4", "{out}"]
    r = subprocess.run([sys.executable, PARTS_SCRIPT, "--ffmpeg", FF, "--seconds", "5", "--overlap", str(overlap), "--crf", "6", str(src), str(out), "--", *big], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "part 3/3" in r.stdout and [x.name for x in tmp_path.iterdir() if x.name.startswith("_parts")] == []

    def gray(f):
        return np.frombuffer(subprocess.run([FF, "-v", "error", "-i", str(f), "-vf", "scale=160:96:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout, np.uint8).reshape(-1, 96 * 160).astype(float)
    a, b = gray(src), gray(out)
    assert a.shape == b.shape == (288, 96 * 160) and np.abs(a - b).mean(1).max() < 2
    assert "audio" in subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv", str(out)], capture_output=True, text=True).stdout


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
def test_a_gap_in_the_times_is_filled(tmp_path):
    src, out = tmp_path / "a.mp4", tmp_path / "o.mp4"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=11", "-vf", "setpts=PTS+gt(N\\,90)*2/24/TB", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", str(src)], check=True)
    big = [FF, "-v", "error", "-y", "-i", "{in}", "-c", "copy", "{out}"]
    r = subprocess.run([sys.executable, PARTS_SCRIPT, "--ffmpeg", FF, "--seconds", "5", str(src), str(out), "--", *big], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "3 段拼成 266 帧" in r.stdout, r.stdout + r.stderr
