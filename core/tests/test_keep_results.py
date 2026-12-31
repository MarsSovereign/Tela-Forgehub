"""What was already made stays, whatever fails after it."""
import json
import subprocess
import sys
import time

import numpy as np
import pytest

from forgehub_core import film as F
from forgehub_core.after_queue import AfterQueue
from forgehub_core.app import opens
from forgehub_core.jobs import Job, JobQueue
from forgehub_core.media_tools import compare_command
from test_storyboard import FF, need_ffmpeg, probe


def ended(tmp_path, second, post=(), first="b'finished'", readable=None):
    s1, out = tmp_path / "s1.mp4", tmp_path / "out.mp4"
    said = []
    q = JobQueue(lambda l: None, lambda j: said.append((j.status, j.meta.get("kept"), j.output)))
    if readable:
        q.readable = readable
    py = lambda code: [sys.executable, "-c", code]                          # noqa: E731
    j = q.submit(Job(kind="t", title="t", params={}, env={}, output=str(out), stage2=py(second.replace("OUT", str(out))), post=list(post), temp_files=[str(s1), str(tmp_path / "s1.json")],
                     command=[*py(f"open(r'{s1}','wb').write({first}); open(r'{tmp_path / 's1.json'}','w').write('data')"), "-o", str(s1)]))
    end = time.time() + 20
    while not said:
        assert time.time() < end
        time.sleep(.02)
    time.sleep(.1)
    q.shutdown()
    return j, s1, out


@pytest.mark.parametrize("second", ["print('tela: out of room'); raise SystemExit(1)", "pass", "open(r'OUT','wb').close()"])
def test_the_first_pass_stays_when_the_second_makes_nothing(tmp_path, second):
    j, s1, out = ended(tmp_path, second)
    assert j.status == "done" and j.meta["kept"] == "first" and j.error.startswith("kept_first:")
    assert out.read_bytes() == b"finished" and not s1.exists() and out.with_suffix(".json").read_text() == "data"


def test_a_broken_second_pass_does_not_count(tmp_path):
    j, _, out = ended(tmp_path, "open(r'OUT','wb').write(b'broken')", readable=lambda p: open(p, "rb").read() != b"broken")
    assert j.meta["kept"] == "first" and out.read_bytes() == b"finished"


def test_nothing_made_at_all_is_a_failure(tmp_path):
    j, _, _ = ended(tmp_path, "raise SystemExit(1)", first="b''")
    assert j.status == "failed" and "kept" not in j.meta


def test_a_good_second_pass_is_the_result(tmp_path):
    j, s1, out = ended(tmp_path, "open(r'OUT','wb').write(b'large')")
    assert (j.status, j.error, out.read_bytes()) == ("done", "", b"large") and not s1.exists()


def test_a_failed_last_step_keeps_the_render(tmp_path):
    def boom():
        raise ValueError("no room")
    for step in (boom, [sys.executable, "-c", "raise SystemExit(1)"], ["<replace>", str(tmp_path / "gone"), str(tmp_path / "x")]):
        j, _, out = ended(tmp_path, "open(r'OUT','wb').write(b'large')", post=[step])
        assert j.status == "done" and j.meta["kept"] == "raw" and j.error.startswith("kept_raw:") and out.read_bytes() == b"large"


def test_a_shutdown_that_cannot_be_called_off_stays_in_view():
    ran, answer = [], [(False, "access denied")]
    a = AfterQueue(lambda: type("S", (), {"language": "en"})(), lambda ev: None, run=lambda c: (ran.append(c), answer[0] if "/a" in c else (True, ""))[1])
    a.armed, a.due = True, time.time() + 100
    s = a.arm(False)
    assert s["left"] > 90 and s["error"] == "cancel:access denied"
    a.arm(True, 300)
    assert not any("/s" in c for c in ran)                                   # no second one on top of it
    answer[0] = (True, "")
    assert a.arm(False)["due"] == 0 and not a.error
    a.due, answer[0] = time.time() + 100, (False, "no shutdown was in progress.(1116)")
    assert a.arm(False)["due"] == 0 and not a.error


@need_ffmpeg
def test_opens(tmp_path):
    bad, ok = tmp_path / "bad.mp4", tmp_path / "ok.png"
    bad.write_bytes(b"x" * 5000)
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "color=s=64x64", "-frames:v", "1", str(ok)], check=True)
    from pathlib import Path
    fp = str(Path(FF).with_name("ffprobe" + Path(FF).suffix))
    assert not opens(fp, str(bad)) and opens(fp, str(ok)) and opens("no-such-program", str(bad)) and opens(fp, str(tmp_path / "a.txt"))


@need_ffmpeg
@pytest.mark.parametrize("sound", [1, 6])
def test_the_compared_video_is_as_long_as_the_pictures(tmp_path, sound):
    a, b, c = (tmp_path / f"{x}.mp4" for x in "abc")
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=3:r=24", str(a)], check=True)
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=3:r=24", "-f", "lavfi", "-i", f"sine=d={sound}", str(b)], check=True)
    ib = {"width": 64, "height": 64, "kind": "video", "fps": 24, "has_audio": True}
    for ia, ib in (({}, ib), ({"has_audio": True}, {**ib, "has_audio": False})):
        subprocess.run([*compare_command(FF, str(a if ib["has_audio"] else b), str(b if ib["has_audio"] else a), str(c), info_a=ia, info_b=ib)], check=True, timeout=30)
        got = probe(c)
        assert got["frames"] == 72 and abs(got["duration"] - 3) < .1


def heard(path):
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-ac", "2", "-ar", "48000", "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


@need_ffmpeg
def test_a_film_with_very_many_sounds(tmp_path):
    clip, voice = tmp_path / "clip.mp4", tmp_path / ("a long name of a recorded line " * 3 + ".wav")
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=20:r=24", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", str(clip)], check=True)
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=48000:d=0.1", "-ac", "2", str(voice)], check=True)
    bed = {"file": str(clip), "start": 0, "in": 0, "out": 20, "volume": .5, "curve": [[i / 40, .5 + .5 * (i % 2)] for i in range(700)]}
    lines = [{"file": str(voice), "start": 2 + i * .1, "in": 0, "out": .1, "volume": .5, "fade_out": .02} for i in range(170)]
    f = F.Film([F.Clip("s", "t", "n", str(clip), 0, 456, probe(clip))], [], (64, 64), [bed, *lines], 1.0)
    (tmp_path / "tmp").mkdir()
    lengths = []

    def run(c):
        lengths.append(len(subprocess.list2cmdline(c)))
        return subprocess.run(c, capture_output=True).returncode
    out = tmp_path / "film.mp4"
    F.make_film(f, str(out), run=run, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe)
    assert max(lengths) < 32000 and probe(out)["frames"] == 456
    wave = heard(out)
    loud = [np.abs(wave[int((1 + i * .1 + .02) * 96000):int((1 + i * .1 + .07) * 96000)]).max() for i in range(170)]
    assert np.abs(wave[:90000]).max() < .01 and min(loud) > .04 and max(loud) / min(loud) < 1.3      # every one is there, equally loud


@need_ffmpeg
def test_mixing_in_parts_changes_nothing(tmp_path):
    v = tmp_path / "v.wav"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "sine=f=330:r=48000:d=2", "-ac", "2", str(v)], check=True)
    s = [{"file": str(v), "start": 1 + i * .3, "in": .1, "out": 1.5, "volume": .3 + i / 20, "fade_in": .1, "fade_out": .2} for i in range(8)]
    mix = lambda some, name: (subprocess.run(F.mix_command(FF, some, 1.0, 5.0, str(tmp_path / name)), check=True), str(tmp_path / name))[1]    # noqa: E731
    one = heard(mix(s, "one.wav"))
    parts = [{"file": mix(s[:4], "a.wav"), "start": 1.0, "volume": 1}, {"file": mix(s[4:], "b.wav"), "start": 1.0, "volume": 1}]
    two = heard(mix(parts, "two.wav"))
    assert len(one) == len(two) and np.abs(one - two).max() < 1e-4
