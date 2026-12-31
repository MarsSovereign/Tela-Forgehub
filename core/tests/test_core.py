import json
import struct
import os
import re
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core.app import create_app
from forgehub_core.engines import tela
from forgehub_core.jobs import GpuLease
from forgehub_core.models import resolve, scan_models
from forgehub_core.recipes import from_webui_recipe

TOKEN = "t0k"


def fake_safetensors(path, tops=("token_refiner", "blocks")):
    """A file with just a safetensors header, enough for the family probe."""
    import struct
    header = json.dumps({f"{t}.0.weight": {"dtype": "F16", "shape": [1], "data_offsets": [0, 2]} for t in tops}).encode()
    path.write_bytes(struct.pack("<Q", len(header)) + header + b"\0\0")


@pytest.fixture
def roots(tmp_path):
    a, b = tmp_path / "tela_models", tmp_path / "comfy_models"
    (a / "text_encoders").mkdir(parents=True)
    (a / "text_encoders" / "te.safetensors").write_bytes(b"x")
    (b / "diffusion_models" / "H3").mkdir(parents=True)
    fake_safetensors(b / "diffusion_models" / "H3" / "ckpt.safetensors")
    fake_safetensors(b / "diffusion_models" / "sdxl.safetensors", tops=("input_blocks", "out"))
    fake_safetensors(b / "diffusion_models" / "seedvr2_3b.safetensors")
    (b / "diffusion_models" / "RelayVSR").mkdir()     # a folder named like the upscaler
    fake_safetensors(b / "diffusion_models" / "relayvsr_x2_int8.safetensors")
    (b / "loras").mkdir()
    (b / "loras" / "fast.safetensors").write_bytes(b"x")
    (b / "loras" / "fast.mp4").write_bytes(b"x")      # preview clips are not models
    (b / "text_encoders").mkdir()
    (b / "text_encoders" / "te.safetensors").write_bytes(b"y")  # shadowed by the first root
    return [str(a), str(b)]


def _client(tmp_path, roots, tela_exe="tela.exe"):
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / "settings.json").write_text(json.dumps({"model_roots": roots, "tela_exe": tela_exe, "llm_services": [{"id": "claude", "name": "Claude Code", "base": "http://claude-code.local", "model": "sonnet"}]}))
    return TestClient(create_app(data, TOKEN, None), headers={"X-Forgehub-Token": TOKEN})


def test_scan_groups_by_kind_and_first_root_wins(roots):
    m = scan_models(roots)
    # SDXL is not something tela runs, and pixel upscalers are not main models
    assert [x["name"] for x in m["checkpoint"]] == ["H3/ckpt.safetensors"]
    assert m["checkpoint"][0]["family"] == "h3"
    assert [x["name"] for x in m["lora"]] == ["fast.safetensors"]
    assert len(m["text_encoder"]) == 1 and m["text_encoder"][0]["root"] == roots[0]
    assert resolve(m, "lora", "fast.safetensors").endswith("fast.safetensors")
    with pytest.raises(KeyError):
        resolve(m, "lora", "missing.safetensors")


def _cmd(**kw):
    base = dict(prompt="fox", checkpoint="H3/c.safetensors")
    p = tela.GenParams(**(base | kw))
    return tela.build_command("tela.exe", p, "out.mp4", lambda k, n: f"/abs/{k}/{n}")


def _arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_build_command_uses_absolute_paths_and_skips_disabled_loras():
    cmd = _cmd(seconds=2, knots="1,0.5,0",
               loras=[tela.LoraSpec(name="a.safetensors", strength=0.75, mode="fold"),
                      tela.LoraSpec(name="b.safetensors", enabled=False)])
    assert cmd[:4] == ["tela.exe", "render", "--checkpoint", "/abs/checkpoint/H3/c.safetensors"]
    assert _arg(cmd, "--frames") == "56"          # 2 s -> 49 -> next 17k+5
    assert _arg(cmd, "--lora") == "/abs/lora/a.safetensors:0.75:fold"
    assert cmd.count("--lora") == 1
    assert "--steps" not in cmd and _arg(cmd, "--knots") == "1,0.5,0"
    assert cmd[-2:] == ["-o", "out.mp4"]


def test_frames_follow_tela_rule():
    assert [tela.frames_for(s) for s in (0.1, 2, 3, 10)] == [5, 56, 73, 243]


def test_beta57_matches_the_webui_recipe_knots():
    from forgehub_core.engines.schedules import knots_for
    assert [round(k, 4) for k in knots_for("beta57", 4, 12)] == [1.0, 0.9686, 0.8719, 0.5631, 0.0]
    cmd = _cmd(scheduler="beta57", steps=4, shift="12/3")
    assert _arg(cmd, "--knots") == "1,0.9686,0.8719,0.5631,0"


def test_simple_scheduler_passes_steps():
    cmd = _cmd(scheduler="simple", steps=8)
    assert _arg(cmd, "--steps") == "8" and "--knots" not in cmd


def test_modes_add_their_inputs():
    i2v = _cmd(mode="i2v", first_frame="a.png")
    assert _arg(i2v, "--first-frame") == "a.png" and "--last-frame" not in i2v
    fl = _cmd(mode="fl2v", first_frame="a.png", last_frame="b.png")
    assert _arg(fl, "--last-frame") == "b.png"
    ref = _cmd(mode="ref", refs=[tela.RefSpec(path="p.png", size="0.5mp"), tela.RefSpec(path="v.mp4", windows="0", prompt_only=True)])
    assert [ref[i + 1] for i, a in enumerate(ref) if a == "--ref"] == ["p.png:0.5mp", "v.mp4:w0:prompt"]
    img = _cmd(kind="image", width=512, height=512)
    assert _arg(img, "--frames") == "1" and "--audio" not in img


def test_audio_lock_window():
    cmd = _cmd(audio=tela.AudioSpec(mode="file", path="v.wav", start=1, end=3.5))
    assert _arg(cmd, "--audio") == "v.wav:1s-3.5s"
    assert _arg(_cmd(audio=tela.AudioSpec(mode="none")), "--audio") == "none"


def test_repaint_keeps_canvas_sound_and_frame_count():
    cmd = _cmd(mode="canvas", canvas="base.mp4", denoise=0.5,
               mask=tela.MaskSpec(path="m.png", feather=12, invert=True))
    assert _arg(cmd, "--mask") == "m.png:invert:feather=12"
    assert _arg(cmd, "--denoise") == "0.5" and _arg(cmd, "--audio") == "base.mp4"
    assert "--frames" not in cmd                  # the canvas decides


def test_latent_split_samples_at_ratio_and_upscales_to_output_size():
    cmd = _cmd(width=640, height=1152, knots="1,0.97,0.87,0.56,0",
               latent=tela.LatentSpec(mode="split", model="up.safetensors", ratio=0.5, s2=2))
    assert _arg(cmd, "--size") == "320x576"
    assert _arg(cmd, "--latent-upscaler") == "/abs/latent_upscaler/up.safetensors:2+2:size=640x1152"
    same = _cmd(latent=tela.LatentSpec(mode="same", denoise=0.3))
    assert _arg(same, "--latent-upscaler") == "none:denoise=0.3"


@pytest.mark.parametrize("kw, msg", [
    (dict(cfg=4.5), "negative"),
    (dict(mode="i2v"), "first frame"),
    (dict(mode="fl2v", first_frame="a.png"), "both"),
    (dict(mode="ref"), "reference"),
    (dict(mode="canvas"), "base"),
    (dict(knots="1,0.5,0", latent=tela.LatentSpec(mode="split", model="u", s2=2)), "between 1 and 1"),
    (dict(latent=tela.LatentSpec(mode="split")), "latent upscaler"),
])
def test_bad_combinations_are_explained(kw, msg):
    with pytest.raises(tela.CommandError, match=msg):
        _cmd(**kw)


def test_hud_lines_are_progress_not_log():
    text, hud = tela.clean_line("\x1b[38;2;1;2;3m\u2580\u2580\u2580  step 2/4   \u2588\u2588   7.5 s")
    assert hud and text.startswith("step 2/4")
    assert tela.step_of("\u2580\u2580 step 2/4  x") == (2, 4)
    assert tela.parse_progress("\u2591\u2592\u2593\u2588 loading  x  25/50 blocks")[1] == "loading"


def test_progress_only_moves_forward_through_stages():
    assert tela.parse_progress("model checkpoint=H:\\x [path]") == (0.02, "loading")
    assert tela.parse_progress("dit_load budget_mib=1")[1] == "sampling"
    assert tela.parse_progress("step 2/4")[0] == pytest.approx(0.525)
    assert tela.parse_progress("clip i=1/1 guide=none out=x") == (1.0, "done")
    assert tela.parse_progress("random noise") is None


def test_webui_recipe_maps_loras_size_and_sampling():
    r = {"name": "fast", "params": {
        "checkpoint": "H3/c.safetensors", "lora": "a.safetensors", "lora_strength": 0.75, "lora_mode": "fold",
        "lora_enabled": True, "lora2": "b.safetensors", "lora2_enabled": False,
        "extra_loras": [{"file": "c.safetensors", "strength": 5, "mode": "auto", "enabled": False}],
        "sampler": "lcm", "steps": 0, "knots": "1,0", "cfg": 1, "shift": "12/3", "size": "320x576"}}
    p = from_webui_recipe(r)
    assert (p["width"], p["height"]) == (320, 576)
    assert [(l["name"], l["enabled"]) for l in p["loras"]] == [
        ("a.safetensors", True), ("b.safetensors", False), ("c.safetensors", False)]
    assert p["scheduler"] == "custom" and p["knots"] == "1,0"
    tela.GenParams(prompt="x", **p)  # must validate


def test_token_is_required(tmp_path, roots):
    c = _client(tmp_path, roots)
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/health", headers={"X-Forgehub-Token": "nope"}).status_code == 401


def test_settings_round_trip_keeps_unknown_keys(tmp_path, roots):
    path = tmp_path / "data" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"model_roots": roots, "future_key": 1}))
    c = TestClient(create_app(tmp_path / "data", TOKEN, None), headers={"X-Forgehub-Token": TOKEN})
    assert c.put("/api/settings", json={"language": "en"}).json()["language"] == "en"
    saved = json.loads(path.read_text())
    assert saved["future_key"] == 1 and saved["language"] == "en"


def test_unknown_model_is_a_400_not_a_crash(tmp_path, roots):
    c = _client(tmp_path, roots)
    r = c.post("/api/preview-command", json={"params": {"prompt": "x", "checkpoint": "nope.safetensors"}})
    assert r.status_code == 400 and "nope" in r.json()["detail"]


def test_media_is_limited_to_the_output_folder(tmp_path, roots):
    c = _client(tmp_path, roots)
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    assert c.get("/media", params={"path": str(secret)}).status_code == 404


def test_job_runs_end_to_end_with_a_fake_tela(tmp_path, roots, monkeypatch):
    monkeypatch.setattr("forgehub_core.app.opens", lambda *a: True)          # what the stand-in writes is no video
    """A stand-in for tela prints tela-like log lines and writes the output file."""
    fake = tmp_path / "fake_tela.py"
    fake.write_text(
        "import sys\n"
        "out = sys.argv[sys.argv.index('-o') + 1]\n"
        "print('model checkpoint=x [path]', flush=True)\n"
        "print('dit_load budget_mib=1', flush=True)\n"
        "open(out, 'wb').write(b'mp4')\n"
        "print('clip i=1/1 guide=none out=' + out, flush=True)\n")
    c = _client(tmp_path, roots)
    # run the fake through the same interpreter: tela_exe becomes "python fake.py"
    import forgehub_core.engines.tela as t
    orig = t.build_command
    t.build_command = lambda exe, p, out, res, **kw: [sys.executable, str(fake)] + orig("x", p, out, res, **kw)[2:]
    try:
        job = c.post("/api/jobs/generate", json={"params": {"prompt": "fox", "checkpoint": "H3/ckpt.safetensors"}}).json()
        for _ in range(100):
            j = next(x for x in c.get("/api/jobs").json() if x["id"] == job["id"])
            if j["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
    finally:
        t.build_command = orig
    assert j["status"] == "done", j
    assert j["progress"] == 1.0
    hist = c.get("/api/history").json()
    assert hist[0]["id"] == job["id"] and hist[0]["params"]["prompt"] == "fox"
    assert hist[0]["params"]["seed"] >= 0  # a random seed is fixed before the run
    assert c.get("/media", params={"path": j["output"]}).content == b"mp4"


def test_gpu_lease_is_exclusive():
    lease = GpuLease()
    with lease.hold("tela"):
        assert lease.holder == "tela"
        assert not lease._lock.acquire(blocking=False)
    assert lease.holder is None


def test_masks_inputs_and_export(tmp_path, roots):
    import base64
    c = _client(tmp_path, roots)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    r = c.post("/api/masks", json={"png_base64": "data:image/png;base64," + base64.b64encode(png).decode()})
    mask = r.json()["path"]
    assert c.get("/media", params={"path": mask}).content == png
    assert c.post("/api/masks", json={"png_base64": base64.b64encode(b"GIF89a").decode()}).status_code == 400

    pic = tmp_path / "elsewhere" / "face.png"
    pic.parent.mkdir()
    pic.write_bytes(b"img")
    assert c.get("/media", params={"path": str(pic)}).status_code == 404     # not picked yet
    info = c.post("/api/files/allow", json={"path": str(pic)}).json()
    assert info["kind"] == "image" and info["exists"]
    assert c.get("/media", params={"path": str(pic)}).content == b"img"

    dst = tmp_path / "export" / "copy.png"
    assert c.post("/api/export", json={"src": mask, "dst": str(dst)}).status_code == 200
    assert dst.read_bytes() == png
    assert c.post("/api/export", json={"src": mask, "dst": str(dst)}).status_code == 409  # never overwrite


def test_upscale_only_takes_known_files(tmp_path, roots):
    c = _client(tmp_path, roots)
    other = tmp_path / "x.mp4"
    other.write_bytes(b"v")
    assert c.post("/api/jobs/upscale", json={"src": str(other)}).status_code == 404
    c.post("/api/files/allow", json={"path": str(other)})
    job = c.post("/api/jobs/upscale", json={"src": str(other), "upscale": {"name": "relayvsr", "scale": 2}}).json()
    assert job["command"][2:4] == ["-i", str(other.resolve())]
    spec = job["command"][job["command"].index("--upscaler") + 1]
    assert spec.endswith("relayvsr_x2_int8.safetensors:x2")      # the file, never the folder
    assert c.post("/api/jobs/upscale", json={"src": str(other), "upscale": {"name": "seedvr2-7b"}}).status_code == 400
    c.delete(f"/api/jobs/{job['id']}")


def test_schedule_endpoint(tmp_path, roots):
    c = _client(tmp_path, roots)
    assert c.get("/api/schedule", params={"name": "beta57", "steps": 4, "shift": 12}).json()["knots"] == "1,0.9686,0.8719,0.5631,0"
    assert c.get("/api/schedule", params={"name": "nope", "steps": 4}).status_code == 400


CELL = "\x1b[38;2;255;0;0m\x1b[48;2;0;0;255m\u2580"


def test_hud_preview_rebuilds_the_picture(tmp_path):
    from PIL import Image

    from forgehub_core.engines.hud import HudPreview
    hud = HudPreview(tmp_path / "p.png")
    assert not hud.feed(CELL * 8 + "\x1b[0m  encode 0.0 s")
    # tela leaves the colour codes out when they repeat: the colours carry over
    assert not hud.feed(CELL + "\u2580" * 7)
    assert not hud.feed("\x1b[15A")            # the cursor jumps up: one redraw complete, shown with the next one
    hud.feed(CELL * 8); hud.feed(CELL * 8)
    assert hud.feed("\x1b[15A")
    assert Image.open(tmp_path / "p.png").size == (8, 4)
    assert not hud.feed("plain text")         # nothing pending, no new picture


def test_queue_survives_a_crashing_job(tmp_path):
    from forgehub_core.jobs import Job, JobQueue
    done = []
    q = JobQueue(lambda l: None, done.append)
    q.preview_factory = lambda job: (_ for _ in ()).throw(RuntimeError("boom"))
    bad = q.submit(Job(kind="t", title="bad", params={}, command=[sys.executable, "-c", "print(1)"], env={},
                       output=str(tmp_path / "a.txt"), preview="x.png"))
    good = q.submit(Job(kind="t", title="good", params={}, env={}, output=str(tmp_path / "b.txt"),
                        command=[sys.executable, "-c", f"open(r'{tmp_path / 'b.txt'}','w').write('ok')"]))
    for _ in range(100):
        if len(done) == 2:
            break
        time.sleep(0.1)
    assert bad.status == "failed" and "boom" in bad.error
    assert good.status == "done"
    q.shutdown()


def test_hud_preview_skips_a_locked_file(tmp_path, monkeypatch):
    from forgehub_core.engines import hud
    p = hud.HudPreview(tmp_path / "p.png")
    monkeypatch.setattr(Path, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    for _ in range(2):
        p.feed(CELL * 8); p.feed(CELL * 8); p.feed("\x1b[15A")
    assert p.public() == [{"step": "", "n": 1}]      # no crash; the step still has it


def test_real_preview_pictures_are_taken_out_of_the_output(tmp_path):
    import base64

    from forgehub_core.engines.hud import HudPreview, PictureFilter

    def sent(rgb: bytes, w=16, h=9) -> bytes:
        b = base64.b64encode(rgb)
        return (f"\x1b_Ga=T,f=24,i=1,s={w},v={h},m=1;".encode() + b[:100] + b"\x1b\\" + b"\x1b_Gm=0;" + b[100:] + b"\x1b\\")
    red, blue, flat = bytes([200, 0, 0] * 72 + [0] * 216), bytes([0, 0, 200] * 72 + [90] * 216), bytes([30, 28, 25]) * 144
    raw = b"before\r\n" + sent(red) + b"\x1b[60B\rmiddle\r\n" + sent(blue) + b"\x1b_Ga=d,d=I,i=1,q=2\x1b\\after\r\n"
    for size in (1, 7, 64, len(raw)):          # wherever the pipe cuts it
        f = PictureFilter()
        text = b"".join(f.feed(raw[i:i + size]) for i in range(0, len(raw), size)).decode()
        assert [x for x in text.replace("\x1b[60B", "").split() if x] == ["before", f.MARK, "middle", f.MARK, "after"]
        assert [p[2] for p in f.pictures] == [red, blue]
    hud = HudPreview(tmp_path / "p.png")
    hud.note("step 1/2  9.4 s", "1/2")
    hud.feed(CELL * 8); hud.feed(CELL * 8); hud.feed("\x1b[15A")      # blocks with a real picture after them are left out
    assert not hud.picture(16, 9, flat)        # nothing in it yet
    assert hud.picture(16, 9, red) and hud.picture(16, 9, blue)
    assert not hud.picture(16, 9, red)         # the clip starts over
    hud.note("vram  15.5 / 16.0 GiB", "")
    hud.note("step 2/2", "2/2")
    assert hud.picture(16, 9, red)
    assert hud.public() == [{"step": "1/2", "n": 2}, {"step": "2/2", "n": 1}] and "15.5" in hud.info
    assert hud.frame(0, 1).startswith(b"\xff\xd8") and hud.frame(0, 2) is None and hud.frame(5, 0) is None


def test_preview_flags_follow_the_webui(tmp_path):
    from forgehub_core.models import preview_mode
    cmd = _cmd()
    assert _arg(cmd, "--preview") == "linear" and _arg(cmd, "--preview-scale") == "4"
    assert _arg(_cmd_preview("on"), "--preview") == "on:fps=12"
    assert "off" == tela.upscale_command("tela.exe", "a.mp4", tela.UpscaleSpec(name="x"), "o.mp4")[-3]
    # only tela's own TAEH3 layout turns the neural preview on
    root = tmp_path / "m"
    (root / "vae_approx").mkdir(parents=True)
    fake_safetensors(root / "vae_approx" / "taeh3.safetensors", tops=("1",))       # kijai 2D: rejected
    assert preview_mode([str(root)]) == "linear"
    fake_safetensors(root / "vae_approx" / "taeh3_decoder_int8.safetensors", tops=("decoder",))
    assert preview_mode([str(root)]) == "on"


def test_short_block_runs_are_not_picture_rows():
    from forgehub_core.engines.hud import parse_row
    assert parse_row("\x1b[38;2;1;1;1m\u2580\u2580 step 2/4") is None


def _cmd_preview(mode):
    p = tela.GenParams(prompt="fox", checkpoint="H3/c.safetensors")
    return tela.build_command("tela.exe", p, "out.mp4", lambda k, n: f"/abs/{k}/{n}", preview=mode)


def test_machine_settings_reach_every_command(tmp_path, roots):
    from forgehub_core.engines.shot_render import make_ctx
    from forgehub_core.settings import Settings
    c = _client(tmp_path, roots)
    c.put("/api/settings", json={"vram_budget_gb": 12, "ram_budget_gb": 20.5, "spill_dir": "D:/spill", "gpu_limit": 80, "text_quant": "int4", "gpu_device": 1})
    params = {"kind": "image", "prompt": "x", "checkpoint": "H3/ckpt.safetensors"}
    cmd = c.post("/api/preview-command", json={"params": params}).json()["command"]
    assert [_arg(cmd, f) for f in ("--vram-budget", "--ram-budget", "--spill-dir", "--gpu-limit", "--device")] == ["12gb", "20992mb", "D:/spill", "80%", "1"]
    assert "text=int4" in cmd
    ctx = make_ctx({}, Settings(ram_budget_gb=16, gpu_limit=70, gpu_device=1), lambda f: {}, "linear")
    assert ctx.ram_flags == ["--ram-budget", "16gb"] and ctx.gpu_limit == 70 and ctx.gpu_device == 1


def test_video_encoder_goes_through_the_environment():
    assert "TELA_VIDEO_CODEC" not in tela.tela_env(["m"], "", "libx264", "p4")
    env = tela.tela_env(["m"], "", "h264_nvenc", "p6")
    assert env["TELA_VIDEO_CODEC"] == "h264_nvenc" and env["TELA_VIDEO_PRESET"] == "p6"
    assert "TELA_VIDEO_PRESET" not in tela.tela_env(["m"], "", "auto", "p6")


def test_vram_tiers():
    from forgehub_core.hardware import vram_tiers
    assert vram_tiers(0) == {}
    assert vram_tiers(16) == {"low": 8, "mid": 12, "high": 14, "total": 16}
    for gb in (6, 8, 10, 12, 16, 24, 32, 48):
        t = vram_tiers(gb)
        assert t["low"] <= t["mid"] <= t["high"] <= gb


def test_settings_status(tmp_path, roots):
    st = _client(tmp_path, roots).get("/api/settings/status").json()
    assert len(st["roots"]) == len(roots) and st["roots"][0]["found"] and st["roots"][0]["files"] > 0
    assert st["output"]["free_gb"] > 0


def test_first_start_takes_places_from_the_computer(tmp_path, monkeypatch):
    from forgehub_core import installed
    from forgehub_core.audio import local
    from forgehub_core.audio.programs import EngineError
    from forgehub_core.settings import Settings, SettingsStore

    assert not re.search(r"[A-Z]:\\\\", json.dumps(Settings().model_dump()))       # nobody's own folders
    s = SettingsStore(tmp_path / "a").settings
    assert (s.tela_exe, s.ace_exe, s.voice_exe, s.llm_services) == ("", "", "", []) and s.model_roots == [str(tmp_path / "models")]
    with pytest.raises(EngineError, match="missing:audio_python"):
        local.worker(s, "separate", "a.wav")

    def put(p, text="x"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p
    ace, cli = put(tmp_path / "Ace" / f"acemusic{installed.EXE}"), put(tmp_path / "Voice" / "resources" / "cli" / f"voicestudio{installed.EXE}")
    monkeypatch.setattr(installed, "_program_dirs", lambda n: [tmp_path / ("Ace" if n == "ACE Music" else "Voice")])
    home, runtime = installed._voice_home(), tmp_path / "runtime"
    put(home / "runtime-location.json", json.dumps({"root": str(runtime)}))
    own = put(runtime / "project" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    heard = put(runtime / "models" / "models--x--faster-whisper-y" / "snapshots" / "1" / "model.bin").parent
    s = SettingsStore(tmp_path / "b").settings
    assert (s.ace_exe, s.voice_exe) == (str(ace), str(cli))
    assert local.find_python(s) == str(own) and local.whisper(s) == str(heard)
    cmd = local.worker(s, "separate", "a.wav", vocals="v.wav")
    assert "--model" not in cmd and cmd[cmd.index("--cache") + 1] == str(runtime / "models")

    other = put(tmp_path / "other.exe")                                            # chosen in VoiceStudio, then here
    put(home / "python-runtime-selection.json", json.dumps({"pythonPath": str(other)}))
    assert local.find_python(s) == str(other)
    s.audio_python = str(own)
    assert local.find_python(s) == str(own)


def _weights(path, **shapes):
    head = json.dumps({k.replace("__", "."): {"dtype": "F16", "shape": v, "data_offsets": [0, 0]} for k, v in shapes.items()}).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<Q", len(head)) + head)


def test_lists_hold_only_what_tela_can_use_and_plain_folders_work(tmp_path):
    a, heap = tmp_path / "a", tmp_path / "heap"
    _weights(a / "loras" / "nothing_in_the_name.safetensors", blocks__0__attn__lora_A__weight=[8, 5376])
    _weights(a / "loras" / "h3_named_but_qwen.safetensors", transformer_blocks__0__lora_A__weight=[8, 4096])
    _weights(a / "loras" / "ideo.safetensors", layers__0__lora_A__weight=[8, 4608])
    _weights(a / "loras" / "pi.safetensors", blocks__0__attn__lora_A__weight=[8, 5376], dwd_pixel_refiner__x=[1])
    _weights(a / "loras" / "codecopsd_x.safetensors", blocks__0__attn__lora_A__weight=[8, 5376])
    _weights(a / "text_encoders" / "umt5.safetensors", shared__weight=[256384, 4096])
    _weights(a / "text_encoders" / "q.safetensors", model__embed_tokens__weight=[151936, 5120], visual__x=[1])
    _weights(heap / "mine.safetensors", blocks__0__attn__lora_A__weight=[8, 5376])
    _weights(heap / "base.safetensors", token_refiner__x=[1])
    m = scan_models([str(a), str(heap)])
    assert {x["name"]: x["family"] for x in m["lora"]} == {"nothing_in_the_name.safetensors": "h3", "ideo.safetensors": "ideogram", "mine.safetensors": "h3",
                                                          "pi.safetensors": "dwd", "codecopsd_x.safetensors": "codecopsd"}
    assert [x["name"] for x in m["text_encoder"]] == ["q.safetensors"]
    assert [x["name"] for x in m["checkpoint"]] == ["base.safetensors"]


def test_a_model_says_what_it_is_for(tmp_path):
    for n in ("viggle_remake_swap", "minimax-h3-image-int4", "image_and_ref2va", "plain"):
        _weights(tmp_path / "diffusion_models" / f"{n}.safetensors", token_refiner__x=[1])
    assert {x["name"][:-12]: x["role"] for x in scan_models([str(tmp_path)])["checkpoint"]} == {
        "viggle_remake_swap": "remake", "minimax-h3-image-int4": "image", "image_and_ref2va": "video", "plain": "video"}


def test_tela_gets_the_folder_that_has_the_vaes(tmp_path):
    (tmp_path / "comfy" / "vae").mkdir(parents=True)
    (tmp_path / "comfy" / "vae" / tela.H3_VAE).touch()
    roots = ["own", str(tmp_path / "loras only"), str(tmp_path / "comfy")]
    assert tela.tela_env(roots)["COMFYUI_MODELS"] == roots[2]
    assert tela.tela_env(roots[:2])["COMFYUI_MODELS"] == roots[1]


def test_very_long_prompts_keep_their_parameters_in_a_side_file():
    from forgehub_core.engines.shot_render import spec_flags
    assert spec_flags(["tela", "render"], ["short", ""]) == []
    assert spec_flags(["tela", "render"], ["x" * 22000, ""]) == ["--metadata", "sidecar"]
    assert spec_flags(["tela", "--metadata", "none"], ["x" * 22000, ""]) == []
