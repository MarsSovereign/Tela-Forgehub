"""What tela can do beyond the WebUI's forms: stopping and going on, people beside a first frame, a voice for a dub, faster pictures."""
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core.app import create_app
from forgehub_core.engines.compile_image import plan_image
from forgehub_core.engines.compile_video import Ctx, _refmod_spec, compile_video, stops_at
from forgehub_core.engines.params import VideoParams
from forgehub_core.engines.prepare_video import reminders
from forgehub_core.engines.shot_render import NotReady, plan_shot

CTX = Ctx(tela_exe="tela", resolve=lambda kind, name: "", probe=lambda f: {"width": 320, "height": 576, "nb_frames": 73, "fps": 24, "has_audio": True})


def shot(**more):
    return VideoParams(**{"checkpoint": "m", "prompt": "x", "seconds": 3, "steps": 4, "aspect": "custom", "size": "320x576", "seed": 7, **more})


def after(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def test_people_and_voices_come_along_with_a_first_frame():
    p = shot(video_submode="fl2va", first_frame="f.png", last_frame="l.png", ref_items=["v.wav", "c.mp4", "a.png:match"])
    cmd = compile_video(p, CTX, "o.mp4").cmd
    assert after(cmd, "--first-frame") == ["f.png"] and after(cmd, "--last-frame") == ["l.png"] and after(cmd, "--ref") == ["a.png:match", "c.mp4", "v.wav"]
    assert {x["file"] for x in reminders(p, CTX.probe) if x["code"] == "file_missing"} == {"f.png", "l.png", "v.wav", "c.mp4", "a.png"}


def test_a_shot_stops_on_the_way_and_goes_on():
    p = shot(stop_after=2, upscaler="seedvr2")
    cmd = compile_video(p, CTX, "o.mp4", stop="o.safetensors").cmd
    assert cmd[-6:] == ["--stop-after-step", "2", "--stop-preview", "o.mp4", "-o", "o.safetensors"] and "--upscaler" not in cmd
    cmd = compile_video(p, CTX, "o.mp4", go={"latent": "o.safetensors", "step": 2, "denoise": 0}).cmd
    assert after(cmd, "--resume-step") == ["2"] and after(cmd, "--canvas") == ["o.safetensors"] and after(cmd, "--audio") == ["generate"] and "--upscaler" in cmd and "--stop-after-step" not in cmd
    cmd = compile_video(p, CTX, "o.mp4", go={"latent": "o.safetensors", "step": 2, "denoise": .35}).cmd
    assert after(cmd, "--denoise") == ["0.35"] and "--resume-step" not in cmd and "--audio" not in cmd


@pytest.mark.parametrize("more", [{"spectral": "on"}, {"dwd_adapter": "d"}, {"video_submode": "inpaint"}, {"stop_after": 4}, {"stop_after": 0}, {"window_mode": "manual", "seconds": 20}])
def test_where_tela_cannot_stop_it_runs_to_the_end(more):
    assert stops_at(shot(**{"stop_after": 2, **more})) == 0
    assert stops_at(shot(stop_after=2)) == 2 and stops_at(shot(stop_after=2), joined=True) == 0


def test_before_a_second_pass_the_first_one_shows_itself_at_its_own_size():
    lu = {"latent_upscaler": "lms", "latent_upscaler_mode": "split", "latent_upscaler_s1": 3, "latent_upscaler_s2": 1, "size": "640x1152"}
    assert stops_at(shot(stop_after=2, **lu)) == 2 and stops_at(shot(stop_after=9, steps=12, **lu)) == 3
    plan = compile_video(shot(stop_after=3, **lu), CTX, "o.mp4", stop="o.safetensors")
    assert after(plan.cmd, "--size") == ["320x576"] and plan.output_size == "320x576" and "--latent-upscaler" not in plan.cmd and after(plan.cmd, "--stop-after-step") == ["3"]


def test_a_picture_on_the_way_is_reference_and_pin_at_once():
    mids = [{"file": "m.png", "at": 1.5}, {"file": "a.png", "at": 0}]
    p = shot(video_submode="multiref", ref_items=["a.png", "b.png", "v.wav"], mid_frames=mids)
    cmd = compile_video(p, CTX, "o.mp4").cmd
    assert after(cmd, "--pins") == ["0,none,36"] and after(cmd, "--ref") == ["a.png", "b.png", "m.png", "v.wav"] and "--extend" not in cmd
    for other in ({"video_submode": "standard", "ref_items": []}, {"ref_items": ["a.png:prompt"]}, {"ref_items": [f"{i}.png" for i in range(9)]}):
        cmd = compile_video(p.model_copy(update=other), CTX, "o.mp4").cmd
        assert "--pins" not in cmd and after(cmd, "--extend") == ["m.png:at=36:soft", "a.png:at=0:soft"]
    assert after(compile_video(shot(mid_frames=mids[:1], spectral="on"), CTX, "o.mp4").cmd, "--pins") == ["36"]


def test_a_dub_takes_voices_and_may_be_a_sound_alone():
    p = shot(video_submode="dub", dub_video="d.mp4", dub_voices=["v.wav"], ref_items=["a.png"])
    cmd = compile_video(p, CTX, "o.wav").cmd
    assert after(cmd, "--ref") == ["v.wav"] and "--crf" not in cmd and cmd[-1] == "o.wav"
    assert "--crf" in compile_video(p, CTX, "o.mp4").cmd


def test_a_reference_video_can_be_pruned_and_masked():
    p = shot(video_submode="multiref", ref_items=["c.mp4"], ref_tokens="pcrg", ref_mask="k.png")
    cmd = compile_video(p, CTX, "o.mp4").cmd
    assert after(cmd, "--ref-tokens") == ["pcrg"] and after(cmd, "--ref-mask") == ["k.png"]
    cmd = compile_video(p.model_copy(update={"ref_tokens": "codec"}), CTX, "o.mp4").cmd
    assert after(cmd, "--ref-tokens") == ["codec"] and any("codecopsd" in x and x.endswith(":ref") for x in after(cmd, "--lora"))
    cmd = compile_video(p.model_copy(update={"ref_items": ["a.png"]}), CTX, "o.mp4").cmd
    assert "--ref-tokens" not in cmd and "--ref-mask" not in cmd


def test_small_things():
    assert _refmod_spec({"file": "r", "strength": 1, "copies": 3}, CTX) == "r:1:3" and _refmod_spec({"file": "r", "strength": 1}, CTX) == "r"
    cmd = compile_video(shot(step_cache="reuse+taylor", step_cache_alpha=-.2), CTX, "o.mp4").cmd
    assert after(cmd, "--step-cache") == ["reuse+taylor"] and after(cmd, "--step-cache-alpha") == ["-0.2"]
    assert "--step-cache-alpha" not in compile_video(shot(step_cache="tea", step_cache_alpha=-.2), CTX, "o.mp4").cmd


def test_the_upscale_after_a_second_pass_reads_a_lossless_clip_and_keeps_to_the_limits():
    ctx = replace(CTX, vram_budget_gb=12, ram_flags=["--ram-budget", "20gb"])
    plan = compile_video(shot(latent_upscaler="same_size", upscaler="seedvr2", crf=20), ctx, "o.mp4")
    assert after(plan.cmd, "--crf") == ["0"] and after(plan.cmd, "--pix-fmt") == ["yuv444p"]
    assert after(plan.post_cmd, "--crf") == ["20"] and after(plan.post_cmd, "--vram-budget") == ["12gb"] and after(plan.post_cmd, "--ram-budget") == ["20gb"]


def test_pictures_go_faster_and_get_a_second_pass(tmp_path, monkeypatch):
    monkeypatch.setattr("forgehub_core.engines.compile_image.is_image_model", lambda *_: True)
    def plan(**p):
        return plan_image({"prompt": "x", "seed": 3, **p}, absolute=str, ctx=CTX, tmp_dir=tmp_path, out="o.png", not_ready=lambda m: ValueError(m))
    cmd = plan(checkpoint="h3")["command"]
    assert not {"--spark", "--step-cache", "--spectral", "--latent-upscaler", "--ref-cache"} & {*cmd}
    cmd = plan(checkpoint="h3", spark_mode="on", step_cache="tea", spectral="on", ref_cache="dna")["command"]
    assert [after(cmd, f) for f in ("--spark", "--step-cache", "--spectral", "--ref-cache")] == [["on"], ["tea"], ["on"], ["dna"]]
    got = plan(checkpoint="h3", latent_upscaler="same_size", latent_upscaler_denoise=.3, upscaler="seedvr2")
    small = got["command"][-1]
    assert after(got["command"], "--latent-upscaler") == ["none:denoise=0.3"] and "--upscaler" not in got["command"]
    assert small != "o.png" and small in got["temp_files"] and after(got["stage2"], "-i") == [small] and got["stage2"][-1] == "o.png"
    cmd = plan(checkpoint="minimax_h3_image.safetensors", latent_upscaler="same_size", ref_images=["a.png", "b.png:match", "c.png:2mp", "d.png:prompt"], aspect="custom", size="1024x1024")["command"]
    assert after(cmd, "--ref") == ["a.png:0.176mp", "b.png:1.000mp", "c.png:2mp", "d.png:prompt"]       # a second pass wants the sizes said
    cmd = plan(checkpoint="ideogram", dit_quant="bf16", upscaler="seedvr2", spark_mode="on")["command"]
    assert after(cmd, "--quant") == ["dit=bf16"] and "--upscaler" in cmd and "--spark" not in cmd


def test_a_stopped_version_keeps_what_it_is_gone_on_from(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}) as c:
        pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
        pr = app.state.projects.get(pid)
        do = lambda name, **a: app.state.projects.apply(pid, name, a)                      # noqa: E731
        asked = {"checkpoint": "m", "prompt": "x", "seconds": 3, "steps": 4, "stop_after": 2, "seed": 9}
        sid = do("add_shot", params=asked)
        job = app.state.renderer.shot_job(pid, sid, {"stage": "draft"})
        half = job.meta["half"]
        assert half["step"] == 2 and half["of"] == 4 and Path(job.command[-1]) == pr.abs(half["file"]) and job.output.endswith(".mp4")
        for f in (job.output, job.command[-1]):
            Path(f).write_bytes(b"x")
        size = f"{job.params['width']}x{job.params['height']}"
        tid = do("add_take", shot=sid, take={"file": pr.rel(Path(job.output)), "kind": "video", "params": job.params, "size": size, "half": half})
        do("update_shot", id=sid, params={"prompt": "something else"})
        on = app.state.renderer.shot_job(pid, sid, {"stage": "final", "go": {"take": tid}})
        assert after(on.command, "--resume-step") == ["2"] and after(on.command, "--size") == [size] and after(on.command, "--seed") == ["9"]
        assert on.meta["parent"] == tid and "half" not in on.meta and on.params["prompt"] == "x" and on.remake().command[2:4] == on.command[2:4]
        do("delete_take", shot=sid, id=tid)
        assert pr.abs(half["file"]) in app.state.projects.trashed_files(pid)


def test_going_on_into_a_second_pass_renders_the_whole_with_the_same_seed(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}):
        pr = app.state.projects.create("t")
        do = lambda name, **a: app.state.projects.apply(pr.id, name, a)                    # noqa: E731
        sid = do("add_shot", params={"checkpoint": "m", "prompt": "x", "seconds": 3, "steps": 4, "stop_after": 3, "aspect": "custom", "size": "640x1152", "latent_upscaler": "lms", "latent_upscaler_mode": "split"})
        job = app.state.renderer.shot_job(pr.id, sid, {"confirmed": True})
        half = job.meta["half"]
        size = f"{job.params['width']}x{job.params['height']}"
        assert half["again"] and half["size"] == "640x1152" and size == "320x576"
        for f in (job.output, job.command[-1]):
            Path(f).write_bytes(b"x")
        tid = do("add_take", shot=sid, take={"file": pr.rel(Path(job.output)), "kind": "video", "params": job.params, "size": size, "half": half})
        on = app.state.renderer.shot_job(pr.id, sid, {"confirmed": True, "go": {"take": tid}}).command
        assert "--resume-step" not in on and "--canvas" not in on and "--latent-upscaler" in on and after(on, "--size") == ["320x576"] and after(on, "--seed") == after(job.command, "--seed")
        over = app.state.renderer.shot_job(pr.id, sid, {"confirmed": True, "go": {"take": tid, "denoise": .3}}).command
        assert "--latent-upscaler" not in over and after(over, "--size") == ["320x576"] and after(over, "--denoise") == ["0.3"]


def test_a_sound_alone_goes_to_the_files_of_the_project(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}):
        pr = app.state.projects.create("t")
        ann = {"name": "Ann", "desc": "a girl", "refs": ["media/a.png"], "voice": "media/v.wav"}
        app.state.projects.apply(pr.id, "add_character", ann)
        sid = app.state.projects.apply(pr.id, "add_shot", {"params": {"checkpoint": "m", "prompt": "@Ann laughs", "dub_video": "d.mp4", "dub_out": "wav", "_mode": "dub"}})
        job = app.state.renderer.shot_job(pr.id, sid, {"confirmed": True})
        assert job.output.endswith(".wav") and "shot" not in job.meta and "asset" in job.meta
        assert [Path(x).name for x in after(job.command, "--ref")] == ["v.wav"]
# ---- two passes at one size -------------------------------------------------------------------------------------
def plan_of(tmp_path, *, confirmed=False, hold=None, **more):
    return plan_shot(shot(**more).model_dump(), absolute=lambda x: x, ctx=CTX, ffmpeg="ffmpeg", tmp_dir=tmp_path, out=str(tmp_path / "o.mp4"), confirmed=confirmed)


def test_relay(tmp_path):
    x = plan_of(tmp_path, relay=True, steps=6, lora="a.safetensors", sampler="lcm", upscaler="seedvr2",
                relay_loras=[{"file": "b.safetensors", "strength": .5}, {"file": "c.safetensors", "enabled": False}], relay_sampler="euler", relay_spark="off")
    one, two, latent = x["command"], x["stage2"], str(tmp_path / "o_relay_tmp.safetensors")
    assert after(one, "--stop-after-step") == after(two, "--resume-step") == ["3"] and after(one, "-o") == after(two, "--canvas") == [latent]
    assert "--stop-preview" not in one and "--upscaler" not in one and "--upscaler" in two and two[-2:] == ["-o", str(tmp_path / "o.mp4")]
    for k in ("--steps", "--seed", "--size", "--frames", "--audio", "--prompt"):
        assert after(one, k) == after(two, k) != [], k
    assert after(one, "--lora") == ["a.safetensors:1"] and after(two, "--lora") == ["b.safetensors:0.5"]
    assert after(two, "--sampler") == ["euler"] and after(one, "--sampler") == ["lcm"] and after(two, "--spark") == ["off"]
    assert latent in x["temp_files"] and "half" not in x


def test_relay_as_the_first_pass(tmp_path):
    x = plan_of(tmp_path, relay=True, relay_at=9, knots="1,0.8,0.5,0", steps=3, lora="a.safetensors")
    assert after(x["command"], "--stop-after-step") == ["2"] and "--steps" not in x["command"]
    assert after(x["command"], "--lora") == after(x["stage2"], "--lora") and after(x["command"], "--knots") == after(x["stage2"], "--knots")
    x = plan_of(tmp_path, relay=True, steps=0, lora="pika_6step.safetensors", relay_loras=[])           # the count is the first LoRA's, for both
    assert after(x["command"], "--steps") == after(x["stage2"], "--steps") == ["6"] and after(x["stage2"], "--lora") == ["none"]


@pytest.mark.parametrize("more,why", [({"spectral": "on"}, "spectral"), ({"latent_upscaler": "same_size"}, "latent"), ({"stop_after": 2}, "stop"), ({"dwd_adapter": "d"}, "dwd"),
                                      ({"window_mode": "manual", "seconds": 20}, "windows"), ({"steps": 0, "lora": "x.safetensors"}, "steps")])
def test_where_there_is_no_relay_it_says_so(tmp_path, more, why):
    with pytest.raises(NotReady) as e:
        plan_of(tmp_path, relay=True, **more)
    assert {"code": f"relay_{why}"} in e.value.reminders
    assert "--resume-step" not in plan_of(tmp_path, relay=True, confirmed=True, **more)["stage2"]


def test_exact_seconds_and_names_of_the_files(tmp_path):
    app = create_app(tmp_path / "data", "tok")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "tok"}):
        pr = app.state.projects.create("t")
        do = lambda op, **a: app.state.projects.apply(pr.id, op, a)                    # noqa: E731
        route = pr.data["routes"][0]["id"]
        sid = do("add_shot", name="雨夜 街头", route=route, params={"checkpoint": "m", "prompt": "x", "seconds": 4, "aspect": "custom", "size": "320x576"})
        job = app.state.renderer.shot_job(pr.id, sid, {"confirmed": True, "route": route})
        assert "trim" not in job.meta and Path(job.output).name.startswith("雨夜")
        do("update_route", id=route, settings={"exact": True})
        for again in (False, True):                          # 107 frames are made, 96 stay; the same when it is tried again
            job = job.remake() if again else app.state.renderer.shot_job(pr.id, sid, {"confirmed": True, "route": route})
            assert job.meta["trim"] == {"in": 0, "out": 4.0} and after(job.command, "--frames") == ["107"] and job.params["seconds"] == 4


GUIDED = """The place is the one in <Picture 1>. <Video 1> was filmed there and is the staging guide. Its camera path is followed exactly.
The blue mannequin is Ann. Ann is a real human being. No mannequin is seen anywhere.
The camera moves closer.

She eats. <Video 2> is her dance."""


def test_a_guide_for_the_first_steps_only(tmp_path):
    more = {"video_submode": "multiref", "ref_items": ["p.png", "g.mp4", "d.mp4"], "brief_ref": "g.mp4", "prompt": GUIDED, "sampler": "lcm", "lora": "a.safetensors"}
    x = plan_of(tmp_path, confirmed=True, steps=6, **more)
    one, two = x["command"], x["stage2"]
    assert after(one, "--stop-after-step") == after(two, "--resume-step") == ["3"] and len(after(one, "--ref")) == 3 and [r.split(":")[0] for r in after(two, "--ref")] == ["p.png", "d.mp4"]
    first, later = (Path(after(c, "--prompt")[0].lstrip("@")).read_text(encoding="utf-8") for c in (one, two))
    assert first == GUIDED and "mannequin" not in later and "<Video 1> is her dance" in later and "Ann is a real human being." in later and "The place is the one in <Picture 1>." in later and "The camera moves closer." in later
    assert after(one, "--lora") == after(two, "--lora") and after(one, "--seed") == after(two, "--seed")
    assert after(plan_of(tmp_path, confirmed=True, steps=6, brief_steps=2, **more)["stage2"], "--resume-step") == ["2"]
    for whole in ({"brief_ref": ""}, {"latent_upscaler": "same_size"}, {"brief_ref": "gone.mp4"}):                      # where the steps cannot be divided, all of them see it
        assert "--stop-after-step" not in plan_of(tmp_path, confirmed=True, steps=6, **{**more, **whole})["command"]
