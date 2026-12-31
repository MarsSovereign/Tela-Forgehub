"""Pictures: command lines, the work around a render, characters in prompts, the API."""
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from forgehub_core import characters as C
from forgehub_core.app import create_app
from forgehub_core.engines import image_ops as ops
from forgehub_core.engines.compile_image import image_size, missing_image_inputs, plan_image
from forgehub_core.engines.compile_video import Ctx
from forgehub_core.engines.params import ImageParams
from forgehub_core.engines.shot_render import NotReady
from forgehub_core.projects import ProjectStore
from forgehub_core.render_jobs import kind_of_ref
from forgehub_core.writer import ideogram

H3, IDEO = "h3_image_int8.safetensors", "Ideogram/ideogram_4.6_int8.safetensors"
CTX = Ctx(tela_exe="tela", resolve=lambda k, n: f"M:/{k}/{n}" if n else "")


def pic(path, size=(640, 480), color=(200, 60, 40)):
    rng = np.random.default_rng(1)
    a = np.clip(rng.normal(0, 12, (size[1], size[0], 3)) + np.array(color), 0, 255).astype(np.uint8)
    Image.fromarray(a).save(path)
    return str(path)


def plan(tmp_path, **params):
    return plan_image(params, absolute=str, ctx=CTX, tmp_dir=tmp_path / "tmp", out=str(tmp_path / "out.png"), not_ready=lambda m: NotReady(missing=m))


def after(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def test_h3_image_sizes_its_references_itself(tmp_path):
    a, model = pic(tmp_path / "a.png"), tmp_path / "h3_image.safetensors"
    model.write_bytes(b"x")
    ask = lambda ckpt, ref: after(plan(tmp_path, checkpoint=ckpt, prompt="x", ref_images=[ref])["command"], "--ref")  # noqa: E731
    ctx, name = CTX.resolve, str(model)
    CTX.resolve = lambda k, n: n if n == name else ctx(k, n)
    try:
        assert ask(name, a) == [a] and ask(name, f"{a}:0.5mp") == [f"{a}:0.5mp"]
        assert ask("h3_ref2va.safetensors", a) == [f"{a}:0.92mp"]             # not an image model: "as the output" would be far too large
    finally:
        CTX.resolve = ctx


def test_h3_text_to_image(tmp_path):
    c = plan(tmp_path, checkpoint=H3, prompt="a cat", aspect="16:9", megapixels="4mp", seed=7)["command"]
    assert after(c, "--size") == ["2560x1440"] and after(c, "--frames") == ["1"] and after(c, "--audio") == ["none"] and after(c, "--lora") == ["none"]
    assert not {"--spark", "--image-vae", "--steps", "--sampler", "--quant", "--crf"} & set(c)      # what is on auto is left to tela


def test_h3_references_and_repaint(tmp_path):
    a = pic(tmp_path / "a.png")
    c = plan(tmp_path, checkpoint=H3, prompt="x", ref_images=[a, a + ":match", a], image_vae="off")["command"]
    assert after(c, "--ref") == [f"{a}:0.5mp", f"{a}:match", f"{a}:0.5mp"] and after(c, "--image-vae") == ["off"]
    c = plan(tmp_path, checkpoint=H3, prompt="x", image_submode="inpaint", canvas_path=a, mask_path=a, mask_grow=4, aspect="source", denoise=.6)["command"]
    assert after(c, "--canvas") == [a] and after(c, "--mask") == [f"{a}:grow=4"] and after(c, "--denoise") == ["0.6"] and after(c, "--size") == ["640x480"]


def test_the_shape_of_the_source_at_another_size(tmp_path):
    a = pic(tmp_path / "a.png")                                   # 640x480
    size = lambda **k: after(plan(tmp_path, prompt="x", aspect="source", **k)["command"], "--size")      # noqa: E731
    assert size(checkpoint=H3, ref_images=[a]) == ["640x480"] and size(checkpoint=H3, ref_images=[a], megapixels="8mp") == ["640x480"]      # recipes from before mean the picture's own size
    assert size(checkpoint=H3, ref_images=[a], source_mp="4mp") == ["2368x1760"]
    assert size(checkpoint=H3, image_submode="inpaint", canvas_path=a, mask_path=a, source_mp="1mp") == ["1184x896"]
    assert size(checkpoint=IDEO, ref_images=[a], source_mp="4mp") == []                                            # an edit keeps its picture's size
    assert size(checkpoint=IDEO, ref_images=[a], source_mp="16mp", snapback="off") == ["4096x3072"]
    assert size(checkpoint=H3, source_mp="4mp") == []
    from forgehub_core.engines.compile_image import sized_as
    assert sized_as(1024, 576, "4mp") == "2720x1536" and sized_as(4000, 500, "16mp") == "6144x768"


def test_ideogram(tmp_path):
    a = pic(tmp_path / "a.png")
    c = plan(tmp_path, checkpoint=IDEO, prompt="x", cfg=4, prompt_neg="bad", text_encoder="qwen32b", text_encoder_8b="qwen8b", megapixels="2mp", aspect="1:1")["command"]
    assert after(c, "--size") == ["1440x1440"] and after(c, "--text-encoder") == ["M:/text_encoder/qwen8b"] and not {"--cfg", "--prompt-neg", "--frames", "--lora"} & set(c)
    assert "--size" not in plan(tmp_path, checkpoint=IDEO, prompt="x", ref_images=[a])["command"]                # an edit keeps its picture's size
    c = plan(tmp_path, checkpoint=IDEO, prompt="x", ref_images=[a], snapback="off")["command"]
    assert after(c, "--snapback") == ["off"] and len(after(c, "--size")) == 1


def test_missing(tmp_path):
    def missing(**p):
        with pytest.raises(NotReady) as e:
            plan(tmp_path, **p)
        return e.value.missing
    assert missing() == ["checkpoint", "prompt"]
    assert missing(checkpoint=H3, prompt="x", image_submode="inpaint", facefix=True) == ["canvas_path", "mask_path"]
    assert missing(checkpoint=H3, image_submode="outpaint") == ["checkpoint", "outpaint"]
    assert missing(checkpoint=IDEO, prompt="x", image_submode="box") == ["box_edit"]


def test_outpaint_keeps_the_picture(tmp_path):
    src = pic(tmp_path / "a.png", (640, 640))
    p = plan(tmp_path, checkpoint=IDEO, image_submode="outpaint", outpaint={"src": src, "pad": {"r": 640}, "strength": .5}, prompt="a wall")
    c = p["command"]
    assert after(c, "--lora") == ["M:/lora/ideogram-4.6-dev-outpaint.safetensors:0.5"] and after(c, "--snapback") == ["off"]
    assert Path(p["temp_files"][0]).read_text().startswith(ops.OUTPAINT_PROMPT)
    canvas = after(c, "--ref")[0]
    w, h = Image.open(canvas).size
    assert after(c, "--size") == [f"{w}x{h}"] and w == 2 * h
    pic(tmp_path / "out.png", (w, h), (190, 70, 60))          # what the model made: a slightly different tone everywhere
    for f in p["post"]:
        f()
    a, b = np.asarray(Image.open(canvas), float), np.asarray(Image.open(tmp_path / "out.png"), float)
    assert np.abs(a[:, :w // 2 - 40] - b[:, :w // 2 - 40]).max() <= 1
    assert abs(b[:, w // 2 + 40:].mean((0, 1)) - a[:, :w // 2 - 40].mean((0, 1))).max() < 3


def test_box_edit_changes_only_the_box(tmp_path):
    src = pic(tmp_path / "a.png", (1200, 900))
    p = plan(tmp_path, checkpoint=IDEO, prompt="x", image_submode="box", box_edit={"src": src, "box": {"x": 300, "y": 200, "w": 300, "h": 300}}, ref_images=[src])
    refs = after(p["command"], "--ref")
    assert len(refs) == 1 and refs[0] != src
    pic(tmp_path / "out.png", Image.open(refs[0]).size, (30, 200, 60))
    for f in p["post"]:
        f()
    a, b = np.asarray(Image.open(src), int), np.asarray(Image.open(tmp_path / "out.png"), int)
    assert a.shape == b.shape and np.abs(a[:, 700:] - b[:, 700:]).max() == 0 and np.abs(a[380, 450] - b[380, 450]).max() > 20


def test_outline_edit_changes_only_what_is_outlined(tmp_path):
    src = pic(tmp_path / "a.png", (1200, 900))
    mask = np.zeros((900, 1200), np.uint8)
    mask[200:500, 300:420] = 255
    Image.fromarray(mask).save(tmp_path / "m.png")
    spec = {"src": src, "mask": str(tmp_path / "m.png"), "way": "outline"}
    p = plan(tmp_path, checkpoint=IDEO, prompt="x", image_submode="box", box_edit=spec, upscaler="seedvr2")
    piece = after(p["command"], "--ref")[0]
    w, h = Image.open(piece).size
    assert w % 32 == h % 32 == 0 and 1.7e6 < w * h < 2.3e6 and "--upscaler" not in p["command"]
    pic(tmp_path / "out.png", (w, h), (30, 200, 60))
    stitch, large, swap = p["post"]                          # enlarged after it is put back
    stitch()
    a, b = np.asarray(Image.open(src), int), np.asarray(Image.open(tmp_path / "out.png"), int)
    far = np.ones(mask.shape, bool)
    far[200 - 45:500 + 45, 300 - 45:420 + 45] = False
    assert a.shape == b.shape and (a[far] == b[far]).all() and np.abs(b[210:490, 310:410] - (30, 200, 60)).max() <= 15
    assert after(large, "--upscaler") and after(large, "-i") == [str(tmp_path / "out.png")] and swap[0] == "<replace>" and swap[1] == after(large, "-o")[0]
    assert missing_image_inputs(ImageParams(checkpoint=IDEO, prompt="x", image_submode="box", box_edit={**spec, "mask": ""})) == ["box_edit"]
    Image.fromarray(mask * 0).save(tmp_path / "m.png")
    with pytest.raises(ops.ImageOpError, match="mask_empty"):
        ops.outline_prepare(spec, str(tmp_path / "x"))


def test_the_outline_window_holds_the_part_and_keeps_its_proportions(tmp_path):
    for (w, h), (x0, y0, x1, y1) in {(1200, 900): (0, 0, 1200, 30), (700, 2000): (10, 5, 690, 1990), (500, 500): (490, 490, 500, 500), (1999, 1111): (900, 300, 1500, 1100)}.items():
        m = np.zeros((h, w), np.uint8)
        m[y0:y1, x0:x1] = 255
        Image.fromarray(m).save(tmp_path / "m.png")
        o = ops.outline_prepare({"src": pic(tmp_path / "a.png", (w, h)), "mask": str(tmp_path / "m.png")}, str(tmp_path / "x"))
        a, b, c, d = o["ctx"]
        tw, th = map(int, o["size"].split("x"))
        assert 0 <= a <= x0 and 0 <= b <= y0 and x1 <= c <= w and y1 <= d <= h
        assert abs((c - a) / (d - b) / (tw / th) - 1) < .03 or c - a == w or d - b == h


def test_layout_and_colour(tmp_path):
    s = ops.layout_prompt([{"x": 0, "y": 0, "w": 1, "h": .2, "text": "OPEN", "desc": "red neon"}, {"x": .7, "y": .5, "w": .3, "h": .5, "desc": "a dog"}, {"x": 0, "y": 0, "w": 1, "h": 1}])
    assert s.splitlines()[0].startswith('The words "OPEN" are written at the top') and "A dog. Placed low" in s and not any(ch.isdigit() for ch in s)
    a, b = pic(tmp_path / "a.png"), pic(tmp_path / "b.png", (320, 240), (20, 30, 200))
    ops.color_match(b, a)
    assert np.abs(np.asarray(Image.open(a), float).mean((0, 1)) - np.asarray(Image.open(b), float).mean((0, 1))).max() < 1.5


def test_sizes_match_the_webui():
    assert image_size("9:16", "4mp") == "1536x2720" and image_size("21:9", "16mp") == "6112x2624" and image_size("custom", "4mp", "500x500") == "512x512"


ANN = {"id": "1", "name": "Ann", "desc": "a tall woman in a red coat", "refs": ["a1.png", "a2.png"], "voice": "a.wav", "refmods": []}
MEI = {"id": "2", "name": "小美", "desc": "", "refs": ["m.png"], "voice": "", "refmods": [{"file": "mei", "strength": 1}]}


def test_characters_in_a_prompt():
    put = lambda text, items, **k: C.put_in(text, items, [ANN, MEI], kind=kind_of_ref, absolute=lambda f: f"P/{f}", **k)      # noqa: E731
    text, refs, mods = put("@小美走向@Ann。@Ann smiles. @Anna and ann@Ann2", ["own.png", "v.mp4"])
    assert refs == ["own.png", "v.mp4", "P/m.png", "P/a1.png", "P/a2.png", "P/a.wav"] and mods == [{"file": "mei", "strength": 1}]
    assert text.startswith("the character from <Picture 2>走向a tall woman in a red coat from <Picture 3> and <Picture 4>。the character from <Picture 3> smiles. @Anna and ann@Ann2")
    assert text.endswith("<Audio 1> is the voice-timbre reference for the character from <Picture 3>.")
    assert put("nobody", ["own.png"]) == ("nobody", ["own.png"], [])
    assert put("@Ann waves", [], style="text")[:2] == ("a tall woman in a red coat waves", [])
    assert "from the first image and the second image" in put("@Ann", [], style="ideogram")[0]
    assert C.rename("@Ann, @小美, @Anna", [{**ANN, "name": "Eve"}, MEI], {**ANN, "name": "Eve"}, "Ann") == "@Eve, @小美, @Anna"


def test_character_ops(tmp_path):
    store = ProjectStore(tmp_path / "p")
    pid = store.create("t").id
    cid = store.apply(pid, "add_character", {"name": "@Ann ", "refs": [f"{i}.png" for i in range(12)]})
    sid = store.apply(pid, "add_shot", {"name": "s", "params": {"prompt": "@Ann sits"}})
    store.apply(pid, "update_character", {"id": cid, "name": "Eve"})
    d = store.get(pid).data
    assert d["shots"][sid]["params"]["prompt"] == "@Eve sits" and len(d["characters"][0]["refs"]) == 8
    with pytest.raises(ValueError):
        store.apply(pid, "add_character", {"name": "Eve"})
    assert len(store.get(pid).data["characters"]) == 1


@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path / "data", "t")
    app.state.queue.pause(True)
    with TestClient(app, headers={"X-Forgehub-Token": "t"}) as c:
        yield c


def test_api(api, tmp_path):
    pid = api.post("/api/projects", json={"name": "x"}).json()["id"]
    url = f"/api/projects/{pid}"
    pic(tmp_path / "a.png")
    a = api.post(f"{url}/import", json={"paths": [str(tmp_path / "a.png")]}).json()[0]
    api.post(f"{url}/ops", json={"op": "add_character", "args": {"name": "Ann", "desc": "a woman", "refs": [a["file"]]}})
    r = api.post(f"{url}/images/render", json={"params": {"prompt": "x"}})
    assert r.status_code == 422 and r.json()["detail"]["missing"] == ["checkpoint"]
    c = api.post(f"{url}/images/command", json={"params": {"checkpoint": H3, "prompt": "@Ann reads"}}).json()["commands"][0]
    assert after(c, "--prompt") == ["a woman from <Picture 1> reads"] and after(c, "--ref")[0].endswith("a.png:0.92mp")
    jobs = api.post(f"{url}/images/render", json={"params": {"checkpoint": H3, "prompt": "@Ann reads", "batch_count": 3, "seed": 5, "batch_seed_mode": "increment"}}).json()
    assert [j["params"]["seed"] for j in jobs] == [5, 6, 7] and jobs[0]["params"]["prompt"] == "@Ann reads"      # what was asked is kept as asked
    # a shot that names someone becomes a reference shot
    sid = api.post(f"{url}/ops", json={"op": "add_shot", "args": {"name": "s", "params": {"prompt": "@Ann reads", "checkpoint": "h3.safetensors"}}}).json()["result"]
    c = api.post(f"{url}/shots/{sid}/command", json={}).json()["commands"][0]
    assert after(c, "--ref")[0].endswith("a.png") and "a woman from <Picture 1> reads" in after(c, "--prompt")[0]


def test_shelf(api, tmp_path):
    one, two = (api.post("/api/projects", json={"name": n}).json()["id"] for n in "ab")
    pic(tmp_path / "a.png")
    a = api.post(f"/api/projects/{one}/import", json={"paths": [str(tmp_path / "a.png")]}).json()[0]
    cid = api.post(f"/api/projects/{one}/ops", json={"op": "add_character", "args": {"name": "Ann", "desc": "old", "refs": [a["file"]]}}).json()["result"]
    kept = api.post(f"/api/projects/{one}/characters/{cid}/shelve").json()
    assert len(kept) == 1
    api.post(f"/api/projects/{two}/characters/take", json={"id": kept[0]["id"]})
    api.post(f"/api/projects/{one}/ops", json={"op": "update_character", "args": {"id": cid, "desc": "new"}})
    assert len(api.post(f"/api/projects/{one}/characters/{cid}/shelve").json()) == 1
    api.post(f"/api/projects/{two}/characters/take", json={"id": kept[0]["id"]})
    d = api.get(f"/api/projects/{two}").json()
    assert [c["desc"] for c in d["characters"]] == ["new"] and (Path(d["folder"]) / d["characters"][0]["refs"][0]).is_file()


def test_magic_prompt(monkeypatch, tmp_path):
    said = iter([{"aspect_ratio": "1:1", "high_level_description": "a cat", "compositional_deconstruction":
                 {"background": "b", "elements": [{"description": "cat", "type": "obj", "bbox": [1, 2]}]}},
                 {"target_canvas": "4:3", "instruction_caption": {"high_level_instruction": "h", "style_change_instructions": [{"type": "t", "description": "d", "x": 1}]}}])
    monkeypatch.setattr(ideogram, "_ask", lambda *_: next(said))
    assert json.loads(ideogram.magic_prompt("cat", [], "1024x1024")) == {"high_level_description": "a cat", "compositional_deconstruction": {"background": "b", "elements": [{"type": "obj", "desc": "cat"}]}}
    out = json.loads(ideogram.magic_prompt("cat", [pic(tmp_path / "a.png")], ""))["instruction_caption"]
    assert out["high_level_instruction"] == "h" and out["style_change_instructions"] == [{"type": "t", "desc": "d"}] and list(out) == list(ideogram.INSTRUCTION_KEYS)
    assert all("[SYSTEM]" not in ideogram._system(n) and len(ideogram._system(n)) > 9000 for n in ("image_to_image_v1", "text_to_image_v1"))


def test_the_writer_sees_what_the_image_model_gets(api, tmp_path, monkeypatch):
    """Of an edit the first picture is the part that is edited, whatever references there are; the red copy comes last."""
    from forgehub_core.writer import llm
    pid = api.post("/api/projects", json={"name": "x"}).json()["id"]
    pic(tmp_path / "a.png", (800, 600)), pic(tmp_path / "r.png", (300, 500), (20, 30, 200))
    Image.new("L", (800, 600), 0).save(tmp_path / "m.png")
    with Image.open(tmp_path / "m.png") as m:
        m.paste(255, (300, 200, 500, 400))
        m.save(tmp_path / "m.png")
    a, r, m = (str(tmp_path / x) for x in ("a.png", "r.png", "m.png"))
    asked = []

    class Said:
        ok, status_code = True, 200

        def __init__(self, text):
            self.text = text

        def json(self):
            return {"choices": [{"message": {"content": self.text}}]}
    answer = ["{}"]
    monkeypatch.setattr(llm, "_post_chat_completion", lambda url, headers, payload, timeout: asked.append(payload["messages"]) or Said(answer[0]))
    api.put("/api/settings", json={"llm_services": [{"id": "x", "name": "x", "base": "http://127.0.0.1:9", "key": "", "model": "m"}], "llm_default": "x"})
    seen = lambda: [c["type"] for c in asked[-1][1]["content"]] if isinstance(asked[-1][1]["content"], list) else []      # noqa: E731
    words = lambda: asked[-1][1]["content"][-1]["text"] if seen() else asked[-1][1]["content"]      # noqa: E731
    magic = lambda **p: api.post(f"/api/projects/{pid}/images/magic-prompt", json={"params": {"checkpoint": "ideogram.safetensors", "prompt": "a green coat", **p}})      # noqa: E731
    answer[0] = '{"instruction_caption": {"high_level_instruction": "h"}}'
    for spec in ({"way": "outline", "mask": m}, {"way": "box", "box": {"x": 300, "y": 200, "w": 200, "h": 200}}):
        q = magic(image_submode="box", box_edit={"src": a, **spec}, ref_images=[r])
        assert q.status_code == 200 and "instruction_caption" in q.json()["prompt"], q.text
        assert seen() == ["image_url"] * 3 + ["text"] and "image 2: 3:5" in words() and "image 3" not in words() and "copy of image 1" in words()
    assert magic(image_submode="box", box_edit={"src": a, "way": "outline"}).json()["detail"]["missing"] == ["box_edit"]
    answer[0] = "The street goes on to the left."
    assert magic(image_submode="outpaint", outpaint={"src": a, "pad": {"l": 200}}, prompt="").json()["prompt"] == answer[0]
    assert seen() == ["image_url", "text"]
    answer[0] = '{"compositional_deconstruction": {"background": "wall", "elements": []}}'
    boxes = [{"x": .1, "y": .2, "w": .5, "h": .25, "text": "OPEN", "desc": "red neon"}, {"x": 0, "y": .5, "w": .3, "h": .5, "desc": "a dog"}]
    made = magic(image_submode="layout", layout_boxes=boxes).json()["prompt"]
    assert "OPEN" not in made and '"OPEN"' in words()
    rows = json.loads(ops.with_layout(made, boxes))["compositional_deconstruction"]["elements"]
    assert rows == [{"type": "text", "bbox": [200, 100, 450, 600], "text": "OPEN", "desc": "red neon"}, {"type": "obj", "bbox": [500, 0, 1000, 300], "desc": "a dog"}]
    assert ops.with_layout("a shop", boxes).startswith("a shop\n\nThe words")
    edit = json.loads(ops.with_layout('{"instruction_caption": {"content_change_instructions": []}}', boxes))["instruction_caption"]["content_change_instructions"]
    assert [x["type"] for x in edit] == ["text_add", "object_add"]
    # H3-Image: the painted picture has no number, the references keep theirs
    answer[0] = "A green coat."
    q = api.post(f"/api/projects/{pid}/write/write", json={"mode": "image", "images": [r], "user_text": "x", "image_submode": "inpaint", "canvas": a, "mask": m})
    assert q.json()["prompt"] == answer[0] and seen().count("image_url") == 3
    api.post(f"/api/projects/{pid}/write/write", json={"mode": "image", "images": [r], "user_text": "x"})
    assert "<Subject 1>" in asked[-1][0]["content"] and "The target image shows" in asked[-1][0]["content"]


def test_refmod_and_picture_recipes(api, tmp_path):
    pid = api.post("/api/projects", json={"name": "x"}).json()["id"]
    (tmp_path / "m").mkdir()
    api.put("/api/settings", json={"model_roots": [str(tmp_path / "m")]})
    pic(tmp_path / "a.png")
    a = api.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp_path / "a.png")]}).json()[0]
    assert api.post(f"/api/projects/{pid}/refmod", json={"name": "x"}).status_code == 422
    r = api.post(f"/api/projects/{pid}/refmod", json={"name": "my: mod", "refs": [a["file"]], "concept": "object", "size": "match"})
    assert r.status_code == 200, r.text
    c = r.json()["command"]
    assert c[1] == "refmod" and after(c, "--ref")[0].endswith("a.png:match") and after(c, "--name") == ["my_ mod"] and "--retention" not in c
    rows = api.post("/api/recipes/fields", json={"name": "still", "params": {"image_submode": "box", "steps": 8, "ref_images": ["a"], "prompt": "x"}}).json()
    row = next(x for x in rows if x["name"] == "still")
    assert row["kind"] == "image" and row["fields"]["steps"] == 8 and not {"prompt", "ref_images", "image_submode"} & set(row["fields"])


def test_the_form_shows_the_size_that_comes_out(tmp_path):
    from forgehub_core.app import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(tmp_path / "data", "t"), headers={"X-Forgehub-Token": "t"}) as c:
        a = pic(tmp_path / "a.png")
        look = lambda **k: c.post("/api/look", json={"image": True, "checkpoint": H3, "aspect": "source", **k}).json()["size"]      # noqa: E731
        assert look(ref_images=[a], source_mp="4mp") == "2368x1760" and look(ref_images=[a]) == "640x480" and look(source_mp="4mp") == "" and look(aspect="1:1") == "2048x2048"
