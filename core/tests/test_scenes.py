import json

import pytest

from forgehub_core.settings import SettingsStore
from forgehub_core.writer import scenes
from forgehub_core.writer.scenes import SCENES, SkillRef
from test_core import _client, roots  # noqa: F401
from test_writer import GOOD, ask, project  # noqa: F401


def skill(tmp_path, name="noir", text="Write like PINEAPPLE. See references/light.md", **more):
    d = tmp_path / "shelf" / name
    (d / "references").mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: >\n  dark\n  films\n---\n{text}", encoding="utf-8")
    (d / "references/light.md").write_text("LOWKEY", encoding="utf-8")
    (d / "references/other.md").write_text("UNUSED", encoding="utf-8")
    return d


def test_one_service_of_before_becomes_the_first(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"llm_api_base": "https://api.x.com/v1", "llm_api_key": "k", "llm_model": "m"}), encoding="utf-8")
    store = SettingsStore(tmp_path)
    s = store.settings
    assert [x.model_dump() for x in s.llm_services] == [{"id": "first", "name": "api.x.com", "base": "https://api.x.com/v1", "key": "k", "model": "m"}] and s.llm_default == "first"
    store.update({"llm_services": [{"id": "b", "base": "http://localhost:1/v1", "model": "n"}], "llm_default": "b"})
    assert SettingsStore(tmp_path).settings.llm_services[0].id == "b"


def test_connection_own_default_and_deleted():
    raw = {"llm_services": [{"id": "a", "base": "A", "key": "1", "model": "ma"}, {"id": "b", "base": "B", "key": "2", "model": "mb"}], "llm_default": "b"}
    assert scenes.connection(raw)["llm_model"] == "mb"
    assert scenes.connection(raw, "a", "big") == {"llm_api_base": "A", "llm_api_key": "1", "llm_model": "big"}
    assert scenes.connection(raw, "gone")["llm_api_base"] == "B"


def test_look_at_files_folders_and_shelves(tmp_path):
    d = skill(tmp_path)
    x = scenes.look(str(d))
    assert (x["kind"], x["name"], x["about"]) == ("skill", "noir", "dark films")
    assert [(f["file"], f["first"]) for f in x["files"]] == [("SKILL.md", True), ("references/light.md", True), ("references/other.md", False)]
    skill(tmp_path, "comedy")
    assert [y["name"] for y in scenes.look(str(tmp_path / "shelf"))["skills"]] == ["comedy", "noir"]
    (tmp_path / "a.txt").write_bytes("中文".encode("gb18030"))
    assert scenes.look(str(tmp_path / "a.txt"))["chars"] == 2
    assert scenes.look(str(tmp_path / "gone"))["kind"] == "none"
    assert scenes.skill_text(SkillRef(path=str(d), files=["SKILL.md", "references/light.md"])).count("description") == 0


def test_a_scene_has_its_own_model_and_skills(tmp_path, roots, ask):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, _ = project(c, tmp_path)
    d = skill(tmp_path)
    ref = {"path": str(d), "files": ["SKILL.md", "references/light.md"]}
    write = lambda: c.post(f"/api/projects/{pid}/write/polish", json={"mode": "video_base", "raw_text": "a fox runs"})      # noqa: E731
    put = lambda **k: c.put("/api/settings", json={"llm_scenes": {"video": k}})      # noqa: E731

    put(model="opus", skills=[ref])
    answers.append(GOOD)
    assert write().status_code == 200
    system = sent[-1]["messages"][0]["content"]
    assert sent[-1]["model"] == "opus" and "OFFICIAL SKILL CONTEXT" in system and "PINEAPPLE" in system and "LOWKEY" in system and "UNUSED" not in system

    put(mode="replace", skills=[ref])
    answers.append("free form")
    n = len(sent)
    assert write().json()["prompt"] == "free form" and len(sent) == n + 1           # its form is not checked
    system = sent[-1]["messages"][0]["content"]
    assert sent[-1]["model"] == "sonnet" and "OFFICIAL" not in system and "integrated_multimodal" not in system and "PINEAPPLE" in system

    put(mode="replace", skills=[{**ref, "on": False}])                               # nothing to replace it with
    answers.append(GOOD)
    write()
    assert "OFFICIAL SKILL CONTEXT" in sent[-1]["messages"][0]["content"] and "PINEAPPLE" not in sent[-1]["messages"][0]["content"]

    (d / "SKILL.md").write_text("MANGO", encoding="utf-8")                           # read anew
    put(skills=[ref])
    answers.append(GOOD)
    write()
    assert "MANGO" in sent[-1]["messages"][0]["content"]

    (d / "SKILL.md").unlink()
    assert write().status_code == 400 and "SKILL.md" in write().json()["detail"]
    put(on=False)
    assert write().status_code == 400


@pytest.mark.parametrize("scene,call,answer,needs", [
    ("split", lambda c, p, f: c.post("/api/script/split", json={"script": "x"}), {"shots": [{"prompt": "p"}]}, '"shots"'),
    ("lyrics", lambda c, p, f: c.post("/api/audio/lyrics", json={"idea": "x"}), {"lyrics": "la"}, '"lyrics"'),
    ("describe", lambda c, p, f: c.post(f"/api/projects/{p}/write/describe", json={"role_image": f}), {"role_desc": "d"}, '"role_desc"'),
    ("image", lambda c, p, f: c.post(f"/api/projects/{p}/write/polish", json={"mode": "image", "raw_text": "x"}), "a cat", "ONE still image"),
    ("swap", lambda c, p, f: c.post(f"/api/projects/{p}/write/polish", json={"mode": "swap", "raw_text": "x", "prompt_style": "concise"}), "r", "<Video 1>"),
])
def test_replacing_keeps_what_the_program_reads(tmp_path, roots, ask, scene, call, answer, needs):
    sent, answers = ask
    c = _client(tmp_path, roots)
    pid, f = project(c, tmp_path)
    c.put("/api/settings", json={"llm_scenes": {scene: {"mode": "replace", "skills": [{"path": str(skill(tmp_path)), "files": ["SKILL.md"]}]}}})
    answers.append(answer if isinstance(answer, str) else json.dumps(answer))
    r = call(c, pid, f)
    assert r.status_code == 200, r.text
    assert "PINEAPPLE" in sent[-1]["messages"][0]["content"] and needs in sent[-1]["messages"][0]["content"]


def test_every_use_is_a_known_scene():
    import re
    from pathlib import Path
    root = Path(scenes.__file__).parents[1]
    text = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
    assert set(re.findall(r'scene="(\w+)"', text)) | set(re.findall(r'\buse\("(\w+)"\)', text)) | {"image", "swap", "video"} == set(SCENES)
