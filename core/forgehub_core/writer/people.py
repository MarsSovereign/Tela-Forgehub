"""Looks at the clip and the reference pictures: who is there, and who could take whose place."""
from __future__ import annotations

import json
import re

import requests
from fastapi import HTTPException
from pydantic import BaseModel

from . import llm as L

KEYS = ('"new": [{"picture": number of the picture, "desc": "..."}], one entry per DIFFERENT character in the pictures, in the order of the pictures and from left to right within one; '
        '"old": ["..."], one entry per person in the video whose face or body can be made out, from left to right as they stand when they are first seen; '
        '"place": 10 to 25 words, a noun phrase for the place of the SOURCE video: ground, background and light, nobody in it; "char_type": "realistic", "cartoon_3d" or "anime"; "is_turnaround": true only when a picture is a sheet with several views of ONE character.')
SYSTEM = ("You help fill in a form for replacing people in a video. First come numbered reference pictures of the NEW characters; one picture may show several different people. "
          "The last image is a grid of frames of the SOURCE video, in order of time. Return STRICT JSON only, no markdown fences. Keys: " + KEYS + "\n"
          'Each "desc": 15 to 35 English words with the visible traits: gender and age impression, hair, every piece of clothing with its color, accessories, body type. When a picture shows several '
          'people, begin with where this one stands in it ("the woman on the left, ..."). Each "old": a short English phrase without a leading article that singles this person out from the others '
          "by clothing, color and position. The same person in several frames, or in several views of a sheet, counts once.")


class PeopleReq(BaseModel):
    images: list[str] = []
    guide_video: str = ""


def look(req: PeopleReq) -> dict:
    how = L.use("describe")
    cfg, model = how.cfg, (how.cfg.get("llm_model") or "").strip()
    if not L._llm_configured(cfg) or not model:
        raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
    if not req.images or not req.guide_video.strip():
        raise HTTPException(400, "swap_people_need")
    show = lambda uri: {"type": "image_url", "image_url": {"url": uri}}      # noqa: E731
    content: list[dict] = []
    for i, x in enumerate(req.images, 1):
        content += [{"type": "text", "text": f"Picture {i}:"}, show(L._image_to_data_uri(L._file(x)))]
    content += [{"type": "text", "text": "The source video:"}, show(L._video_frames_to_data_uri(L._file(req.guide_video)))]
    try:
        r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=120, payload={
            "model": model, "temperature": .2, "max_tokens": 3000, "messages": [{"role": "system", "content": how.system(SYSTEM, "Return STRICT JSON only. Keys: " + KEYS)}, {"role": "user", "content": content}]})
    except requests.exceptions.Timeout as e:
        raise HTTPException(504, "看图识别超时，请重试。") from e
    except requests.RequestException as e:
        raise HTTPException(502, f"调用大模型接口失败：{e}") from e
    if not r.ok:
        raise L._vision_error(r, model)
    said = L._clean_model_output(L._extract_llm_content(r.json()))
    got = re.search(r"\{.*\}", said, re.S)
    try:
        d = json.loads(got[0]) if got else {}
        new = [{"picture": min(len(req.images), max(1, int(x.get("picture") or 1))), "desc": str(x.get("desc") or "").strip()} for x in d["new"] if isinstance(x, dict)]
        old = [str(x).strip() for x in d["old"] if str(x).strip()]
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(502, f"模型没有按格式回答：{said[:200]}") from e
    return {"ok": True, "new": sorted(new, key=lambda x: x["picture"])[:7], "old": old[:7], "place": " ".join(str(d.get("place") or "").split()).rstrip("."),
            "char_type": d.get("char_type") if d.get("char_type") in ("realistic", "cartoon_3d", "anime") else "realistic", "is_turnaround": bool(d.get("is_turnaround"))}
