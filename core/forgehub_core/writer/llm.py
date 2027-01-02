"""AI writing: prompts from pictures or a draft, watching the swap clip, describing characters.

Ported from Tela-H3-Studio (panxxpan).
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests
from fastapi import HTTPException
from pydantic import BaseModel, Field

from ..engines.compile_video import seconds_to_frames
from ..engines.image_ops import reddened
from ..engines.swap_prompt import role_text
from .local_models import reach
from .scenes import ENGLISH, Use, connection
from .h3_skill import (H3_MAX_TOKENS, H3_TEMPERATURE, H3SkillError, H3SkillRoute, build_h3_repair_instruction, build_h3_system_prompt,
                       resolve_h3_skill_route, validate_h3_prompt_output)


@dataclass
class Env:
    """Set once by the app: settings, media info, ffmpeg and a folder for temporary pictures."""
    config: Callable[[], dict[str, Any]] = dict
    probe: Callable[[Path], dict[str, Any]] = lambda path: {}
    ffmpeg: str = "ffmpeg"
    tmp: Path = field(default_factory=Path)


ENV = Env()


def use(scene: str) -> Use:
    return Use(scene, ENV.config())


class LlmTestReq(BaseModel):
    service: str = ""        # empty: the default one
    model: str = ""          # empty: the service's own


class LlmModelsReq(BaseModel):
    service: str = ""


class AnalyzeMediaReq(BaseModel):
    role_image: str = ""
    kind: str = ""                     # "" a character | place | prop: what the picture shows
    guide_video: str = ""
    only: str = ""                     # of a character: "face" leaves the clothes out, "wear" asks for nothing else; of a clip: "wear" is what its main person has on
    start: float = 0.0                 # of a clip: the stretch that is looked at; 0 seconds: all of it
    seconds: float = 0.0


WEAR = ('Key: "wear": what the main person {where} wears, as one comma-separated English list from the head down, at most 60 words. For each piece: color, fabric, kind, fit, and the neckline, sleeves or length, '
        'for example "a gray fitted ribbed cotton tank top with a square neckline, a thin silver chain, long black loose cotton pants". Take in hats, hair bows, gloves, belts and jewelry. '
        "Name only what can be seen: never guess what is under a closed top or out of the picture, and never say that something is missing. Nothing about the face, the hair, the body, the pose or the background.")


class AiWritePromptReq(BaseModel):
    mode: str = "image"  # image | video_standard | video_multiref | video_fl2va
    images: list[str] = []
    frame_role: str = ""
    other_refs: list[str] = []
    user_text: str = ""
    seconds: float = 5.0
    windows: list[tuple[float, float]] = []      # of a long shot: (seconds of the window, how many of them it shares with the one before)
    image_submode: str = "standard"
    facefix: bool = False
    aspect: str = ""
    canvas: str = ""                             # the picture that is painted over, and the painted part of it (white)
    mask: str = ""
    layout: str = ""                             # sentences the program puts after the prompt


class PolishPromptReq(BaseModel):
    mode: str  # image | video_base | video_standard | video_multiref | video_fl2va | swap | viggle_edit
    raw_text: str
    has_ref_image: bool = False
    frame_role: str = ""
    image_count: int = 0
    image_submode: str = "standard"
    facefix: bool = False
    aspect: str = ""
    blur_mode: str = "none"
    keep_bg: bool = True
    char_type: str = "realistic"
    prompt_style: str = "concise"
    is_turnaround: bool = False
    extra_ref_count: int = 0
    target_desc: str = ""
    seconds: float = 5.0
    windows: list[tuple[float, float]] = []
    extra_ref_roles: list[str] = Field(default_factory=list)
    swap_scene_note: str = ""
    layout: str = ""


class SwapWatchReq(BaseModel):
    role_image: str = ""
    guide_video: str = ""
    extra_images: list[str] = []
    extra_ref_roles: list[str] = Field(default_factory=list)
    prompt_style: str = "h3_6section"
    swap_engine: str = "ref2va"
    keep_bg: bool = True
    keep_audio: bool = True
    blur_mode: str = "none"
    seconds: float = 0.0
    notes: str = ""
    swap_scene_note: str = ""
    start: float = 0.0                           # with seconds: the part of the clip that is used
    role_desc: str = ""
    motion: str = ""                             # see engines/motion.py
    motion_clip: str = ""
    grey_only: bool = False                      # guide_video is a grey video, there is no clip


def _file(raw: str) -> Path:
    p = Path(raw.strip())
    if not p.is_file():
        raise HTTPException(status_code=404, detail=f"找不到素材文件：{p.name}")
    return p


def _looks_turnaround(path: Path) -> bool:
    info = ENV.probe(path)
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    return h > 0 and w / h >= 2.2


def _llm_is_local(base_url: str) -> bool:
    try:
        host = (urlparse(base_url.strip()).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local")


def _llm_configured(cfg: dict[str, Any]) -> bool:
    base = (cfg.get("llm_api_base") or "").strip()
    key = (cfg.get("llm_api_key") or "").strip()
    return bool(base) and (bool(key) or _llm_is_local(base))


def _llm_chat_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + "/chat/completions"
    return url


def _llm_models_url(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    if not url.endswith("/models"):
        url = url + "/models"
    return url


def _post_chat_completion(url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout: int | float) -> requests.Response:
    """Adapt once per rejected option (max_completion_tokens / temperature); other errors return unchanged."""
    from . import claude_code  # Local: Claude Code as an LLM provider
    if claude_code.handles(url):
        return claude_code.complete(payload, timeout)
    from . import local_cli
    if local_cli.handles(url):
        return local_cli.complete(url, payload, timeout)
    body = dict(payload)
    if (
        urlparse(url).hostname == "api.openai.com"
        and "max_tokens" in body
        and re.match(r"^(?:gpt-[5-9]|o[1-9])(?:[.-]|$)", str(body.get("model", "")))
    ):
        body["max_completion_tokens"] = body.pop("max_tokens")
    while True:
        response = requests.post(reach(url), headers=headers, json=body, timeout=timeout)
        if response.status_code != 400:
            return response
        try:
            data = response.json()
        except ValueError:
            return response
        error = data.get("error") if isinstance(data, dict) else None
        if not isinstance(error, dict):
            return response
        param = error.get("param")
        message_text = str(error.get("message", "")).lower()
        if param == "max_tokens" and param in body and "max_completion_tokens" in message_text:
            body["max_completion_tokens"] = body.pop(param)
        elif param == "temperature" and param in body and (
            error.get("code") in ("unsupported_parameter", "unsupported_value")
            or "not supported" in message_text
            or "does not support" in message_text
        ):
            body.pop(param)
        else:
            return response


def _llm_headers(api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    k = api_key.strip()
    if k:
        headers["Authorization"] = f"Bearer {k}"
    return headers


def _extract_llm_content(data: dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text"]
        return "\n".join(parts).strip()
    return ""


def _parse_llm_json(raw: str) -> dict[str, Any]:
    txt = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S | re.I).strip()
    m_fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.S | re.I)
    if m_fence:
        txt = m_fence.group(1).strip()
    else:
        s_idx = txt.find("{")
        e_idx = txt.rfind("}")
        if s_idx != -1 and e_idx > s_idx:
            txt = txt[s_idx : e_idx + 1]
    obj = json.loads(txt)
    if not isinstance(obj, dict):
        raise ValueError("JSON root is not an object")
    return obj


def _image_to_data_uri(img_path: Path, max_side: int = 1024) -> str:
    out_dir = ENV.tmp
    ffmpeg = ENV.ffmpeg
    ext = img_path.suffix.lower()
    need_resize = bool(ffmpeg) and (img_path.stat().st_size > 900_000 or ext not in (".jpg", ".jpeg", ".png", ".webp"))
    if need_resize:
        tmp_jpg = out_dir / f"_vlm_{os.getpid()}_{secrets.token_hex(6)}.jpg"
        try:
            proc = subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error", "-i", str(img_path),
                    "-vf", f"scale='if(gt(iw,ih),min({max_side},iw),-2)':'if(gt(iw,ih),-2,min({max_side},ih))'",
                    "-q:v", "4", "-frames:v", "1", str(tmp_jpg),
                ],
                capture_output=True,
                timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode == 0 and tmp_jpg.is_file() and tmp_jpg.stat().st_size > 0:
                return "data:image/jpeg;base64," + base64.b64encode(tmp_jpg.read_bytes()).decode("ascii")
        except Exception:
            pass
        finally:
            tmp_jpg.unlink(missing_ok=True)
    mime = mimetypes.guess_type(str(img_path))[0] or "image/jpeg"
    if not mime.startswith("image/"):
        mime = "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(img_path.read_bytes()).decode("ascii")


_FRAME_LABEL_FONTS = (
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)


def _frame_label_font() -> str:
    for p in _FRAME_LABEL_FONTS:
        if Path(p).is_file():
            return p.replace("\\", "/").replace(":", "\\:")
    return ""


def _shot_frame_stamps(duration: float) -> list[float]:
    """Samples adaptive time-ordered frame stamps across a guide clip (1 / 6 / 9 / 12 frames)."""
    dur = float(duration or 0.0)
    if dur <= 1.5:
        return [0.0]
    n = 6 if dur <= 5.0 else (9 if dur <= 15.0 else 12)
    return [max(0.0, dur * (0.02 + 0.96 * i / max(1, n - 1))) for i in range(n)]


def _video_frames_to_data_uri(video_path: Path, moments: list[tuple[float, float]] | None = None) -> str:
    """Renders a time-ordered contact-sheet grid from source video with optional timestamp labels.
    moments: [(second of the video, second written on the picture)] in place of the usual few."""
    out_dir = ENV.tmp

    ffmpeg = ENV.ffmpeg
    if not ffmpeg:
        raise HTTPException(status_code=400, detail="抽取视频画面需要 FFmpeg，请先在顶部『模型管家』一键配置。")
    meta = ENV.probe(video_path)
    width, height = int(meta.get("width") or 0), int(meta.get("height") or 0)
    portrait = height > width
    full_dur = float(meta.get("duration") or 0.0)
    stamps = [a for a, _ in moments] if moments else _shot_frame_stamps(full_dur)
    shown = [b for _, b in moments] if moments else stamps
    n = len(stamps)
    cols = 3 if n <= 9 else 4
    rows = (n + cols - 1) // cols
    if portrait:
        cell_w, cell_h = (288, 512) if cols == 3 else (216, 384)
    else:
        cell_w, cell_h = (448, 252) if cols == 3 else (352, 198)  # Local: even sizes (336x189 broke ffmpeg)
    bar, head = 24, 42
    fs = 14 if cell_w >= 288 else 11
    inputs: list[str] = []
    for ts in stamps:
        inputs += ["-ss", f"{ts:.2f}", "-i", str(video_path)]
    fit = (
        f"scale={cell_w}:{cell_h}:force_original_aspect_ratio=decrease,"
        f"pad={cell_w}:{cell_h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    font = _frame_label_font()

    def _build_graph(with_labels: bool) -> str:
        parts: list[str] = []
        for idx, ts in enumerate(stamps):
            cell = f"[{idx}:v]{fit}"
            if with_labels and font:
                cell += (
                    f",pad={cell_w}:{cell_h + bar}:0:{bar}:color=0x141414"
                    f",drawtext=fontfile='{font}':text='{idx + 1}/{n} t={shown[idx]:.1f}s':x=6:y=5:fontsize={fs}:fontcolor=white"
                )
            parts.append(cell + f"[f{idx}];")
        graph = "".join(parts) + "".join(f"[f{idx}]" for idx in range(n))
        cell_h_eff = cell_h + (bar if (with_labels and font) else 0)
        if n > 1:
            layout = "|".join(f"{(i % cols) * cell_w}_{(i // cols) * cell_h_eff}" for i in range(n))
            graph += f"xstack=inputs={n}:layout={layout}:fill=0x141414"
        else:
            graph += "null"
        if with_labels and font:
            total_w = cols * cell_w
            total_h = rows * cell_h_eff + head
            graph += (
                f",pad={total_w}:{total_h}:0:{head}:color=0x0b0b0b,"
                f"drawtext=fontfile='{font}':text='SAME VIDEO - SAME PERSON - TIME ORDER L->R TOP->DOWN':"
                f"x=8:y=12:fontsize=12:fontcolor=0x9fe8ff"
            )
        return graph

    tmp_jpg = out_dir / f"_vlm_{os.getpid()}_{secrets.token_hex(6)}.jpg"
    # Local: the filter graph goes into a file, so many shots can't push the command past Windows' 8191-char limit.
    # ffmpeg 7.1+ reads it with `-/filter_complex <file>` (9.x dropped -filter_complex_script); older ffmpeg needs the latter.
    tmp_graph = tmp_jpg.with_suffix(".txt")
    tmp_jpg.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = None
        for attempt in (("labels", "plain") if font else ("plain",)):
            tmp_graph.write_text(_build_graph(attempt == "labels"), encoding="utf-8")
            for gflag in ("-/filter_complex", "-filter_complex_script"):
                proc = subprocess.run(
                    [ffmpeg, "-y", "-v", "error", *inputs, gflag, str(tmp_graph), "-q:v", "2", "-frames:v", "1", str(tmp_jpg)],
                    capture_output=True,
                    timeout=45,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                if proc.returncode == 0 and tmp_jpg.is_file() and tmp_jpg.stat().st_size > 0:
                    return "data:image/jpeg;base64," + base64.b64encode(tmp_jpg.read_bytes()).decode("ascii")
                if b"Unrecognized option" not in (proc.stderr or b"") and b"Option not found" not in (proc.stderr or b""):
                    break  # this ffmpeg understood the flag; the graph itself failed
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] if proc is not None else []
        raise HTTPException(status_code=500, detail="从原视频抽取画面失败，请确认视频文件完整。" + (f"（ffmpeg：{err[0][:200]}）" if err else ""))
    finally:
        tmp_jpg.unlink(missing_ok=True)
        tmp_graph.unlink(missing_ok=True)


_PERF_LEAK_RE = re.compile(
    r"\b(?:mannequin|dummy|white model|gray model|grey model|original performer|source actor|"
    r"白模|灰模|假人|木偶|原演员)\b",
    re.I,
)


def _scrub_performer(text: str) -> str:
    """Removes leaked source-performer/mannequin sentences from candidate descriptions."""
    if not text or not text.strip():
        return ""
    parts = re.split(r"(?<=[.!?。！？])\s+", text.strip())
    kept = [s.strip() for s in parts if s.strip() and not _PERF_LEAK_RE.search(s)]
    return " ".join(kept).strip()


def _inline_phrase(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".,;:")
    return (s[0].lower() + s[1:]) if len(s) > 1 and s[0].isupper() and not s[:2].isupper() else s


def _split_watch_meta(raw: str) -> tuple[dict[str, Any], str]:
    text = (raw or "").strip()
    meta: dict[str, Any] = {}
    lines = text.splitlines()
    if lines:
        first = lines[0].strip()
        m = re.match(r"^(?:META\s*[:：]?\s*)(\{.*\})\s*$", first, re.I)
        if m:
            try:
                parsed = json.loads(m.group(1))
                if isinstance(parsed, dict):
                    meta = parsed
            except Exception:
                pass
            text = "\n".join(lines[1:]).strip()
    return meta, text


def _six_analysis_json(raw: str) -> dict[str, Any] | None:
    cleaned = _clean_model_output(raw)
    _, rest = _split_watch_meta(cleaned)
    cand = rest or cleaned
    try:
        obj = json.loads(cand)
        if isinstance(obj, dict) and ("shots" in obj or "cast" in obj or "scene" in obj):
            return obj
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", cand)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def _parse_six_analysis_text(raw: str) -> dict[str, Any]:
    an: dict[str, Any] = {"cast": [], "shots": []}
    for line in _clean_model_output(raw).splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^style\s*:", s, re.I):
            an["style"] = re.split(r":", s, 1)[1].strip()
        elif re.match(r"^scene\s*:", s, re.I):
            an["scene"] = re.split(r":", s, 1)[1].strip()
        elif re.match(r"^soundscape\s*:", s, re.I):
            an["soundscape"] = re.split(r":", s, 1)[1].strip()
        elif re.match(r"^music\s*:", s, re.I):
            an["music"] = re.split(r":", s, 1)[1].strip()
        elif m := re.match(r"^cast\s*(\d+)\s*:\s*(.+)$", s, re.I):
            an["cast"].append({"pic": int(m.group(1)), "desc": m.group(2).strip()})
        elif m := re.match(r"^shot\s*\d+\s*:\s*(.+)$", s, re.I):
            an["shots"].append({"action": m.group(1).strip()})
    return an


def _compose_six_section(
    an: dict[str, Any],
    pic_count: int,
    *,
    keep_bg: bool = True,
    keep_audio: bool = True,
    char_type: str = "realistic",
    is_turnaround: bool = False,
    extra_ref_roles: list[str] | tuple[str, ...] | None = None,
    swap_scene_note: str = "",
) -> str:
    """Programmatically assembles an official 6-section Ref2VA swap prompt from structured analysis."""
    desc_by_pic: dict[int, str] = {}
    for item in (an.get("cast") or []):
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get("pic"))
        except Exception:
            continue
        d = _scrub_performer(str(item.get("desc") or "").strip())
        if d:
            desc_by_pic[idx] = d if d.endswith(".") else f"{d}."
    has_aux_roles = extra_ref_roles is not None and pic_count > 1
    n_cast = 1 if has_aux_roles else max([pic_count] + list(desc_by_pic.keys()))
    subs = [f"<Subject {i}>" for i in range(1, n_cast + 1)]

    style = _inline_phrase(_scrub_performer(str(an.get("style") or ""))) or "the same visual style as <Video 1>"
    scene = _inline_phrase(str(an.get("scene") or ""))
    soundscape = _scrub_performer(_inline_phrase(str(an.get("soundscape") or "")))
    music_raw = re.sub(r"\s+", " ", str(an.get("music") or "").strip())
    music = "N/A" if (not music_raw or re.match(r"^n\s*/?\s*a\b", music_raw, re.I)) else _inline_phrase(music_raw)

    prop_note = (
        " Preserve original compact 3D cartoon head-to-body proportions."
        if char_type == "cartoon_3d"
        else (" Keep authentic anime styling and proportions." if char_type == "anime" else "")
    )
    turn_note = " Render only ONE unified character from the multi-view sheet." if is_turnaround else ""
    env_phrase = "scene, background, lighting, props, framing, lens and camera movement" if keep_bg else "framing, lens, camera movement and motion timing"
    # Local: a <Picture N> tagged "bg" takes over the environment; <Video 1> then only supplies framing and motion
    bg_pics = [i + 2 for i, r in enumerate(list(extra_ref_roles or [])[: max(0, pic_count - 1)])
               if str(r or "").strip().lower() == "bg"] if has_aux_roles else []
    bg_tag = f"<Picture {bg_pics[0]}>" if bg_pics else ""
    if bg_tag:
        env_phrase = "framing, lens, camera movement and motion timing"

    out: list[str] = ["subject_definitions:"]
    for i in range(1, n_cast + 1):
        desc = desc_by_pic.get(i) or f"the character shown in <Picture {i}>."
        out.append(
            f"<Subject {i}> is the character from <Picture {i}>. {desc} "
            f"Appearance is decided by <Picture {i}> alone: face, hair, skin, body proportions, garments and accessories "
            f"are rebuilt exclusively from <Picture {i}> across every frame.{prop_note}{turn_note}"
        )
    if has_aux_roles:
        roles_list = list(extra_ref_roles or [])
        for idx in range(pic_count - 1):
            pic_idx = idx + 2
            role_txt = role_text(roles_list[idx] if idx < len(roles_list) else "")
            extra_desc = desc_by_pic.get(pic_idx)
            if pic_idx in bg_pics:  # Local: never let a person in the background photo become another subject
                out.append(
                    f"<Picture {pic_idx}> is an environment and background reference only, NOT a character: the setting, "
                    f"architecture, materials, lighting direction and colour palette come from <Picture {pic_idx}>; "
                    f"any people visible in it are ignored." + (f" {extra_desc}" if extra_desc else "")
                )
                continue
            out.append(
                f"<Picture {pic_idx}> provides {role_txt}."
                + (f" {extra_desc}" if extra_desc else "")
            )
    out.append(
        "<Video 1> is the source reference video supplying motion and camera trajectory, in which performers are replaced by "
        + ", ".join(subs)
        + " matching each corresponding reference image."
    )
    if keep_audio:
        out.append("<Audio 1> is the original audio track of <Video 1> reused continuously.")

    out += [
        "",
        "summary:",
        f"[video editing + reference generation{' + audio reuse' if keep_audio else ''}] "
        f"The target video is an edited version of <Video 1>. Replace the source performer(s) with {', '.join(subs)} "
        f"from frame 1 through the final frame; the {env_phrase} follow <Video 1>"
        + (f", while the background in <Video 1> is replaced with the environment of {bg_tag}." if bg_tag else "."),
        "",
        "retention_analysis:",
    ]
    for i in range(1, n_cast + 1):
        out.append(
            f"<Subject {i}> (every shot): fully_preserved - the face, hair, skin, body proportions, outfit and accessories from <Picture {i}>."
        )
    out.append(
        f"<Video 1> ({env_phrase}): {'fully_preserved' if (keep_bg or bg_tag) else 'weak_reference'} - layout, timing and motion trajectory follow <Video 1>."
    )
    if bg_tag:  # Local
        out.append(f"{bg_tag} (background): fully_preserved - environment, architecture, materials, light direction and colour palette from {bg_tag}.")
    if keep_audio:
        out.append("<Audio 1>: fully_copy - the original synchronized audio of <Video 1> is preserved intact.")

    out += ["", "detailed_description:"]
    stage_txt = (
        f"the setting follows {scene}"
        if (keep_bg and scene)
        else ("the setting matches <Video 1>" if keep_bg else "the motion staging follows <Video 1>")
    )
    if bg_tag:  # Local
        bg_desc = (desc_by_pic.get(bg_pics[0]) or "").rstrip(".")
        bg_desc = bg_desc[:1].lower() + bg_desc[1:] if bg_desc[:2] != bg_desc[:2].upper() else bg_desc
        stage_txt = f"the background in <Video 1> is replaced with {bg_tag}; the setting follows {bg_tag}" + (f": {bg_desc}" if bg_desc else "")
    scene_note_clean = " ".join((swap_scene_note or "").split()).strip()
    out.append(
        f"The target video features {style}. {', '.join(subs)} appear from the opening frame onwards, "
        f"consistent in wide shots and close-ups alike; {stage_txt}."
    )
    shots = [s for s in (an.get("shots") or []) if isinstance(s, dict)][:4]
    if not shots:
        shots = [{"framing": "The same framing as <Video 1>", "camera": "matching camera movement", "action": "performing the action sequence from <Video 1>", "sound": ""}]
    for idx, sh in enumerate(shots, 1):
        segs = [
            str(sh.get("framing") or "").strip(),
            str(sh.get("camera") or "").strip(),
            _scrub_performer(str(sh.get("action") or "").strip()),
        ]
        body = ". ".join(x.rstrip(".") for x in segs if x) or "The performance follows <Video 1>"
        snd = str(sh.get("sound") or "").strip()
        extra_note = f" Scene direction: {scene_note_clean.rstrip('.')}." if (idx == 1 and scene_note_clean) else ""
        out.append(f"[Shot {idx}] {body}.{extra_note}" + (f" {snd}" if snd else ""))
    if keep_audio:
        out.append("The synchronized original audio of <Audio 1> continues uninterrupted.")

    out += [
        "",
        "overall_soundscape:",
        soundscape or ("The original audio of <Audio 1> and natural room ambience match <Video 1>." if keep_audio else "Natural physical motion sounds and ambient atmosphere."),
        "",
        "non_diegetic_music:",
        music,
    ]
    return "\n".join(out).strip()


_VISION_MODEL_HINT = "请到『设置 · LLM』换成支持看图的模型（如 qwen-vl-max、glm-4.5v、gpt-4o-mini）。"


def _vision_error(resp: requests.Response, model_name: str) -> HTTPException:
    snippet = resp.text[:200].strip()
    if resp.status_code in (400, 404, 422):
        return HTTPException(
            status_code=400,
            detail=f"当前模型「{model_name}」不支持看图或名称有误。{_VISION_MODEL_HINT}（返回 {resp.status_code}：{snippet}）",
        )
    return HTTPException(status_code=502, detail=f"视觉模型返回错误 ({resp.status_code})：{snippet}")


def _clean_model_output(text: str) -> str:
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S | re.I).strip()
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```\s*$", "", t)
    return t.strip()


def _build_h3_video_prompt_rules(seconds: float, windows: list[tuple[float, float]], *, is_multiref: bool = False) -> str:
    """Official MiniMax-H3 (sfumato-ai/tela) prompt rules: duration pacing, [Shot N], verbatim <d> dialogue, N/A music, and strict || beat control."""
    sec_val = max(1.0, float(seconds or 5.0))
    eff_sec = seconds_to_frames(sec_val) / 24.0
    body_field = "detailed_description" if is_multiref else "integrated_multimodal_description"
    if len(windows) >= 2:
        spans = "; ".join(f"window {i}: {a:.1f}s long" + (f", its first {b:.1f}s are the end of window {i - 1}" if b else "") for i, (a, b) in enumerate(windows, 1))
        window_rule = (
            f"Multi-window rule: the video is made of {len(windows)} overlapping windows and each window reads ONLY its own text. Output EXACTLY {len(windows)} sequential window prompts "
            f"separated by ' || ' ({spans}). Each one is a complete self-contained prompt block with all sections, describing people, clothes, place, light and style again in the same words. "
            "It opens in the pose, framing and place the previous window ends with, holds that through the shared seconds, then goes on with NEW action—NEVER repeat events or lines from earlier windows, "
            "never let a spoken line run across a window boundary, and keep new speech out of the shared seconds. Timestamps inside a window count from the start of that window."
        )
    else:
        window_rule = (
            f"Single-pass rule: output ONE continuous prompt for the entire {sec_val:g}s video. "
            "Do NOT insert '||' separators and do NOT split the prompt into separate windows."
        )
    return (
        f"Target duration: {sec_val:g}s (actual {eff_sec:.2f}s at 24fps). Pace camera motion, physical actions, and dialogue naturally for this exact duration without repeating scenes. "
        f"Start {body_field} with '[Shot 1]' stating the visual style and opening framing (no timestamp on Shot 1). "
        f"If an intra-clip scene cut happens, write '[Shot 2] At 00:xx.xxx, the camera cuts to ...' with a strictly increasing timestamp within {eff_sec:.2f}s. "
        "Dialogue rule: assign stable speaker IDs like (S1), (S2) and format spoken lines as: (S1) says: <d>[Language] verbatim line</d> "
        "(e.g., <d>[Chinese] 报警！</d> or <d>[English] Wait!</d>). Keep spoken dialogue ONLY in its original language verbatim—"
        "NEVER translate it, NEVER append parenthetical English translations like (\"Call the police!\"), and NEVER repeat the line. "
        "overall_soundscape: 1–3 concise English sentences for ambient sound and physical foley only (do not repeat dialogue). "
        "non_diegetic_music: write 'N/A' UNLESS the user explicitly requests background music / BGM / score. "
        + window_rule
    )


def _execute_h3_skill_chat(
    *,
    how: Use,
    model_name: str,
    route: H3SkillRoute,
    task_instruction: str,
    runtime_rules: str,
    user_content: Any,
    eff_sec: float,
    req_beats: int,
    timeout: int,
    use_vision_error: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Run an H3 prompt generation/rewrite using the bundled official skill with validation + 1 retry."""
    try:
        sys_prompt = build_h3_system_prompt(
            route=route,
            task_instruction=task_instruction,
            runtime_rules=runtime_rules,
            eff_sec=eff_sec,
            req_beats=req_beats,
        )
    except H3SkillError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"MiniMax-H3 官方写词规范缺失或不可读取：{exc}",
        ) from exc
    cfg = how.cfg
    sys_prompt = how.system(sys_prompt, (
        f"{task_instruction.replace(' 6-section', '')}\nThe video is ONE continuous generation of {eff_sec:.2f} seconds, picture and sound together. {ENGLISH}\n"
        + (f"{runtime_rules[runtime_rules.index('Multi-window rule'):]}\n" if req_beats > 1 else "") +
        "Output ONLY the finished prompt as plain text: no code fences, no comments, no alternatives."))

    url = _llm_chat_url(cfg["llm_api_base"])
    headers = _llm_headers(cfg.get("llm_api_key", ""))
    base_messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_content},
    ]

    def _call(messages: list[dict[str, Any]]) -> str:
        try:
            resp = _post_chat_completion(
                url,
                headers=headers,
                payload={
                    "model": model_name,
                    "messages": messages,
                    "temperature": H3_TEMPERATURE,
                    "max_tokens": max(H3_MAX_TOKENS, 1200 * req_beats),
                },
                timeout=timeout,
            )
        except requests.exceptions.Timeout as exc:
            raise HTTPException(status_code=504, detail=f"AI 写词超时（{timeout}秒），请重试。") from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"调用大模型接口失败：{exc}") from exc
        if not resp.ok:
            if use_vision_error:
                raise _vision_error(resp, model_name)
            raise HTTPException(
                status_code=502,
                detail=f"大模型接口返回错误 ({resp.status_code}): {resp.text[:160]}",
            )
        return _extract_llm_content(resp.json())

    raw_out = _call(base_messages)
    if how.replace:                     # another way of writing: the official form is not asked for, so not checked either
        if not (cleaned := _clean_model_output(raw_out)):
            raise HTTPException(status_code=502, detail="模型返回了空内容，请重试。")
        return cleaned, {"ok": True, "skipped": True}
    validation = validate_h3_prompt_output(
        raw_out,
        route=route,
        eff_sec=eff_sec,
        req_beats=req_beats,
    )

    if not validation["ok"]:
        initial_errors = list(validation["errors"])
        repair_msg = build_h3_repair_instruction(
            initial_errors,
            route=route,
            eff_sec=eff_sec,
            req_beats=req_beats,
        )
        retry_messages = base_messages + [
            {"role": "assistant", "content": raw_out or ""},
            {"role": "user", "content": repair_msg},
        ]
        try:
            retry_raw = _call(retry_messages)
        except HTTPException:
            retry_raw = ""
        if retry_raw and retry_raw.strip():
            raw_out = retry_raw
            validation = validate_h3_prompt_output(
                raw_out,
                route=route,
                eff_sec=eff_sec,
                req_beats=req_beats,
            )
        validation["retried"] = True
        validation["initial_errors"] = initial_errors

    cleaned = _clean_model_output(raw_out)
    if not cleaned:
        raise HTTPException(status_code=502, detail="模型返回了空内容，请重试。")
    if not validation["ok"] and not any(re.search(rf"(?m)^[ \t]*{re.escape(s)}:", cleaned) for s in route.expected_sections):
        raise HTTPException(status_code=502, detail=f"not_a_prompt:{' '.join(cleaned.split())[:140]}")          # an apology or a question, no prompt at all: the user's text stays
    return cleaned, validation


def _build_h3_image_system_prompt(
    *,
    image_count: int = 0,
    pics: str = "",
    image_submode: str = "standard",
    facefix: bool = False,
    aspect: str = "",
    notes_line: str = "",
    is_vision: bool = False,
) -> str:
    """Build MiniMax-H3-Image-PE aligned plain-text prompt instructions for still-image modes."""
    sub = (image_submode or "standard").strip().lower()
    cnt = max(0, int(image_count or 0))
    pics_str = (pics or ", ".join(f"<Picture {i}>" for i in range(1, cnt + 1))).strip()
    aspect_clean = (aspect or "").strip()

    parts = [
        "You are an expert still-image prompt engineer for sfumato-ai/tela MiniMax-H3-Image, following MiniMax-H3-Image-PE still-image caption principles.",
        "Describe ONE finished, visually inspectable still image in fluent, concrete English" + ("." if cnt > 0 and sub != "inpaint" else " rather than meta editing commands."),
        "For photographs, portraits, or depicted scenes: specify subject identity, explicit camera-relative orientation "
        "(front-facing, back-facing, left/right profile, front/rear three-quarter), readable pose and hand-to-object contact, "
        "garment fabric weave, environment, directional lighting, optical lens depth, and natural skin or material texture.",
        "For design or communication artifacts (posters, character cards, product sheets, infographics, UI screens, covers, packaging): "
        "organize reading-order layout slots (headline, hero visual, supporting callouts or labels, palette, intentional negative space) with concrete visible content.",
        "Preserve all requested visible text (Chinese, English, numbers, formulas, punctuation, casing) verbatim inside quotes and state where it sits on the surface.",
        "Respect exact requested subject count and left/right/depth spatial layout; use positive visual wording (avoid negative tokens such as no, never, or without under CFG=1.0).",
        "Avoid quality-tag spam such as 'masterpiece, 8k' and avoid writing raw pixel dimensions.",
    ]

    if sub == "inpaint" and facefix:
        parts.append(
            "Submode — FaceFix inpainting: focus on high-fidelity facial restoration inside the masked area (crisp eyes, authentic skin pores, natural expression), "
            "seamlessly matching surrounding skin tone, directional lighting, and fine grain."
            + (f" Preserve any explicitly cited references ({pics_str}) cleanly." if cnt > 0 and pics_str else "")
        )
    elif sub == "inpaint":
        ref_clause = f" Reference {pics_str} only for newly synthesized details inside the masked area." if cnt > 0 and pics_str else ""
        parts.append(
            "Submode — Still-image masked inpainting: describe the target completed appearance inside the masked area "
            "so it blends seamlessly with surrounding perspective, lighting, color grading, and grain. "
            "Write about the picture as it is once the area is repainted: first the repainted thing in detail, then briefly the surroundings it sits in." + ref_clause
        )
    elif cnt > 0:
        parts.append(
            f"Submode — Editing or combining pictures: attached references are {pics_str}. "
            "Cite these exact <Picture N> tags accurately and avoid inventing unattached <Picture M> tags. "
            "Write running text without headings, in the order this model was trained on. "
            "(1) Name what is used, one sentence each: 'The woman in a red coat in <Picture 1> is <Subject 1>.' Do so for every person or thing that changes, moves, or is taken from a picture, "
            "for text that must survive (quote it), and once for the surroundings that are kept: 'The snowy street with its lamps in <Picture 1> is <Subject 3>.' "
            "(2) One sentence starting with 'The target image shows' that tells the whole result, with the subject tags. "
            "(3) For each subject how much of it is kept: '<Subject 3> is fully preserved.' or '<Subject 1> is partially preserved; her face, hair and pose remain, while her red coat becomes a green raincoat.' "
            "(4) What the changed parts look like in the result, concretely: shape, material, colour, contact with what is around them, light and shadows. "
            "Change only what the user asks for; everything else is preserved and said to be so. When the user wants a new scene instead of an edit, the subjects keep their identity and part 4 describes the new scene. "
            "If a reference is a multi-view turnaround sheet, say that it shows one character and that the result has only one."
        )
    else:
        parts.append(
            "Submode — Text-to-Image still generation: expand into a rich completed English still-image caption "
            "(60-180 words, or longer when detailing posters, infographics, or character sheets)"
            + (", keeping any user-written <Picture N> tags intact." if not is_vision else ".")
        )

    if aspect_clean and aspect_clean.lower() not in ("auto", "custom"):
        parts.append(f"Compose naturally for a {aspect_clean} canvas without writing pixel dimensions into the caption.")

    if notes_line and notes_line.strip():
        parts.append(notes_line.strip())

    parts.append(
        "STRICT OUTPUT: Output ONLY ONE plain-text still-image English caption. "
        "Never wrap in JSON objects or Markdown code fences, omit explanations, and never output video section headers such as "
        "integrated_multimodal_description:, overall_soundscape:, non_diegetic_music:, or subject_definitions:."
    )
    return " ".join(parts)


def run_swap_watch_prompt(req: SwapWatchReq) -> dict[str, Any]:
    """One-click analyze-then-assemble swap prompt generator from reference images + video grid."""
    editing = (req.swap_engine or "").strip().lower() == "viggle_edit"
    if editing and "bg" not in req.extra_ref_roles:
        raise HTTPException(status_code=400, detail="Viggle 视频编辑只在同时换人和换背景时能看片写词；其他编辑请用『AI 写词 / 扩写』。")
    how = use("swap")
    cfg = how.cfg
    if not _llm_configured(cfg):
        raise HTTPException(status_code=400, detail="尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
    if not req.role_image.strip():
        raise HTTPException(status_code=400, detail="请先上传目标人物参考图。")
    if not req.guide_video.strip():
        raise HTTPException(status_code=400, detail="请先上传原动作视频，看片写词需要视频画面。")
    model_name = (cfg.get("llm_model") or "").strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="请先在『设置』填写支持看图的模型名称。")
    if editing or req.motion and (req.swap_engine or "ref2va") == "ref2va" or "bg" in req.extra_ref_roles and not req.keep_bg and (req.swap_engine or "ref2va") == "ref2va" and (req.prompt_style or "h3_6section") == "h3_6section" and not how.replace:
        from . import new_place
        return new_place.look(req, how)

    role_path = _file(req.role_image)
    vid_path = _file(req.guide_video)
    raw_roles = list(getattr(req, "extra_ref_roles", None) or [])
    extra_paths: list[Path] = []
    extra_roles: list[str] = []
    for idx, raw_img in enumerate(req.extra_images[:6]):
        s_img = str(raw_img or "").strip()
        if s_img:
            extra_paths.append(_file(s_img))
            extra_roles.append(str(raw_roles[idx]).strip() if idx < len(raw_roles) else "")
    pic_count = 1 + len(extra_paths)

    content: list[dict[str, Any]] = [
        {"type": "text", "text": "<Picture 1> (New replacement character reference):"},
        {"type": "image_url", "image_url": {"url": _image_to_data_uri(role_path, max_side=640)}},
    ]
    for i, (ep, role_tag) in enumerate(zip(extra_paths, extra_roles), 2):
        role_desc_txt = role_text(role_tag)
        tag_badge = f" [{role_tag}]" if role_tag else ""
        content.append({"type": "text", "text": f"<Picture {i}>{tag_badge} ({role_desc_txt}):"})
        content.append({"type": "image_url", "image_url": {"url": _image_to_data_uri(ep, max_side=640)}})
    content.append({"type": "text", "text": "<Video 1> sampled frame grid (chronological L->R top->bottom):"})
    moments = None
    if req.seconds > 0:                       # one part of the clip: its own moments, counted from its beginning
        n = max(4, min(9, round(req.seconds * 1.5)))
        moments = [(req.start + (k := req.seconds * (i + .5) / n), k) for i in range(n)]
    content.append({"type": "image_url", "image_url": {"url": _video_frames_to_data_uri(vid_path, moments)}})
    scene_note = (getattr(req, "swap_scene_note", "") or "").strip()
    user_notes = (req.notes or "").strip()
    if scene_note:
        content.append({"type": "text", "text": f"Pre-write scene/action/camera guidance: {scene_note}"})
    if user_notes and user_notes != scene_note:
        content.append({"type": "text", "text": f"Additional user notes: {user_notes}"})

    extra_role_hint = ""
    if extra_paths:
        role_lines = [
            f"<Picture {i}> role: {role_text(r)}"
            for i, r in enumerate(extra_roles, 2)
        ]
        extra_role_hint = " Auxiliary reference asset roles: " + "; ".join(role_lines) + "."
    scene_hint = f' Follow the user scene/action/camera guidance: "{scene_note[:800]}".' if scene_note else ""

    # a skill in place of the built-in way writes the whole prompt itself, so nothing is assembled from an analysis
    style_mode = "skill" if how.replace else (req.prompt_style or "h3_6section").strip().lower()
    if style_mode == "h3_6section":
        sys_prompt = (
            "You analyze character-swap assets for MiniMax-H3 Ref2VA and return STRICT JSON only (no markdown fences).\n"
            f"Images supplied: <Picture 1..{pic_count}> = replacement character & auxiliary reference assets; last image = <Video 1> sampled frame grid.\n"
            + (f"{extra_role_hint.strip()}\n" if extra_role_hint else "")
            + (f"{scene_hint.strip()}\n" if scene_hint else "")
            + "CRITICAL: Describe character appearance ONLY from <Picture N>, and NEVER describe the original source performer's appearance or clothing inside scene/shots.\n"
            "Use positive wording only (avoid 'never/not/no/without').\n"
            'Return JSON with keys:\n'
            '- "char_type": "realistic" | "cartoon_3d" | "anime"\n'
            '- "is_turnaround": boolean (true only if <Picture 1> is a multi-view turnaround sheet)\n'
            '- "target_desc": short phrase identifying who to replace in multi-person shots, or "" for solo shots\n'
            '- "style": concise visual look phrase (e.g. "live-action photorealistic footage")\n'
            '- "scene": setting and lighting description of <Video 1>\n'
            '- "cast": [{"pic": 1, "desc": "25-40 word English description of visible face, hair, outfit and accessories in <Picture 1>"}]\n'
            '- "shots": [{"framing": "...", "camera": "...", "action": "motion and timing in <Video 1> without naming original performer traits", "sound": "..."}]\n'
            '- "soundscape": concise ambient sound description\n'
            '- "music": "N/A"'
        )
    else:
        multi_rule = (
            f"You have <Picture 1..{pic_count}>.{extra_role_hint}"
            if pic_count > 1
            else "CRITICAL: Only ONE reference image <Picture 1> exists; describe only <Subject 1> / <Picture 1> and use ZERO <Picture 2> tags."
        )
        sys_prompt = (
            "Write a concise single-paragraph English prompt for MiniMax-H3 character swap. Use positive wording only.\n"
            + multi_rule
            + (f"\n{scene_hint.strip()}" if scene_hint else "")
            + "\nOutput line 1 strictly as: META "
            + '{"char_type":"realistic|cartoon_3d|anime","is_turnaround":false,"target_desc":""}\n'
            + 'target_desc is a short phrase for the ORIGINAL person in <Video 1> who gets replaced (position or clothing), "" when only one person appears; '
            + "never the new character.\n"
            + "Then blank line and ONE concise prompt starting with 'Replace ... in <Video 1> with the character from <Picture 1>, ...', "
            + "describing <Picture 1>'s visible outfit/hair and <Video 1>'s motion/setting without describing the source actor's clothes."
        )
    sys_prompt = how.system(sys_prompt, (
        f"Write the prompt that replaces the person in <Video 1> with the character from <Picture 1>. Images supplied: <Picture 1..{pic_count}>, then a grid of frames of <Video 1> in order of time. "
        f"Name them by these tags.{extra_role_hint}{scene_hint}\n"
        f"{'Keep the background, camera and light of <Video 1>.' if req.keep_bg else 'Keep the motion and camera of <Video 1>.'}{' The sound of <Video 1> stays.' if req.keep_audio else ''}\n"
        'Line 1 of the answer is strictly: META {"char_type":"realistic|cartoon_3d|anime","is_turnaround":false,"target_desc":""}\n'
        '(is_turnaround: <Picture 1> shows the same character in several views. target_desc: a short phrase for the ORIGINAL person who gets replaced, "" when only one person appears.)\n'
        "Then a blank line and the finished prompt as plain text, nothing else."))

    try:
        resp = _post_chat_completion(
            _llm_chat_url(cfg["llm_api_base"]),
            headers=_llm_headers(cfg.get("llm_api_key", "")),
            payload={
                "model": model_name,
                "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": content}],
                "temperature": 0.25,
                "max_tokens": 3000,
            },
            timeout=90,
        )
    except requests.exceptions.Timeout as exc:
        raise HTTPException(status_code=504, detail="看片写词超时（90秒），请重试。") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用大模型接口失败：{exc}") from exc
    if not resp.ok:
        raise _vision_error(resp, model_name)

    raw_out = _clean_model_output(_extract_llm_content(resp.json()))
    if not raw_out:
        raise HTTPException(status_code=502, detail="视觉模型返回了空内容，请重试。")

    meta_out: dict[str, Any] = {"char_type": "realistic", "is_turnaround": _looks_turnaround(role_path), "target_desc": ""}
    if style_mode == "h3_6section":
        an = _six_analysis_json(raw_out) or _parse_six_analysis_text(raw_out)
        if an.get("char_type") in ("realistic", "cartoon_3d", "anime"):
            meta_out["char_type"] = an["char_type"]
        if isinstance(an.get("is_turnaround"), bool):
            meta_out["is_turnaround"] = an["is_turnaround"] or meta_out["is_turnaround"]
        if isinstance(an.get("target_desc"), str):
            meta_out["target_desc"] = re.sub(r"^(the|a|an)\s+", "", an["target_desc"].strip(), flags=re.I)
        final_prompt = _compose_six_section(
            an,
            pic_count,
            keep_bg=bool(req.keep_bg),
            keep_audio=bool(req.keep_audio),
            char_type=meta_out["char_type"],
            is_turnaround=bool(meta_out["is_turnaround"]),
            extra_ref_roles=extra_roles if extra_paths else None,
            swap_scene_note=scene_note,
        )
    else:
        parsed_meta, clean_body = _split_watch_meta(raw_out)
        if parsed_meta.get("char_type") in ("realistic", "cartoon_3d", "anime"):
            meta_out["char_type"] = parsed_meta["char_type"]
        if isinstance(parsed_meta.get("is_turnaround"), bool):
            meta_out["is_turnaround"] = parsed_meta["is_turnaround"] or meta_out["is_turnaround"]
        if isinstance(parsed_meta.get("target_desc"), str):
            meta_out["target_desc"] = re.sub(r"^(the|a|an)\s+", "", parsed_meta["target_desc"].strip(), flags=re.I)
        final_prompt = clean_body

    return {
        "ok": True,
        "prompt": final_prompt,
        "meta": meta_out,
        "model": model_name,
    }


def run_llm_test(req: LlmTestReq) -> dict[str, Any]:
    cfg = connection(ENV.config(), req.service, req.model)
    base, key, model = (cfg[k].strip() for k in ("llm_api_base", "llm_api_key", "llm_model"))
    if not base:
        raise HTTPException(status_code=400, detail="请先填写接口地址（Base URL）")
    if not key and not _llm_is_local(base):
        raise HTTPException(status_code=400, detail="请填写 API Key（本地 Ollama / LM Studio 可留空）")
    if not model:
        raise HTTPException(status_code=400, detail="请先填写模型名称")


    t0 = time.monotonic()
    try:
        resp = _post_chat_completion(
            _llm_chat_url(base),
            headers=_llm_headers(key),
            payload={"model": model, "messages": [{"role": "user", "content": "Reply with OK only."}], "max_tokens": 64, "temperature": 0},
            timeout=30,
        )
    except requests.exceptions.Timeout as exc:
        raise HTTPException(status_code=504, detail="连接超时（30秒），请检查网络或接口地址。") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"无法连接到接口：{exc}") from exc

    latency_ms = int((time.monotonic() - t0) * 1000)
    if resp.status_code == 401:
        raise HTTPException(status_code=502, detail="鉴权失败 (401)：API Key 无效或已过期。")
    if resp.status_code == 404:
        raise HTTPException(status_code=502, detail="路径或模型不存在 (404)：请检查 Base URL 和模型名。")
    if not resp.ok:
        raise HTTPException(status_code=502, detail=f"接口返回错误 ({resp.status_code})：{resp.text[:200].strip()}")
    try:
        data = resp.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail="接口返回的不是有效 JSON。") from exc
    return {"ok": True, "model": data.get("model") or model, "reply": _extract_llm_content(data)[:60], "latency_ms": latency_ms}


def run_llm_models(req: LlmModelsReq) -> dict[str, Any]:
    cfg = connection(ENV.config(), req.service)
    base, key = cfg["llm_api_base"].strip(), cfg["llm_api_key"].strip()
    if not base:
        raise HTTPException(status_code=400, detail="请先填写接口地址（Base URL）")
    if not key and not _llm_is_local(base):
        raise HTTPException(status_code=400, detail="请先填写 API Key")
    from . import claude_code  # Local
    if claude_code.handles(base):
        return {"ok": True, "models": claude_code.MODELS}
    from . import local_cli
    if local_cli.handles(base):
        return {"ok": True, "models": [local_cli.OWN]}
    try:
        resp = requests.get(reach(_llm_models_url(base)), headers=_llm_headers(key), timeout=15)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"拉取模型列表失败：{exc}") from exc
    if not resp.ok:
        raise HTTPException(status_code=502, detail=f"该服务商不支持拉取模型列表 ({resp.status_code})，请手动填写模型名称。")
    try:
        data = resp.json()
        raw_items = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        ids = {str(m.get("id") or m.get("name") or "").strip() for m in raw_items if isinstance(m, dict)}
        models = sorted(i for i in ids if i)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"解析模型列表失败：{exc}") from exc
    return {"ok": True, "models": models[:300]}


def run_analyze_media(req: AnalyzeMediaReq) -> dict[str, Any]:
    how = use("describe")
    cfg = how.cfg
    if not _llm_configured(cfg):
        raise HTTPException(status_code=400, detail="尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
    model_name = (cfg.get("llm_model") or "").strip()
    has_role = bool(req.role_image.strip())
    has_video = bool(req.guide_video.strip())
    if not model_name:
        raise HTTPException(status_code=400, detail="请先在『设置』填写模型名称。")
    if not has_role and not has_video:
        raise HTTPException(status_code=400, detail="请先上传角色参考图或原动作视频。")


    strict = "Return STRICT JSON only — no markdown fences, no commentary. "
    if has_role:
        path = _file(req.role_image)
        image_uri = _image_to_data_uri(path)
        sys_prompt = (
            "You help fill in a character-swap form for a video generation model. The image is the reference of the NEW "
            "character that will replace a person in a video. " + strict +
            "Keys:\n"
            '- "role_desc": concise English description (20-40 words) of the visible traits that distinguish this character: '
            "gender and age impression, hair or headwear, every clothing layer with its color, notable accessories, body type. "
            "For cartoons, mascots or anime also give proportions and rendering style. "
            "Only describe what is visible; do not describe the background; do not write tags like <Picture 1>.\n"
            '- "char_type": "realistic", "cartoon_3d" or "anime".\n'
            '- "is_turnaround": true only if the image is a multi-view character sheet showing the same character several times.\n'
            '- "crop_warning": if the image looks like an uncropped phone screenshot, a short Chinese tip; otherwise "".'
        )
        if req.kind in ("place", "prop"):
            sys_prompt = ("The image is the reference picture of " + (
                "a place that comes back in a film. " + strict + 'Key: "role_desc": one English noun phrase of 30 to 60 words: what the place is, how it is laid out '
                "(what stands left, right, at the back), walls, furniture, fixed things, materials, colors and its own lamps. Leave out people, weather and the camera." if req.kind == "place" else
                "an object that comes back in a film. " + strict + 'Key: "role_desc": one English noun phrase of 12 to 35 words: what it is, size, shape, material, color and marks. Leave out the background and hands.'))
        user_content: Any = [
            {"type": "text", "text": f"Describe the {({'place': 'place', 'prop': 'object'}).get(req.kind, 'character')} in this reference image."},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]
    else:
        path = _file(req.guide_video)
        long = req.seconds or max(0.0, float((ENV.probe(path) or {}).get("duration") or 0) - req.start)
        image_uri = _video_frames_to_data_uri(path, [(req.start + long * (i + .5) / 6, long * (i + .5) / 6) for i in range(6)] if req.only == "wear" and long > .3 else None)
        sys_prompt = (
            "You help fill in a character-swap form. The image shows frames from the SOURCE video where ONE person will be replaced. "
            + strict +
            "Keys:\n"
            '- "target_desc": an English phrase, without a leading article, singling out the person to replace (clothing, colors, position). '
            'If only one person appears, return "".\n'
            '- "shot_note": one short Chinese sentence (40 chars max) naming who you picked, or "单人镜头，替换对象留空即可".'
        )
        user_content = [
            {"type": "text", "text": "Who in these source-video frames should be replaced?"},
            {"type": "image_url", "image_url": {"url": image_uri}},
        ]
    if req.only == "face" and has_role:
        sys_prompt += ' IMPORTANT: "role_desc" here is only about the person, as one noun phrase: sex, age impression, face shape, skin, eyes, hair length, color and style, beard, glasses or freckles if seen. No clothes, no jewelry, no pose.'
    if req.only == "wear":
        sys_prompt = strict + WEAR.format(where="in this picture" if has_role else "of this clip, seen in the same shot at several moments,")
        user_content[0] = {"type": "text", "text": "What does the main person wear?"}
    sys_prompt = sys_prompt if req.only else how.system(sys_prompt, strict + (
        'Key: "role_desc": English description of what the image shows, one noun phrase.' if has_role and req.kind in ("place", "prop") else
        'Keys: "role_desc": English description of the character in the image; "char_type": "realistic", "cartoon_3d" or "anime"; "is_turnaround": true only for a sheet with several views of one character; "crop_warning": "".'
        if has_role else 'The image shows frames of a video. Keys: "target_desc": English phrase singling out the person to replace, "" when only one appears; "shot_note": one short Chinese sentence naming who you picked.'))

    try:
        resp = _post_chat_completion(
            _llm_chat_url(cfg["llm_api_base"]),
            headers=_llm_headers(cfg.get("llm_api_key", "")),
            payload={
                "model": model_name,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_content},
                ],
                "temperature": 0.2,
                "max_tokens": 1200,
            },
            timeout=60,
        )
    except requests.exceptions.Timeout as exc:
        raise HTTPException(status_code=504, detail="看图识别超时（60秒），请重试。") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用大模型接口失败：{exc}") from exc
    if not resp.ok:
        raise _vision_error(resp, model_name)

    raw_text = _extract_llm_content(resp.json())
    try:
        parsed = _parse_llm_json(raw_text)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="模型返回内容不是有效 JSON，请重试或更换视觉模型。") from exc

    if req.only == "wear":
        said = parsed.get("wear") or next((v for v in parsed.values() if v and isinstance(v, (str, list))), "")
        said = " ".join((", ".join(map(str, said)) if isinstance(said, list) else str(said)).split()).rstrip(".")
        if not said:
            raise HTTPException(status_code=502, detail="模型没有读出衣服，请重试。")
        return {"ok": True, "model": model_name, "wear": said}
    if has_role:
        char_type = str(parsed.get("char_type") or "").strip().lower()
        return {
            "ok": True,
            "model": model_name,
            "role_desc": str(parsed.get("role_desc") or "").strip(),
            "char_type": char_type if char_type in ("realistic", "cartoon_3d", "anime") else "realistic",
            "is_turnaround": str(parsed.get("is_turnaround")).strip().lower() in ("true", "1", "yes"),
            "crop_warning": str(parsed.get("crop_warning") or "").strip(),
        }
    target_desc = str(parsed.get("target_desc") or "").strip()
    return {
        "ok": True,
        "model": model_name,
        "target_desc": re.sub(r"^(the|a|an)\s+", "", target_desc, flags=re.I) if target_desc else "",
        "shot_note": str(parsed.get("shot_note") or "").strip(),
    }


def run_ai_write_prompt(req: AiWritePromptReq) -> dict[str, Any]:
    how = use("image" if req.mode == "image" else "video")
    cfg = how.cfg
    if not _llm_configured(cfg):
        raise HTTPException(status_code=400, detail="尚未配置大模型接口，请到『设置 · LLM』填写支持看图的模型。")
    model_name = (cfg.get("llm_model") or "").strip()
    if not model_name:
        raise HTTPException(status_code=400, detail="请先在『设置』填写模型名称。")
    if req.mode not in ("image", "video_standard", "video_multiref", "video_fl2va"):
        raise HTTPException(status_code=400, detail=f"无效的写词模式：{req.mode}")

    image_uris = [_image_to_data_uri(_file(p)) for p in req.images[:9] if p.strip()]
    canvas = _file(req.canvas) if req.mode == "image" and req.canvas.strip() else None
    if not image_uris and not canvas:
        raise HTTPException(status_code=400, detail="没有参考图时请先写几句草稿，再点「AI 扩写」。")

    pics = ", ".join(f"<Picture {i}>" for i in range(1, len(image_uris) + 1))
    unseen = [t.strip() for t in req.other_refs if re.fullmatch(r"<(?:Video|Audio) \d+>", t.strip())]
    notes = (req.user_text or "").strip()
    sec_val = max(1.0, float(req.seconds or 5.0))
    eff_sec = seconds_to_frames(sec_val) / 24.0
    req_beats = len(req.windows) if len(req.windows) > 1 else 1
    notes_line = (
        f" The user's notes: \"{notes[:1200]}\". Use them for scene, action, mood and spoken lines."
        if notes
        else " The user wrote no notes: choose a natural scene and action fitting the pictures."
    )
    unseen_line = (
        " Also reference unseen attachments: " + ", ".join(unseen) + "."
        if unseen
        else ""
    )

    content: list[dict[str, Any]] = [{"type": "text", "text": (f"Notes: {notes}" if notes else "No notes.") + " Write the prompt."}]
    for i, uri in enumerate(image_uris, 1):
        content.append({"type": "text", "text": f"<Picture {i}>:"})
        content.append({"type": "image_url", "image_url": {"url": uri}})
    if canvas:
        content += [{"type": "text", "text": "The picture that is repainted. It has no <Picture N> tag:"}, {"type": "image_url", "image_url": {"url": _image_to_data_uri(canvas)}}]
        if req.mask.strip():
            with tempfile.TemporaryDirectory(prefix="forgehub_write_") as tmp:
                red = _image_to_data_uri(Path(reddened(str(canvas), str(Path(tmp) / "red.png"), mask=str(_file(req.mask)))))
            content += [{"type": "text", "text": "The same picture with red over the area that gets repainted. Only you see this copy: never mention it or the red."}, {"type": "image_url", "image_url": {"url": red}}]

    route = resolve_h3_skill_route(
        mode=req.mode,
        image_count=len(image_uris),
        frame_role=req.frame_role,
    )
    if route is not None:
        rules = _build_h3_video_prompt_rules(
            sec_val, req.windows, is_multiref=route.is_multiref
        )
        if route.h3_input_mode == "Ref2VA":
            task_instruction = (
                f"Generate a complete MiniMax-H3 Ref2VA prompt from attached reference images ({pics}). "
                f"Keep all <Picture N>, <Subject N>, <Video N>, and <Audio N> tags consistent.{unseen_line}{notes_line}"
            )
        elif route.h3_input_mode == "FL2VA":
            task_instruction = (
                f"Generate a complete MiniMax-H3 FL2VA prompt connecting first frame <Picture 1> to last frame <Picture 2> "
                f"with a smooth, continuous physical path.{notes_line}"
            )
        elif route.h3_input_mode == "L2VA":
            task_instruction = (
                "Generate a complete MiniMax-H3 L2VA prompt where <Picture 1> is the final frame. "
                f"Infer a plausible opening state and converge smoothly onto <Picture 1> at the end.{notes_line}"
            )
        else:
            task_instruction = (
                "Generate a complete MiniMax-H3 I2VA prompt where <Picture 1> is the starting frame. "
                f"Anchor [Shot 1] on the subjects, clothing, composition, and scene in <Picture 1> before moving forward.{notes_line}"
            )
        out, validation = _execute_h3_skill_chat(
            how=how,
            model_name=model_name,
            route=route,
            task_instruction=task_instruction,
            runtime_rules=rules,
            user_content=content,
            eff_sec=eff_sec,
            req_beats=req_beats,
            timeout=90 if req_beats < 3 else 30 * req_beats,
            use_vision_error=True,
        )
        return {
            "ok": True,
            "prompt": out,
            "model": model_name,
            "window_beats": req_beats,
            "skill_id": route.skill_id,
            "h3_input_mode": route.h3_input_mode,
            "h3_guide": route.h3_guide,
            "h3_validation": validation,
        }

    # Non-H3-video mode: H3-Image still-image prompt (does NOT load H3 video skill)
    sys_prompt = _build_h3_image_system_prompt(
        image_count=len(image_uris),
        pics=pics,
        image_submode=req.image_submode,
        facefix=req.facefix,
        aspect=req.aspect,
        notes_line=notes_line + _layout_note(req.layout),
        is_vision=True,
    )
    sys_prompt = how.system(sys_prompt, _image_task(req, pics) + notes_line)

    try:
        resp = _post_chat_completion(
            _llm_chat_url(cfg["llm_api_base"]),
            headers=_llm_headers(cfg.get("llm_api_key", "")),
            payload={
                "model": model_name,
                "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": content}],
                "temperature": 0.35,
                "max_tokens": 3000,
            },
            timeout=90,
        )
    except requests.exceptions.Timeout as exc:
        raise HTTPException(status_code=504, detail="AI 写词超时（90秒），请重试。") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用大模型接口失败：{exc}") from exc
    if not resp.ok:
        if canvas and not image_uris and notes:              # a model without eyes still has the user's words
            return run_polish_prompt(PolishPromptReq(mode="image", raw_text=notes, image_submode=req.image_submode, facefix=req.facefix, aspect=req.aspect, layout=req.layout))
        raise _vision_error(resp, model_name)

    out = _clean_model_output(_extract_llm_content(resp.json()))
    if not out:
        raise HTTPException(status_code=502, detail="模型返回了空内容，请重试。")
    return {"ok": True, "prompt": out, "model": model_name, "window_beats": req_beats}


def _layout_note(layout: str) -> str:
    return f" The program puts these sentences after the prompt, so do not repeat them and make the rest fit them: {layout}" if layout.strip() else ""


def _image_task(req: AiWritePromptReq | PolishPromptReq, pics: str) -> str:
    where = " The prompt is for repainting a masked area only." if req.image_submode == "inpaint" else ""
    canvas = f" The canvas is {req.aspect}." if req.aspect and req.aspect not in ("auto", "custom") else ""
    refs = f" Reference pictures: {pics}; name them by these tags." if pics else ""
    return f"Write the prompt for ONE still image. {ENGLISH}{where}{canvas}{refs}{_layout_note(req.layout)} Output ONLY the finished prompt as plain text."


def run_polish_prompt(req: PolishPromptReq) -> dict[str, Any]:
    how = use("image" if req.mode == "image" else "swap" if req.mode in ("swap", "viggle_edit") else "video")
    cfg = how.cfg
    scene_note = (getattr(req, "swap_scene_note", "") or "").strip()
    text = req.raw_text.strip() or (scene_note if req.mode in ("swap", "viggle_edit") else "")
    if not text:
        raise HTTPException(status_code=400, detail="请先输入画面或角色要点，再调用 AI 扩写")
    if not _llm_configured(cfg):
        raise HTTPException(status_code=400, detail="尚未在『设置 · LLM』配置大模型接口；无 AI 接口时可直接手写或使用模板。")

    model_name = (cfg.get("llm_model") or "deepseek-chat").strip() or "deepseek-chat"
    base_url = _llm_chat_url(cfg["llm_api_base"])
    sec_val = max(1.0, float(req.seconds or 5.0))
    eff_sec = seconds_to_frames(sec_val) / 24.0
    req_beats = len(req.windows) if len(req.windows) > 1 else 1

    roles_list = list(getattr(req, "extra_ref_roles", None) or [])
    eff_extra_count = max(0, int(req.extra_ref_count or 0))
    if eff_extra_count == 0 and any(str(r or "").strip() for r in roles_list):
        eff_extra_count = max(idx + 1 for idx, r in enumerate(roles_list) if str(r or "").strip())
    if eff_extra_count > 0:
        role_clauses = [
            f"<Picture {idx + 2}> ({role_text(roles_list[idx] if idx < len(roles_list) else '')})"
            for idx in range(eff_extra_count)
        ]
        swap_extra_hint = "Reference additional assets with exact roles: " + "; ".join(role_clauses) + ". "
    else:
        swap_extra_hint = ""
    swap_scene_hint = (
        f' Incorporate the user\'s pre-write scene/action/camera guidance: "{scene_note[:800]}".'
        if scene_note
        else ""
    )
    user_prompt_input = (
        f"{text}\n\n[Scene/Action Guidance]: {scene_note}"
        if (scene_note and req.mode in ("swap", "viggle_edit") and scene_note != text)
        else text
    )

    route = resolve_h3_skill_route(
        mode=req.mode,
        prompt_style=req.prompt_style,
        image_count=req.image_count,
        frame_role=req.frame_role,
        has_ref_image=req.has_ref_image,
    )

    if route is not None:
        rules = _build_h3_video_prompt_rules(
            sec_val, req.windows, is_multiref=route.is_multiref
        ) if req.mode != "viggle_edit" else "The clip sets the length: times are those of <Video 1>, and all of the draft's times are right. overall_soundscape: the source soundtrack continues throughout, unless the draft says otherwise. non_diegetic_music: N/A."
        if req.mode == "swap":
            target_raw = req.target_desc.strip()
            if target_raw:
                target_subject = f"the blurred {target_raw}" if req.blur_mode != "none" else f"the {target_raw}"
            else:
                target_subject = "the blurred person" if req.blur_mode != "none" else "the main person"
            turnaround_hint = (
                "<Picture 1> is a multi-view character sheet of ONE character; render only ONE character. "
                if req.is_turnaround
                else ""
            )
            type_hint = {
                "cartoon_3d": "The character is a 3D cartoon/chibi mascot: preserve original head-to-body ratio and compact cartoon proportions. ",
                "anime": "The character is a stylized anime character: keep anime facial proportions, hair, outfit and shading. ",
            }.get(req.char_type, "The character is a realistic human: keep concrete face, hair and clothing fabric traits. ")
            bg_clause = (
                "Preserve the scene background, camera motion, and lighting from <Video 1>."
                if req.keep_bg
                else "Preserve the motion rhythm and camera movement from <Video 1>."
            )
            task_instruction = (
                "Rewrite the user's character-swap draft into a complete MiniMax-H3 Ref2VA 6-section video-editing prompt. "
                f"{type_hint}{turnaround_hint}{swap_extra_hint}"
                f"Replace {target_subject} in <Video 1> with <Subject 1> from <Picture 1>. {bg_clause}{swap_scene_hint}"
            )
        elif req.mode == "viggle_edit":
            bg = next((i for i, r in enumerate(roles_list, 2) if str(r).strip().lower() == "bg"), 2)
            task_instruction = (
                "Rewrite the user's draft into a complete 6-section prompt for Viggle Remake, a video editing model. Describe the finished target video, never give an order. "
                f"The person of <Video 1>{f' ({req.target_desc.strip()})' if req.target_desc.strip() else ''} becomes the character of <Picture 1>, and the whole setting becomes the place of <Picture {bg}>. {swap_extra_hint}"
                "subject_definitions: <Video 1> is the source video for the target video edit; <Subject 1> is the new character with the full look; <Subject 2> is the old setting; <Subject 3> is the new place. "
                "retention_analysis is followed to the letter: camera motion, framing, body movement, expressions and timing of <Video 1> are copied frame for frame, while the old look and the old setting are said to be replaced in every frame, "
                "with the new ground, background, light and a shadow on the new ground. detailed_description: keep every action and every time the draft gives, in their order, and invent none. "
                f"Keep all tags.{swap_scene_hint}"
            )
        elif route.h3_input_mode == "Ref2VA":
            task_instruction = (
                "Rewrite the user's multi-reference video draft into a complete MiniMax-H3 Ref2VA 6-section prompt. "
                "Keep all <Picture N>, <Video N>, <Audio N>, and <Subject N> tags consistent."
            )
        elif route.h3_input_mode == "FL2VA":
            task_instruction = (
                "Rewrite the user's draft into a complete MiniMax-H3 FL2VA prompt connecting first frame <Picture 1> "
                "to last frame <Picture 2> along a continuous physical path."
            )
        elif route.h3_input_mode == "L2VA":
            task_instruction = (
                "Rewrite the user's draft into a complete MiniMax-H3 L2VA prompt where <Picture 1> is the final frame, "
                "inferring a plausible opening state and landing smoothly on <Picture 1>."
            )
        elif route.h3_input_mode == "I2VA":
            task_instruction = (
                "Rewrite the user's draft into a complete MiniMax-H3 I2VA prompt anchored on <Picture 1> as the starting frame, "
                "preserving any <Picture N> tags verbatim."
            )
        else:
            task_instruction = (
                "Rewrite the user's draft into a complete MiniMax-H3 T2VA prompt with concrete camera moves, "
                "continuous physical actions, and synchronized sound."
            )

        out, validation = _execute_h3_skill_chat(
            how=how,
            model_name=model_name,
            route=route,
            task_instruction=task_instruction,
            runtime_rules=rules,
            user_content=user_prompt_input,
            eff_sec=eff_sec,
            req_beats=req_beats,
            timeout=90 if req_beats < 3 else 30 * req_beats,
            use_vision_error=False,
        )
        return {
            "prompt": out,
            "engine": "llm",
            "window_beats": req_beats,
            "skill_id": route.skill_id,
            "h3_input_mode": route.h3_input_mode,
            "h3_guide": route.h3_guide,
            "h3_validation": validation,
        }

    # Non-H3-video modes: concise swap, viggle_edit, and H3-Image (never load H3 video skill)
    if req.mode == "swap":
        target_raw = req.target_desc.strip()
        if target_raw:
            target_subject = f"the blurred {target_raw}" if req.blur_mode != "none" else f"the {target_raw}"
        else:
            target_subject = "the blurred person" if req.blur_mode != "none" else "the main person"
        turnaround_hint = (
            "<Picture 1> is a multi-view character sheet of ONE character; render only ONE character. "
            if req.is_turnaround
            else ""
        )
        type_hint = {
            "cartoon_3d": "The character is a 3D cartoon/chibi mascot: preserve original head-to-body ratio and compact cartoon proportions. ",
            "anime": "The character is a stylized anime character: keep anime facial proportions, hair, outfit and shading. ",
        }.get(req.char_type, "The character is a realistic human: keep concrete face, hair and clothing fabric traits. ")
        bg_clause = (
            "Preserve the scene background, camera motion, and lighting from <Video 1>."
            if req.keep_bg
            else "Preserve the motion rhythm and camera movement from <Video 1>."
        )
        sys_prompt = (
            "You are the official prompt engineer for sfumato-ai/tela character swap. "
            f"{type_hint}{turnaround_hint}{swap_extra_hint}"
            f"Start with 'Replace {target_subject} in <Video 1> with the character from <Picture 1>', repeating the same actions. {bg_clause}{swap_scene_hint} Output ONLY the prompt."
        )
        fixed = (f"Rewrite the user's draft into a prompt that replaces {target_subject} in <Video 1> with the character from <Picture 1>. "
                 f"{type_hint}{turnaround_hint}{swap_extra_hint}{bg_clause}{swap_scene_hint} Output ONLY the finished prompt as plain text.")
    elif req.mode == "viggle_edit":
        sys_prompt = (
            "You are a video editing prompt engineer for Viggle Remake (sfumato-ai/tela). "
            f"{swap_extra_hint}Rewrite the user's video edit instruction into a clear, concise English instruction "
            f"describing the exact visual edit while preserving camera motion, lighting consistency, and any <Picture N> / <Video 1> tags.{swap_scene_hint} "
            "Output ONLY the prompt text with no markdown fences."
        )
        fixed = (f"Rewrite the user's instruction for editing <Video 1> into an English instruction for a video editing model. {swap_extra_hint}{swap_scene_hint} "
                 "Keep the tags. Output ONLY the finished instruction as plain text.")
    else:
        img_cnt = max(0, int(req.image_count or (1 if req.has_ref_image else 0)))
        img_pics = ", ".join(f"<Picture {i}>" for i in range(1, img_cnt + 1))
        sys_prompt = _build_h3_image_system_prompt(
            image_count=img_cnt,
            pics=img_pics,
            image_submode=req.image_submode,
            facefix=req.facefix,
            aspect=req.aspect,
            notes_line=_layout_note(req.layout),
            is_vision=False,
        )
        fixed = "Rewrite the user's draft. " + _image_task(req, img_pics)
    sys_prompt = how.system(sys_prompt, fixed)

    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt_input}],
        "temperature": 0.35,
    }
    if req.mode == "image":
        payload["max_tokens"] = 1500

    try:
        resp = _post_chat_completion(
            base_url,
            headers=_llm_headers(cfg.get("llm_api_key", "")),
            payload=payload,
            timeout=60,
        )
        if not resp.ok:
            raise HTTPException(status_code=502, detail=f"大模型接口返回错误 ({resp.status_code}): {resp.text[:160]}")
        return {"prompt": _clean_model_output(_extract_llm_content(resp.json())), "engine": "llm", "window_beats": req_beats}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用大模型 API 失败: {exc}") from exc
