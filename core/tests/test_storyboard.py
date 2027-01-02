"""Routes, joined shots, redone moments and films, on small real clips made with ffmpeg."""
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgehub_core import film as F
from forgehub_core.captions import burn_filter, names_ass
from forgehub_core import routes as R
from forgehub_core.api_storyboard import segments_of
from forgehub_core.app import create_app, media_info
from forgehub_core.engines import continuity as C
from forgehub_core.handover import hand_over
from forgehub_core.engines import seams
from forgehub_core.projects import ProjectError, ProjectStore

FF, FP = shutil.which("ffmpeg"), shutil.which("ffprobe")
need_ffmpeg = pytest.mark.skipif(not FF or not FP, reason="needs ffmpeg")


def probe(p):
    return media_info(FP, str(p))


def clip(path, frames=73, color="testsrc2", tone=440, size="320x192", sound=True):
    src = f"{color}=s={size}:r=24" if color.startswith("testsrc") else f"color={color}:s={size}:r=24"
    cmd = [FF, "-v", "error", "-y", "-f", "lavfi", "-i", src]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine={tone}:r=32000"]
    subprocess.run([*cmd, "-frames:v", str(frames), "-t", f"{frames / 24:.4f}", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", str(path)], check=True)
    return str(path)


def pixels(path, w=320, h=192):
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.int16)


def run(cmds):
    for c in cmds:
        if c[0] == "<replace>":
            Path(c[1]).replace(c[2])
        else:
            subprocess.run(c, check=True)


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


def project(store, n=3, joined=(), takes=True):
    p = store.create("t")
    ids = [store.apply(p.id, "add_shot", {"name": f"S{i + 1}", "params": {"prompt": f"p{i}", "seconds": 3}}) for i in range(n)]
    rid = p.data["current_route"]
    for i in joined:
        store.apply(p.id, "set_join", {"route": rid, "shot": ids[i], "head": 22})
    if takes:
        for i, s in enumerate(ids):
            srcs = R.neighbours(p.data, p.route(rid), i)
            store.apply(p.id, "add_take", {"shot": s, "take": {"file": f"takes/{s}.mp4", "kind": "video", "duration": 73 / 24, "frames": 73, "srcs": srcs}}, undoable=False)
    return p, rid, ids


# ---- the frame grid ------------------------------------------------------------------------------
def test_grid():
    assert [C.snap_carry(x) for x in (0, 3, 22, 30, 39, 60)] == [0, 5, 22, 22, 39, 56]
    assert C.grid_total(124, 22) == 158 and (C.grid_total(100, 22, 22) - 5) % 17 == 0
    assert C.redo_span(30, 50, 124) == (22, 56) and C.redo_span(0, 3, 124) == (0, 5) and C.redo_span(110, 124, 124) == (107, 124)
    assert C.keeps_ends(22, 100, 124) and not C.keeps_ends(5, 56, 124)


# ---- routes ---------------------------------------------------------------------------------------
def test_order_states_and_chain(store):
    p, rid, ids = project(store, joined=(1, 2))
    r = p.route(rid)
    assert set(R.states(p.data, r).values()) == {"ok"}
    store.apply(p.id, "add_take", {"shot": ids[0], "take": {"file": "takes/x.mp4", "kind": "video", "duration": 73 / 24, "frames": 73}})
    # what was made from the old one steps back with it; what only cuts stays
    assert R.states(p.data, r) == {ids[0]: "ok", ids[1]: "none", ids[2]: "none"}
    store.apply(p.id, "pick_take", {"shot": ids[0], "take": p.shot(ids[0])["takes"][0]["id"], "route": rid})
    assert set(R.states(p.data, r).values()) == {"ok"}
    store.apply(p.id, "set_join", {"route": rid, "shot": ids[0], "tail": 22})     # 1 now lands on 2: the other direction goes
    assert R.joins(p.data, r)[1]["head"] == 0
    assert R.render_order(R.joins(p.data, r)) == [1, 0, 2]


def test_loop_waits_for_first(store):
    p, rid, ids = project(store, joined=(1, 2))
    store.apply(p.id, "update_route", {"id": rid, "loop": True})
    js = R.joins(p.data, p.route(rid))
    assert js[2]["tail_of"] == 0 and js[2]["tail"] == 22 and R.render_order(js) == [0, 1, 2]


def test_shared_shot_differs_per_route(store):
    p, rid, ids = project(store, joined=(1, 2))
    made = store.apply(p.id, "fork", {"route": rid, "shot": ids[1], "cut": 2.0})
    new = p.route(made["route"])
    assert new["ids"][:2] == ids[:2] and R.joins(p.data, new)[2]["head"] == 22
    t = R.take_of(p.data, new, ids[1])
    assert R.span_of(new, ids[1], t) == (0, 48) and R.span_of(p.route(rid), ids[1], t) == (0, 73)
    assert R.neighbours(p.data, new, 2)[0]["at"] == 48
    store.apply(p.id, "update_shot", {"id": ids[1], "params": {"prompt": "only here"}, "route": made["route"]})
    assert R.params_of(p.data, p.route(rid), ids[1])["prompt"] == "p1" and R.params_of(p.data, new, ids[1])["prompt"] == "only here"
    t2 = store.apply(p.id, "add_take", {"shot": ids[1], "route": made["route"], "take": {"file": "takes/y.mp4", "kind": "video", "frames": 73}})
    assert R.take_of(p.data, new, ids[1])["id"] == t2 and R.take_of(p.data, p.route(rid), ids[1])["id"] != t2


def test_join_to_retake_and_delete_route(store):
    p, rid, ids = project(store, joined=(1, 2))
    a = store.apply(p.id, "join_to", {"route": rid, "shot": ids[0], "target_route": rid, "target": ids[2]})
    assert p.route(a["route"])["ids"] == [ids[0], a["shot"], ids[2]]
    assert R.joins(p.data, p.route(a["route"]))[1]["tail_of"] == 2
    with pytest.raises(ProjectError):
        store.apply(p.id, "join_to", {"route": rid, "shot": ids[2], "target_route": rid, "target": ids[1]})
    loop = store.apply(p.id, "join_to", {"route": rid, "shot": ids[2], "target_route": rid, "target": ids[0]})
    assert p.route(loop["route"])["loop"]
    b = store.apply(p.id, "retake", {"route": rid, "shot": ids[1]})
    j = R.joins(p.data, p.route(b["route"]))[1]
    assert (j["head"], j["tail"]) == (22, 22) and R.joins(p.data, p.route(b["route"]))[2]["head"] == 0
    store.apply(p.id, "delete_route", {"id": b["route"], "with_shots": True})
    assert b["shot"] not in p.data["shots"] and ids[1] in p.data["shots"]


def test_split_and_undo(store):
    p, rid, ids = project(store)
    new = store.apply(p.id, "split_shot", {"route": rid, "shot": ids[0], "at": 1.0})
    r = p.route(rid)
    assert r["ids"][:2] == [ids[0], new]
    assert R.span_of(r, ids[0], R.take_of(p.data, r, ids[0])) == (0, 24) and R.span_of(r, new, R.take_of(p.data, r, new)) == (24, 73)
    store.undo(p.id)
    assert store.get(p.id).route(rid)["ids"] == ids


def test_cascade_delete(store):
    p, rid, ids = project(store, joined=(1, 2))
    first = p.shot(ids[0])["takes"][0]["id"]
    assert len(R.children(p.data, first)) == 2
    store.apply(p.id, "delete_take", {"shot": ids[0], "id": first, "cascade": True})
    assert not any(p.shot(i)["takes"] for i in ids)


def test_scene_shared(store):
    p, rid, ids = project(store, takes=False)
    store.apply(p.id, "update_shot", {"id": ids[0], "params": {"_shared": True, "_own": ["steps"], "steps": 9, "cfg": 1, "ref_items": ["b.png"]}})
    p.data["defaults"] = {"style": "film look", "params": {"steps": 4, "cfg": 3, "prompt": "no"}, "ref_items": ["a.png"]}
    q = R.params_of(p.data, p.route(rid), ids[0])
    assert (q["steps"], q["cfg"], q["ref_items"], q["prompt"]) == (9, 3, ["a.png", "b.png"], "p0")


def test_shared_material_in_each_shot(store):
    """The scene's video goes on from shot to shot, and the numbers in the prompts follow the scene's material."""
    p, rid, ids = project(store, takes=False)
    p.data["assets"] = [{"id": "a", "file": "v.mp4", "duration": 12.0, "kind": "video"}, {"id": "b", "file": "s.wav", "duration": 100.0, "kind": "audio"}]
    p.data["defaults"] = {"ref_items": ["v.mp4", "a.png"], "audio_file": "s.wav"}
    for i in ids[:3]:
        store.apply(p.id, "update_shot", {"id": i, "params": {"_shared": True, "seconds": 5, "audio_mode": "custom_file", "prompt": "<Picture 2> like <Picture 1>", "ref_items": ["b.png"]}})
    part = lambda i: R.shared_parts(p.data, p.route(rid), ids[i])            # noqa: E731
    assert [part(i)["v.mp4"] for i in range(3)] == [[0, 5.0], [5.0, 10.0], [10.0, None]] and part(2)["s.wav"] == [10.0, 15.0]
    q = R.params_of(p.data, p.route(rid), ids[1])
    assert q["ref_trims"] == {"v.mp4": [5.0, 10.0], "s.wav": [5.0, 10.0]} and q["audio_start"] == 5.0
    store.apply(p.id, "update_shot", {"id": ids[0], "params": {"shared_trims": {"v.mp4": [1, 3]}}})
    assert part(0)["v.mp4"] == [1.0, 3.0] and part(1)["v.mp4"] == [3.0, 8.0]              # what follows goes on from there
    store.apply(p.id, "update_shot", {"id": ids[1], "params": {"shared_trims": {"v.mp4": "all"}}})
    assert part(1)["v.mp4"] == [0, None] and part(2)["v.mp4"] == [3.0, 8.0]
    store.apply(p.id, "set_defaults", {"ref_items": ["c.png", "a.png"]})
    assert p.shot(ids[0])["params"]["prompt"] == "<Picture 3> like <Picture 2>"
    store.apply(p.id, "set_defaults", {"follow": False})
    assert p.shot(ids[0])["params"]["prompt"] == "<Picture 1> like <Picture 2>"


@need_ffmpeg
def test_fast_movement_is_no_cut(tmp_path):
    from forgehub_core.api_storyboard import detect_cuts
    # one take that jumps about every fourth frame, then another scene, then a jump within that scene
    a = "testsrc2=s=160x160:r=24:d=2,crop=80:80:x='20+20*mod(floor(n/4),2)':y=40,scale=64:64,format=yuv420p"
    b = "mandelbrot=s=128x128:r=24,trim=end_frame=36,setpts=PTS-STARTPTS,scale=64:64,format=yuv420p"
    out = tmp_path / "x.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", a, "-f", "lavfi", "-i", b, "-filter_complex", "[0:v][1:v]concat=n=2:v=1", str(out)], check=True)
    assert detect_cuts(FF, str(out)) == [2.0]


# ---- canvas, mask, trims on real files ----------------------------------------------------------------
@need_ffmpeg
def test_hold_join_keeps_neighbour_frames(tmp_path):
    a, b = clip(tmp_path / "a.mp4"), clip(tmp_path / "b.mp4", color="testsrc", tone=880)
    out = tmp_path / "out.mp4"
    h = C.hold_join(FF, tmp_path, str(out), head=C.Source(a, 51, 22, probe(a)), tail=C.Source(b, 0, 22, probe(b)), new=39)
    assert h.total == C.grid_total(39, 44) and h.audio.endswith(f":0s-{round(22 / 24 * 1000)}ms")
    run(h.pre)
    cv, mk = pixels(h.canvas), pixels(h.mask)
    assert len(cv) == len(mk) == h.total and probe(h.canvas)["color_space"] == "bt709"
    assert np.abs(cv[:22] - pixels(a)[51:73]).mean() < 2 and np.abs(cv[-22:] - pixels(b)[:22]).mean() < 2
    assert mk[:22].max() < 20 and mk[-22:].max() < 20 and mk[22:-22].min() > 230
    shutil.copy(h.canvas, out)
    run(h.post)
    assert len(pixels(out)) == h.total - 44


@need_ffmpeg
def test_hold_redo_leaves_the_rest_alone(tmp_path):
    a = clip(tmp_path / "a.mp4", frames=70)
    out = tmp_path / "out.mp4"
    h = C.hold_redo(FF, tmp_path, str(out), src=a, info=probe(a), a=22, b=39, strength=1, size=(320, 192))
    run(h.pre)
    assert h.total == 73 and len(pixels(h.mask)) == 73
    clip(out, frames=73, color="white")
    run(h.post)
    got, src = pixels(out), pixels(a)
    assert len(got) == 70 and got[22:39].min() > 230
    assert np.abs(got[:22] - src[:22]).mean() < 2 and np.abs(got[39:] - src[39:]).mean() < 2


@need_ffmpeg
def test_level_closes_a_seam(tmp_path):
    parts = [clip(tmp_path / f"{i}.mp4", frames=60, color=c, sound=False) for i, c in enumerate(("0x808080", "0x8c8c8c", "0x202020"))]
    src = str(tmp_path / "j.mp4")
    subprocess.run(F.join_command(FF, parts, str(tmp_path / "l.txt"), src), check=True)
    out = str(tmp_path / "lev.mp4")
    assert seams.level(FF, src, out, [60, 60, 60], [False, True, False], probe(src))
    y = pixels(out).mean((1, 2))
    assert abs(y[62] - y[57]) < 1.5 and abs(y[110] - y[5]) < 6 and y[125] < 60       # joined: levelled; hard cut: untouched


@need_ffmpeg
def test_film_with_everything(store, tmp_path):
    p, rid, ids = project(store, joined=(1,))
    for i, s in enumerate(ids):
        clip(p.folder / "takes" / f"{s}.mp4", tone=300 + 200 * i)
    store.apply(p.id, "update_card", {"route": rid, "shot": ids[0], "edit": {"speed": 2, "volume": .5}})
    store.apply(p.id, "update_card", {"route": rid, "shot": ids[2], "edit": {"transition": {"type": "fade", "dur": .5}, "fade_out": .4, "crop": {"x": .1, "y": .1, "w": .5, "h": .5}}})
    music = clip(p.folder / "media" / "m.mp4", frames=240, tone=100)
    store.apply(p.id, "update_route", {"id": rid, "sounds": [{"file": p.rel(Path(music)), "track": "music", "start": 1, "in": 0, "out": 5, "volume": .3, "fade_out": 1}]})
    f = F.film_of(p.data, p.route(rid), absolute=lambda x: str(p.abs(x)), probe=probe)
    assert [c.frames for c in f.clips] == [36, 73, 73] and f.clips[1].joined and f.clips[2].fade == 12
    assert F.starts(f.clips) == [0, 36, 97]
    out = tmp_path / "film.mp4"
    (tmp_path / "tmp").mkdir()
    F.make_film(f, str(out), run=lambda c: subprocess.run(c).returncode, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe)
    i = probe(out)
    assert i["frames"] == 170 and i["has_audio"] and abs(i["duration"] - 170 / 24) < .1 and not list((tmp_path / "tmp").iterdir())
    part = F.film_of(p.data, p.route(rid), absolute=lambda x: str(p.abs(x)), probe=probe, first=2)
    assert len(part.clips) == 1 and part.offset == pytest.approx(97 / 24)


@need_ffmpeg
def test_shots_without_a_version_stand_in_for_their_time(store, tmp_path):
    from PIL import Image
    p, rid, ids = project(store)
    for i, s in enumerate(ids[:2]):
        clip(p.folder / "takes" / f"{s}.mp4", tone=300)
    drawn, bare = store.apply(p.id, "add_shot", {"route": rid, "params": {"seconds": 2, "audio_mode": "custom_file", "audio_file": f"takes/{ids[1]}.mp4", "audio_start": 1}}), store.apply(p.id, "add_shot", {"route": rid, "name": "很长的名字" * 30, "params": {"seconds": 1}})
    Image.new("RGB", (400, 200), (200, 40, 40)).save(p.folder / "media" / "b.png")
    p.data["shots"][drawn]["board"] = "media/b.png"
    p.data["routes"][0]["ids"] = [drawn, ids[0], bare, ids[1]]
    of = lambda **k: F.film_of(p.data, p.route(rid), absolute=lambda x: str(p.abs(x)), probe=probe, **k)       # noqa: E731
    assert len(of().clips) == 2 and len(of().skipped) == 2
    f = of(gaps=True)
    n = f.clips[1].frames
    assert F.starts(f.clips) == [0, 48, 48 + n, 72 + n] and not f.skipped and f.size == (f.clips[1].info["width"], f.clips[1].info["height"])
    assert of(gaps=True, first=1).offset == 2
    (tmp_path / "tmp").mkdir()
    out = tmp_path / "film.mp4"
    F.make_film(f, str(out), run=lambda c: subprocess.run(c).returncode, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe)
    assert probe(out)["frames"] == 72 + 2 * n and not list((tmp_path / "tmp").iterdir())
    y = pixels(out).mean((1, 2))
    assert abs(y[0] - y[47]) < 2 and y[50 + n] < 50                  # held; the dark card
    assert F.film_key(f, {}) != F.film_key(of(gaps=True, last=1), {})
    # what was cut stays: only the shot that changed is cut again
    cuts, keep = [], tmp_path / "clips"

    def run(c):
        cuts.append(Path(c[-1]).name[0] == "p")
        return subprocess.run(c).returncode
    make = lambda x: (cuts.clear(), F.make_film(x, str(out), quick=True, run=run, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe, keep=keep), sum(cuts))[-1]       # noqa: E731
    slates = sum(c.still and not c.path for c in f.clips)
    first = make(f)
    assert first == len(f.clips) and make(of(gaps=True)) == slates < first
    f.clips[0].edit = {**f.clips[0].edit, "volume": .5}
    assert make(f) == slates + (not f.clips[0].still or bool(f.clips[0].path))
    assert probe(out)["frames"] == 72 + 2 * n and probe(out)["has_audio"]
    F.trim_kept(keep.glob("*.mov"), 0)
    assert not list(keep.glob("*.mov"))


@need_ffmpeg
def test_a_shot_staged_in_3d_shows_its_walk_until_it_is_rendered(store, tmp_path):
    p, rid, ids = project(store)
    for s in ids[:2]:
        clip(p.folder / "takes" / f"{s}.mp4", tone=300)
    walk = p.folder / "media" / "walk.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=864x480:r=24:d=4", "-pix_fmt", "yuv420p", str(walk)], check=True)
    at = {"_floor": {"file": "media/walk.mp4"}, "ref_items": ["media/walk.mp4:match"], "seconds": 2, "audio_mode": "custom_file", "audio_file": f"takes/{ids[1]}.mp4"}
    on, long, gone = (store.apply(p.id, "add_shot", {"route": rid, "name": n, "params": {**at, **x}}) for n, x in (("a", {}), ("b", {"seconds": 8, "audio_mode": "generate"}), ("c", {"ref_items": []})))
    p.data["routes"][0]["ids"] = [ids[0], on, long, gone]
    of = lambda: F.film_of(p.data, p.route(rid), absolute=lambda x: str(p.abs(x)), probe=probe, gaps=True)       # noqa: E731
    c = of().clips
    assert [(x.moving, x.start, x.frames) for x in c[1:]] == [(True, 0, 48), (True, 0, 192), (False, 0, 48)] and c[1].sound and not c[2].sound
    assert F._stand_in(p.data, p.route(rid), on, lambda x: str(p.abs(x)), probe, 22).start == 22               # those were in the shot before
    (tmp_path / "tmp").mkdir()
    out = tmp_path / "film.mp4"
    names = tmp_path / "n.ass"
    f = of()
    names.write_text(names_ass([(x.name, a, x.frames) for x, a in zip(f.clips, F.starts(f.clips)) if x.still], *f.size, 24), encoding="utf-8")
    F.make_film(f, str(out), run=lambda c: subprocess.run(c).returncode, report=lambda *a, **k: None, ffmpeg=FF, tmp=tmp_path / "tmp", probe=probe, burn=burn_filter(str(names)))
    n, px = c[0].frames, pixels(out)
    assert probe(out)["frames"] == n + 48 + 192 + 48 and abs(px[n + 5] - px[n + 40]).mean() > .5                 # it moves, and is held when the shot is longer
    assert abs(px[n + 48 + 120] - px[n + 48 + 180]).mean() < 1
    xml = tmp_path / "edit" / "film.xml"
    xml.parent.mkdir()
    hand_over(of(), xml, "t", run=lambda c: subprocess.run(c).returncode, report=lambda *a, **k: None, ffmpeg=FF, probe=probe)
    files = sorted(x for x in xml.parent.rglob("*") if x.is_file() and x != xml)
    assert len(files) == 4 and [probe(x)["frames"] for x in files[1:3]] == [48, 192]                         # also for an editor: as videos of the right length
    assert "0:00:0" in names.read_text(encoding="utf-8") and "  2.0s" in names.read_text(encoding="utf-8")


def test_segments():
    assert segments_of(10, [3, 3.4, 7]) == [{"start": 0.0, "end": 3.4}, {"start": 3.4, "end": 7}, {"start": 7, "end": 10}]


# ---- API --------------------------------------------------------------------------------------------
@need_ffmpeg
def test_api_clip_join_command_film(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
        pr = c.get(f"/api/projects/{pid}").json()
        rid = pr["current_route"]
        src = clip(Path(pr["folder"]) / "media" / "in.mp4", frames=120)
        cut = c.post(f"/api/projects/{pid}/cuts", json={"file": src}).json()
        assert cut["segments"][0]["start"] == 0
        r = c.post(f"/api/projects/{pid}/clips", json={"file": src, "parts": [{"start": 1, "end": 4}], "route": rid})
        assert r.status_code == 200, r.text
        first = r.json()["shots"][0]
        op = lambda name, **a: c.post(f"/api/projects/{pid}/ops", json={"op": name, "args": a}).json()  # noqa: E731
        sid = op("add_shot", route=rid, after=first, params={"checkpoint": "m.safetensors", "prompt": "he walks", "seconds": 3, "aspect": "custom", "size": "320x192"}, join={"head": 22})["result"]
        r = c.post(f"/api/projects/{pid}/shots/{sid}/command", json={"route": rid})
        assert r.status_code == 200, r.text
        tela = next(x for x in r.json()["commands"] if "--canvas" in x)
        assert "--mask" in tela and re.search(r":0s-917ms$", tela[tela.index("--audio") + 1]) and tela[tela.index("--frames") + 1] == str(C.grid_total(73, 22))
        assert c.get(f"/api/projects/{pid}/routes/{rid}/state").json()["states"] == {first: "ok", sid: "none"}
        Image.new("RGB", (64, 64)).save(Path(pr["folder"]) / "media" / "face.png")
        for given, flag in (({"ref_items": ["media/face.png"]}, "--ref"), ({"first_frame": "media/face.png"}, "--first-frame")):
            free = op("add_shot", route=rid, params={"checkpoint": "m.safetensors", "prompt": "x", "seconds": 3, **given})["result"]
            r = c.post(f"/api/projects/{pid}/shots/{free}/command", json={"route": rid, "overrides": {"video_submode": "standard"}})     # what an interface that is a step behind sends
            assert flag in r.json()["commands"][0], r.text
            op("delete_shot", id=free)
        third = op("add_shot", route=rid, params={"prompt": "x", "checkpoint": "m.safetensors"}, join={"head": 22})["result"]
        r = c.post(f"/api/projects/{pid}/shots/{third}/render", json={"route": rid})
        assert r.status_code == 400 and "no_take" in r.text
        r = c.post(f"/api/projects/{pid}/routes/{rid}/render", json={"which": "missing", "confirmed": True}).json()
        assert r["count"] == 2
        r = c.post(f"/api/projects/{pid}/frame", json={"shot": first, "take": c.get(f"/api/projects/{pid}").json()["shots"][first]["active"]}).json()
        assert r["kind"] == "image"
        r = c.post(f"/api/projects/{pid}/routes/{rid}/film", json={}).json()        # the light lane runs although the renders are paused
        import time
        for _ in range(100):
            j = next(x for x in c.get("/api/jobs").json() if x["id"] == r["job"]["id"])
            if j["status"] not in ("queued", "running"):
                break
            time.sleep(.1)
        assert j["status"] == "done", j
        assert r["skipped"] == ["镜头 2", "镜头 3"] and c.post(f"/api/projects/{pid}/routes/{rid}/film", json={}).json()["job"] is None


def test_picking_a_version_moves_the_chain(store):
    p, rid, ids = project(store, joined=(1, 2))
    r = p.route(rid)
    old = [p.shot(i)["active"] for i in ids]
    add = lambda k: store.apply(p.id, "add_take", {"shot": ids[k], "take": {"file": f"takes/n{k}.mp4", "kind": "video", "frames": 73, "srcs": R.neighbours(p.data, r, k)}})  # noqa: E731
    new = [add(0), add(1), add(2)]
    assert set(R.states(p.data, r).values()) == {"ok"}
    store.apply(p.id, "pick_take", {"shot": ids[0], "take": old[0], "route": rid})
    assert [p.shot(i)["active"] for i in ids] == old and set(R.states(p.data, r).values()) == {"ok"}
    store.apply(p.id, "pick_take", {"shot": ids[0], "take": new[0], "route": rid})
    assert [p.shot(i)["active"] for i in ids] == new


@need_ffmpeg
def test_bridge_fits_a_next_shot_of_another_size(tmp_path):
    a, b = clip(tmp_path / "a.mp4"), clip(tmp_path / "b.mp4", size="640x384")
    out = tmp_path / "canvas.mp4"
    run([C.canvas_command(FF, str(out), C.Source(a, 0, 22, probe(a)), C.Source(b, 0, 22, probe(b)), 90, sound=True)])
    info = probe(out)
    assert (info["width"], info["height"]) == (320, 192)


def test_new_routes_keep_the_sound(store):
    p, rid, ids = project(store, joined=(1, 2))
    clip = {"file": "a.mp3", "name": "a", "track": "music", "in": 0, "out": 5}
    store.apply(p.id, "update_route", {"id": rid, "sounds": [{**clip, "start": 0}, {**clip, "start": 7}]})
    fork = store.apply(p.id, "fork", {"route": rid, "shot": ids[0]})
    retake = store.apply(p.id, "retake", {"route": rid, "shot": ids[1]})
    assert [x["start"] for x in p.route(fork["route"])["sounds"]] == [0]
    assert [x["start"] for x in p.route(retake["route"])["sounds"]] == [0, 7]
    assert len({x["id"] for r in p.data["routes"] for x in r["sounds"]} if all("sounds" in r for r in p.data["routes"]) else [1] * 5) == 5


@need_ffmpeg
def test_a_recording_only_holds_while_somebody_speaks(tmp_path):
    a = clip(tmp_path / "a.mp4")
    h = C.hold_join(FF, tmp_path, str(tmp_path / "o.mp4"), head=C.Source(a, 51, 22, probe(a)), tail=None, new=80, sound="lock", drive=a, drive_end=2.0)
    assert h.audio.endswith(f":0s-{round((22 + 48) / 24 * 1000)}ms")


@need_ffmpeg
def test_the_sound_of_a_video_is_taken_out_to_be_heard(tmp_path):
    from forgehub_core.audio import local
    from forgehub_core.audio.programs import EngineError
    a, go = clip(tmp_path / "a.mp4"), lambda c: subprocess.run(c).returncode      # noqa: E731
    with local.heard(go, FF, str(a), tmp_path / "t") as wav:
        assert wav.endswith(".wav") and Path(wav).stat().st_size > 1000
    assert not list((tmp_path / "t").glob("*"))
    (tmp_path / "x.mp4").write_bytes(b"no")
    with pytest.raises(EngineError), local.heard(go, FF, str(tmp_path / "x.mp4"), tmp_path / "t"):
        pass


@need_ffmpeg
def test_the_timeline_goes_to_an_editing_program(store, tmp_path):
    from xml.etree import ElementTree as E

    from forgehub_core import handover
    pr, rid, ids = project(store, 4, joined=(1,))
    pid = pr.id
    for i, s in enumerate(ids):
        clip(pr.folder / "takes" / f"{s}.mp4", tone=300 + 200 * i)
    look = lambda sid, **e: store.apply(pid, "update_card", {"route": rid, "shot": sid, "edit": e})       # noqa: E731
    look(ids[0], volume=.5)
    look(ids[2], transition={"type": "fade", "dur": .5})
    look(ids[3], speed=2)
    song = pr.folder / "media" / "song.wav"
    song.parent.mkdir(exist_ok=True)
    run([[FF, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=300:duration=20", str(song)]])
    base = {"file": "media/song.wav", "name": "a/b", "track": "music", "start": 1, "in": 2, "out": 6, "volume": .5, "fade_in": 1}
    store.apply(pid, "update_route", {"id": rid, "sounds": [{"id": "x1", **base}, {"id": "x2", **base, "start": 3, "fade_in": 0}, {"id": "x3", **base, "track": "dialogue", "start": 500}]})
    f = F.film_of(pr.data, pr.route(rid), absolute=lambda x: str(pr.abs(x)), probe=probe)
    xml = tmp_path / "out" / "cut.xml"
    xml.parent.mkdir()
    handover.hand_over(f, xml, "p main", run=lambda c: run([c]) or 0, report=lambda *a, **k: None, ffmpeg=FF, probe=probe)
    root = E.fromstring(xml.read_bytes())
    pic = root.findall("sequence/media/video/track/clipitem")
    span = [[int(c.find(k).text) for k in ("start", "end", "in", "out")] for c in pic]
    at = F.starts(f.clips)
    assert len(pic) == 4 and all(b - a == o - i for a, b, i, o in span) and [s[1] for s in span[:-1]] == [s[0] for s in span[1:]]      # no hole, no overlap
    assert span[0][0] == 0 and span[-1][1] == at[-1] + f.clips[-1].frames
    x = root.find("sequence/media/video/track/transitionitem")
    assert (int(x.find("start").text), int(x.find("end").text)) == (at[2], at[2] + 12) and span[2][0] == at[2] + 6
    names = sorted(p.name for p in handover.media_folder(xml).iterdir())
    assert len(names) == 6 and names[3].endswith(".mov") and names[4] == "music_01_a_b.wav"                 # four shots, the one at another speed made anew, the song twice
    urls = [e.text for e in root.iter("pathurl")]
    assert len(urls) == 6 and all(u.startswith("file://localhost/") for u in urls)
    tracks = root.findall("sequence/media/audio/track")
    assert len(tracks) == 6                                                              # the shots' own sound and two songs over each other, left and right
    level = tracks[0].find("clipitem/filter/effect/parameter/value")
    assert float(level.text) == .5
    keys = [(int(k.find("when").text), float(k.find("value").text)) for k in tracks[2].iter("keyframe")]
    assert keys[0] == (48, 0) and keys[1] == (72, .5)
    ids_ = {e.get("id") for e in root.iter("clipitem")}
    assert all(e.text in ids_ for e in root.iter("linkclipref"))


@need_ffmpeg
def test_a_film_is_brought_to_a_loudness(tmp_path):
    import subprocess

    from forgehub_core import film as F
    ff, f = shutil.which("ffmpeg"), tmp_path / "f.mp4"
    make = lambda src: subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=64x64:d=4", "-f", "lavfi", "-i", src, "-shortest", "-c:a", "aac", str(f)], check=True)      # noqa: E731
    run = lambda cmd: subprocess.run(cmd).returncode      # noqa: E731
    make("sine=f=440:d=4,volume=-20dB")
    assert abs(F.even_out(ff, str(f), -14, run=run) + 14) < .6
    assert abs(F.even_out(ff, str(f), -23, run=run) + 23) < .6 and [x.name for x in tmp_path.iterdir()] == ["f.mp4"]
    make("anullsrc=d=4")
    assert F.even_out(ff, str(f), -14, run=run) is None


@need_ffmpeg
def test_a_wide_shot_on_a_tall_film(tmp_path):
    from forgehub_core import film as F
    src = tmp_path / "s.mp4"
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=160x90:r=24:d=1", "-vf", "drawbox=x=0:y=0:w=20:h=90:color=red:t=fill", "-pix_fmt", "yuv420p", str(src)], check=True)

    def look(fit, still=False):
        c = F.Clip("a", "", "a", str(src), 0, 12, {"fps": 24}, {"fit": fit, "fade_in": .1}, still=still)
        subprocess.run(F.clip_part(FF, c, (90, 160), str(tmp_path / "o.mov")), check=True)
        raw = subprocess.run([FF, "-v", "error", "-i", str(tmp_path / "o.mov"), "-vf", "select=eq(n\\,8)", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(160, 90, 3).astype(int)
    red = lambda p: p[0] > 180 and p[1] < 80      # noqa: E731
    assert not red(look("")[80, 3])                                                # the side is cut off
    for still in (False, True):
        pad, blur = look("pad", still), look("blur", still)
        assert red(pad[80, 3]) and pad[5].max() < 20
        assert red(blur[80, 3]) and blur[5].min() > 120
