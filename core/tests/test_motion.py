"""What a swap takes its movement from: a grey body, the clip with its depth, or the motion transfer LoRA."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_face_motion as F
from forgehub_core.app import create_app, media_info
from forgehub_core.engines import motion as MO
from forgehub_core.engines.compile_video import Ctx
from forgehub_core.engines.params import SwapParams
from forgehub_core.engines.shot_render import NotReady, plan_shot
from forgehub_core.engines.swap import missing_swap_inputs, swap_prompt, swap_reminders
from forgehub_core.engines.swap_prompt import guided

INFO = {"width": 320, "height": 576, "duration": 8.0, "nb_frames": 192, "fps": 24, "has_audio": True}
CTX = Ctx(tela_exe="tela", resolve=lambda kind, name: f"/m/{name}" if name.endswith("v1.0_ref2va.safetensors") or kind != "lora" else "", probe=lambda f: INFO)
have = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")


def raw(tmp_path, **more):
    for n in ("c.mp4", "g.mp4", "r.png", "b.png"):
        (tmp_path / n).write_bytes(b"x")
    return {"video_submode": "swap", "checkpoint": "m", "guide_video": "c.mp4", "role_image": "r.png", "extra_ref_images": ["b.png"], "extra_ref_roles": ["bg"], "keep_bg": False,
            "duration_mode": "full", "aspect": "custom", "size": "320x576", "role_desc": "a girl in red", **more}


def plan(tmp_path, **more):
    return plan_shot(raw(tmp_path, **more), absolute=lambda f: str(tmp_path / f) if f else "", ctx=CTX, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"), confirmed=True)


def after(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def test_the_clip_alone_is_as_before(tmp_path):
    cmd = plan(tmp_path)["command"]
    assert after(cmd, "--audio") == ["forced"] and len(after(cmd, "--ref")) == 3 and "--extend" not in cmd


def test_grey_takes_the_place_of_the_clip(tmp_path):
    s = plan(tmp_path, motion="grey", motion_video="g.mp4", motion_from=1.0, guide_in=2.0)
    refs = after(s["command"], "--ref")
    assert len(refs) == 3 and "guide_" in refs[-1] and after(s["command"], "--audio")[0] == refs[-1].replace("\\", "/")
    last = s["pre"][-1]                                                 # the guide is drawn over with the grey one, a second later than it begins, with the clip's sound
    assert last[last.index("-ss") + 1] == "1.000000" and str(tmp_path / "g.mp4") in last and "1:a:0?" in last and last[-1] == refs[-1]
    assert "plain grey 3D body" in s["params"]["prompt"] and "never exaggerated" in s["params"]["prompt"]


def test_a_grey_video_can_stand_alone(tmp_path):
    s = plan(tmp_path, guide_video="", motion="grey", motion_video="g.mp4", motion_from=3.0)
    assert s["params"]["guide_video"] == str(tmp_path / "g.mp4") and s["params"]["motion_from"] == 0
    assert "guide_video" in missing_swap_inputs(SwapParams(checkpoint="m", role_image="r", motion="depth", motion_video="d"))


def test_depth_goes_beside_the_clip(tmp_path):
    s = plan(tmp_path, motion="depth", motion_video="g.mp4")
    refs = after(s["command"], "--ref")
    assert ["guide_" in refs[2], "beside_" in refs[3], len(refs)] == [True, True, 4] and "-an" in s["pre"][-1] and refs[3] in s["temp_files"]
    assert "<Video 2> is the synchronized depth" in s["params"]["prompt"] and "The whole picture is filled" not in s["params"]["prompt"]
    (tmp_path / "p.mp4").write_bytes(b"x")
    alone = plan(tmp_path, motion="depth", motion_video="g.mp4", motion_clip="p.mp4")
    assert str(tmp_path / "p.mp4") in alone["pre"][-2] and "The whole picture is filled by <Subject 2>" in alone["params"]["prompt"] and "grey" not in alone["params"]["prompt"]
    seen = {"place_old": "a bamboo terrace", "place_new": "a road"}      # what is cut out of the clip is not named, or it would be painted
    told = [guided(SwapParams(**raw(tmp_path, motion="depth", motion_clip=x)), True, seen) for x in ("", "p.mp4")]
    assert ["bamboo" in x for x in told] == [True, False] and all("a road" in x for x in told)


def test_the_lora_lays_the_clip_under_the_take(tmp_path):
    s = plan(tmp_path, motion="lora", motion_strength=.9, lora="x")
    cmd = s["command"]
    assert all(x.endswith(":max") for x in after(cmd, "--ref")) and len(after(cmd, "--ref")) == 2 and after(cmd, "--extend")[0].endswith(":192:at=0:soft:no-audio") and after(cmd, "--frames") == ["192"]
    assert any(x.endswith("motion_transfer_v1.0_ref2va.safetensors:0.9") for x in after(cmd, "--lora")) and s["params"]["prompt"].startswith("motion_transfer:")
    none = Ctx(tela_exe="tela", resolve=lambda k, n: "", probe=lambda f: INFO)
    with pytest.raises(NotReady) as e:
        plan_shot(raw(tmp_path, motion="lora"), absolute=lambda f: str(tmp_path / f) if f else "", ctx=none, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"))
    assert e.value.missing == ["motion_lora"]


def test_what_does_not_reach_is_said_and_viggle_is_left_alone(tmp_path):
    p = SwapParams(**{**raw(tmp_path, motion="grey", motion_video=str(tmp_path / "g.mp4"), motion_from=2), "guide_video": str(tmp_path / "c.mp4"), "role_image": "", "extra_ref_images": []})
    assert [x["code"] for x in swap_reminders(p, lambda f: INFO)] == ["motion_short"]
    assert missing_swap_inputs(p.model_copy(update={"motion_video": "", "role_image": "r"})) == ["motion_video"]
    assert MO.kind(p.model_copy(update={"swap_engine": "viggle_swap"})) == ""
    two = p.model_copy(update={"swap_people": [{"who": "man", "desc": "", "image": ""}], "target_desc": "woman"})
    text = swap_prompt(two, True)                                      # grey bodies look alike: they are told apart by where they stand
    assert "two plain grey 3D bodies" in text and "<Subject 2> performs the motion of the grey body on the right" in text
    text = swap_prompt(two.model_copy(update={"motion_colors": ["blue", "red"]}), True)
    assert "one blue and one red" in text and "<Subject 1> performs the motion of the blue body" in text and "grey body" not in text and "on the right" not in text
    assert MO.colors_for(["", ""], 2) == ["red", "blue"] and MO.colors_for(["woman on the right", "man on the left"], 2) == ["blue", "red"]
    assert MO.colors_for(["the one on the right"], 3) == ["green", "red", "blue"] and MO.colors_for(["a"], 1) == []
    assert "one red and one blue" in swap_prompt(two.model_copy(update={"motion_video": ""}), True)         # written before it is made: the colours it will have
    crossed = two.model_copy(update={"target_desc": "woman on the right", "swap_people": [{"who": "man on the left", "desc": "", "image": ""}]})
    assert "<Subject 1> performs the motion of the grey body on the right" in swap_prompt(crossed, True)
    assert swap_prompt(two.model_copy(update={"motion": "lora"}), True).startswith("motion_transfer:\n") and "<Video 2> is the synchronized" in swap_prompt(two.model_copy(update={"motion": "depth"}), True)


def test_every_part_gets_its_own_stretch(tmp_path):
    s = plan(tmp_path, motion="depth", motion_video="g.mp4", seg_mode="fixed", seg_seconds=5)
    assert s["of"] == 2
    first = s["chain"][0][1]()
    assert len(after(first["command"], "--ref")) == 4 and first["pre"][-1][first["pre"][-1].index("-ss") + 1] == "0.000000"


@have
def test_a_motion_video_is_made_once_and_put_on_its_shot(tmp_path, monkeypatch):
    clip = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=128x96:r=24:d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    monkeypatch.setattr(F, "libraries", lambda site: "gpu")
    monkeypatch.setattr(F, "part_of", lambda part, roots: Path("model"))
    monkeypatch.setattr(F, "weights_of", lambda roots: Path("weights"))
    app = create_app(tmp_path / "data", "tok")
    asked = []

    def worker(job, cmd, **_):
        ask = json.loads(Path(cmd[-1]).read_text(encoding="utf-8"))
        asked.append(ask)
        for k in ("mesh", "clip"):
            shutil.copy(clip, ask[k])
        if ask.get("colors"):
            Path(ask["mesh"]).with_suffix(".json").write_text('{"people": 2, "figures": [1]}', encoding="utf-8")
        return 0
    monkeypatch.setattr(app.state.queue, "run_command", worker)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        pr = app.state.projects.create("t")
        file = c.post(f"/api/projects/{pr.id}/upload", params={"name": "in.mp4"}, content=clip.read_bytes()).json()["file"]
        shot = lambda **p: app.state.projects.apply(pr.id, "add_shot", {"params": {"video_submode": "swap", **p}})      # noqa: E731
        out = shot(motion="depth")
        sid = out[0] if isinstance(out, (list, tuple)) else out

        def go(**more):
            r = c.post(f"/api/projects/{pr.id}/face/motion", json={"file": file, "kind": "depth", "alone": True, "start": .5, "seconds": 1, "shot": sid, **more}).json()
            for _ in range(100):
                if not r["job"] or app.state.queue.jobs[r["job"]["id"]].status in ("done", "failed"):
                    break
                time.sleep(.05)
            return r
        go()
        now = app.state.projects.get(pr.id).data["shots"][sid]["params"]
        assert now["motion_video"] and now["motion_clip"] and now["motion_from"] == .5
        assert asked[0]["frames"] == 24 and asked[0]["alone"] and media_info(shutil.which("ffprobe"), str(pr.abs(now["motion_video"])))["width"] == 128
        assert go()["result"]["motion_video"] == now["motion_video"] and len(asked) == 1                 # kept
        go(kind="grey", head=False)                                       # the shot goes by depth: the grey one waits
        now = app.state.projects.get(pr.id).data["shots"][sid]["params"]
        assert now["motion_from"] == .5 and now["_motion_files"]["grey"]["motion_video"] and now["_motion_files"]["grey"]["motion_video"] != now["motion_video"]
        app.state.projects.apply(pr.id, "update_shot", {"id": sid, "params": {"motion": "grey", "target_desc": "man on the right", "swap_people": [{"who": "woman"}]}})
        go(kind="grey", head=False, who="all")
        assert asked[-1]["colors"][:2] == ["red", "blue"] and app.state.projects.get(pr.id).data["shots"][sid]["params"]["motion_colors"] == ["blue", "red"]
        assert [a["params"].get("figures") for a in app.state.projects.get(pr.id).data["assets"] if (a.get("params") or {}).get("element")] == [None, None, None, [1]]
        assert c.get(f"/api/projects/{pr.id}/figure", params={"file": now["motion_video"]}).json()["detail"] == "no_figure"
        assert c.post(f"/api/projects/{pr.id}/face/motion", json={"file": file, "seconds": .1}).status_code >= 400


SWAP = Ctx(tela_exe="tela", resolve=lambda kind, name: f"/m/{name}" if "character_swap_v1.1" in name or kind != "lora" else "", probe=lambda f: INFO)


def blurred_swap(tmp_path, **more):
    from forgehub_core.recipes import starters
    fields = next(x["fields"] for x in starters(set()) if x["fields"].get("motion") == "swap")
    for n in ("m.mp4", "cut.png"):
        (tmp_path / n).write_bytes(b"x")
    given = {**fields, "motion_video": "m.mp4", "extra_ref_images": [], "extra_ref_roles": [], "keep_bg": True, "motion_role": "cut.png", "motion_role_of": "r.png", "size": "704x1280", **more}
    return plan_shot(raw(tmp_path, **given), absolute=lambda f: str(tmp_path / f) if f else "", ctx=SWAP, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"), confirmed=True)


def test_a_blurred_swap_lies_under_the_first_pass_only(tmp_path):
    s = blurred_swap(tmp_path, duration_mode="preview_5s")
    one, two = s["command"], s["stage2"]
    assert after(one, "--extend")[0].endswith(":124:at=0:soft:no-audio") and not [x for x in after(one, "--ref") if x.endswith(".mp4")]
    assert "--extend" not in two and after(two, "--canvas") and after(two, "--steps") == ["2"] or "0.571" in " ".join(two)
    for cmd in (one, two):
        assert sum("character_swap" in x for x in after(cmd, "--lora")) == 1 and [x.split(":match")[0].endswith("cut.png") for x in after(cmd, "--ref")] == [True]
    mask = s["pre"][-1]
    assert "maskedmerge" in mask[mask.index("-filter_complex") + 1] and str(tmp_path / "m.mp4") in mask
    assert any(callable(x) for x in s["post"]) and not any(callable(x) for x in blurred_swap(tmp_path, swap_match=False)["post"])
    assert s["params"]["prompt"].startswith("body_swap:")


def test_another_picture_is_not_replaced_by_the_old_cut_out(tmp_path):
    (tmp_path / "other.png").write_bytes(b"x")
    assert "other.png" in after(blurred_swap(tmp_path, role_image="other.png")["command"], "--ref")[0]


def test_what_is_replaced_is_said(tmp_path):
    say = lambda **k: swap_prompt(SwapParams(motion="swap", role_image="r.png", role_desc="a young woman with red hair", **k), True)      # noqa: E731
    new, same, head = say(swap_wear="a blue coat"), say(swap_scope="body", swap_wear="a grey shirt"), say(swap_scope="head", char_type="anime")
    assert "the complete outfit shown in <Picture 1>: a blue coat" in new and "never the clothes of the guide video" in new and "a real person" in new
    assert "wears a grey shirt, and <Subject 1> wears exactly the same" in same and "The clothes in <Picture 1> are not used" in same
    assert "only the head of the main subject" in head and "an anime character" in head and "from head to toe" not in head
    assert not any("{" in x or "<Video 1>" in x for x in (new, same, head))


def test_a_blurred_swap_reminds(tmp_path):
    for n in ("c.mp4", "m.mp4", "r.png", "b.png"):
        (tmp_path / n).write_bytes(b"x")
    f = lambda n: str(tmp_path / n)      # noqa: E731
    p = SwapParams(motion="swap", guide_video=f("c.mp4"), motion_video=f("m.mp4"), role_image=f("r.png"), motion_cut="person")
    codes = lambda **k: [x["code"] for x in swap_reminders(p.model_copy(update=k), lambda _: INFO)]      # noqa: E731
    assert codes() == [] and codes(swap_scope="body") == [] and codes(swap_scope="head") == ["swap_scope"]
    assert codes(swap_people=[{"who": "man"}], extra_ref_images=[f("b.png")], extra_ref_roles=["bg"]) == ["swap_one", "swap_place"]


@have
def test_parts_without_the_person_are_the_clip_itself(tmp_path):
    def ff(*a):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)
    ff("-f", "lavfi", "-i", "testsrc2=s=128x224:r=24:d=4", "-f", "lavfi", "-i", "sine=d=4", "-pix_fmt", "yuv420p", str(tmp_path / "c.mp4"))
    ff("-f", "lavfi", "-i", "color=black:s=128x224:r=24:d=4", "-vf", "drawbox=x=40:y=60:w=40:h=120:color=white:t=fill:enable='lt(t,2)'", "-pix_fmt", "yuv420p", str(tmp_path / "m.mp4"))
    assert MO.nobody("ffmpeg", str(tmp_path / "m.mp4"), 2, 48) and not MO.nobody("ffmpeg", str(tmp_path / "m.mp4"), 1, 48)
    (tmp_path / "r.png").write_bytes(b"x")
    p = {"video_submode": "swap", "checkpoint": "m", "guide_video": "c.mp4", "role_image": "r.png", "motion": "swap", "motion_video": "m.mp4", "duration_mode": "full", "aspect": "custom", "size": "128x224",
         "seg_mode": "manual", "seg_cuts": [{"at": 2, "hard": True}]}
    ctx = Ctx(tela_exe="tela", resolve=SWAP.resolve, probe=lambda f: media_info(shutil.which("ffprobe"), f))
    s = plan_shot(p, absolute=lambda f: str(tmp_path / f) if f else "", ctx=ctx, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"), confirmed=True)
    for cmd in s["pre"]:
        subprocess.run(cmd, check=True, capture_output=True)
    with_her, without = (x[1]() for x in s["chain"])
    assert with_her["command"] and without["command"] == []
    for cmd in with_her["pre"]:                                            # the filter itself: outside the mask the clip stays, inside it is soft
        subprocess.run(cmd, check=True, capture_output=True)
    for x in [*without["pre"][:1], *without["post"]]:
        x() if callable(x) else subprocess.run(x, check=True, capture_output=True)
    assert s["done"][1] and media_info(shutil.which("ffprobe"), s["done"][1]["file"])["nb_frames"] == 48


@have
def test_the_light_of_the_clip_comes_back_beside_the_person(tmp_path):
    import numpy as np
    from forgehub_core.engines import seams

    def ff(*a):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)

    def mean(f, crop):
        return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", f"{crop},format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout, np.uint8).mean()
    a, b, m, o = (tmp_path / n for n in ("a.mp4", "b.mp4", "m.mp4", "o.mp4"))
    ff("-f", "lavfi", "-i", "testsrc2=s=128x224:r=24:d=1", "-pix_fmt", "yuv420p", str(a))
    ff("-i", str(a), "-vf", "lutyuv=y=val-12,drawbox=x=30:y=20:w=70:h=190:color=yellow:t=fill", "-pix_fmt", "yuv420p", str(b))
    ff("-f", "lavfi", "-i", "color=black:s=128x224:r=24:d=1", "-vf", "drawbox=x=30:y=20:w=70:h=190:color=white:t=fill", "-pix_fmt", "yuv420p", str(m))
    assert seams.as_before("ffmpeg", str(a), str(b), str(o), 0, 24, {"width": 128, "height": 224, "fps": 24}, away=(str(m), 0.0), size="128x224")
    side = "crop=16:224:0:0"
    assert abs(mean(b, side) - mean(a, side)) > 6 > 3 > abs(mean(o, side) - mean(a, side))
    ff("-f", "lavfi", "-i", "color=white:s=128x224:r=24:d=1", "-pix_fmt", "yuv420p", str(m))
    assert not seams.as_before("ffmpeg", str(a), str(b), str(o), 0, 24, {"width": 128, "height": 224, "fps": 24}, away=(str(m), 0.0), size="128x224")      # nothing left to judge by
