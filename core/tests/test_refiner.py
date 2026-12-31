"""A second pass by another model: two renders, the clip goes over as a latent file."""
from pathlib import Path

import pytest

from forgehub_core.engines.compile_video import Ctx, other_refiner, refiner_block, takes_references
from forgehub_core.engines.params import SwapParams, VideoParams
from forgehub_core.engines.shot_render import NotReady, plan_shot

INFO = {"width": 320, "height": 576, "duration": 8, "fps": 24, "nb_frames": 192, "has_audio": True}
CTX = Ctx(tela_exe="tela", resolve=lambda kind, name: f"/m/{name}" if name else "", probe=lambda f: INFO)
BASE = {"checkpoint": "ref2va.st", "lora": "pika.st", "knots": "1.0,0.8,0.5,0.0", "prompt": "x", "aspect": "custom", "size": "640x1152", "latent_upscaler": "3d.st", "latent_upscaler_mode": "refine",
        "latent_upscaler_denoise": .2, "latent_upscaler_steps": 3, "latent_upscaler_sampler": "euler"}


def plan(tmp_path, confirmed=True, **more):
    for f in ("a.png", "c.mp4"):
        (tmp_path / f).write_bytes(b"x")
    return plan_shot({**BASE, **more}, absolute=lambda f: str(tmp_path / f) if f else "", ctx=CTX, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"), confirmed=confirmed)


def after(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def test_without_another_model_it_stays_one_command(tmp_path):
    s = plan(tmp_path, video_submode="multiref", ref_items=["a.png"])
    assert not s["stage2"] and after(s["command"], "--latent-upscaler")[0].endswith("denoise=0.2:steps=3:sampler=euler:size=640x1152")


def test_another_model_makes_two(tmp_path):
    s = plan(tmp_path, video_submode="multiref", ref_items=["a.png"], dit_quant="int8", latent_upscaler_checkpoint="h3_fl2va.st", latent_upscaler_loras=[{"file": "tao.st", "strength": .75}])
    one, two = s["command"], s["stage2"]
    latent = one[-1]
    assert latent.endswith("_refine_tmp.safetensors") and latent in s["temp_files"] and after(one, "--size") == ["320x576"] and "denoise" not in after(one, "--latent-upscaler")[0]
    assert after(two, "--checkpoint") == ["/m/h3_fl2va.st"] and after(two, "--lora") == ["/m/tao.st:0.75"] and after(two, "--canvas") == [latent] and after(two, "--denoise") == ["0.2"]
    assert after(two, "--steps") == ["3"] and after(two, "--sampler") == ["euler"] and after(two, "--size") == ["640x1152"] and after(two, "--frames") == after(one, "--frames")
    assert after(one, "--quant") == ["dit=int8"] and "--quant" not in two
    assert "--ref" in one and not {"--ref", "--knots", "--audio", "--latent-upscaler"} & set(two) and two[-1].endswith("o.mp4") and s["params"]["checkpoint"] == "ref2va.st"


def test_only_other_loras_and_an_upscale_behind(tmp_path):
    s = plan(tmp_path, video_submode="multiref", ref_items=["a.png"], latent_upscaler="same_size", latent_upscaler_loras=[], upscaler="relayvsr")
    assert "--latent-upscaler" not in s["command"] and "--upscaler" not in s["command"] and "--upscaler" in s["stage2"]
    assert after(s["stage2"], "--lora") == ["none"] and after(s["stage2"], "--checkpoint") == ["/m/ref2va.st"] and len(after(s["stage2"], "--ref")) == 1


def test_steps_are_the_users_and_4_bit_takes_branches(tmp_path):
    more = {"video_submode": "multiref", "ref_items": ["a.png"], "latent_upscaler_steps": 0, "latent_upscaler_checkpoint": "h3-fl2va-int4.st"}
    auto = {"file": "Tao-3Step.st", "strength": .75, "mode": "auto"}
    two = plan(tmp_path, **more, latent_upscaler_loras=[auto])
    assert "--steps" not in two["stage2"] and after(two["stage2"], "--lora") == ["/m/Tao-3Step.st:0.75:branch"] and after(two["command"], "--lora") == ["/m/pika.st:1"]
    assert after(plan(tmp_path, **more, latent_upscaler_loras=[{**auto, "mode": "fold"}])["stage2"], "--lora") == ["/m/Tao-3Step.st:0.75:fold"]


def test_a_failed_second_pass_goes_on_from_the_first(tmp_path):
    base, more = tmp_path / "keep" / "p_s", {"video_submode": "multiref", "ref_items": ["a.png"], "latent_upscaler_checkpoint": "b_ref2va.st"}

    def go(**x):
        for f in ("a.png",):
            (tmp_path / f).write_bytes(b"x")
        return plan_shot({**BASE, **more, **x}, absolute=lambda f: str(tmp_path / f) if f else "", ctx=CTX, ffmpeg="ffmpeg", tmp_dir=tmp_path / "t", out=str(tmp_path / "o.mp4"), confirmed=True, first_pass=base)
    s = go()
    seed = after(s["command"], "--seed")
    Path(s["command"][-1]).write_bytes(b"latent")
    assert s["stage2"] and s["keep"]() and base.with_suffix(".safetensors").read_bytes() == b"latent"
    again = go(latent_upscaler_denoise=.4, latent_upscaler_loras=[])                       # other settings for the second: it alone is rendered
    assert not again["stage2"] and after(again["command"], "--canvas") == [str(base.with_suffix(".safetensors"))] and after(again["command"], "--denoise") == ["0.4"]
    assert after(again["command"], "--seed") == seed and str(again["params"]["seed"]) == seed[0] and again["keep"]()
    assert go(prompt="y")["stage2"] and go(seed=int(seed[0]) + 1)["stage2"] and not go(seed=int(seed[0]))["stage2"]
    again["post"][-1]()                                                                      # done: nothing is left
    assert not list(base.parent.iterdir()) and go()["stage2"]


def test_a_swap_too(tmp_path):
    s = plan(tmp_path, video_submode="swap", guide_video="c.mp4", role_image="a.png", duration_mode="full", latent_upscaler_checkpoint="other_ref2va.st")
    assert after(s["command"], "--ref") == after(s["stage2"], "--ref") and after(s["stage2"], "--frames") == ["192"] and after(s["stage2"], "--lora") == ["/m/pika.st:1"]
    parts = plan(tmp_path, video_submode="swap", guide_video="c.mp4", role_image="a.png", duration_mode="full", seg_mode="fixed", seg_seconds=5, latent_upscaler_checkpoint="other_ref2va.st")
    assert not parts["chain"][0][1]()["stage2"]
    with pytest.raises(NotReady) as e:
        plan(tmp_path, confirmed=False, video_submode="swap", guide_video="c.mp4", role_image="a.png", duration_mode="full", seg_mode="fixed", seg_seconds=5, latent_upscaler_checkpoint="other_ref2va.st")
    assert "refiner_joined" in [x["code"] for x in e.value.reminders]


def test_where_it_cannot_be(tmp_path):
    other = {"latent_upscaler": "3d.st", "latent_upscaler_mode": "refine", "latent_upscaler_checkpoint": "b"}
    assert other_refiner(VideoParams(**other)) and not other_refiner(VideoParams(**{**other, "latent_upscaler_mode": "split"})) and not other_refiner(VideoParams(**{**other, "latent_upscaler": "off"}))
    assert refiner_block(VideoParams(**other), True) == "joined" and refiner_block(VideoParams(**other, video_submode="inpaint")) == "mask" and refiner_block(SwapParams(**other)) == ""
    assert [takes_references(x) for x in ("a_fl2va.st", "hybrid_fl2va_ref2va.st", "x/singularity.st")] == [False, True, True]


@pytest.mark.parametrize("keep", [False, True])
def test_a_latent_file_is_never_kept_as_the_video(tmp_path, keep):
    import sys
    import time

    from forgehub_core.jobs import Job, JobQueue
    latent, out = tmp_path / "o_refine_tmp.safetensors", tmp_path / "o.mp4"
    q = JobQueue(lambda l: None, lambda j: None)
    job = Job(kind="tela", title="t", params={}, env={}, output=str(out), command=[sys.executable, "-c", "import sys; open(sys.argv[2], 'w').write('x')", "-o", str(latent)],
              stage2=[sys.executable, "-c", "raise SystemExit(1)", "--canvas", str(latent), "-o", str(out)], temp_files=[str(latent)], keep=(lambda: True) if keep else None)
    q.submit(job)
    for _ in range(100):
        if job.status in ("done", "failed"):
            break
        time.sleep(.05)
    assert job.status == "failed" and not out.exists() and job.error.startswith("kept_latent:") == keep and "keep" not in job.public()
