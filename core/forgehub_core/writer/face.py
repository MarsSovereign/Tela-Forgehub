"""The prompt of a shot that follows a performance: the model looks at the reference pictures and at a few moments of the video.

Both instructions are those of the Face Motion LoRA's own ComfyUI workflow (ComfyUI-MFM, Apache-2.0): it learned from texts written like this.
"""
from __future__ import annotations

import secrets
import subprocess
from pathlib import Path

import numpy as np
import requests
from fastapi import HTTPException

from . import llm as L

CAPTION = """Write one caption for a MiniMax-H3 face_motion LoRA in Ref2VA mode, matching the dataset examples below.

INPUTS: The images contain one or two reference pictures followed by chronological RGB guide keyframes. REFERENCE IDENTITY in the user message identifies the reference count and appearance. The text before that section is the user's requested video. Follow explicit user changes; otherwise use the references for appearance and the guide for motion, framing, setting and lighting. Picture 1 corresponds to Subject 1, Picture 2 to Subject 2. Use the workflow's initial left/right convention unless explicitly mapped otherwise; preserve identities across cuts and position changes. Do not invent a second reference subject.

STYLE: Write natural, concise, present-tense English like the examples. Describe the shot, significant expressions, gaze, head movements, mouth movements, gestures and interactions in chronological order, with brief appearance and scene details. Prioritize visible facial motion without mechanically listing facial features. Describe actual camera behavior. Use [Shot 2], [Shot 3], etc. for distinct cuts only, on the same line. Describe only visible actions; do not invent missing details. Never mention meshes, mesh colors, markers, wireframes or conditioning. Ignore subtitles, captions, logos, watermarks and on-screen text entirely, including their presence or absence.

OUTPUT: Exactly six lines, no markdown or extra text:
face_motion:
subject_definitions:
<Subject 1> is the [reference appearance], as seen in <Picture 1>.
detailed_description: Live-action, [visual style]. [Shot 1] [natural chronological description]
overall_soundscape: N/A
non_diegetic_music: N/A

For two references append the Subject 2 definition on the same line, using <Picture 2>. Use exact subject identifiers in the description, with natural pronouns. Describe age, hair, clothing and distinctive visible features as appropriate. Normally use 3–6 sentences; add more only for meaningful motion or cuts. Visible conversation may be described without inventing audible speech. Only if the user explicitly supplies spoken words, copy them verbatim as <Subject 1> (S1) says: <d>[Language] LINE</d> (or Subject 2 / S2; sings: if requested). Describe explicitly requested sound in overall_soundscape; otherwise N/A. Keep non_diegetic_music: N/A. Use English except verbatim dialogue.

DATASET EXAMPLES (style only; never copy their content into unrelated captions):

face_motion:
subject_definitions:
<Subject 1> is the woman with dark and blonde braids, wearing a yellow tank top, as seen in <Picture 1>. <Subject 2> is the woman with blonde hair, wearing a light blue button-up shirt, as seen in <Picture 2>.
detailed_description: Live-action, studio portrait style. [Shot 1] A medium shot shows <Subject 1> and <Subject 2> standing close against a light background. <Subject 2> has her arm around <Subject 1>'s shoulder. Both women smile warmly at the camera. <Subject 1> then turns her head to look at <Subject 2>, who also turns her head to meet <Subject 1>'s gaze, both smiling. They then turn their heads back to face the camera, maintaining their smiles. The camera holds a static shot.
overall_soundscape: N/A
non_diegetic_music: N/A

face_motion:
subject_definitions:
<Subject 1> is the young man with curly dark hair and glasses in <Picture 1>, wearing a plaid shirt and a dark jacket. <Subject 2> is the young man with long brown hair in <Picture 2>, wearing a white t-shirt, a black jacket with patches, and silver necklaces.
detailed_description: Live-action, urban street photography style. [Shot 1] <Subject 1> and <Subject 2> walk side-by-side, pushing their bicycles along a modern building with tall columns. <Subject 1>, with curly dark hair and glasses, wears a plaid shirt and dark jacket, pushing a bicycle with pink handlebars. <Subject 2>, with long brown hair, wears a white t-shirt, a black jacket with patches, and silver necklaces, pushing a black bicycle. They look at each other and converse, with <Subject 1> briefly placing his arm around <Subject 2>'s shoulder. They continue walking and smiling. The camera holds a static medium full shot.
overall_soundscape: N/A
non_diegetic_music: N/A"""

WHO_IS_IT = """Look only at the attached picture(s); each shows one person. For each picture, in order, write exactly one line:
Picture N: <age and gender word> with <skin tone>, <hair color, length and style>, <facial hair / glasses / marks if any>, wearing <main clothing and accessories>
Describe only what is visible. No names, even for famous people or characters. Output only those lines."""
MOMENTS, SIDE = 6, 448


def moments(gray: np.ndarray, many: int = MOMENTS) -> list[int]:
    """First, last and the middle of what changes in between; the peaks of a movement are blurred."""
    n = len(gray)
    if n <= many:
        return list(range(n))
    grown = np.concatenate([[0], np.abs(np.diff(gray.astype(np.float32), axis=0)).mean(axis=(1, 2))]).cumsum()
    out, edges = {0, n - 1}, np.linspace(1, n - 2, many - 1)
    for a, b in zip(edges[:-1], edges[1:]):
        a, b = int(a), max(int(a) + 1, int(b))
        out.add(a + int(np.abs(grown[a:b] - (grown[a] + grown[b - 1]) / 2).argmin()))
    return sorted(out)


def _pictures(video: str, start: float, seconds: float) -> list[Path]:
    read = [L.ENV.ffmpeg, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", video]
    raw = subprocess.run([*read, "-vf", "fps=24,scale=64:36:flags=area", "-pix_fmt", "gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE).stdout
    pick = moments(np.frombuffer(raw, np.uint8, len(raw) // 2304 * 2304).reshape(-1, 36, 64))
    if not pick:
        raise HTTPException(400, "face_short")
    L.ENV.tmp.mkdir(parents=True, exist_ok=True)
    name = f"_face_{secrets.token_hex(4)}_"
    subprocess.run([*read, "-vf", f"fps=24,select='{'+'.join(f'eq(n,{x})' for x in pick)}',scale={SIDE}:{SIDE}:force_original_aspect_ratio=decrease:flags=area", "-fps_mode", "passthrough", "-q:v", "3", str(L.ENV.tmp / f"{name}%d.jpg")])
    return sorted(L.ENV.tmp.glob(f"{name}*.jpg"))


def write(pictures: list[str], video: str, start: float, seconds: float, text: str, known: str = "") -> dict:
    """known: what the pictures do not tell, such as who stands where and whose place it is."""
    how = L.use("video")
    cfg, model = how.cfg, (how.cfg.get("llm_model") or "").strip()
    if not L._llm_configured(cfg) or not model:
        raise HTTPException(400, "尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")

    def ask(system: str, content: list, most: int) -> str:
        try:
            r = L._post_chat_completion(L._llm_chat_url(cfg["llm_api_base"]), headers=L._llm_headers(cfg.get("llm_api_key", "")), timeout=180, payload={
                "model": model, "temperature": .2, "max_tokens": most, "messages": [*([{"role": "system", "content": system}] if system else []), {"role": "user", "content": content}]})
        except requests.exceptions.Timeout as e:
            raise HTTPException(504, "AI 写词超时，请重试。") from e
        except requests.RequestException as e:
            raise HTTPException(502, f"调用大模型接口失败：{e}") from e
        if not r.ok:
            raise L._vision_error(r, model)
        if out := L._clean_model_output(L._extract_llm_content(r.json())):
            return out
        raise HTTPException(502, "模型返回了空内容，请重试。")

    def show(x: str | Path) -> dict:
        return {"type": "image_url", "image_url": {"url": L._image_to_data_uri(L._file(str(x)))}}
    seen, shots = [show(x) for x in pictures[:2]], _pictures(video, start, seconds)
    try:
        who = ask("", [{"type": "text", "text": WHO_IS_IT}, *seen], 3000) if seen else "none given: describe the person of the guide"
        said = "\n\n".join(x for x in (f"USER PROMPT: {text.strip()}" if text.strip() else "", f"ABOUT THIS SHOT (wins over what the pictures suggest): {known}" if known else "",
                                      f"REFERENCE IDENTITY (one line per reference picture; authoritative for appearance unless USER PROMPT explicitly overrides):\n{who}") if x)
        return {"ok": True, "prompt": ask(how.system(CAPTION, CAPTION), [{"type": "text", "text": said}, *seen, *map(show, shots)], 6000), "model": model}
    finally:
        for x in shots:
            x.unlink(missing_ok=True)
