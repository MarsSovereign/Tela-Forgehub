"""The character sheet: layout and words against those of the node they were ported from, and the job made of them."""
import json
from pathlib import Path

import pytest
from PIL import Image

from forgehub_core import character_sheet as S
from forgehub_core.library import group_of
from test_cast import desk  # noqa: F401

REF = json.loads((Path(__file__).parent / "sheet_ref.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("i", range(len(REF)))
def test_words_and_size_are_those_of_the_original(i):
    r = REF[i]
    m = S.compile_sheet(r["sheet"], edge=16384)
    assert m["prompt"] == r["prompt"] and [m["width"], m["height"]] == r["size"]


def test_odd_settings_become_known_ones():
    s = S.clean({"views": ["hands", "nose", "face_front"], "style": "x", "body_height": "abc", "width": 99999, "refs": [{"file": ""}, {"file": "a", "role": "?"}], "part_prompts": None})
    assert s["views"] == ["face_front", "hands"] and s["style"] == "none" and s["body_height"] == 1120 and s["width"] == 6144 and s["refs"] == [{"file": "a", "role": "same_character"}]
    assert S.compile_sheet({"views": []})["panels"] == []


@pytest.mark.parametrize("edge", [4096, 6144])
def test_the_longest_side_stays_within_what_the_model_can_do(edge):
    for s in ({"views": list(S.VIEWS), "profile": "max_16mp"}, {"views": list(S.VIEWS), "body_height": 1792}, {"sizing": "manual", "width": 6144, "height": 1024}):
        m = S.compile_sheet(s, edge=edge)
        assert max(m["width"], m["height"]) <= edge and m["width"] % 32 == m["height"] % 32 == 0


def test_ideogram_gets_an_instruction_in_its_own_form():
    m = S.compile_sheet({"guide": True, "refs": [{"file": "a", "role": "clothing"}], "style": "photo"}, ideogram=True)
    c = json.loads(m["prompt"])["instruction_caption"]
    assert "<Picture" not in m["prompt"] and "Use image 3 for outfit." in c["content_change_instructions"][0]["desc"]
    assert "outfit" not in c["content_that_stay_the_same"][0]["desc"] and not c["style_that_stay_the_same"]
    for s in ({"moods": True}, {"views": list(S.PORTRAITS)}, {"views": ["hands"]}, {"views": list(S.VIEWS)}):
        assert json.loads(S.compile_sheet(s, ideogram=True)["prompt"])["instruction_caption"]["content_change_instructions"]


def test_preset_words_are_there_for_every_view_also_those_not_on_the_sheet():
    for ideogram in (False, True):
        m = S.compile_sheet({"views": ["face_front", "hands"], "hand_state": "bare", "part_prompts": {"hands": "red nails"}, "view_prompts": {"face_front": "mine"}}, ideogram=ideogram)
        assert set(S.VIEWS) <= set(m["defaults"]) and m["defaults"]["face_front"] != "mine"
        assert [x["id"] for x in m["says"]] == ["face_front", "hands"] and m["says"][0]["text"] == "mine" and "Bare hands. red nails" in m["says"][1]["text"]
        assert [x["id"] for x in S.compile_sheet({"moods": True}, ideogram=ideogram)["says"]] == list(S.MOODS) and len(S.compile_sheet({"views": list(S.PORTRAITS)}, ideogram=ideogram)["says"]) == 6


def test_every_view_has_a_figure(tmp_path):
    for s in ({"views": list(S.VIEWS)}, {"moods": True}, {"views": list(S.PORTRAITS)}):
        m = S.compile_sheet({**s, "body_height": 256})
        with Image.open(S.draw_guide(m, str(tmp_path / "g.png"))) as im:
            assert im.size == (m["width"], m["height"]) and im.convert("L").getextrema()[0] < 245
    assert set(S.FIGURES) == set(S.WIDE) == set(S.VIEWS) and set(S.MOOD_FIGURES) == set(S.MOODS)


def test_a_sheet_becomes_a_job(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    for n in ("a", "b"):
        import io
        b = io.BytesIO()
        Image.new("RGB", (64, 96), "red").save(b, "PNG")
        c.post(f"/api/projects/{pid}/upload?name={n}.png", content=b.getvalue())
    a, b = [x["file"] for x in c.get(f"/api/projects/{pid}").json()["assets"]][:2]
    url, params = f"/api/projects/{pid}/sheet/render", {"checkpoint": "ideogram_4.6.safetensors", "seed": 5, "batch_count": 2}
    assert c.post(url, json={"sheet": {"views": []}, "params": params}).json()["detail"]["missing"] == ["sheet_person", "sheet_views"]
    jobs = c.post(url, json={"sheet": {"guide": True, "refs": [{"file": b, "role": "clothing"}]}, "person": a, "params": params}).json()
    assert len(jobs) == 2 and group_of({"kind": "image", "label": "sheet"}) == "角色"
    job = app.state.queue.jobs[jobs[0]["id"]]
    refs = [job.command[i + 1] for i, x in enumerate(job.command) if x == "--ref"]
    assert len(refs) == 3 and "sheet_" in refs[1] and job.command[job.command.index("--snapback") + 1] == "off" and "--size" in job.command
    assert job.params["ref_images"] and len(job.params["ref_images"]) == 2 and job.params["sheet"]["person"] == a and job.meta["asset"]["label"] == "sheet"
    again = job.remake()
    assert Path([again.command[i + 1] for i, x in enumerate(again.command) if x == "--ref"][1]).is_file() and again.params["sheet"]["person"] == a
    assert c.post(f"/api/projects/{pid}/sheet/command", json={"sheet": {}, "person": a, "params": params}).json()["commands"][0][1] == "render"
    assert c.post("/api/sheet/preview", json={"sheet": {}}).json()["width"] == 2560 and "hands" in c.get("/api/sheet/figures").json()["figures"]


def test_columns_can_be_made_wider_and_narrower(tmp_path):
    plain, m = S.compile_sheet({}), S.compile_sheet({"widths": {"face_front": 1.8, "nose": 3, "body_left": "x"}})
    a, b = plain["columns"], m["columns"]
    assert [c["id"] for c in b] == ["face_front", *S.BODIES] and (m["width"], m["height"]) == (plain["width"], plain["height"])
    assert b[0]["w"] > a[0]["w"] * 1.3 and len({round(y["w"] / x["w"], 4) for x, y in zip(a[1:], b[1:])}) == 1 and abs(sum(c["w"] for c in b) - 1) < 1e-6
    assert "differ in width" in m["prompt"] and "differ in width" not in plain["prompt"]
    assert S.compile_sheet({"views": list(S.BODIES), "widths": {v: .7 for v in S.BODIES}})["prompt"] == S.compile_sheet({"views": list(S.BODIES)})["prompt"]     # all alike is as usual
    for views in (list(S.VIEWS), ["face_front", "face_left", "face_right", "hands", "feet", "body_front"], ["hands", "feet"]):
        n = S.compile_sheet({"views": views, "widths": {"face_front": 2, "feet": .5}})
        assert all(p["rect"][0] >= 0 and p["rect"][0] + p["rect"][2] <= 1.00001 for p in n["panels"])
        for i, p in enumerate(n["panels"]):
            for q in n["panels"][i + 1:]:
                (x, y, w, h), (x2, y2, w2, h2) = p["rect"], q["rect"]
                assert x + w <= x2 + 1e-5 or x2 + w2 <= x + 1e-5 or y + h <= y2 + 1e-5 or y2 + h2 <= y + 1e-5
    assert m["sheet"]["guide"] and "<Picture 2>" in m["prompt"] and "slimmer" in m["prompt"] and not plain["sheet"]["guide"] and "slimmer" not in plain["prompt"]
    i = S.compile_sheet({"widths": {"face_front": 1.8}}, ideogram=True)
    assert not i["sheet"]["guide"] and "slimmer" in i["prompt"] and "about 39% of the width" in i["prompt"]
    assert S.compile_sheet({"moods": True, "widths": {"face_front": 2}})["columns"] == []

    def figure(made):                                        # height and width of the first full figure in the layout picture
        with Image.open(S.draw_guide(made, str(tmp_path / "g.png"))) as im:
            x, _, w, _ = next(p["rect"] for p in made["panels"] if p["id"] == "body_front")
            box = im.convert("L").point(lambda v: 255 * (v < 240)).crop((int(x * im.width), 0, int((x + w) * im.width), im.height)).getbbox()
            return box[3] - box[1], box[2] - box[0]
    (tall, wide), (tall2, wide2) = figure(plain), figure(m)
    assert abs(tall - tall2) < 4 and wide2 < wide * .95
