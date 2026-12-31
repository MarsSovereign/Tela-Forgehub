"""What is said about a shot's material becomes words of its prompt, and the material alone decides how a shot is generated."""
from types import SimpleNamespace as NS

from forgehub_core import material as M
from forgehub_core import routes as R
from forgehub_core.characters import put_in
from forgehub_core.engines.params import VideoParams
from forgehub_core.render_jobs import Renderer, kind_of_ref

PEOPLE = [{"id": "c1", "name": "小红", "desc": "a woman in a red coat", "refs": ["red.png"], "voice": "red.wav"}]


def cast(p: VideoParams, people=PEOPLE, loud=(), joined=False):
    """As the renderer does it, with files that do not have to exist."""
    r = Renderer.__new__(Renderer)
    r.media = lambda f: {"has_audio": f in loud}
    return Renderer.cast(r, NS(data={"characters": people}, abs=lambda f: f), joined)(p)


def shot(**kw):
    p = VideoParams(**{"prompt": "x", **kw})
    return p.model_copy(update={"video_submode": R.mode_of(p.model_dump() | {"_mode": "gen"})})


def test_a_name_becomes_the_files_tag():
    p = shot(prompt="@图1 lies on @椅子, not @图12. @小红 comes in.", ref_items=["chair.png", "walk.mp4", "coat.png"],
             material={"coat.png": {"name": "图1"}, "chair.png": {"name": "椅子"}})
    text = cast(p).prompt
    assert text.startswith("<Picture 2> lies on <Picture 1>, not @图12. a woman in a red coat from <Picture 3> comes in.")
    assert "subject_definitions" not in text                                     # nothing was said about them but their names
    assert cast(shot(prompt="plain")).prompt == "plain"


def test_the_sound_of_a_video_is_numbered_before_the_recordings():
    said = {"v.wav": {"name": "声音"}}
    p = shot(prompt="like @声音, @小红", ref_items=["v.wav", "a.mp4"], material=said)
    assert cast(p, loud=("a.mp4",)).prompt == "like <Audio 2>, a woman in a red coat from <Picture 1>\n<Audio 3> is the voice-timbre reference for the character from <Picture 1>."
    p = p.model_copy(update={"material": {**said, "a.mp4": {"sound": "off"}}})
    assert cast(p, loud=("a.mp4",)).prompt.startswith("like <Audio 1>,")


def test_what_is_said_goes_into_h3s_sections_and_the_text_stays():
    said = {"a.png": {"name": "女主", "what": ["person"], "desc": "a tall woman."}, "coat.png": {"what": ["clothing"], "owner": "a.png"},
            "s.png": {"what": ["style"]}, "cam.mp4": {"use": "camera"}, "v.wav": {"use": "voice", "owner": "a.png"}, "b.png": {"use": "storyboard"}}
    p = shot(prompt="@女主 走进屋里。", ref_items=["a.png", "coat.png", "s.png", "b.png", "cam.mp4", "v.wav"], material=said)
    text = cast(p).prompt
    for x in ("subject_definitions:\n<Subject 1> is a tall woman from <Picture 1>.\n", "<Subject 1> wears the outfit in <Picture 2>.", "<Picture 3> is the reference for the visual style.", "<Picture 4> is a storyboard",
              "<Video 1> is the reference for the camera movement.", "<Audio 1> is the voice-timbre reference for <Subject 1>.", "summary: [reference generation + audio reference]",
              "<Subject 1>: fully_preserved - its identity, face and build stays exactly the same; the clothing stays exactly the same", "<Audio 1>: reference"):
        assert x in text, (x, text)
    assert text.endswith("detailed_description: <Subject 1> 走进屋里。")
    off = cast(p.model_copy(update={"explain": False})).prompt
    assert off == "<Picture 1> 走进屋里。"
    own = cast(p.model_copy(update={"prompt": "subject_definitions:\n<Subject 1> is @女主.\ndetailed_description: x"})).prompt
    assert own == "subject_definitions:\n<Subject 1> is <Picture 1>.\ndetailed_description: x"      # its own sections: nothing is put in front


def test_how_much_is_kept():
    marker = lambda **k: M._kept({"m": {"what": ["person"], "keep": k}})      # noqa: E731
    assert marker()[0] == "fully_preserved" and marker(identity="low")[0] == "weak_reference" and marker(clothing="medium")[0] == "partially_preserved"
    assert "the pose is only a loose guide" in marker(pose="low")[1] and "background of the picture is kept" in marker(background="keep")[1]


def test_something_that_belongs_to_a_character_brings_them_along():
    said = {"coat.png": {"what": ["clothing"], "owner": "c1"}, "new.wav": {"use": "voice", "owner": "c1"}}
    p = shot(prompt="rain", ref_items=["coat.png", "new.wav"], material=said)
    got = cast(p)
    assert got.ref_items == ["coat.png", "new.wav", "red.png"]                    # their picture comes, their own voice makes room for the recording
    assert "a woman in a red coat from <Picture 2> wears the outfit in <Picture 1>." in got.prompt and "<Audio 1> is the voice-timbre reference for the character from <Picture 2>." in got.prompt
    raw = {"prompt": "rain", "material": said}
    assert "@小红" in M.said_names(raw, PEOPLE) and "@" not in M.said_names({**raw, "explain": False}, PEOPLE)


def test_frames_are_numbered_after_everything_else():
    said = {"f.png": {"name": "开头"}, "m.png": {"name": "中间"}, "l.png": {"name": "结尾"}}
    p = shot(prompt="@开头, @中间, @结尾, @小红", ref_items=["a.png"], first_frame="f.png", last_frame="l.png", mid_frames=[{"file": "m.png", "at": 2}], material=said)
    assert cast(p).prompt.startswith("<Picture 4>, <Picture 3>, <Picture 5>, a woman in a red coat from <Picture 2>")
    alone = shot(prompt="@中间", mid_frames=[{"file": "m.png", "at": 2}], material=said)
    assert cast(alone).prompt == "the picture at 2 s"                             # without references it is no picture of its own
    assert cast(p, joined=True).prompt.startswith("it, the picture at 2 s, <Picture 3>,")


def test_each_window_gets_the_words():
    p = shot(prompt="@女主 a\n||\n@女主 b", ref_items=["a.png"], material={"a.png": {"name": "女主", "what": ["person"]}}, window_mode="manual")
    text = cast(p).prompt
    assert text.count("subject_definitions:") == 2 and text.endswith("detailed_description: <Subject 1> b")


def test_a_clip_that_goes_on_takes_references():
    p = shot(prompt="@女主", ref_items=["a.png", "v.wav"], extend_clip="c.mp4", last_frame="l.png", material={"a.png": {"name": "女主"}, "l.png": {"name": "结尾"}, "c.mp4": {"name": "原片"}})
    assert p.video_submode == "extend"
    got = cast(p.model_copy(update={"prompt": "@女主 @结尾 @原片"}))
    assert got.prompt == "<Picture 1> <Picture 2> the clip this goes on from" and got.ref_items == ["a.png"]      # a voice does not go beside the sound that is held


def test_put_in_counts_the_sounds_of_videos():
    text, *_ = put_in("@小红", ["a.mp4"], PEOPLE, kind=kind_of_ref, absolute=str, sounds=1)
    assert "<Audio 2> is the voice" in text


def test_older_shots_keep_what_they_were_made_with():
    data = lambda p, over=None: {"version": 2, "defaults": {}, "scenes": [{"id": "s", "settings": {}}], "assets": [], "characters": [], "routes": [{"id": "r", "ids": ["a"], "loop": False, "overrides": {"a": {"params": over}} if over else {}}],      # noqa: E731
                                 "shots": {"a": {"id": "a", "scene": "s", "params": p, "takes": [{"id": "t", "sig": ""}]}}}
    one = data({"_mode": "standard", "ref_image": "a.png", "ref_items": ["b.png"], "first_frame": "c.png"})
    one["shots"]["a"]["takes"][0]["sig"] = R.signature(one["shots"]["a"]["params"])
    got = R.upgrade(one)
    p = got["shots"]["a"]["params"]
    assert p["ref_items"] == ["a.png"] and not p["ref_image"] and not p["first_frame"] and R.mode_of(p) == "multiref"
    assert got["shots"]["a"]["takes"][0]["sig"] == R.signature(p) and got["version"] == 3
    assert R.upgrade(got) is got
    two = R.upgrade(data({"_mode": "multiref", "ref_items": ["b.png"], "last_frame": "c.png"}, {"_mode": "fl2va"}))
    assert two["shots"]["a"]["params"]["last_frame"] == "" and two["routes"][0]["overrides"]["a"]["params"]["last_frame"] == "c.png"
    dub = R.upgrade(data({"_mode": "dub", "dub_video": "a.mp4", "ref_image": "x.png"}))["shots"]["a"]["params"]
    assert dub == {"_mode": "dub", "dub_video": "a.mp4", "ref_image": "x.png"}


def test_left_over_clips_do_not_change_what_is_generated():
    p = {"_mode": "gen", "canvas_path": "c.mp4", "dub_video": "d.mp4"}
    assert R.mode_of(p) == "standard" and R.mode_of({**p, "extend_clip": "e.mp4"}) == "extend" and R.mode_of({**p, "last_frame": "l.png"}) == "fl2va" and R.mode_of({**p, "_mode": "auto"}) == "dub"


def test_a_model_says_what_a_file_is(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException

    from forgehub_core.writer import llm as L
    from forgehub_core.writer import material_look as ML
    asked = []
    use = NS(cfg={"llm_model": "m", "llm_api_base": "http://x/v1"}, system=lambda a, b: a)
    monkeypatch.setattr(L, "use", lambda k: use)
    monkeypatch.setattr(L, "_llm_configured", lambda c: True)
    monkeypatch.setattr(L, "_file", lambda x: tmp_path / x)
    monkeypatch.setattr(L, "_image_to_data_uri", lambda p: "data:image")
    monkeypatch.setattr(L, "ENV", NS(probe=lambda p: {"duration": 10}))
    monkeypatch.setattr(L, "_video_frames_to_data_uri", lambda p, m: asked.append(m) or "data:frames")
    said = {"text": '{"what": ["clothing", "nonsense", "person"], "use": "motion", "desc": "A red coat.", "name": "@红 大衣"}'}
    monkeypatch.setattr(L, "_post_chat_completion", lambda *a, **k: NS(ok=True, json=lambda: {"choices": [{"message": {"content": said["text"]}}]}))
    assert ML.look(ML.MaterialReq(file="a.png")) == {"what": ["clothing", "person"], "use": "", "desc": "A red coat", "name": "红 大衣"}
    assert ML.look(ML.MaterialReq(file="a.mp4", start=4, seconds=2))["use"] == "motion"
    assert asked[0][0][0] >= 4 and asked[0][-1][0] <= 6                          # only the part that is used is looked at
    with pytest.raises(HTTPException):
        ML.look(ML.MaterialReq(file="a.wav"))
    said["text"] = "no idea"
    with pytest.raises(HTTPException):
        ML.look(ML.MaterialReq(file="a.png"))


def test_only_what_is_sent_gets_a_number():
    said = {"l.png": {"name": "结尾"}, "m.png": {"name": "中间"}}
    base = dict(prompt="@中间 @结尾", ref_items=["a.png"], last_frame="l.png", mid_frames=[{"file": "m.png", "at": 1}], material=said)
    r = Renderer.__new__(Renderer)
    r.media = lambda f: {}
    pr = NS(data={"characters": []}, abs=lambda f: f)
    assert Renderer.cast(r, pr, True)(shot(**base)).prompt == "the picture at 1 s <Picture 2>"                      # goes on from the shot before: it still ends on its picture
    assert Renderer.cast(r, pr, True, tail=True)(shot(**base)).prompt == "the picture at 1 s it"
    for how in ({"extend_soft": True}, {"extend_at": -22}, {"extend_at": 10}):
        assert cast(shot(**base, extend_clip="c.mp4", **how)).prompt == "it it", how
    assert cast(shot(**base, extend_clip="c.mp4")).prompt == "the picture at 1 s <Picture 2>"


def test_an_owner_who_is_gone_counts_for_nothing():
    text = cast(shot(prompt="x", ref_items=["a.png"], material={"a.png": {"what": ["person"], "owner": "gone"}})).prompt
    assert "<Subject 1> is the person from <Picture 1>." in text


def test_a_character_keeps_their_voice_when_nothing_is_explained():
    p = shot(prompt="@小红 says hi", ref_items=["v.wav"], material={"v.wav": {"use": "voice", "owner": "c1"}}, explain=False)
    assert "red.wav" in cast(p).ref_items and "red.wav" not in cast(p.model_copy(update={"explain": True})).ref_items


def test_a_version_is_up_to_date_when_an_owner_plays_no_part_in_the_words():
    from forgehub_core.characters import outdated
    people = [*PEOPLE, {"id": "c2", "name": "小明", "desc": "a man", "refs": ["m.png"]}]
    p, who, r = shot(prompt="@小明", ref_items=["c.mp4"], material={"c.mp4": {"use": "camera", "owner": "c1"}}), {}, Renderer.__new__(Renderer)
    r.media = lambda f: {}
    Renderer.cast(r, NS(data={"characters": people}, abs=lambda f: f), False, who)(p)
    assert not outdated(who, M.said_names(p.model_dump(), people), people)


def test_older_shots_that_left_the_projects_references_out_still_do():
    d = {"version": 2, "defaults": {"ref_items": ["logo.png"]}, "scenes": [{"id": "s", "settings": {}}], "assets": [], "characters": [], "shots": {}, "routes": [{"id": "r", "ids": ["a", "b", "c"], "loop": False, "overrides": {"c": {"params": {"_mode": "fl2va", "first_frame": "f.png"}}}}]}
    for sid, q in (("a", {"_mode": "standard", "ref_image": "a.png", "_shared": True}), ("b", {"_mode": "extend", "extend_clip": "e.mp4", "_shared": True}), ("c", {"ref_image": "a.png"})):
        d["shots"][sid] = {"id": sid, "scene": "s", "params": q, "takes": []}
    R.upgrade(d)
    refs = lambda sid: R.params_of(d, d["routes"][0], sid).get("ref_items") or []      # noqa: E731
    assert [refs(x) for x in "abc"] == [["a.png"], [], []] and R.params_of(d, d["routes"][0], "c")["_opens"]


def test_a_controlnet_without_a_file_is_no_controlnet(tmp_path):
    import pytest

    from forgehub_core.engines.compile_video import Ctx
    from forgehub_core.engines.shot_render import NotReady, check_shot
    ctx = Ctx(tela_exe="tela", resolve=lambda k, n: n, find=lambda k, h: "", preview="off", probe=lambda f: {}, vram_budget_gb=16, text_quant="auto", ram_flags=[], gpu_device=0, gpu_limit=0)
    raw = {"checkpoint": "m.safetensors", "prompt": "x", "controlnet": "net.safetensors"}
    assert check_shot(raw, absolute=str, ctx=ctx, confirmed=True).controlnet == "off"
    assert check_shot({**raw, "control_media": "pose.mp4"}, absolute=str, ctx=ctx, confirmed=True).controlnet == "net.safetensors"
    with pytest.raises(NotReady) as e:                                     # an edited clip has the switch on its page, and is told
        check_shot({**raw, "video_submode": "inpaint", "canvas_path": "c.mp4"}, absolute=str, ctx=ctx, confirmed=True)
    assert e.value.missing == ["control_media"]
