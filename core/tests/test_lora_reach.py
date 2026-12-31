"""A LoRA at some steps, with several strengths, or on some blocks (tela 0.6.3)."""
import pytest

from forgehub_core.engines.compile_video import extra_loras, lora_blocks, lora_specs, lora_when
from forgehub_core.engines.params import ImageParams, VideoParams


def test_a_lora_without_limits_is_written_as_before():
    assert lora_specs("a", .8, "auto") == ["a:0.8"] and lora_specs("a", 1, "fold", when=[], blocks="") == ["a:1:fold"]
    assert lora_specs("a", 1, "auto", "m_int4.safetensors") == ["a:1:branch"]


def test_each_stretch_becomes_a_lora_of_its_own():
    when = [{"lo": .76, "hi": 1, "strength": .8}, {"lo": 0, "hi": .75, "strength": .3}]
    assert lora_specs("a", 1, "fold", when=when, blocks="0-41") == ["a:0.8:branch:sigma=0.76..1:blocks=0..41", "a:0.3:branch:sigma=0..0.75:blocks=0..41"]
    assert lora_specs("a", .5, "auto", when=[{"lo": 1, "hi": .4}]) == ["a:0.5:branch:sigma=0.4..1:blocks=0..49"]
    assert lora_specs("a", .5, "auto", when=[{"lo": 1, "hi": .4}], last=33) == ["a:0.5:branch:sigma=0.4..1:blocks=0..33"]
    assert lora_specs("a", 1, "auto", when=[{"lo": 0, "hi": 1, "strength": 0}]) == []
    assert lora_specs("a", 1, "auto", blocks="3") == ["a:1:blocks=3"] and lora_specs("a", 1, "ref", blocks="3") == ["a:1:branch:blocks=3"]


def test_odd_input():
    assert lora_when([{"lo": "x", "hi": 1}, None, {"hi": 1}]) == [] and lora_when(None) == []
    assert lora_blocks(" 0 - 4，7、9..12 ") == "0..4,7,9..12"
    with pytest.raises(ValueError, match="lora_blocks:abc"):
        lora_blocks("abc")
    with pytest.raises(ValueError, match="tela_old:0.6.3"):
        lora_specs("a", 1, "auto", blocks="1", version=(0, 6, 1))


def test_rows_keep_their_limits():
    p = VideoParams(extra_loras=[{"file": "b", "strength": .4, "when": [{"lo": 0, "hi": .5, "strength": .2}], "blocks": "1"}, {"file": "c"}])
    assert extra_loras(p, "") == [{"file": "b", "strength": .4, "mode": "auto", "when": [{"lo": 0, "hi": .5, "strength": .2}], "blocks": "1"}, {"file": "c", "strength": 1.0, "mode": "auto"}]
    assert ImageParams().lora_when == [] and ImageParams().lora_blocks == ""
