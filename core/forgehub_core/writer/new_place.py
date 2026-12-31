"""Looks at a clip, a character and a place, and writes the prompt that puts the character into the clip and the clip into the place (Viggle's edit model, or an ordinary one that only takes the movement)."""
from __future__ import annotations

from types import SimpleNamespace

import requests
from fastapi import HTTPException
from pydantic import BaseModel

from ..engines.swap_prompt import both, elsewhere, guided, new_place, role_text
from . import llm

LOOKS = 20               # moments of the clip that are looked at: movement has to be told with its times


def _seen(how, model: str, ask: str, content: list[dict]) -> dict:
    """What the model that sees answers to `ask`, as JSON."""
    cfg = how.cfg
    system = how.system("You watch video material and describe it for a video model.\n" + ask, ask)
    try:
        resp = llm._post_chat_completion(llm._llm_chat_url(cfg["llm_api_base"]), headers=llm._llm_headers(cfg.get("llm_api_key", "")), timeout=120, payload={
            "model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}], "temperature": 0.25, "max_tokens": 4000})
    except requests.exceptions.Timeout as e:
        raise HTTPException(504, "看片写词超时（120秒），请重试。") from e
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"调用大模型接口失败：{e}") from e
    if not resp.ok:
        raise llm._vision_error(resp, model)
    raw = llm._extract_llm_content(resp.json())
    try:
        seen = llm._parse_llm_json(raw)
    except Exception as e:
        raise HTTPException(502, "模型返回内容不是有效 JSON，请重试或更换视觉模型。") from e
    return seen if isinstance(seen, dict) else {}


def look(req, how) -> dict:
    cfg = how.cfg
    model = (cfg.get("llm_model") or "").strip()
    clip = llm._file(req.guide_video)
    whole = float(llm.ENV.probe(clip).get("duration") or 0)
    start = min(max(0.0, float(req.start or 0)), max(0.0, whole - .2)) if req.seconds else 0.0
    length = max(.2, min(float(req.seconds or whole), whole - start))
    at = [length * (i + .5) / LOOKS for i in range(LOOKS)]
    pics = [(req.role_image, "the new character")] + [(x, role_text(req.extra_ref_roles[i] if i < len(req.extra_ref_roles) else "")) for i, x in enumerate(req.extra_images[:6]) if x.strip()]
    content: list[dict] = []
    for i, (x, what) in enumerate(pics, 1):
        content += [{"type": "text", "text": f"<Picture {i}> ({what}):"}, {"type": "image_url", "image_url": {"url": llm._image_to_data_uri(llm._file(x), max_side=640)}}]
    content += [{"type": "text", "text": f"<Video 1>, {length:.1f} seconds long, {LOOKS} moments in order of time, each marked with its second t:"},
                {"type": "image_url", "image_url": {"url": llm._video_frames_to_data_uri(clip, [(start + x, x) for x in at])}}]
    if req.notes.strip():
        content.append({"type": "text", "text": f"Who is replaced: {req.notes.strip()}"})
    if req.swap_scene_note.strip():
        content.append({"type": "text", "text": f"Wishes of the user: {req.swap_scene_note.strip()}"})
    place = new_place(SimpleNamespace(role_image=req.role_image, extra_ref_images=req.extra_images, extra_ref_roles=req.extra_ref_roles))
    way = req.motion if req.swap_engine not in ("viggle_edit", "viggle_swap") else ""
    grey = way == "grey" and req.grey_only                             # what is watched is the grey video itself: it shows nobody and no place
    job = f" and the whole setting by the place of <Picture {place}>" if place else ""
    ask = (
        f"A video model will replace a person of <Video 1> by the character of <Picture 1>{job}.{' <Video 1> is a plain grey 3D body on black that only shows the movement.' if grey else ''} You supply what it has to know. Return STRICT JSON only, in English, with these keys:\n"
        '- "char_type": "realistic", "cartoon_3d" or "anime": how <Picture 1> is drawn\n'
        '- "is_turnaround": true only if <Picture 1> shows the same character several times\n'
        '- "style": a noun phrase of 5 to 12 words for how the finished video is rendered, going by <Picture 1>, such as "a semi-realistic illustrated character animation" or "a photorealistic live-action video"\n'
        '- "target_desc": at most 6 words, a noun phrase without a verb for the person of <Video 1> who is replaced, such as "woman with blue hair"\n'
        '- "look": 30 to 60 words, a noun phrase: face, hair, every piece of clothing with its colour, accessories and shoes of <Picture 1>\n'
        + (f'- "place_new": 25 to 50 words, a noun phrase: the place of <Picture {place}>, what the ground is, what stands left, right and behind, the sky and the light\n' if place else "")
        + ("" if grey else '- "place_old": 10 to 25 words, a noun phrase: ground, background and light of <Video 1>\n')
        + '- "shots": the movement of that person and of the camera from the first second to the last, without gaps, each entry one or two seconds long: '
        '[{"from": 0.0, "to": 1.2, "action": "<Subject 1> turns over the right shoulder towards the camera while one arm sweeps up; the camera moves in"}]. '
        "Seconds as marked in the pictures. Say <Subject 1> for the person. Tell which way the body faces, what the hands do, the expression, and whether the picture is a full body view, a close-up or a view of the legs. "
        "Never mention the clothes, the hair colour or the setting of <Video 1> here.")
    seen = _seen(how, model, ask, content)
    target = llm.re.sub(r"^(the|a|an)\s+", "", req.notes.strip() or str(seen.get("target_desc") or "").strip(), flags=llm.re.I)
    meta = {"char_type": seen["char_type"] if seen.get("char_type") in ("realistic", "cartoon_3d", "anime") else "realistic", "is_turnaround": seen.get("is_turnaround") is True, "target_desc": target}
    p = SimpleNamespace(role_image=req.role_image, extra_ref_images=req.extra_images, extra_ref_roles=req.extra_ref_roles, target_desc=target, role_desc=req.role_desc, swap_scene_note=req.swap_scene_note,
                        char_type=meta["char_type"], is_turnaround=meta["is_turnaround"], motion=way, motion_clip=req.motion_clip)
    return {"ok": True, "prompt": (both if req.swap_engine == "viggle_edit" else guided if way else elsewhere)(p, req.keep_audio, {**seen, "shots": seen.get("shots") if isinstance(seen.get("shots"), list) else []}), "meta": meta, "model": model}


class PlacesReq(BaseModel):
    guide_video: str = ""
    at: float = 0.0                    # the second of the clip that is painted
    images: list[str] = []             # the picture of the new place


def places(req: PlacesReq) -> dict:
    """The two places in words, for painting a frame: told only to take "the place of the picture", the picture model keeps the old one."""
    how = llm.use("describe")
    model = (how.cfg.get("llm_model") or "").strip()
    if not llm._llm_configured(how.cfg) or not model:
        raise HTTPException(400, "尚未配置能看图的大模型。请到『设置 · LLM』填写，或者自己写一句新场景和原场景。")
    if not req.guide_video.strip() or not req.images:
        raise HTTPException(400, "请先放入原视频和背景图。")
    content = [{"type": "text", "text": "The old picture:"}, {"type": "image_url", "image_url": {"url": llm._video_frames_to_data_uri(llm._file(req.guide_video), [(max(0.0, req.at), 0.0)])}},
               {"type": "text", "text": "The new place:"}, {"type": "image_url", "image_url": {"url": llm._image_to_data_uri(llm._file(req.images[0]), max_side=640)}}]
    ask = ("An image model will move the person of the old picture to the new place. Return STRICT JSON only, in English, with these keys:\n"
           '- "new": 25 to 45 words, a noun phrase for the new place: what the ground is and what lies on it, what stands left, right and behind, the sky, the light\n'
           '- "old": up to 8 things of the old picture that must be gone, 1 to 3 words each, separated by commas: floor, plants, walls, objects, lights, writing; '
           "nothing that the new place has as well, and nothing the person wears or holds")
    seen = _seen(how, model, ask, content)
    return {k: " ".join(str(seen.get(k) or "").split()).rstrip(".") for k in ("new", "old")}
