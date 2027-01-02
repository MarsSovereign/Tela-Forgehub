"""Recipes as files: out on one computer, in on another."""
import json

import pytest

from forgehub_core.recipes import RecipeStore, absent


@pytest.fixture
def store(tmp_path):
    return RecipeStore(tmp_path / "r.json")


FIELDS = {"checkpoint": "H3/base.safetensors", "lora": "a/six.safetensors", "lora2": "off.safetensors", "lora2_enabled": False,
          "extra_loras": [{"file": "x.safetensors"}, {"file": "y.safetensors", "enabled": False}], "text_encoder": r"D:\models\my_te.safetensors", "steps": 6, "prompt": "mine"}


def test_out_and_in(store, tmp_path):
    store.save_fields("快/六步", FIELDS)
    store.to_file("快/六步", tmp_path / "out.json")
    raw = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    f = raw["recipes"][0]["fields"]
    assert f["text_encoder"] == "my_te.safetensors" and "prompt" not in f
    here = {"other/base.safetensors", "a/six.safetensors"}
    assert store.take_in(raw, here) == ["快/六步 2"] and store.take_in(raw, here) == ["快/六步 3"]
    f = next(r for r in store.list() if r["name"] == "快/六步 2")["fields"]
    assert f["checkpoint"] == "other/base.safetensors" and f["steps"] == 6
    assert absent(f, here) == ["x.safetensors", "my_te.safetensors"]                    # what is switched off is not missed


def test_from_the_webui(store):
    assert store.take_in([{"name": "w", "params": {"checkpoint": "b.safetensors", "steps": 4}}], set()) == ["w"]
    assert store.list()[0]["fields"]["steps"] == 4


@pytest.mark.parametrize("raw", [{}, [], [1], {"a": 1}, {"recipes": [{"name": "x", "fields": {"steps": "many"}}]}])
def test_not_a_recipe(store, raw):
    with pytest.raises(ValueError):
        store.take_in(raw, set())
    assert store.list() == []


def test_starters_take_the_models_that_are_here():
    from forgehub_core import recipes as Q
    from forgehub_core.engines.compile_video import latent_split_sizes
    from forgehub_core.engines.params import SwapParams, VideoParams
    files = {x["filename"] for x in __import__("forgehub_core.downloads", fromlist=["CATALOG"]).CATALOG}
    assert all({*mains, lora} <= files for _, mains, lora in Q.STARTERS)                                   # whatever they name can be downloaded here
    text, refs, blurred, depth = Q.starters({"H3/minimax-h3-fl2va-int4.safetensors", "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "MinimaxH3/pika_h3_flex_fl2va_v1_bf16.safetensors"})
    assert text["fields"]["checkpoint"] == "minimax_h3_fl2va_pruned_int8_convrot.safetensors" and text["fields"]["lora"].startswith("MinimaxH3/")
    assert refs["fields"]["checkpoint"] == "minimax-h3-ref2va-int4.safetensors" and set(Q.absent(refs["fields"], set())) == {"minimax-h3-ref2va-int4.safetensors", "pika_h3_flex_ref2va_v1_bf16.safetensors"}
    p = VideoParams(**text["fields"])
    assert p.steps == 6 and len(p.knots.split(",")) == 7
    assert Q.DEPTH[3] in files and Q.DEPTH[3] in Q.absent(depth["fields"], set())
    assert SwapParams(**blurred["fields"]).motion == "swap" and {k: v for k, v in blurred["fields"].items() if k != "motion"} == {k: v for k, v in depth["fields"].items() if k != "motion"}
    q = SwapParams(**depth["fields"])
    assert (q.motion, q.steps, q.latent_upscaler_mode, q.latent_upscaler_steps, latent_split_sizes(q, "704x1280")[0]) == ("depth", 6, "refine", 2, "480x864")
