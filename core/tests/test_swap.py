import json
from pathlib import Path

import pytest

from forgehub_core.engines.compile_video import Ctx, format_refs, is_video, parse_ref
from forgehub_core.engines.params import SwapParams
from forgehub_core.engines.swap import (clip_frames, missing_swap_inputs, prepare_swap, split_steps, swap_look, swap_prompt, swap_reminders, swap_size, swap_template)

INFO = {"width": 1080, "height": 1920, "duration": 10.0, "has_audio": True}


def P(**kw):
    return SwapParams(**{"checkpoint": "m.safetensors", "guide_video": "g.mp4", "role_image": "r.png", **kw})


def prep(tmp_path, info=INFO, **kw):
    return prepare_swap(P(**kw), probe=lambda f: info, ffmpeg="ffmpeg", tmp_dir=str(tmp_path), out=str(tmp_path / "o.mp4"))


def test_reference_size_tiers_reach_tela_as_an_area():
    ctx = Ctx(tela_exe="t", resolve=lambda k, n: n, probe=lambda f: {"width": 1024, "height": 2048})
    assert format_refs(["C:/a.png:512", "C:/a.png:1024:w0", "C:/a.png:match", "C:/a.png:max", "C:/a.png"], ctx) == \
        ["C:/a.png:0.5mp", "C:/a.png:2mp:w0", "C:/a.png:match", "C:/a.png:max", "C:/a.png"]
    small = Ctx(tela_exe="t", resolve=lambda k, n: n, probe=lambda f: {"width": 512, "height": 512})
    assert format_refs(["a.png:1024"], small) == ["a.png:0.25mp"]      # never enlarged
    assert parse_ref("C:/a.png:768")["path"] == "C:/a.png" and is_video("v.mp4:768")


def test_viggle_keeps_to_its_recipe():
    from forgehub_core.engines.swap import compile_swap
    ctx = Ctx(tela_exe="t", resolve=lambda k, n: n)
    p = P(swap_engine="viggle_swap", lora="x", steps=9, latent_upscaler="u", latent_upscaler_s1=2, latent_upscaler_s2=2, spectral="on", controlnet="c")
    c = compile_swap(p, ctx, "o.mp4", size="640x1152", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd
    assert not {"--latent-upscaler", "--spectral", "--controlnet", "--steps"} & set(c)
    assert c[c.index("--size") + 1] == "640x1152" and c[c.index("--lora") + 1] == "none"


def test_required_swap_inputs():
    assert missing_swap_inputs(SwapParams()) == ["checkpoint", "guide_video", "role_image"]
    assert missing_swap_inputs(P()) == []
    assert missing_swap_inputs(P(role_image="", refmods=["hero"])) == []


def test_clip_length_and_size_follow_the_guide():
    assert clip_frames(P(), INFO) == 124 and clip_frames(P(duration_mode="full"), INFO) == 240
    assert clip_frames(P(start_sec=8), INFO) == 48
    assert swap_size(P(), INFO) == "768x1344" and swap_size(P(aspect="1:1", mp="0.5"), INFO) == "736x736"


def test_guide_goes_onto_the_grid_and_back(tmp_path):
    r = prep(tmp_path, duration_mode="full")                           # 240 frames -> grid 243
    assert r.pre[1][r.pre[1].index("-frames:v") + 1] == "243"
    assert r.post[0][r.post[0].index("-frames:v") + 1] == "240"
    assert r.post[-1][0] == "<replace>" and r.post[-1][2] == r.source_clip
    assert len(prep(tmp_path).post) == 1                              # 124 is on the grid: nothing to trim
    blur = prep(tmp_path, blur_mode="head_only").pre[1]
    assert "avgblur=26" in blur[blur.index("-vf") + 1]


def test_sound_choice(tmp_path):
    silent = INFO | {"has_audio": False}
    assert prep(tmp_path).audio == "forced" and prep(tmp_path, info=silent).audio == "generate"
    assert prep(tmp_path, info=silent, audio_mode="forced").audio == "forced"      # the user's choice stays, with a reminder
    for f in ("g.mp4", "r.png"):
        (tmp_path / f).write_bytes(b"x")
    p = P(audio_mode="forced", guide_video=str(tmp_path / "g.mp4"), role_image=str(tmp_path / "r.png"))
    assert [n["code"] for n in swap_reminders(p, lambda f: silent)] == ["sound_silent"]
    late = p.model_copy(update={"start_sec": 12})
    assert "start_past_end" in [n["code"] for n in swap_reminders(late, lambda f: INFO)]


REF = json.loads((Path(__file__).parent / "swap_prompt_ref.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(REF))
def test_prompt_is_the_webuis_word_for_word(name):
    c = REF[name]
    assert swap_prompt(SwapParams(**c["params"]), c["keep_audio"]) == c["prompt"]


def test_a_pasted_finished_prompt_is_unwrapped():
    inner = "subject_definitions:\n<Subject 1> is (a) fox"
    wrapped = f"Replace the main person in <Video 1> with a single character ({inner}) from <Picture 1>, with the face"
    assert swap_prompt(P(custom_prompt=wrapped), True) == inner
    plain = "Replace the main person in <Video 1> with a single character (a fox) from <Picture 1>."
    assert swap_prompt(P(custom_prompt=plain), True) == plain


def test_second_pass_divides_the_steps_by_itself():
    from forgehub_core.engines.swap import compile_swap
    on = {"latent_upscaler": "u.safetensors"}
    assert split_steps(P(**on, steps=4)) == (3, 1) and split_steps(P(**on, steps=8, latent_upscaler_s2=3)) == (5, 3)
    assert split_steps(P(**on, lora="x_4step.safetensors")) == (3, 1) and split_steps(P(**on, lora="x_4step.safetensors", lora_enabled=False)) == (4, 2)
    assert missing_swap_inputs(P(**on, lora="style.safetensors")) == ["steps"]      # nobody can tell how many it takes
    assert missing_swap_inputs(P(**on, lora="style.safetensors", latent_upscaler_mode="refine")) == []
    c = compile_swap(P(**on, lora="x_4step.safetensors"), Ctx(tela_exe="t", resolve=lambda k, n: n), "o.mp4", size="640x1152", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd
    assert c[c.index("--steps") + 1] == "4" and ":3+1:" in c[c.index("--latent-upscaler") + 1]
    look = swap_look(P(**on, steps=4, upscaler="relayvsr-x4"), INFO)
    assert (look["first"], look["size"], look["final"], look["frames"], look["split"]) == ("384x672", "768x1344", "3072x5376", 124, (3, 1))


def test_structure_template_says_what_the_form_says():
    p = P(target_desc="man in white", role_desc="a robot", extra_ref_images=["a.png", "b.png"], extra_ref_roles=["outfit", "sunglasses"])
    text = swap_template(p, True)
    assert text.startswith("Replace the man in white in <Video 1> with a robot from <Picture 1> (incorporating outfit/accessories from <Picture 2>, sunglasses from <Picture 3>)")
    assert "<Audio 1>" in swap_template(p.model_copy(update={"prompt_style": "h3_6section"}), True)
    assert "pedestrians" in swap_template(P(swap_engine="viggle_edit"), True)


# ---- several people ------------------------------------------------------------------------------------------------
TWO = {"checkpoint": "m", "guide_video": "g.mp4", "role_image": "a.png", "role_desc": "a woman in red", "target_desc": "the man on the left", "extra_ref_images": ["hat.png"], "extra_ref_roles": ["outfit"],
       "swap_people": [{"who": "man on the right", "desc": "the boy beside her", "image": ""}, {"who": "dog", "desc": "", "image": "cat.png"}]}


def test_several_people_are_each_tied_to_a_picture():
    from forgehub_core.engines.swap_prompt import people, swap_images
    p = SwapParams(**TWO)
    assert swap_images(p) == ["a.png", "hat.png", "cat.png"] and [x["picture"] for x in people(p)] == [1, 1, 3]
    text = swap_prompt(p, True)
    for part in ("Replace three people", "the man on the left becomes the character (a woman in red) from <Picture 1>", "the man on the right becomes the character (the boy beside her) from <Picture 1>",
                 "the dog becomes the character from <Picture 3>", "<Picture 2> (outfit"):
        assert part in text, part
    six = swap_prompt(p.model_copy(update={"prompt_style": "h3_6section"}), True)
    for part in ("<Subject 3> is the character from <Picture 3>.", "<Subject 5> is the man on the right in <Video 1>, replaced by <Subject 2>.", "<Subject 7> is everything else",
                 "<Subject 4> by <Subject 1>, <Subject 5> by <Subject 2> and <Subject 6> by <Subject 3>", "fully_copy"):
        assert part in six, part
    assert "<Subject 8>" not in six and "Subject 7" not in swap_prompt(SwapParams(**{**TWO, "swap_people": [], "prompt_style": "h3_6section"}), True)


def test_several_people_with_viggle_are_described_not_ordered():
    text = swap_prompt(SwapParams(**{**TWO, "swap_engine": "viggle_swap"}), True)
    names = ["subject_definitions:", "summary:", "retention_analysis:", "detailed_description:", "overall_soundscape:", "non_diegetic_music:"]
    assert [x for x in text.splitlines() if x in names] == names
    for part in ("<Subject 2> replaces the man on the right in <Video 1>", "the man on the left becomes <Subject 1>, the man on the right becomes <Subject 2> and the dog becomes <Subject 3>",
                 "only the look of <Subject 1> and <Subject 2> is taken", "fully_preserved - the framing", "the same turns of the head", "clothing of the dog are completely replaced by <Subject 3>", "All three are replaced"):
        assert part in text, part
    assert "Replace" not in text and "<Subject 4>" not in text and "attribute_transfer" not in text
    bg = swap_prompt(SwapParams(**{**TWO, "swap_engine": "viggle_swap", "extra_ref_roles": ["bg"], "keep_bg": False}), False)
    assert "partially_preserved" in bg and "set in the setting shown in <Picture 2>" in bg


def test_a_painted_keyframe_is_pinned_and_told_of():
    from forgehub_core.engines.swap import compile_swap, swap_pins
    p = SwapParams(**{**TWO, "swap_engine": "viggle_swap", "extra_ref_images": ["hat.png", "key.png"], "extra_ref_roles": ["outfit", "keyframe:48"]})
    assert swap_pins(p) == "none,none,48,none" and swap_pins(p.model_copy(update={"pins": "0"})) == "0" and swap_pins(SwapParams(**TWO)) == ""
    c = compile_swap(p, Ctx(tela_exe="t", resolve=lambda k, n: n), "o.mp4", size="832x480", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd
    assert c[c.index("--pins") + 1] == "none,none,48,none" and c.count("--ref") == 5
    text = swap_prompt(p, True)
    for part in ("<Picture 3> is a frame of the target video, from [Shot 1] at window frame 48 (00:02.000).", "<Subject 1> is the character in <Picture 1> and <Picture 3>", "<Picture 2> shows the outfit"):
        assert part in text, part
    one = swap_prompt(P(swap_engine="viggle_swap", extra_ref_images=["key.png"], extra_ref_roles=["keyframe"]), True)      # with one person as well
    assert "<Picture 2> is a frame of the target video, from [Shot 1] at window frame 0 (00:00.000)" in one and "Replace" not in one
    assert "--pins" not in compile_swap(p.model_copy(update={"swap_engine": "ref2va"}), Ctx(tela_exe="t", resolve=lambda k, n: n), "o.mp4", size="832x480", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd


def test_person_and_place_without_words_of_the_users_own():
    p = P(swap_engine="viggle_edit", prompt_style="h3_6section", extra_ref_images=["road.png"], extra_ref_roles=["bg"], custom_prompt="", keep_bg=False, checkpoint="edit.safetensors")
    assert missing_swap_inputs(p) == [] and swap_prompt(p, True) == swap_template(p, True) and "<Subject 3> is the place shown in <Picture 2>" in swap_prompt(p, True)
    short = p.model_copy(update={"prompt_style": "concise"})
    assert swap_prompt(short, True) == swap_prompt(short.model_copy(update={"swap_engine": "viggle_swap"}), True) and "<Picture 2>" in swap_prompt(short, True)
    assert "custom_prompt" in missing_swap_inputs(P(swap_engine="viggle_edit", custom_prompt=""))


def test_a_frame_with_a_new_place_is_told_which_picture_is_which():
    from forgehub_core.engines import swap_still as ST
    one = ST.placed_prompt([("", "a cook", 2)], 3, "She smiles.")
    assert "<Subject 1> is the person in <Picture 1>; the complete appearance comes from <Picture 2>: a cook." in one and "<Picture 3> is the new location" in one and one.endswith("She smiles.")
    two = ST.placed_prompt([("the man", "", 2), ("the boy", "", 3)], 4)
    assert "<Subject 2> is the boy" in two and "from <Picture 2> and <Picture 3>" in two and "one person" not in two
    told = ST.placed_prompt([("", "", 2)], 3, new="a grey road.", old="bamboo, wooden floor.")
    assert "<Picture 3> is the new location: a grey road. " in told and "remains: no bamboo, no wooden floor. Do not" in told


def test_pins_that_hold_nothing_are_left_out():
    from forgehub_core.engines.swap import compile_swap
    p = P(swap_engine="viggle_edit", extra_ref_images=["bg.png"], extra_ref_roles=["bg"], pins="none, none")
    c = compile_swap(p, Ctx(tela_exe="t", resolve=lambda k, n: n), "o.mp4", size="832x480", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd
    assert "--pins" not in c and "--keyframe-until" not in c


def test_a_painted_frame_alone_takes_the_place_of_the_character():
    from forgehub_core.engines.swap import settle, swap_images, swap_pins
    p = settle(P(swap_engine="viggle_swap", role_image="", extra_ref_images=["hat.png", "key.png", "end.png"], extra_ref_roles=["outfit", "keyframe:0", "keyframe:40"]))
    assert swap_images(p) == ["key.png", "hat.png", "end.png"] and swap_pins(p) == "0,none,40" and not missing_swap_inputs(p)
    one = settle(P(swap_engine="viggle_swap", role_image="", extra_ref_images=["key.png"], extra_ref_roles=["keyframe"], target_desc="the woman"))
    assert swap_pins(one) == "0" and swap_prompt(one, True).startswith("Replace the woman in <Video 1>") and "turnaround" not in swap_prompt(one, True)
    assert "All one" not in swap_prompt(P(swap_engine="viggle_swap", extra_ref_images=["key.png"], extra_ref_roles=["keyframe"]), True)
    for same in (P(swap_engine="viggle_swap", extra_ref_images=["key.png"], extra_ref_roles=["keyframe"]), P(role_image="", extra_ref_images=["key.png"], extra_ref_roles=["keyframe"])):
        assert settle(same) is same


def test_the_people_to_replace_are_hatched():
    from PIL import Image
    from forgehub_core.engines import swap_still as ST
    assert ST.paint_size(576, 1024) == (1440, 2560) and all(x % 32 == 0 for x in ST.paint_size(832, 480))
    left, right = [[[.1, .1], [.4, .1], [.4, .9], [.1, .9]]], [[[.6, .1], [.9, .1], [.9, .9], [.6, .9]]]
    m = ST.marked(Image.new("RGB", (640, 400), "white"), [left, right])
    seen = lambda box: {c for _, c in m.crop(box).getcolors(1 << 16)}      # noqa: E731
    assert (235, 40, 40) in seen((64, 40, 256, 360)) and (255, 255, 255) in seen((64, 40, 256, 360)) and (35, 110, 235) in seen((384, 40, 576, 360))
    assert seen((270, 0, 370, 400)) == {(255, 255, 255)}                     # nobody there
    assert ST.cropped([[[.5, .5], [.25, .5]]], (200, 100), (100, 100)) == [[(.5, .5), (0, .5)]]          # the sides are cut off
    text = ST.prompt(["", "a boy."], "The red-marked person laughs.")
    assert "red contour in <Picture 1>; its complete appearance comes from <Picture 2>." in text and "comes from <Picture 3> (a boy)." in text and "green" not in text and text.endswith("laughs.")
    alone = ST.prompt([""], "She smiles.", marks=False)
    assert "hatching" not in alone and "comes from <Picture 2>." in alone and alone.endswith("She smiles.")
    assert ST.prompt([""], marks=False, who=[""]) == ST.prompt([""], marks=False)
    two = ST.prompt(["", "the boy"], marks=False, who=["the man on the left", "the dog."])
    assert "<Subject 1> is the man on the left in <Picture 1>; its complete appearance comes from <Picture 2>." in two and "<Subject 2> is the dog in <Picture 1>; its complete appearance comes from <Picture 3> (the boy)." in two
    assert "lora" not in ST.settings({}, "h3.safetensors", "") and ST.settings({"steps": 30}, "h3.safetensors", "x")["steps"] == 6


def test_several_people_need_to_be_told_apart():
    p = SwapParams(**{**TWO, "target_desc": "", "swap_people": [{"who": " ", "desc": "", "image": ""}]})
    assert {"target_desc", "swap_people"} <= set(missing_swap_inputs(p))
    assert not {"target_desc", "swap_people"} & set(missing_swap_inputs(p.model_copy(update={"custom_prompt": "mine"})))


def test_looking_who_is_there(monkeypatch, tmp_path):
    from forgehub_core.writer import claude_code, people as W
    from forgehub_core.writer import llm
    monkeypatch.setattr(W.L, "use", lambda scene: type("U", (), {"cfg": {"llm_api_base": "http://127.0.0.1:1", "llm_model": "m"}, "system": staticmethod(lambda a, b: a)}))
    monkeypatch.setattr(W.L, "_image_to_data_uri", lambda *a, **k: "data:,")
    monkeypatch.setattr(W.L, "_video_frames_to_data_uri", lambda *a, **k: "data:,")
    monkeypatch.setattr(W.L, "_file", lambda x: x)
    said = ['Here: {"new": [{"picture": 2, "desc": "b"}, {"picture": 1, "desc": "a"}, {"picture": 9, "desc": "c"}], "old": ["man in blue", ""], "char_type": "robot"}', "no idea"]
    monkeypatch.setattr(W.L, "_post_chat_completion", lambda *a, **k: claude_code._response(200, {"choices": [{"message": {"content": said.pop(0)}}]}))
    r = W.look(W.PeopleReq(images=["1.png", "2.png"], guide_video="g.mp4"))
    assert [(x["picture"], x["desc"]) for x in r["new"]] == [(1, "a"), (2, "b"), (2, "c")] and r["old"] == ["man in blue"] and r["char_type"] == "realistic"
    with pytest.raises(llm.HTTPException):
        W.look(W.PeopleReq(images=["1.png"], guide_video="g.mp4"))


def test_a_swap_goes_in_windows_when_asked():
    from forgehub_core.engines.swap import compile_swap
    ctx = Ctx(tela_exe="t", resolve=lambda k, n: n)
    go = lambda **k: compile_swap(P(**k), ctx, "o.mp4", size="640x1152", guide="g.mp4", audio="forced", prompt_file="p.txt").cmd      # noqa: E731
    for engine in ("ref2va", "viggle_swap", "viggle_edit"):
        one, many = go(swap_engine=engine), go(swap_engine=engine, window_mode="manual", window_frames=141, window_overlap=39)
        assert one.count("--window-frames") == 1 and one[one.index("--window-frames") + 1] == "532" and "--window-overlap" not in one
        assert many.count("--window-frames") == 1 and many[many.index("--window-frames") + 1] == "141" and many[many.index("--window-overlap") + 1] == "39"
    long = {**INFO, "duration": 60.0}
    look = lambda **k: [x["code"] for x in swap_reminders(P(guide_video=__file__, role_image=__file__, duration_mode="full", **k), lambda f: long)]      # noqa: E731
    assert look() == ["too_long"] and look(window_mode="manual") == []


def test_new_character_and_new_place_are_told_in_six_sections():
    from forgehub_core.engines.swap_prompt import both
    p = P(swap_engine="viggle_edit", prompt_style="h3_6section", extra_ref_images=["hat.png", "road.png", "key.png"], extra_ref_roles=["outfit", "bg", "keyframe:48"], target_desc="blue-haired woman", role_desc="a cook")
    text = swap_template(p, True)
    assert [x.split(":")[0] for x in text.split("\n\n")] == ["subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape", "non_diegetic_music"]
    for part in ("the place shown in <Picture 3>", "the blue-haired woman", "a cook, as in <Picture 1>", "At 00:02.000 the scene matches <Picture 4>", "<Subject 2>: replaced"):
        assert part in text, part
    seen = both(p, True, {"style": "an illustrated animation", "place_new": "a road.", "shots": [{"from": 0, "to": 1.5, "action": "<Subject 1> turns."}, {"from": "x"}, "junk"]})
    assert "From 00:00.000 to 00:01.500, <Subject 1> turns." in seen and "<Picture 3>: a road." in seen and "The target video is an illustrated animation, set in" in seen
    assert "pedestrians" in swap_template(p.model_copy(update={"extra_ref_roles": ["outfit", "prop", "keyframe:48"]}), True)              # other edits stay as they were
    assert "pedestrians" in swap_template(p.model_copy(update={"extra_ref_roles": ["outfit", "outfit", "outfit"]}), True)
