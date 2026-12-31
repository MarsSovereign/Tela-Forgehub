from forgehub_core import hardware
from forgehub_core.recipes import RecipeStore, fields_from_webui
from test_core import _client, roots  # noqa: F401


def shot(c, **params):
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/ops", json={"op": "add_shot", "args": {"name": "s", "params": params}}).json()
    return pid, r["result"]


def test_defaults_cover_video_swap_and_upscale(tmp_path, roots):
    d = _client(tmp_path, roots).get("/api/defaults").json()
    assert d["video"]["checkpoint"] == "" and d["video"]["lora"] == "none" and d["video"]["spark_mode"] == "on"
    assert d["swap"]["swap_engine"] == "ref2va" and d["upscale"]["upscaler"] == "relayvsr"


def test_upload_lands_in_media_and_never_escapes(tmp_path, roots):
    c = _client(tmp_path, roots)
    pid, _ = shot(c)
    a = c.post(f"/api/projects/{pid}/upload", params={"name": "../../face.png"}, content=b"img").json()
    b = c.post(f"/api/projects/{pid}/upload", params={"name": "face.png"}, content=b"img2").json()
    assert (a["file"], b["file"]) == ("media/face.png", "media/face_2.png")
    assert c.post(f"/api/projects/{pid}/upload", params={"name": "x.exe"}, content=b"x").status_code == 400


def test_show_command_has_the_prompt_and_leaves_no_files(tmp_path, roots):
    c = _client(tmp_path, roots)
    pid, sid = shot(c, prompt="a red fox", checkpoint="H3/ckpt.safetensors")
    cmds = c.post(f"/api/projects/{pid}/shots/{sid}/command", json={}).json()["commands"]
    assert cmds[0][cmds[0].index("--prompt") + 1] == "a red fox"
    assert not list((tmp_path / "data" / "tmp").glob("*"))
    pid, sid = shot(c, prompt="x")
    assert c.post(f"/api/projects/{pid}/shots/{sid}/command", json={}).json()["detail"]["missing"] == ["checkpoint"]


def test_webui_recipe_fields_keep_choices_and_drop_auto():
    f = fields_from_webui({"params": {"checkpoint": "m.safetensors", "lora": "auto", "knots": "1,0.5,0", "prompt": "no", "seed": 5, "cfg": 1,
                                      "text_encoder": "auto", "latent_upscaler": "lms_v01", "latent_upscaler_s1": 2, "latent_upscaler_s2": 2}})
    assert f["checkpoint"] == "m.safetensors" and f["lora"] == "none" and f["text_encoder"] == ""
    assert f["scheduler_preset"] == "custom" and f["latent_upscaler"] == "h3_upscaler_lms_v0.1.safetensors" and f["latent_upscaler_s2"] == 2
    assert "prompt" not in f and "seed" not in f


def test_recipes_save_load_delete(tmp_path):
    s = RecipeStore(tmp_path / "r.json")
    s.save_fields("mine", {"checkpoint": "a", "steps": 8, "prompt": "p", "seed": 3})
    f = s.list()[0]["fields"]
    assert f["steps"] == 8 and "prompt" not in f and "seed" not in f
    s.delete("mine")
    assert s.list() == []


def test_hardware_readings():
    hardware.host()
    h = hardware.host()
    assert 0 <= h["cpu"] <= 100 and h["ram_used"] <= h["ram_total"]


def test_draft_scale_keeps_the_shape():
    from pathlib import Path
    from forgehub_core.engines.compile_video import Ctx
    from forgehub_core.engines.shot_render import plan_shot
    ctx = Ctx(tela_exe="t", resolve=lambda k, n: n)
    raw = {"prompt": "x", "checkpoint": "m", "aspect": "9:16", "mp": "0.7"}
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        r = plan_shot(raw, absolute=lambda f: f, ctx=ctx, ffmpeg="ffmpeg", tmp_dir=Path(d), out="o.mp4", scale=0.5)
    assert (r["params"]["width"], r["params"]["height"]) == (320, 576)
