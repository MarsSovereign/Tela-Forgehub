"""From a shot's saved parameters to everything one render job needs."""
from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any, Callable

from ..models import resolve
from .compile_video import Ctx, align32, brief, compile_refined, compile_relay, compile_video, without_guide, format_refs, other_refiner, refiner_block, is_audio, is_video, missing_inputs, parse_ref, relay_block, seconds_to_frames, size_of, stops_at, total_steps
from .continuity import Hold, trim_media_command
from ..material import GEN, silent
from .extend import hold_clip, in_the_middle
from .face_motion import acts, fit
from .params import SwapParams, VideoParams
from .prepare_video import prepare_video, reminders
from . import kept_pass as KP
from . import motion as MO
from . import reframe as RF
from . import segments as SEG
from . import windows as W
from .swap import compile_swap, compile_two, missing_swap_inputs, prepare_swap, settle, swap_prompt, swap_reminders, swap_size, two_runs

FILE_FIELDS = ("ref_image", "first_frame", "last_frame", "canvas_path", "mask_path", "dub_video", "extend_clip", "audio_file", "control_media",
               "guide_video", "role_image", "ref_mask", "rf_src", "rf_first", "motion_video", "motion_clip", "motion_role", "motion_role_of", "brief_ref")


class NotReady(Exception):
    """missing: required fields left empty. reminders: things to know first; the user may render anyway."""

    def __init__(self, missing: list[str] | None = None, reminders: list[dict] | None = None):
        super().__init__("not ready")
        self.missing, self.reminders = missing or [], reminders or []


def from_m2(d: dict[str, Any]) -> dict[str, Any]:
    """Parameters saved by the M1/M2 screens (nested, own names) in today's field names."""
    if "loras" not in d and "mode" not in d:
        return d
    loras = [x for x in d.get("loras") or [] if x.get("name")]
    lat, up, mask, audio = (d.get(k) or {} for k in ("latent", "upscale", "mask", "audio"))
    out = {k: d[k] for k in ("prompt", "checkpoint", "text_encoder", "sampler", "steps", "knots", "cfg", "shift", "seconds",
                             "seed", "first_frame", "last_frame", "denoise", "facefix", "dit_quant", "attn_quant",
                             "step_cache") if d.get(k) not in (None, "")}
    out |= {"prompt_neg": d.get("negative", ""), "aspect": "custom", "size": f"{d.get('width', 320)}x{d.get('height', 576)}",
            "video_submode": {"i2v": "fl2va", "fl2v": "fl2va", "ref": "multiref", "canvas": "inpaint"}.get(d.get("mode", ""), "standard"),
            "canvas_path": d.get("canvas", ""), "mask_path": mask.get("path", ""), "mask_invert": mask.get("invert", False),
            "mask_grow": mask.get("grow", 0), "mask_feather": mask.get("feather", 0),
            "ref_items": [r["path"] + (f":{r['size']}" if r.get("size") else "") + (f":w{r['windows']}" if r.get("windows") else "")
                          + (":prompt" if r.get("prompt_only") else "") for r in d.get("refs") or [] if r.get("path")],
            "audio_mode": "custom_file" if audio.get("mode") == "file" else audio.get("mode", "generate"),
            "audio_file": audio.get("path", ""), "audio_lock_start": audio.get("start"), "audio_lock_end": audio.get("end"),
            "extra_args": d.get("extra", ""), "spark_mode": "off" if d.get("spark") == "off" else "on"}
    if loras:
        out |= {"lora": loras[0]["name"], "lora_strength": loras[0].get("strength", 1.0),
                "lora_mode": loras[0].get("mode", "auto"), "lora_enabled": loras[0].get("enabled", True),
                "extra_loras": [{"file": x["name"], "strength": x.get("strength", 1.0), "mode": x.get("mode", "auto"),
                                 "enabled": x.get("enabled", True)} for x in loras[1:]]}
    if lat.get("mode") in ("split", "refine", "same"):
        out |= {"latent_upscaler": "same_size" if lat["mode"] == "same" else lat.get("model", ""),
                "latent_upscaler_mode": "split" if lat["mode"] == "split" else "refine", "latent_upscaler_ratio": lat.get("ratio", 0.5),
                "latent_upscaler_s2": lat.get("s2", 0) if lat["mode"] == "split" else 0,
                "latent_upscaler_denoise": lat.get("denoise", 0.45), "latent_upscaler_steps": lat.get("steps", 0),
                "latent_upscaler_sampler": lat.get("sampler", "")}
    if up.get("name", "off") != "off":
        out |= {"upscaler": up["name"], "upscaler_scale": up.get("scale", 2)}
    return out


def make_ctx(models: dict[str, list[dict]], settings, probe: Callable[[str], dict], preview: str) -> Ctx:
    def look(kind: str, name: str) -> str:
        try:
            return resolve(models, kind, name)
        except KeyError:
            base = name.replace("\\", "/").split("/")[-1].lower()      # records from another folder layout
            return next((m["path"] for m in models.get(kind, []) if m["name"].split("/")[-1].lower() == base), "")

    def find(kind: str, hint: str) -> str:
        pool = models.get("vae" if kind == "upscaler_vae" else kind, [])
        return next((m["path"] for m in pool if hint in m["name"].lower()), "")

    return Ctx(tela_exe=settings.tela_exe, resolve=look, find=find, preview=preview, probe=probe,
               vram_budget_gb=settings.vram_budget_gb, text_quant=settings.text_quant,
               ram_flags=settings.ram_flags(), gpu_device=settings.gpu_device, gpu_limit=settings.gpu_limit)


JOINABLE = ("standard", "multiref", "fl2va")        # ways of rendering that can hang on a neighbour's frames


def _paths(p: VideoParams | SwapParams, absolute: Callable[[str], str]) -> dict[str, Any]:
    """Every field that names a file, with its full path."""
    is_swap = isinstance(p, SwapParams)

    def full(x: str) -> str:                        # the project stores its own files relative to its folder
        path = parse_ref(x)["path"]
        return absolute(path) + x.strip()[len(path):]

    upd: dict[str, Any] = {k: full(v) for k in FILE_FIELDS if (v := getattr(p, k, ""))}
    many = "extra_ref_images" if is_swap else "ref_items"
    upd[many] = [full(x) for x in getattr(p, many) if x.strip()]
    if is_swap:
        upd["swap_people"] = [{**x, "image": full(str(x["image"])) if str(x.get("image") or "").strip() else ""} for x in p.swap_people]
    else:
        upd["mid_frames"] = [{**m, "file": full(str(m["file"]))} for m in p.mid_frames if str(m.get("file") or "").strip()]
        upd["dub_voices"] = [full(x) for x in p.dub_voices if x.strip()]
        upd["ref_trims"] = {full(k): v for k, v in p.ref_trims.items()}
        upd["material"] = {full(k): {**m, **({"owner": full(o)} if "/" in (o := str(m.get("owner") or "")) or "\\" in o else {})} for k, m in p.material.items() if isinstance(m, dict)}
        upd["rf_regions"] = [{**x, "mask": full(str(x["mask"]))} for x in p.rf_regions if str(x.get("mask") or "").strip()]
        if p.face_motion:
            upd["face_motion"] = {**p.face_motion, **{k: full(str(v)) for k in ("mesh", "src") if (v := p.face_motion.get(k))}}
    return upd


def words_of(raw: dict[str, Any], *, absolute: Callable[[str], str], cast: Callable) -> str:
    """The prompt as it is sent, with everybody and everything it names in place. Nothing has to be ready for that."""
    p = VideoParams(**from_m2(raw))
    p = p.model_copy(update=_paths(p, absolute))
    return cast(p.model_copy(update={"prompt": W.filled(p.prompt)}) if W.on(p) else p).prompt


def check_shot(raw: dict[str, Any], *, absolute: Callable[[str], str], ctx: Ctx, confirmed: bool = False, scale: float = 1.0,
               joined: bool = False, cast: Callable = lambda p: p) -> VideoParams | SwapParams:
    """The shot's parameters with full paths and a fixed seed. Raises NotReady instead of changing or guessing anything.
    joined: it takes frames from a neighbour, so a missing first or last frame is not missing.
    cast: puts the characters named in the prompt in place; what they bring counts as given."""
    is_swap = raw.get("video_submode") == "swap"
    p = SwapParams(**raw) if is_swap else VideoParams(**from_m2(raw))

    upd = _paths(p, absolute)
    if not is_swap and p.video_submode in GEN and not p.control_media.strip():
        upd["controlnet"] = "off"                    # for a generated shot the control picture or video is the switch; a net alone does nothing
    if p.seed < 1:                                  # tela draws its own for 0 and -1; fix one so the take can be repeated
        upd["seed"] = 1 + secrets.randbelow(2**31 - 1)
    p = p.model_copy(update=upd)
    if is_swap:
        p = settle(MO.alone(p))

    if scale != 1.0 and RF.is_reframe(p):
        p = p.model_copy(update={"rf_short": align32(p.rf_short * scale)})
    elif scale != 1.0:                              # a draft: the same shot, smaller
        full_size = swap_size(p, ctx.probe(p.guide_video) or {}) if is_swap else size_of(p, ctx.probe)
        w, h = (align32(int(x) * scale) for x in full_size.split("x"))
        p = p.model_copy(update={"aspect": "custom", "size": f"{w}x{h}"})

    given = p if is_swap else cast(p)
    missing = missing_swap_inputs(p) if is_swap else [*missing_inputs(given), *RF.missing(given)]
    if is_swap and MO.kind(p) in MO.UNDER and not MO.lora_of(p, ctx.resolve):
        missing.append("motion_lora")
    if joined:
        missing = [x for x in missing if x != "first_frame"]
    if missing:
        raise NotReady(missing=missing)
    notes = [] if confirmed else (swap_reminders if is_swap else reminders)(given, ctx.probe)
    if joined and not confirmed and (p.latent_upscaler or "off") not in ("off", "none", "same_size") and p.latent_upscaler_mode == "upscale_only":
        notes.append({"code": "join_upscale_only"})      # tela takes a kept beginning into a second pass, not into a bare upscale
    if other_refiner(p) and not confirmed and (why := refiner_block(p, joined or (SEG.on(p) and len(SEG.spans(p, ctx.probe(p.guide_video) or {})) > 1 if is_swap else in_parts(p, ctx.probe)))):
        notes.append({"code": f"refiner_{why}"})
    if not is_swap and p.relay and not confirmed and (why := relay_block(given, joined)):
        notes.append({"code": f"relay_{why}"})
    if not is_swap and RF.is_reframe(p) and not confirmed:
        if p.rf_lora != "off" and not ctx.resolve("lora", p.rf_lora or RF.LORA):
            notes.append({"code": "reframe_lora", "file": p.rf_lora or RF.LORA})
        if not Path(parse_ref(p.rf_src)["path"]).is_file():
            notes.append({"code": "file_missing", "file": p.rf_src})
    if notes:
        raise NotReady(reminders=notes)
    return p


def _trim_refs(p: VideoParams, *, probe: Callable[[str], dict], ffmpeg: str, tmp_dir: Path, seconds: float, joined: bool) -> tuple[VideoParams, list, list[str]]:
    """Only the chosen part of a reference video or sound; the sound file that drives the shot starts where it was told to."""
    pre: list[list[str]] = []
    temp: list[str] = []

    def part(path: str, a: float, b: float | None, mute: bool = False) -> str:
        out = str(tmp_dir / f"part_{secrets.token_hex(4)}{'.wav' if is_audio(path) else '.mp4'}")
        pre.append(trim_media_command(ffmpeg, path, out, a, b, probe(path) or {}, mute))
        temp.append(out)
        return out

    items = []
    for x in p.ref_items:
        path = parse_ref(x)["path"]
        a, b = ((p.ref_trims.get(path) or [None, None]) + [None])[:2]
        mute = is_video(path) and silent(p, path) and bool((probe(path) or {}).get("has_audio"))
        items.append(part(path, float(a or 0), None if b is None else float(b), mute) + x.strip()[len(path):]
                     if (a or b is not None or mute) and (is_audio(path) or is_video(path)) else x)
    upd: dict[str, Any] = {"ref_items": items}
    if p.audio_mode == "custom_file" and p.audio_start > 0 and p.audio_file and not joined:
        upd["audio_file"] = part(p.audio_file, p.audio_start, p.audio_start + seconds)
    return p.model_copy(update=upd), pre, temp


def sound_of(p: VideoParams) -> tuple[str, str, float]:
    """(generate | lock | mute, sound file, its start) for a shot that hangs on a neighbour."""
    if p.audio_mode == "none":
        return "mute", "", 0.0
    if p.audio_mode == "custom_file":
        return "lock", p.audio_file, p.audio_start
    if p.audio_mode == "forced":
        items = [parse_ref(x)["path"] for x in p.ref_items if x.strip()]
        src = next((x for x in items if is_audio(x)), "") or next((x for x in items if is_video(x)), "")
        return ("lock", src, 0.0) if src else ("generate", "", 0.0)
    return "generate", "", 0.0


# tela hands every option and the whole prompt to ffmpeg as one argument to store them in the video. A Windows command
# line ends at 32,767 characters, so a very long prompt would fail at the very end of the render (WinError 206).
SPEC_LIMIT = 24000


def spec_flags(cmd: list[str], texts: list[str]) -> list[str]:
    """Past the limit the parameters go to a .json next to the video. Nothing when the user chose a way."""
    size = sum(len(x) + 6 for x in cmd) + sum(len(json.dumps(x, ensure_ascii=False)) for x in texts)
    return ["--metadata", "sidecar"] if size * 1.15 >= SPEC_LIMIT and "--metadata" not in cmd else []


HoldFor = Callable[[VideoParams, int], Hold]         # (parameters, new frames) -> what the render is tied to


def again(p: VideoParams, probe: Callable[[str], dict]) -> dict:
    """tela cannot go on into a second pass from what the first one left: with the same seed the whole is rendered at once. The size it is to have."""
    if (p.latent_upscaler or "off").strip().lower() in ("", "off", "none"):
        return {}
    return {"again": True, "size": size_of(p, probe)}


def _in_parts(p: SwapParams, *, ctx: Ctx, ffmpeg: str, tmp_dir: Path, out: str, kept: list | None, upto: int | None = None) -> dict[str, Any]:
    info = ctx.probe(p.guide_video) or {}

    def part(q: SwapParams, made: str, guide: str, audio: str, media: list[str], beside: str = "", frames: int = 0):
        text = swap_prompt(q, keep_audio=audio != "generate" and audio != "none" and p.audio_mode in ("auto", "forced", ""))
        tag, neg = secrets.token_hex(4), q.prompt_neg.strip()
        files = [tmp_dir / f"{tag}.txt", *([tmp_dir / f"{tag}_neg.txt"] if neg else [])]
        for f, words in zip(files, (text, neg)):
            f.write_text(words, encoding="utf-8", newline="\n")
        texts = {"prompt_file": str(files[0]), "neg_file": str(files[1]) if neg else ""}
        make = lambda r, o: compile_swap(r, ctx, o, size=size, guide=guide, audio=audio, held=media, beside=beside, frames=frames, **texts)      # noqa: E731
        plan = compile_two(q, ctx, made, make, size=size, guide=guide, beside=beside, frames=frames, **texts) if MO.kind(q) == "swap" and two_runs(q, bool(media)) else make(q, made)
        plan.cmd[-2:-2] = spec_flags(plan.cmd, [text, neg])
        return plan, [str(f) for f in files]
    size = swap_size(p, info)
    steps = SEG.plan_segments(p, info=info, size=size, ffmpeg=ffmpeg, tmp_dir=tmp_dir, out=out, compile_part=part, kept=kept, upto=upto)
    w, h = size.split("x")
    text = W.SEP.join(swap_prompt(SEG.part_params(p, x, k), keep_audio=p.audio_mode in ("auto", "forced")) for k, x in enumerate(SEG.spans(p, info))) if p.custom_prompt.strip() else swap_prompt(p, keep_audio=p.audio_mode in ("auto", "forced"))
    return {**{k: v for k, v in steps.items() if k not in ("source_clip", "size")},
            "params": p.model_dump() | {"width": int(w), "height": int(h), "video_submode": "swap", "prompt": text, "source_clip": steps["source_clip"]}}


def edited_clip(p: VideoParams) -> str:
    """The video that is repainted, reshaped or has things taken out of it; "" for any other way of rendering."""
    f = p.canvas_path if p.video_submode == "inpaint" else p.rf_src if RF.is_reframe(p) else ""
    f = parse_ref(f)["path"] if f.strip() else ""
    return f if f and is_video(f) else ""


def in_parts(p: VideoParams, probe: Callable[[str], dict]) -> bool:
    """Is the clip cut or divided before it is edited?"""
    f = edited_clip(p)
    if not f:
        return False
    return SEG.on(p) and len(SEG.spans(p, probe(f) or {})) > 1 or p.video_submode == "inpaint" and bool(p.guide_in or p.guide_out is not None)


def _edit_in_parts(p: VideoParams, *, ctx: Ctx, ffmpeg: str, tmp_dir: Path, out: str, kept: list | None, cast: Callable, upto: int | None = None) -> dict[str, Any]:
    shaped = RF.is_reframe(p)
    texts = W.beats(W.filled(p.prompt))
    ready = lambda q: RF.as_inpaint(q, probe=ctx.probe, ffmpeg=ffmpeg, folder=tmp_dir.parent / "reframe", resolve=ctx.resolve) if shaped else q      # noqa: E731
    one = ready(p)                                                     # the rough cut is made once and kept
    clip = parse_ref(one.canvas_path)["path"]
    info = {**(ctx.probe(edited_clip(p)) or {}), **{k: (ctx.probe(clip) or {}).get(k) for k in ("width", "height", "has_audio")}}
    mode = p.audio_mode or "auto"
    audio = "none" if mode == "none" else "own" if mode in ("auto", "forced") and info["has_audio"] else "parts"

    def part(k: int, x: dict, canvas: str, mask: str, made: str) -> dict:
        text = texts[min(k, len(texts) - 1)]
        first = parse_ref(p.rf_first)["path"] if shaped and p.rf_first.strip() else ""
        q = ready(p.model_copy(update={"prompt": text, **({"rf_first": "", "ref_items": [first, *p.ref_items]} if k and first else {})})) if shaped else p.model_copy(update={"prompt": text})
        refs = [canvas if shaped and parse_ref(r)["path"] == clip else r for r in q.ref_items]
        a = x["a"] - x["ctx"]
        q = q.model_copy(update={"canvas_path": canvas, "mask_path": mask, "mask_invert": False, "ref_items": refs, "seconds": (x["b"] - a) / 24, "seg_mode": "off", "guide_in": 0.0, "guide_out": None,
                                 "stop_after": 0, "audio_start": p.audio_start + a / 24 if mode == "custom_file" else p.audio_start})
        steps = plan_shot(q.model_dump(), absolute=lambda f: f, ctx=ctx, ffmpeg=ffmpeg, tmp_dir=tmp_dir, out=made, confirmed=True, cast=cast)
        steps.pop("params")
        if audio == "parts" and mode != "custom_file" and x["ctx"] and "--audio" in steps["command"]:      # the sound goes on as well
            at = steps["command"].index("--audio") + 1
            steps["command"][at] = f"{canvas.replace(chr(92), '/')}:0s-{round(x['ctx'] / 24 * 1000)}ms"
        return steps
    start = 0 if shaped else SEG.clip_range(p, info)[0]
    steps = SEG.plan_edit(p if not shaped else p.model_copy(update={"mask_invert": False}), info=info, canvas=clip, mask=one.mask_path, start=start, ffmpeg=ffmpeg, tmp_dir=tmp_dir, out=out,
                          part=part, audio=audio, crf=int(p.crf), kept=kept, upto=upto)
    return {**steps, "params": p.model_dump() | {"width": info["width"], "height": info["height"]}}


def plan_shot(raw: dict[str, Any], *, absolute: Callable[[str], str], ctx: Ctx, ffmpeg: str, tmp_dir: Path, out: str,
              confirmed: bool = False, scale: float = 1.0, hold: HoldFor | None = None, cast: Callable = lambda p: p, go: dict | None = None, kept: list | None = None, first_pass: Path | None = None, upto: int | None = None) -> dict[str, Any]:
    """Job fields for one take. kept: finished parts of a clip made in parts; upto: none behind that many are made. go: the version it goes on from, see compile_video.
    first_pass: where the first of two renders is kept when the second fails (kept_pass.py). `half` in the answer: the render stops on the way."""
    p = check_shot(raw, absolute=absolute, ctx=ctx, confirmed=confirmed, scale=scale, joined=hold is not None, cast=cast)
    is_swap = isinstance(p, SwapParams)
    asked = p
    tmp_dir.mkdir(parents=True, exist_ok=True)
    if is_swap and SEG.on(p) and len(SEG.spans(p, ctx.probe(p.guide_video) or {})) > 1:
        return _in_parts(p, ctx=ctx, ffmpeg=ffmpeg, tmp_dir=tmp_dir, out=out, kept=kept, upto=upto)
    if not is_swap and not hold and not go and in_parts(p, ctx.probe):
        return _edit_in_parts(p, ctx=ctx, ffmpeg=ffmpeg, tmp_dir=tmp_dir, out=out, kept=kept, cast=cast, upto=upto)
    pre: list[list[str]] = []
    temp: list[str] = []
    tie: Hold | None = None
    later = ""
    if not is_swap:
        if brief(p, hold is not None) and not go and not p.stop_after:
            q = without_guide(p)
            later = cast(q.model_copy(update={"prompt": W.filled(q.prompt)}) if W.on(q) else q).prompt
        p = cast(p.model_copy(update={"prompt": W.filled(p.prompt)}) if W.on(p) else p)
        if RF.is_reframe(p):
            p = RF.as_inpaint(p, probe=ctx.probe, ffmpeg=ffmpeg, folder=tmp_dir.parent / "reframe", resolve=ctx.resolve)
        frames = seconds_to_frames(p.seconds)
        if not hold and p.video_submode == "extend" and not in_the_middle(p):
            hold = lambda q, n: hold_clip(ffmpeg, tmp_dir, out, q, ctx.probe(q.extend_clip) or {}, max(1, round(q.seconds * 24)), size_of(q, ctx.probe), sound_of(q))  # noqa: E731
        p, pre, temp = _trim_refs(p, probe=ctx.probe, ffmpeg=ffmpeg, tmp_dir=tmp_dir, seconds=frames / 24, joined=hold is not None)
        if hold:
            tie = hold(p, frames)
            pre, temp = [*pre, *tie.pre], [*temp, *tie.temp]
        if face := acts(p):
            room = min(frames, tie.total - tie.begin) if tie else frames
            p, more, files = fit(p, ffmpeg, tmp_dir, size_of(p, ctx.probe), room, ctx.probe(face["mesh"]) or {})
            pre, temp = [*pre, *more], [*temp, *files]
    prep = (prepare_swap if is_swap else prepare_video)(p, probe=ctx.probe, ffmpeg=ffmpeg, tmp_dir=str(tmp_dir), out=out)
    prompt = swap_prompt(p, keep_audio=prep.audio == "forced") if is_swap else p.prompt
    # Prompts go through files: a Windows command line ends at 8191 characters.
    tag = secrets.token_hex(4)
    files = {"prompt": tmp_dir / f"{tag}.txt", "neg": tmp_dir / f"{tag}_neg.txt"}
    files["prompt"].write_text(prompt, encoding="utf-8", newline="\n")
    neg = p.prompt_neg.strip()
    if neg:
        files["neg"].write_text(neg, encoding="utf-8", newline="\n")
    texts = {"prompt_file": str(files["prompt"]), "neg_file": str(files["neg"]) if neg else ""}
    if is_swap:
        make = lambda q, o: compile_swap(q, ctx, o, size=prep.size, guide=prep.guide, audio=prep.audio, beside=prep.beside, frames=prep.frames, **texts)      # noqa: E731
        if two_runs(p):
            plan = compile_two(p, ctx, out, make, size=prep.size, guide=prep.guide, beside=prep.beside, frames=prep.frames, **texts)
        else:
            plan = make(p, out)
    else:
        half = 0 if go else stops_at(prep.params, tie is not None)
        stop = str(Path(out).with_suffix(".safetensors")) if half else ""
        if (prep.params.relay or later and brief(prep.params)) and not go and not relay_block(prep.params, tie is not None):
            more = {}
            if later and brief(prep.params):
                files["later"] = tmp_dir / f"{tag}_later.txt"
                files["later"].write_text(later, encoding="utf-8", newline="\n")
                more = {"later": {"ref_items": without_guide(prep.params).ref_items, "prompt_file": str(files["later"])}}
            plan = compile_relay(prep.params, ctx, out, audio_resolved=prep.audio_resolved, **more, **texts)
            plan.post_cmd[-2:-2] = spec_flags(plan.post_cmd, [prompt, neg])
        elif other_refiner(prep.params) and not half and not go and not refiner_block(prep.params, tie is not None):
            plan = compile_refined(prep.params, ctx, out, lambda q, o: compile_video(q, ctx, o, audio_resolved=prep.audio_resolved, **texts), **texts)
            plan.post_cmd[-2:-2] = spec_flags(plan.post_cmd, [prompt, neg])
        else:
            plan = compile_video(prep.params, ctx, out, audio_resolved=prep.audio_resolved, hold=tie, stop=stop, go=go, **texts)
    plan.cmd[-2:-2] = spec_flags(plan.cmd, [prompt, neg])
    w, h = plan.output_size.split("x")
    steps = {"command": plan.cmd, "stage2": plan.post_cmd, "pre": [*pre, *prep.pre],
            "post": [*prep.post, *(tie.post if tie else [])],
            "temp_files": [*temp, *prep.temp_files, *map(str, files.values()), *([plan.stage2_out, str(Path(plan.stage2_out).with_suffix(".json"))] if plan.stage2_out else [])],
            **({"half": {"file": stop, "step": half, "of": total_steps(prep.params), **again(prep.params, ctx.probe)}} if not is_swap and half else {}),
            "params": asked.model_dump() | {"width": int(w), "height": int(h)}
            | ({"video_submode": "swap", "prompt": prompt, "source_clip": prep.source_clip} if is_swap else {})}
    if first_pass and plan.stage2_out.endswith(".safetensors"):
        return KP.go_on(steps, plan, first_pass, tmp_dir=tmp_dir, drawn=int(raw.get("seed") or 0) < 1)
    return steps
