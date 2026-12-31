"""What a render cannot do without, and what is offered for it."""
import pytest
from fastapi.testclient import TestClient

from forgehub_core import downloads as D
from forgehub_core.api_setup import fill, need
from forgehub_core.app import create_app
from forgehub_core.jobs import Job, JobQueue

BIG = 15 << 30


def lib(**kinds):
    return {k: [{"name": n, "size": BIG, **x} for n, x in v] for k, v in kinds.items()}


def lacks(m):
    return [x["id"] for x in need(m, True, True) if not x["ok"]]


REF = ("singularity_v1.3_int8.safetensors", {"family": "h3", "role": "video"})
VAES = [("minimax_h3_video_vae_int8.safetensors", {}), ("sub/minimax_h3_audio_vae_fp32.safetensors", {})]
TEXT = ("qwen_int8.safetensors", {"family": "qwen3vl"})


def test_any_file_of_a_kind_will_do():
    assert lacks({}) == ["model", "text", "video_vae", "audio_vae"]
    assert lacks(lib(checkpoint=[REF], text_encoder=[TEXT], vae=VAES)) == []
    small = lib(checkpoint=[REF], text_encoder=[(TEXT[0], TEXT[1] | {"size": 5 << 30})], vae=VAES)
    assert lacks(small) == ["text"] and lacks(small | {"plato_key": [{"name": "k"}]}) == []
    still = lib(checkpoint=[("h3_image.safetensors", {"family": "h3", "role": "image"})], text_encoder=[TEXT], vae=[("minimax_h3_image_vae.safetensors", {})])
    assert lacks(still) == []                                     # pictures only: nothing about video is asked for
    ideo = lib(checkpoint=[("ideogram.safetensors", {"family": "ideogram"})], text_encoder=[(TEXT[0], TEXT[1] | {"size": 5 << 30})])
    assert lacks(ideo) == []
    assert [x["id"] for x in need({}, False, False)][:2] == ["tela", "ffmpeg"]


def test_what_is_here_in_another_precision_is_not_offered_again():
    assert fill({}, "int4", []) == []
    assert fill({}, "int4", ["video"]) == ["qwen3vl_int4", "video_vae_int8", "audio_vae_fp32", "dit_fl2va_int4", "lora_pika_fl2va_6step"]
    m = lib(checkpoint=[REF], text_encoder=[TEXT], vae=VAES)
    assert fill(m, "int4", ["swap"]) == ["lora_pika_ref2va_6step"]                 # a main model is slow or poor without one
    m["lora"] = [{"name": "MinimaxH3/minimax_h3_ref2v_turbo_4step_v1.0.safetensors"}]
    assert fill(m, "int4", ["swap"]) == []                                        # any that fits will do
    assert fill(m, "nvfp4", ["video", "swap", "image"]) == ["image_vae_2d", "dit_fl2va_nvfp4", "lora_pika_fl2va_6step", "dit_image_nvfp4"]
    swap = lib(checkpoint=[("viggle_remake_swap_int8.safetensors", {"family": "h3", "role": "remake"})])
    got = fill(swap, "int8", ["swap", "remake"])
    assert "dit_viggle_remake_swap_int8" not in got and {"dit_viggle_remake_edit_int8", "dit_singularity_int8"} <= set(got)


def test_every_model_of_the_catalogue_has_its_place():
    ids = [i for _, _, x in D.SECTIONS for i in x]
    assert sorted(ids) == sorted(x["id"] for x in D.CATALOG)


def test_over_the_wire(tmp_path, monkeypatch):
    from forgehub_core import api_setup
    monkeypatch.setattr(api_setup.requests, "head", lambda *a, **k: (_ for _ in ()).throw(api_setup.requests.ConnectionError()))
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        got = c.get("/api/need").json()
        assert not got["ok"] and not next(x for x in got["items"] if x["id"] == "tela")["ok"]
        assert c.get("/api/settings").json()["setup_done"] is False
        assert c.get("/api/library").json()[0]["section"] == "text"
        pc = c.get("/api/setup/pc").json()
        assert pc["net"]["ok"] is False and pc["ram"]["ok"] is None and pc["disk"]["gb"] > 0


@pytest.mark.parametrize("exe", ["", "C:/nowhere/bin/tela.exe"])
def test_a_render_without_tela_says_so(tmp_path, exe):
    q = JobQueue(lambda *a: None, lambda job: None)
    job = q.submit(Job(kind="tela", title="x", params={}, command=[exe, "render"], env={}, output=str(tmp_path / "a.mp4")))
    for _ in range(300):
        if job.status in ("failed", "done"):
            break
        __import__("time").sleep(.02)
    assert job.status == "failed" and job.error.endswith("no_tela"), job.error
