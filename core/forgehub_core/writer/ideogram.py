"""Ideogram 4.6's own prompt writing (Magic Prompt) on the user's language model.

The system prompts are those Ideogram gives general models (skills/ideogram). A picture from words: a JSON caption of the whole picture.
With pictures: one edit instruction in JSON. The minified JSON is what Ideogram reads. Painting past the edges goes by a LoRA that
knows one plain sentence, so there the words stay plain.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from PIL import Image

from . import llm as L
from .split import first_object

HERE = Path(__file__).parent / "skills" / "ideogram"
EDIT_SHAPE = ('An instruction for editing pictures, the first of them being the one that is edited. Output raw JSON only: {"instruction_caption": {"high_level_instruction": "...", '
              '"content_change_instructions": [{"type": "...", "desc": "..."}], "content_that_stay_the_same": [...], "style_change_instructions": [...], '
              '"style_that_stay_the_same": [...]}}, the last three lists made of the same entries. In English; call the pictures image 1, image 2 and so on; say places in words, no coordinates.')
WHOLE_SHAPE = ('A full description of one picture, in English; text that is to be seen in the picture stays in its own language. Output raw JSON only: {"high_level_description": "...", '
               '"compositional_deconstruction": {"background": "...", "elements": [{"type": "obj", "desc": "..."}, {"type": "text", "text": "...", "desc": "..."}]}}')
PAST_EDGES = ("You write for an image model that continues a picture past its edges. You get the picture on its new, larger canvas: the solid gray areas are what it will paint. "
              "Say in one to three plain English sentences what appears in the gray areas and where (left, right, above, below): first what the user asks for, otherwise the natural "
              "continuation of the ground, the background and whatever the old edge cuts off. Do not describe the existing picture again and do not ask to change it. Do not mention "
              "gray. Output only the sentences: no JSON, no heading, no quotes around them.")
ELEMENT_KEYS = ('type', 'text', 'desc', 'color_palette')
INSTRUCTION_KEYS = ('high_level_instruction', 'content_change_instructions', 'content_that_stay_the_same', 'style_change_instructions', 'style_that_stay_the_same')


def ratio(w: int, h: int) -> str:
    if w > 6 * h:
        return "6:1"
    if h > 6 * w:
        return "1:6"
    d = math.gcd(w, h)
    return f"{w // d}:{h // d}"


def _system(name: str) -> str:
    return (HERE / f"{name}.txt").read_text(encoding="utf-8").split("[SYSTEM]\n", 1)[1].split("\n[USER]", 1)[0].strip()


def _desc(entry: Any) -> Any:
    """A general model sometimes calls "desc" by another name."""
    if isinstance(entry, dict) and "desc" not in entry:
        for alt in ("description", "details", "detail"):
            if alt in entry:
                return {**{k: v for k, v in entry.items() if k != alt}, "desc": entry[alt]}
    return entry


def _say(cfg: dict[str, Any], system: str, user: Any) -> str:
    if not L._llm_configured(cfg):
        raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写。")
    model = (cfg.get("llm_model") or "").strip()
    resp = L._post_chat_completion(
        L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=180,
        payload={"model": model, "temperature": 0.7, "top_p": 0.8, "max_tokens": 8192,
                 "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    if not resp.ok:
        raise L._vision_error(resp, model) if isinstance(user, list) else HTTPException(502, f"大模型接口返回错误：{resp.status_code} {resp.text[:300]}")
    return L._clean_model_output(L._extract_llm_content(resp.json()) or "")


def _ask(cfg: dict[str, Any], system: str, user: Any, need: str) -> dict[str, Any]:
    """The answer as an object that has `need` in it."""
    last = ""
    for _ in range(2):
        last = _say(cfg, system, user)
        if isinstance((data := first_object(last) or {}).get(need), dict):
            return data
    raise HTTPException(502, f"Magic Prompt 没有返回有效的 JSON：{last[:300]}")


def _picture(path: str) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": L._image_to_data_uri(Path(path))}}


def _shown(pictures: list[str], text: str) -> Any:
    return [*map(_picture, pictures), {"type": "text", "text": text}] if pictures else text


def past_edges(prompt: str, canvas: str) -> str:
    """What to say about the new areas of a picture on its larger canvas."""
    use = L.use("image")
    out = _say(use.cfg, use.system(PAST_EDGES, PAST_EDGES), _shown([canvas], f"The user's request: {prompt}" if prompt.strip() else "The user asks for nothing special."))
    if not out:
        raise HTTPException(502, "模型返回了空内容，请重试。")
    return out


def magic_prompt(prompt: str, images: list[str], size: str, *, marked: str = "", seen: str = "", boxes: list[str] | None = None) -> str:
    """images: what the model gets, in its order. marked: the picture that is worked on with red over the part that may change.
    seen: the picture that is painted over, when it is not among the images. boxes: what the program adds to the caption itself."""
    if not prompt.strip() and not boxes:
        raise HTTPException(400, "请先写几个词再扩写")
    use = L.use("image")
    notes = []
    if marked:
        notes.append(f"The last picture is {'a copy of image 1' if images and not seen else 'the picture being repainted'} with red over the only part that can change; everything outside the red stays as it is, "
                     "pixel by pixel. The copy is for your eyes only: the image model does not get it, so it has no number, and neither it nor the red is ever mentioned. Say in words which thing it is that changes.")
    if seen and images:
        notes.append("Right after the numbered pictures comes the picture that is painted over. It has no number either: call it the picture being repainted.")
    if boxes:
        notes.append("The program itself adds the following to your answer, so leave these things out of your lists. The one-sentence summary of the whole picture may name them. Do not call their places empty, blank or plain; just say nothing about them. Make what carries them large enough, such as a sign that spans the whole width of the words on it:\n" + "\n".join(f"- {b}" for b in boxes))
    more = "".join(f"\n\nNOTE: {n}" for n in notes)
    shown = [x for x in (seen, marked) if x]
    if images:
        ratios = []
        for i, path in enumerate(images, 1):
            with Image.open(path) as im:
                ratios.append(f"  image {i}: {ratio(*im.size)}")
        text = "REFERENCE IMAGE ASPECT RATIOS:\n{}\n\nUSER PROMPT:\n{}{}".format("\n".join(ratios), prompt, more)
        made = _ask(use.cfg, use.system(_system("image_to_image_v1"), EDIT_SHAPE), _shown([*images, *shown], text), "instruction_caption")["instruction_caption"]
        caption: dict[str, Any] = {"instruction_caption": {
            k: str(made.get(k) or prompt) if k == INSTRUCTION_KEYS[0] else
            [{"type": str(x.get("type") or "general_edits"), "desc": x["desc"]} for x in map(_desc, made.get(k) or []) if isinstance(x, dict) and x.get("desc")] for k in INSTRUCTION_KEYS}}
    else:
        m = re.fullmatch(r"(\d+)x(\d+)", size.lower())
        shape = ratio(int(m[1]), int(m[2])) if m else "auto"
        text = f"TARGET IMAGE ASPECT RATIO: {shape} (width:height).\nUser idea: {prompt or 'a picture that fits what the program adds'}{more}"
        if shown:
            text += "\n\nNOTE: Describe the whole picture as it is to be once the repainting is done."
        caption = _ask(use.cfg, use.system(_system("text_to_image_v1"), WHOLE_SHAPE), _shown(shown, text), "compositional_deconstruction")
        comp = caption["compositional_deconstruction"]
        rows = comp.get("elements") if isinstance(comp.get("elements"), list) else []
        caption = {**({"high_level_description": caption["high_level_description"]} if caption.get("high_level_description") else {}),
                   "compositional_deconstruction": {"background": str(comp.get("background") or ""),
                                                    "elements": [{k: e[k] for k in ELEMENT_KEYS if k in e} for e in map(_desc, rows) if isinstance(e, dict)]}}
    return json.dumps(caption, ensure_ascii=False, separators=(",", ":"))
