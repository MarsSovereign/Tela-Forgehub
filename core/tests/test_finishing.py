"""What is done to finished shots: checks, overlapping cuts, volume curves, see-through export, face repair, grouping of jobs."""
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgehub_core import film as F
from forgehub_core import routes as R
from forgehub_core.app import create_app
from forgehub_core.checks import Checker
from forgehub_core.engines import alpha, flow, seams
from forgehub_core.engines import face as FC
from forgehub_core.engines.image_ops import _spread
from forgehub_core.jobs import Job, JobQueue
from forgehub_core.projects import ProjectStore
from test_storyboard import FF, clip, need_ffmpeg, pixels, probe, project, run


def scene(w=260, h=200, seed=1):
    return np.asarray(Image.fromarray((np.random.default_rng(seed).random((h // 8, w // 8)) * 200 + 20).astype(np.uint8)).resize((w, h), Image.Resampling.BICUBIC), np.float32)


def write(path, frames, sound=False):
    h, w = frames[0].shape[:2]
    rgb = frames[0].ndim == 3
    cmd = [FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24" if rgb else "gray", "-s", f"{w}x{h}", "-r", "24", "-i", "-"]
    if sound:
        cmd += ["-f", "lavfi", "-i", "sine=440:r=32000", "-shortest"]
    subprocess.run([*cmd, "-c:v", "libx264", "-crf", "6", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", str(path)],
                   input=b"".join(np.clip(f, 0, 255).astype(np.uint8).tobytes() for f in frames), check=True)
    return str(path)


def test_colour_change_is_read_from_what_stayed():
    s = scene()
    a = np.dstack([s[10:100, 10:170]] * 3)
    b = np.dstack([s[12:102, 13:173]] * 3) + np.array([4, 2, -3.])
    assert np.abs(flow.stable_change(a, b) - [4, 2, -3]).max() < .3
    b[20:80, 90:150] = 235                                        # someone in white walks in
    assert np.abs(flow.stable_change(a, b) - [4, 2, -3]).max() < 1
    f = flow.local_field([a] * 8, [a + np.array([6., 0, 0])] * 8, 8)
    step = (a + np.array([6., 0, 0]) + f[0]) - (a + f[-1])
    assert abs(step[..., 0].mean()) < 1 and np.abs(f[7]).max() < .5


@need_ffmpeg
def test_level_is_not_fooled_by_something_new(tmp_path):
    s = scene(320, 192)
    a = [s] * 40
    white = s + 6
    white[40:150, 200:300] = 235
    src = write(tmp_path / "a.mp4", [*a, *[white] * 40])
    for local in (False, True):
        assert seams.level(FF, src, str(tmp_path / f"o{local}.mov"), [40, 40], [False, True], probe(src), local=local)
        y = pixels(tmp_path / f"o{local}.mov")[:, :, :190].mean((1, 2))
        assert abs(y[41] - y[38]) < 1.6, local


@need_ffmpeg
def test_raw_frames_keep_their_values(tmp_path):
    """The colour tags of the output alone make ffmpeg convert untagged raw frames."""
    raw = np.concatenate([np.full(n, v, np.uint8) for n, v in ((96 * 64, 110), (48 * 32, 100), (48 * 32, 150))]).tobytes() * 8
    tags = {"color_space": "bt709", "color_primaries": "bt709", "color_transfer": "bt709", "color_range": "tv"}
    enc = FC._writer(FF, 96, 64, FC._h264(8, tags), str(tmp_path / "x.mp4"), tags)
    enc.stdin.write(raw)
    FC._close(enc, [], "x")
    got = np.frombuffer(subprocess.run([FF, "-v", "error", "-i", str(tmp_path / "x.mp4"), "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], capture_output=True).stdout, np.uint8)
    f = got[:96 * 96].astype(float)
    assert abs(f[:6144].mean() - 110) < .3 and abs(f[6144:7680].mean() - 100) < .3 and abs(f[7680:].mean() - 150) < .3


@need_ffmpeg
def test_overlapping_cut_and_curve(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    p, rid, ids = project(store, 2, joined=(1,))
    r = p.route(rid)
    s = scene(700, 192)
    move = [s[:, i * 3:i * 3 + 320] for i in range(120)]
    write(p.folder / "takes" / f"{ids[0]}.mp4", move[:73], True)
    write(p.folder / "takes" / f"{ids[1]}.mp4", move[40:113], True)
    lead = [m + (0 if 10 <= i <= 12 else 25) for i, m in enumerate(move[51:73])]
    write(p.folder / "takes" / "lead.mp4", lead)
    t = p.shot(ids[1])["takes"][-1]
    t["srcs"], t["lead"] = R.neighbours(p.data, r, 1), {"file": "takes/lead.mp4", "n": 22}
    f = F.film_of(p.data, r, absolute=lambda x: str(p.abs(x)), probe=probe)
    assert f.clips[1].over == 22
    (tmp_path / "tmp").mkdir()
    for how in ("smart", "mix"):
        F.make_film(f, str(tmp_path / f"{how}.mp4"), run=lambda c: subprocess.run(c).returncode, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe, overlap=how, color=False)
        assert probe(tmp_path / f"{how}.mp4")["frames"] == 146
    y = pixels(tmp_path / "smart.mp4").mean((1, 2))
    plain = np.array([np.clip(m, 0, 255).mean() for m in move[:73]])
    assert abs(y[60] - plain[60]) < 6 and y[70] - plain[70] > 12             # over to the other one at frame 11 or 12 of the overlap
    t["srcs"][0]["at"] = 60                                                   # the shot before was cut elsewhere since
    assert not F.film_of(p.data, r, absolute=lambda x: str(p.abs(x)), probe=probe).clips[1].lead
    graph = F.curve_filter([[1, 0], [3, 1]], 0, 1)
    wav = tmp_path / "c.wav"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=440:r=32000:d=4", "-af", graph, str(wav)], check=True)
    raw = np.abs(np.frombuffer(wav.read_bytes()[100:], np.int16).astype(float))
    at = lambda x: raw[int(x * 32000):int((x + .1) * 32000)].max()  # noqa: E731
    assert at(.5) < 10 and abs(at(2) / at(3.5) - .5) < .06


@need_ffmpeg
def test_see_through_film(tmp_path):
    green = np.zeros((96, 160, 3)) + (20, 200, 40)
    green[30:70, 50:110] = (220, 40, 60)
    src = write(tmp_path / "g.mp4", [green] * 12, True)
    alpha.to_webm(FF, src, str(tmp_path / "g.webm"), probe(src), black=False)
    raw = subprocess.run([FF, "-v", "error", "-c:v", "libvpx-vp9", "-i", str(tmp_path / "g.webm"), "-f", "rawvideo", "-pix_fmt", "rgba", "-"], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 96, 160, 4)
    assert len(f) == 12 and probe(tmp_path / "g.webm")["has_audio"]
    assert f[5, 5:25, 5:45, 3].max() < 8 and f[5, 40:60, 60:100, 3].min() > 245 and abs(int(f[5, 50, 80, 0]) - 220) < 12
    half = alpha.cut_out(np.full((2, 2, 3), 128, np.uint8), None)
    assert half[0, 0].tolist() == [255, 255, 255, 128]                        # light on black


@need_ffmpeg
def test_checks(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    p, rid, ids = project(store, 3, joined=(1,))
    s, other = scene(500, 192), scene(500, 192, 9)
    move = [s[:, i * 2:i * 2 + 320] for i in range(80)]
    write(p.folder / "takes" / f"{ids[0]}.mp4", [*move[:30], *[move[30]] * 20, *move[31:54]])
    write(p.folder / "takes" / f"{ids[1]}.mp4", [*[m + 12 for m in move[54:80]], *[other[:, i:i + 320] for i in range(47)]])
    write(p.folder / "takes" / f"{ids[2]}.mp4", [*move[:60], *[np.zeros((192, 320))] * 13])
    r = p.route(rid)
    c = Checker()
    got = {(x["shot"], x["what"]): x for x in c.route(p.data, {**r, "settings": {"seam_color": False}}, p.abs, FF)}
    assert got[ids[0], "still"]["a"] == 30 and got[ids[1], "cut"]["a"] == 26 and got[ids[2], "black"]["a"] == 60 and (ids[1], "seam_color") in got
    assert not {k for k in got if k[1] in ("soft", "seam_jump")}
    assert (ids[1], "seam_color") not in {(x["shot"], x["what"]) for x in c.route(p.data, r, p.abs, FF)}      # the film levels it


@need_ffmpeg
def test_face_is_followed_and_put_back(tmp_path):
    s = scene(320, 192) * .4 + 60
    face = scene(24, 24, 5)[:24, :24]
    frames, where = [], []
    for i in range(50):
        f, x, y = s.copy(), 40 + 4 * i, 60 + round(20 * np.sin(i / 8))
        f[y:y + 24, x:x + 24] = face
        frames.append(f)
        where.append((x + 12, y + 12))
    src = write(tmp_path / "s.mp4", frames, True)
    p = FC.follow(np.stack(frames).astype(np.uint8), 20, (*np.subtract(where[20], 12), 24, 24))
    assert np.abs(p.x - [w[0] for w in where]).max() < 3 and np.abs(p.y - [w[1] for w in where]).max() < 3
    out = tmp_path / "out.mp4"
    x, y = np.subtract(where[20], 12)
    h = FC.hold_face(FF, tmp_path, str(out), src=src, info=probe(src), box=[x / 320, y / 192, 24 / 320, 24 / 192], at=20, strength=.6, side=256)
    h.pre[0]()
    big = pixels(h.canvas, 256, 256)
    assert h.total == 56 and len(big) == 56 and len(pixels(h.mask, 256, 256)) == 56 and pixels(h.mask, 256, 256)[10, 0, 0] < 3
    write(out, [np.where((np.hypot(*np.indices((256, 256)) - 128) < 20), 250, b) for b in big])       # the "model" leaves a white dot in the middle
    h.post[0]()
    got, before = pixels(out), pixels(src)
    assert len(got) == 50 and probe(out)["has_audio"]
    for i in (3, 25, 46):
        cx, cy = where[i]
        assert got[i, cy, cx] > 200 and np.abs(got[i, :, :max(0, cx - 40)] - before[i, :, :max(0, cx - 40)]).mean() < 2.5


def test_middle_pictures_notes_and_tools(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
        op = lambda name, **a: c.post(f"/api/projects/{pid}/ops", json={"op": name, "args": a}).json()  # noqa: E731
        pr = c.get(f"/api/projects/{pid}").json()
        rid = pr["current_route"]
        Image.new("RGB", (64, 64)).save(Path(pr["folder"]) / "media" / "m.png")
        sid = op("add_shot", route=rid, params={"checkpoint": "m.safetensors", "prompt": "x", "seconds": 3, "mid_frames": [{"file": "media/m.png", "at": 1.5}, {"file": "", "at": 1}, {"file": "media/m.png", "at": 99}]})["result"]
        r = c.post(f"/api/projects/{pid}/shots/{sid}/command", json={"route": rid, "confirmed": True})
        assert r.status_code == 200, r.text
        cmd = next(x for x in r.json()["commands"] if "--prompt" in x)
        at = [cmd[i + 1].rsplit("m.png", 1)[1] for i, x in enumerate(cmd) if x == "--extend"]
        assert at == [":at=36:soft", ":at=72:soft"]
        op("update_route", id=rid, notes=[{"shot": sid, "take": "", "frame": 5, "box": None, "text": "hand"}], ignored=["a", "a"])
        got = next(x for x in c.get(f"/api/projects/{pid}").json()["routes"] if x["id"] == rid)
        assert got["notes"][0]["id"] and got["ignored"] == ["a"]
        assert c.get(f"/api/projects/{pid}/routes/{rid}/checks").json() == []
        r = c.post(f"/api/projects/{pid}/shots/{sid}/face", json={"take": "nope", "box": [0, 0, .1, .1]})
        assert r.status_code == 400


def test_jobs_with_one_model_go_together():
    q = JobQueue(lambda l: None, lambda j: None)
    q.pause(True)
    add = lambda name, model, **meta: q.submit(Job(kind="tela", title=name, params={"checkpoint": model}, command=["x"], env={}, output="x", meta={"project": "p", **meta}))  # noqa: E731
    add("a", "1", shot="a"), add("b", "2", shot="b"), add("c", "1", shot="c", needs=["b"]), add("d", "1", shot="d"), add("a again", "2", shot="a")
    q.group()
    assert [q.jobs[i].title for i in q.state()["order"]] == ["a", "d", "b", "a again", "c"]
    q.shutdown()


def test_spread_carries_an_edge_difference_in():
    known = np.pad(np.zeros((36, 56), bool), 2, constant_values=True)
    d = _spread(np.full((40, 60, 3), 5.0) * known[..., None], known)
    assert abs(d[3, 30, 0] - 5) < 1.5 and 0 < d[20, 30, 0] < 5.1            # full at the edge, softer further in


@need_ffmpeg
def test_softer_than_the_first_shot(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    p, rid, ids = project(store, 3, joined=(1, 2))
    s = np.asarray(Image.fromarray((np.random.default_rng(3).random((96, 250)) * 200 + 20).astype(np.uint8)).resize((500, 192), Image.Resampling.BICUBIC), np.float32)
    blur = np.asarray(Image.fromarray(s.astype(np.uint8)).resize((160, 60), Image.Resampling.BOX).resize((500, 192), Image.Resampling.BICUBIC), np.float32)
    bare = s.copy()
    bare[60:] = 90                                             # less in the picture, but as crisp
    for sid, pic in zip(ids, (s, bare, blur)):
        write(p.folder / "takes" / f"{sid}.mp4", [pic[:, i:i + 320] for i in range(73)])
    got = [(x["shot"], x["what"]) for x in Checker().route(p.data, p.route(rid), p.abs, FF) if x["what"] == "drift_soft"]
    assert got == [(ids[2], "drift_soft")]


@need_ffmpeg
@pytest.mark.parametrize("drifting", [False, True])
def test_levelling_follows_things_not_the_whole_picture(tmp_path, drifting):
    """The camera pans into the dark: that is no drift. An evenly lit pan that grows brighter is. (Where the two pull in opposite
    directions nothing is done: better too little than a wrong change.)"""
    rng = np.random.default_rng(5)
    wide = np.asarray(Image.fromarray((rng.random((24, 64)) * 80).astype(np.uint8)).resize((640, 192), Image.Resampling.BICUBIC), np.float32)
    wide = wide + (80 if drifting else np.where(np.arange(640) < 330, 120, 40))
    grow = lambda i: 12 * i / 146 if drifting else 0                                    # noqa: E731
    write(tmp_path / "in.mp4", [wide[:, i * 2:i * 2 + 320] + grow(i) for i in range(146)])
    info = {"width": 320, "height": 192}

    def luma(f):
        raw = subprocess.run([FF, "-v", "error", "-i", str(f), "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 320 * 192 * 3 // 2)[-10:, :320 * 192].mean()
    assert seams.level(FF, str(tmp_path / "in.mp4"), str(tmp_path / "out.mp4"), [73, 73], [False, True], info)
    a, b = (luma(tmp_path / f"{n}.mp4") for n in ("in", "out"))
    assert (3 < a - b < 11) if drifting else abs(a - b) < 2.5
