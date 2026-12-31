"""Looks at one picture or video of a shot's material and says what it is, for its settings window."""
from __future__ import annotations

import re

import requests
from fastapi import HTTPException
from pydantic import BaseModel

from ..engines.compile_video import is_audio, is_video
from ..material import PICTURE, VIDEO
from . import llm as L

IMAGE_KEYS = ('"what": array of what the picture is good for as a reference, the most important first, from: ' + ", ".join(PICTURE) + ' ("person": a whole person; "face": only a face; "clothing": clothes without a person to go by; "scene": a place); '
              '"use": "storyboard" when the picture is a sheet of drawn or numbered panels, else ""; '
              '"desc": one English noun phrase of 12 to 40 words with the visible traits that single it out: for a person gender and age impression, hair, every piece of clothing with its color, accessories, body type; '
              'for a place its layout, materials and light; for an object shape, material, color and marks. No sentence, no tags like <Picture 1>, nothing that cannot be seen; "name": what it could be called, 1 to 4 words in {tongue}')
VIDEO_KEYS = ('"what": array of what the video shows most clearly, the most important first, from: ' + ", ".join(VIDEO) + ' ("motion": how people move, "camera": how the camera moves, "rhythm": cuts and pace); '
              '"use": "motion" when somebody\'s movement is the point of it, "camera" when the camera movement is, "structure" when it is a sequence of several shots; '
              '"desc": one English phrase of 12 to 40 words: the movement, the camera and the course of what happens, in order of time. No tags like <Video 1>; "name": what it could be called, 1 to 4 words in {tongue}')


class MaterialReq(BaseModel):
    file: str
    start: float = 0.0                         # the part of the video that is used
    seconds: float = 0.0                       # 0: to its end
    language: str = "Chinese"


def look(req: MaterialReq) -> dict:
    how = L.use("describe")
    cfg, model = how.cfg, (how.cfg.get("llm_model") or "").strip()
    if not L._llm_configured(cfg) or not model:
        raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
    path, video = L._file(req.file), is_video(req.file)
    if is_audio(req.file):
        raise HTTPException(400, "material_sound")
    if video:
        whole = float(L.ENV.probe(path).get("duration") or 0)
        a = max(0.0, min(req.start, whole))
        long = min(req.seconds or whole, whole - a)
        seen = L._video_frames_to_data_uri(path, [(a + x, x) for x in L._shot_frame_stamps(long)])
    else:
        seen = L._image_to_data_uri(path)
    keys = (VIDEO_KEYS if video else IMAGE_KEYS).replace("{tongue}", "English" if req.language == "English" else "Chinese")
    fixed = "Return STRICT JSON only, no markdown fences. Keys: " + keys
    system = ("The image is a grid of frames of one video, in order of time. It is a reference for a video that is going to be made. " if video else "The image is a reference for a video that is going to be made. ") + fixed
    try:
        r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=90, payload={
            "model": model, "temperature": .2, "max_tokens": 1500, "messages": [{"role": "system", "content": how.system(system, fixed)},
                                                                               {"role": "user", "content": [{"type": "text", "text": "What is it?"}, {"type": "image_url", "image_url": {"url": seen}}]}]})
    except requests.exceptions.Timeout as e:
        raise HTTPException(504, "看图识别超时，请重试。") from e
    except requests.RequestException as e:
        raise HTTPException(502, f"调用大模型接口失败：{e}") from e
    if not r.ok:
        raise L._vision_error(r, model)
    said = L._extract_llm_content(r.json())
    try:
        d = L._parse_llm_json(said)
        what = d.get("what") if isinstance(d.get("what"), list) else [d.get("what")]
    except Exception as e:                      # noqa: BLE001 - whatever a model answers instead of JSON
        raise HTTPException(502, f"模型没有按格式回答：{str(said)[:200]}") from e
    kinds, uses = (VIDEO, ("motion", "camera", "structure")) if video else (PICTURE, ("storyboard",))
    return {"what": [w for w in dict.fromkeys(map(str, what)) if w in kinds], "use": d.get("use") if d.get("use") in uses else "",
            "desc": re.sub(r"^(?:a|an|the)\s+(?=reference)", "", " ".join(str(d.get("desc") or "").split())).rstrip("."), "name": re.sub(r"[@＠<>\s]+", " ", str(d.get("name") or "")).strip()[:24]}
