import sys
import time

from forgehub_core.engines.compile_video import Ctx, compile_video, missing_inputs, split_args
from forgehub_core.engines.params import VideoParams
from forgehub_core.engines.prepare_video import grid_pad, prepare_video, reminders
from forgehub_core.jobs import Job, JobQueue


def prep(tmp_path, probe=lambda p: {}, **kw):
    return prepare_video(VideoParams(**{"prompt": "she smiles", **kw}), probe=probe, ffmpeg="ffmpeg",
                         tmp_dir=str(tmp_path), out=str(tmp_path / "out.mp4"))


def notes(probe=lambda p: {}, **kw):
    return [n["code"] for n in reminders(VideoParams(**{"prompt": "she smiles", **kw}), probe)]


def test_prompt_is_never_rewritten(tmp_path):
    assert prep(tmp_path, video_submode="multiref", ref_items=["a.png", "v.mp4"]).params.prompt == "she smiles"
    assert prep(tmp_path, ref_image="a.png").params.prompt == "she smiles"


def test_sound_problems_are_reported_and_the_choice_stays(tmp_path):
    clip = tmp_path / "v.mp4"
    clip.write_bytes(b"v")
    kw = dict(audio_mode="forced", seconds=5, video_submode="multiref", ref_items=[str(clip)])
    assert notes(lambda p: {"has_audio": False}, **kw) == ["sound_silent"]
    assert notes(lambda p: {"has_audio": True, "duration": 1.0}, **kw) == ["sound_short"]
    assert notes(lambda p: {"has_audio": True, "duration": 6.0}, **kw) == []
    assert notes(audio_mode="custom_file", audio_file=str(tmp_path / "gone.wav")) == ["file_missing"]
    assert notes(audio_mode="forced") == ["sound_no_source"]
    assert prep(tmp_path, probe=lambda p: {"has_audio": False}, **kw).params.audio_mode == "forced"


def test_too_long_for_one_pass_is_a_reminder():
    assert notes(seconds=15) == [] and notes(seconds=30) == ["too_long"]


CTX = Ctx(tela_exe="tela", resolve=lambda k, n: n)


def cmd(**kw):
    return compile_video(VideoParams(**{"prompt": "x", "checkpoint": "m.safetensors", **kw}), CTX, "o.mp4").cmd


def test_nothing_is_picked_for_the_user():
    c = cmd(lora="none", steps=0, sampler="auto")
    assert c[c.index("--lora") + 1] == "none"                 # or tela's default preset attaches its own LoRA
    for flag in ("--sampler", "--steps", "--knots", "--shift", "--quant", "--cuda-graph", "--vram-budget"):
        assert flag not in c, flag
    turbo = cmd(lora="fl2v_lightx2v_turbo_4step.safetensors")
    assert "--steps" not in turbo and "--shift" not in turbo


def test_always_one_pass_except_where_tela_refuses_the_flag():
    c = cmd(seconds=10, prompt="dawn || night")
    assert c[c.index("--window-frames") + 1] == c[c.index("--frames") + 1]
    assert "--window-frames" not in cmd(spectral="on")
    assert "--window-frames" not in cmd(controlnet="cn.safetensors", control_media="pose.mp4")
    assert "--window-frames" not in cmd(latent_upscaler="u.safetensors", latent_upscaler_s1=2, latent_upscaler_s2=2)
    assert "--window-frames" in cmd(latent_upscaler="u.safetensors", latent_upscaler_mode="refine")


def test_only_required_inputs_are_asked_for():
    ok = dict(prompt="x", checkpoint="m")
    assert missing_inputs(VideoParams()) == ["checkpoint", "prompt"]
    assert missing_inputs(VideoParams(**ok)) == []
    assert missing_inputs(VideoParams(**ok, cfg=4)) == ["prompt_neg"]
    assert missing_inputs(VideoParams(**ok, video_submode="fl2va")) == ["first_frame"]
    assert missing_inputs(VideoParams(**ok, video_submode="inpaint")) == ["canvas_path"]
    assert missing_inputs(VideoParams(**ok, latent_upscaler="u", lora="style.safetensors")) == ["steps"]
    assert missing_inputs(VideoParams(**ok, latent_upscaler="u", latent_upscaler_s2=2, steps=6)) == []


def test_extra_flags_keep_quoted_paths_together():
    assert split_args('--ref "C:/my files/a.png" --k 3') == ["--ref", "C:/my files/a.png", "--k", "3"]


def test_inpaint_canvas_is_padded_to_the_grid_and_trimmed_back(tmp_path):
    canvas = tmp_path / "canvas.mp4"
    canvas.write_bytes(b"v")
    assert grid_pad(60) == (73, 13) and grid_pad(56) == (56, 0)
    r = prep(tmp_path, probe=lambda p: {"nb_frames": 60, "fps": 24, "has_audio": True}, video_submode="inpaint",
             canvas_path=str(canvas), audio_mode="forced", seconds=3)
    assert r.params.canvas_path != str(canvas) and r.params.canvas_path in r.temp_files
    assert "tpad=stop_mode=clone:stop=13" in r.pre[0]
    assert r.audio_resolved == r.params.canvas_path          # keep the canvas sound, from the padded copy
    assert r.post[0][r.post[0].index("-frames:v") + 1] == "60" and r.post[1][0] == "<replace>"
    plan = compile_video(r.params, Ctx(tela_exe="tela", resolve=lambda k, n: n), str(tmp_path / "out.mp4"),
                         audio_resolved=r.audio_resolved)
    assert plan.cmd[plan.cmd.index("--audio") + 1] == r.params.canvas_path


def test_a_repainted_clip_keeps_its_size_and_sound(tmp_path):
    canvas = tmp_path / "canvas.mp4"
    canvas.write_bytes(b"v")

    def go(frames, sound=True, **kw):
        info = {"width": 720, "height": 1280, "nb_frames": frames, "fps": 24, "has_audio": sound}
        probe = lambda p: info if p == str(canvas) else {}  # noqa: E731
        r = prep(tmp_path, probe=probe, video_submode="inpaint", canvas_path=str(canvas), mask_path="m.png", aspect="auto", audio_mode="auto", seconds=10, **kw)
        return r, compile_video(r.params, Ctx(tela_exe="tela", resolve=lambda k, n: n, probe=probe), "o.mp4", audio_resolved=r.audio_resolved)

    for frames in (56, 60):                                   # on the grid, and padded onto it
        r, plan = go(frames, facefix=True, facefix_mp=0.6)
        assert "--size" not in plan.cmd and plan.size == "704x1280"
        assert plan.cmd[plan.cmd.index("--audio") + 1] == r.params.canvas_path
        assert plan.cmd[plan.cmd.index("--facefix") + 1:][:2] == ["--megapixels", "0.6"]
        small = go(frames, latent_upscaler="3d.safetensors", steps=8)[1].cmd
        assert small[small.index("--size") + 1] == "352x640" and any(x.endswith(":size=704x1280") for x in small)
    plan = go(56, sound=False)[1]
    assert plan.cmd[plan.cmd.index("--audio") + 1] == "generate" and "--megapixels" not in plan.cmd


def test_job_runs_its_steps_in_order_and_cleans_up(tmp_path):
    out, mid, tmp = tmp_path / "out.mp4", tmp_path / "stage1.mp4", tmp_path / "temp.mp4"
    py = sys.executable
    tmp.write_bytes(b"t")
    job = Job(kind="t", title="steps", params={}, env={}, output=str(out),
              pre=[[py, "-c", f"open(r'{tmp_path / 'pre'}','w').write('1')"]],
              command=[py, "-c", f"open(r'{mid}','w').write('1')"],
              stage2=[py, "-c", f"open(r'{out}','w').write('2')"],
              post=[[py, "-c", f"open(r'{tmp_path / 'trimmed'}','w').write('3')"],
                    ["<replace>", str(tmp_path / "trimmed"), str(out)]],
              temp_files=[str(tmp)])
    done = []
    q = JobQueue(lambda l: None, done.append)
    q.submit(job)
    for _ in range(100):
        if done:
            break
        time.sleep(0.05)
    q.shutdown()
    assert job.status == "done", job.error
    assert (tmp_path / "pre").exists() and mid.exists() and out.read_text() == "3"
    assert not tmp.exists()                                  # temp files removed


def test_failed_preparation_stops_the_job(tmp_path):
    job = Job(kind="t", title="bad", params={}, env={}, output=str(tmp_path / "o.mp4"),
              pre=[[sys.executable, "-c", "raise SystemExit(3)"]],
              command=[sys.executable, "-c", "open('never','w')"])
    done = []
    q = JobQueue(lambda l: None, done.append)
    q.submit(job)
    for _ in range(100):
        if done:
            break
        time.sleep(0.05)
    q.shutdown()
    assert job.status == "failed" and "preparation failed" in job.error


def test_done_is_announced_after_the_result_is_stored(tmp_path):
    out = tmp_path / "o.mp4"
    seen = []
    q = None

    def store(job):
        time.sleep(0.2)
        seen.append(("stored", q.list()[0]["status"]))
    q = JobQueue(lambda l: None, store)
    q.subscribe(lambda ev: seen.append(("event", ev["job"]["status"])))
    q.submit(Job(kind="t", title="x", params={}, env={}, output=str(out), command=[sys.executable, "-c", f"open(r'{out}','w').write('1')"]))
    for _ in range(100):
        if ("event", "done") in seen:
            break
        time.sleep(0.05)
    q.shutdown()
    assert seen.index(("stored", "running")) < seen.index(("event", "done"))


def test_a_shot_divides_its_steps_like_the_swap_does():
    from forgehub_core.engines.compile_video import look
    p = VideoParams(checkpoint="c", prompt="x", latent_upscaler="u.safetensors", lora="x_4step.safetensors", upscaler="relayvsr", mp="0.98")
    c = cmd(latent_upscaler="u.safetensors", lora="x_4step.safetensors")
    assert c[c.index("--steps") + 1] == "4" and ":3+1" in c[c.index("--latent-upscaler") + 1]
    assert look(p, "1344x768") == {"first": "672x384", "size": "1344x768", "final": "2688x1536", "split": (3, 1), "refine": {"base": 4, "steps": 4}}
    assert look(VideoParams(), "1344x768")["split"] is None


def test_windows():
    from forgehub_core import routes as R
    from forgehub_core.characters import put_in
    from forgehub_core.engines import windows as W

    def cmd(**kw):
        return compile_video(VideoParams(**{"prompt": "x", "checkpoint": "m", "seconds": 18.6, "window_mode": "manual", **kw}), CTX, "o.mp4").cmd
    at = lambda c, k: c[c.index(k) + 1] if k in c else None      # noqa: E731
    c = cmd(window_blend="warmup:2:5", window_rope="global")
    assert [at(c, k) for k in ("--frames", "--window-frames", "--window-overlap", "--window-blend", "--window-rope")] == ["447", "141", "22", "warmup:2:5", "global"]
    c = cmd(window_overlap=None)
    assert "--window-overlap" not in c and "--window-blend" not in c and "--window-rope" not in c
    refs = dict(video_submode="multiref", ref_items=["C:/a.png:w0,2"])
    assert at(cmd(**refs), "--ref") == "C:/a.png:w0,2" and at(cmd(**{**refs, "ref_items": ["C:/a.png:w1"]}, seconds=5), "--ref") == "C:/a.png"       # one window: one pass
    for one in (cmd(seconds=5), cmd(window_mode="auto"), cmd(window_mode="off")):
        assert at(one, "--window-frames") == at(one, "--frames")
    assert notes(seconds=30, window_mode="manual") == [] and notes(seconds=30, window_mode="manual", window_frames=600) == ["too_long"]

    assert W.beats("a || b\n||\n\n||\nc") == ["a", "b", "", "c"] and W.beats("a||b") == ["a||b"]
    assert W.filled("\n||\na\n||\n\n||\nb") == "a\n||\na\n||\na\n||\nb" and W.filled("a\n||\n") == "a" and W.filled("a") == "a"
    ann = {"id": "1", "name": "Ann", "desc": "a tall woman", "refs": []}
    text, _, _ = put_in("@Ann sits\n||\n@Ann stands", [], [ann], kind=lambda f: "image", absolute=str)
    assert text == "a tall woman sits\n||\na tall woman stands"
    from forgehub_core.shared import upgrade
    data = {"shots": {"s": {"scene": "c", "takes": [], "params": {"_shared": True, "prompt": "a\n||\n\n||\nb", "window_mode": "manual"}}}, "routes": [], "scenes": [{"id": "c", "settings": {"prompt": "Film."}}]}
    assert R.params_of(upgrade(data), None, "s")["prompt"] == "Film.\na\n||\nFilm.\na\n||\nFilm.\nb"
