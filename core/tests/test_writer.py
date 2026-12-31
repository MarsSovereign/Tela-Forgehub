import json

import pytest

from forgehub_core.writer import claude_code, llm
from forgehub_core.writer.library import PromptLibrary
from test_core import _client, roots  # noqa: F401

GOOD = "integrated_multimodal_description: x\n\noverall_soundscape: y\n\nnon_diegetic_music:\nN/A"


@pytest.fixture
def ask(monkeypatch):
    """Replaces the model: records what it was sent, answers with the queued texts."""
    sent, answers = [], []

    def post(url, *, headers, payload, timeout):
        sent.append(payload)
        return claude_code._response(200, {"model": "m", "choices": [{"message": {"content": answers.pop(0)}}]})
    monkeypatch.setattr(llm, "_post_chat_completion", post)
    return sent, answers


def project(c, tmp_path):
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    f = c.post(f"/api/projects/{pid}/upload", params={"name": "a.png"}, content=b"\x89PNG").json()["file"]
    return pid, f


def test_polish_uses_the_official_guide_and_repairs_once(tmp_path, roots, ask):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, _ = project(c, tmp_path)
    answers += ["no sections", GOOD]
    r = c.post(f"/api/projects/{pid}/write/polish", json={"mode": "video_base", "raw_text": "a fox runs", "seconds": 5}).json()
    assert r["prompt"] == GOOD and len(sent) == 2 and r["h3_input_mode"] == "T2VA"
    system = sent[0]["messages"][0]["content"]
    assert "OFFICIAL SKILL CONTEXT" in system and "Studio" not in system.split("=== CURRENT TASK")[1]


def test_writing_from_references_sends_the_pictures(tmp_path, roots, ask):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, f = project(c, tmp_path)
    answers += ["x", "overall_soundscape: rain"]                      # half a prompt is handed over, with a word about it
    r = c.post(f"/api/projects/{pid}/write/write", json={"mode": "video_multiref", "images": [f + ":768"], "user_text": "she waves"}).json()
    assert r["h3_input_mode"] == "Ref2VA" and r["prompt"] == "overall_soundscape: rain" and r["h3_validation"]["ok"] is False
    kinds = [b["type"] for b in sent[0]["messages"][1]["content"]]
    assert kinds.count("image_url") == 1
    assert c.post(f"/api/projects/{pid}/write/write", json={"mode": "video_multiref", "images": ["media/gone.png"]}).status_code == 404


def test_an_answer_that_is_no_prompt_is_refused(tmp_path, roots, ask):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, _ = project(c, tmp_path)
    answers += ["Hi!", "Please provide\nthe instructions you would like me to follow."]
    r = c.post(f"/api/projects/{pid}/write/polish", json={"mode": "video_base", "raw_text": "a fox runs", "seconds": 5})
    assert r.status_code == 502 and r.json()["detail"] == "not_a_prompt:Please provide the instructions you would like me to follow." and len(sent) == 2


def test_describe_character(tmp_path, roots, ask):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, f = project(c, tmp_path)
    answers.append(json.dumps({"role_desc": "a tall knight", "char_type": "anime", "is_turnaround": False, "crop_warning": ""}))
    r = c.post(f"/api/projects/{pid}/write/describe", json={"role_image": f}).json()
    assert r["role_desc"] == "a tall knight" and r["char_type"] == "anime"


def test_models_of_claude_code(tmp_path, roots):
    assert "sonnet" in _client(tmp_path, roots).post("/api/llm/models", json={}).json()["models"]


def test_prompt_library(tmp_path):
    lib = PromptLibrary(tmp_path / "p.json")
    lib.save("one"); lib.save("two", "Zwei"); rows = lib.save("one", "Eins")
    assert [(r["text"], r["title"]) for r in rows] == [("one", "Eins"), ("two", "Zwei")]
    assert [r["text"] for r in lib.delete(rows[0]["id"])] == ["two"]


def test_viggle_edit_writes_six_sections_only_for_character_and_place(tmp_path, roots, ask, monkeypatch):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, f = project(c, tmp_path)
    url = f"/api/projects/{pid}/write"
    six = "\n\n".join(f"{k}:\nx" for k in ("subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape", "non_diegetic_music"))
    draft = {"mode": "viggle_edit", "raw_text": "she dances", "extra_ref_count": 1, "extra_ref_roles": ["bg"]}
    answers += ["Remove the dog.", six]
    assert c.post(f"{url}/polish", json={**draft, "prompt_style": "concise"}).json()["prompt"] == "Remove the dog."
    assert "concise English instruction" in sent[0]["messages"][0]["content"]
    assert c.post(f"{url}/polish", json={**draft, "prompt_style": "h3_6section"}).json()["prompt"].startswith("subject_definitions:")
    said = sent[1]["messages"][0]["content"]
    assert "Viggle Remake" in said and "place of <Picture 2>" in said and "Target duration" not in said

    seen = []
    monkeypatch.setattr(llm, "_image_to_data_uri", lambda *a, **k: "data:x")
    monkeypatch.setattr(llm, "_video_frames_to_data_uri", lambda path, moments: seen.append(moments) or "data:v")
    monkeypatch.setattr(llm.ENV, "probe", lambda path: {"duration": 20.0})
    watch = {"role_image": f, "guide_video": f, "extra_images": [f], "extra_ref_roles": ["bg"], "prompt_style": "h3_6section", "swap_engine": "viggle_edit", "seconds": 5, "start": 4}
    answers.append(json.dumps({"char_type": "anime", "is_turnaround": True, "target_desc": "the dancer", "look": "a cook", "place_new": "a road", "place_old": "a wood", "shots": [{"from": 0, "to": 1, "action": "<Subject 1> turns"}]}))
    r = c.post(f"{url}/watch", json=watch).json()
    assert r["meta"] == {"char_type": "anime", "is_turnaround": True, "target_desc": "dancer"} and "From 00:00.000 to 00:01.000, <Subject 1> turns." in r["prompt"]
    assert 4 < seen[0][0][0] < seen[0][-1][0] < 9 and seen[0][0][1] < .5                                       # the part that is used, counted from its start
    assert c.post(f"{url}/watch", json={**watch, "extra_images": [], "extra_ref_roles": []}).status_code == 400


def test_both_places_are_put_into_words_from_one_frame(tmp_path, roots, ask):
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("no ffmpeg")
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, _ = project(c, tmp_path)
    up = {}
    for name, extra in (("clip.mp4", ["-t", "1"]), ("bg.png", ["-frames:v", "1"])):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=96x160:r=24", *extra, str(tmp_path / name)], check=True)
        up[name] = c.post(f"/api/projects/{pid}/upload", params={"name": name}, content=(tmp_path / name).read_bytes()).json()["file"]
    answers += ['{"new": "a grey  road.", "old": "bamboo, wooden floor"}']
    r = c.post(f"/api/projects/{pid}/write/places", json={"guide_video": up["clip.mp4"], "at": .5, "images": [up["bg.png"]]})
    assert r.status_code == 200, r.text
    assert r.json() == {"new": "a grey road", "old": "bamboo, wooden floor"} and sum(x["type"] == "image_url" for x in sent[0]["messages"][1]["content"]) == 2
