"""One clip, swapped or edited in parts, one take.

A long clip needs far more memory and time in one go than in parts. It stays one shot: the clip is cut where the user says, at its
scene cuts, or every few seconds; the parts are rendered one after another in one job and put together again. Where a take is merely
divided, a part starts from the last frames of the one before (held by canvas and mask, as joined shots are). Behind a real scene
cut it starts afresh: there is nothing to go on from. A part made again between two that stay is held at both ends: it also lands
on the first frames of the part behind it.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
from itertools import takewhile
from pathlib import Path
from typing import Any, Callable

from . import motion as MO
from . import seams
from .compile_video import is_video, parse_ref, seconds_to_frames
from .continuity import FPS, TELA_TAGS, Source, canvas_command, cut_command, grid_total, mask_command, snap_carry, splice_command
from .params import SwapParams
from .swap_prompt import keyframe_at, swap_pins
from .windows import beats, filled

SHORTEST = 24                    # a rest shorter than this is shared out with the part before it
MODES = ("manual", "cuts", "fixed")


def clip_range(p: SwapParams, info: dict) -> tuple[int, int]:
    """(first frame of the source that is used, how many), at 24 fps: the part picked by hand, and of that the quick look if it is one."""
    total = round(float(info.get("duration") or 0) * FPS)
    if getattr(p, "video_submode", "") == "reframe":              # its own fields say where it starts and how long it is
        a = min(total, round(max(0.0, float(p.rf_start or 0)) * FPS))
        return a, min(total - a, seconds_to_frames(p.seconds))
    a = min(total, max(0, round(float(p.guide_in or 0) * FPS)))
    b = total if p.guide_out is None else min(total, round(float(p.guide_out) * FPS))
    if getattr(p, "duration_mode", "full") == "preview_5s":
        a = max(a, round(max(0.0, float(p.start_sec or 0)) * FPS))
        b = min(b, a + 124)
    return a, max(0, b - a)


def on(p: SwapParams) -> bool:
    return p.seg_mode in MODES and getattr(p, "duration_mode", "full") != "preview_5s"


def carry_of(p: SwapParams, longest: int = 0, room: int = 0) -> int:
    """Frames a part takes over, on the model's 17k+5 grid; never more than a part leaves room for, nor than there are."""
    want = snap_carry(p.seg_carry)
    for most in (longest - 17 if longest else 0, room):
        if most and want > most:
            want = 17 * ((most - 5) // 17) + 5 if most >= 5 else 0
    return want


def _divided(a: int, b: int, longest: int, carry: int) -> list[int]:
    """Where to cut [a, b) so that no part, with what it takes over, is longer than `longest`: even parts."""
    n = b - a
    if n <= longest:
        return []
    k = 1 + -(-(n - longest) // (longest - carry))
    size = -(-(n + (k - 1) * carry) // k)
    return [a + size + i * (size - carry) for i in range(k - 1)]


def spans(p: SwapParams, info: dict) -> list[dict]:
    """The parts: {a, b: frames of the used clip, hard: behind a scene cut, ctx: frames taken over, frames: what one pass comes to}."""
    start, n = clip_range(p, info)
    at: dict[int, bool] = {}
    longest = seconds_to_frames(max(1.7, float(p.seg_seconds or 5)))
    carry = carry_of(p, longest)
    if on(p) and p.seg_mode == "fixed":
        x = longest
        while x < n:
            at[x] = False
            x += longest - carry
        if at and n - (last := max(at)) < SHORTEST:
            del at[last]
            before = max(at, default=0)
            at[(before + n) // 2] = False
    elif on(p) and p.seg_mode == "cuts":
        scenes = sorted({f for x in p.seg_scenes if 5 <= (f := round(float(x) * FPS) - start) <= n - 5})
        at = dict.fromkeys(scenes, True)
        for a, b in zip([0, *scenes], [*scenes, n]):
            at |= dict.fromkeys(_divided(a, b, longest, carry), False)
    elif on(p):
        at = {f: bool(x.get("hard")) for x in p.seg_cuts if 5 <= (f := round(float(x.get("at") or 0) * FPS) - start) <= n - 5}
    edges = sorted(at)
    out = []
    for a, b in zip([0, *edges], [*edges, n]):
        ctx = carry_of(p, room=a - out[-1]["a"]) if out and not at[a] else 0
        out.append({"a": a, "b": b, "hard": bool(out) and at[a], "ctx": ctx, "frames": grid_total(b - a, ctx)})
    return out


def shown(p: SwapParams, info: dict) -> dict:
    """For the form and the editor: the parts in seconds of the source."""
    start, n = clip_range(p, info)
    return {"clip": [start / FPS, (start + n) / FPS],
            "segs": [{**x, "from": round((start + x["a"]) / FPS, 4), "to": round((start + x["b"]) / FPS, 4)} for x in spans(p, info)]}


def part_params(p: SwapParams, x: dict, k: int) -> SwapParams:
    """The settings for one part. A painted frame is pinned in the part it belongs to; elsewhere it stays a picture like the others, so the numbers in the prompt hold."""
    first = x["a"] - x["ctx"]

    def here(f: int) -> int | None:
        return f - first if x["a"] <= f < x["b"] else None
    roles = [p.extra_ref_roles[i] if i < len(p.extra_ref_roles) else "" for i in range(len(p.extra_ref_images))]
    for i, r in enumerate(roles):
        if (f := keyframe_at(r)) is not None:
            roles[i] = "other" if here(f) is None else f"keyframe:{here(f)}"
    pins = []
    for v in (v.strip() for v in swap_pins(p).replace("，", ",").split(",") if v.strip()):
        f = here(int(v)) if v.lstrip("-").isdigit() and int(v) >= 0 else None
        pins.append(v if v.startswith("-") else "none" if f is None else str(f))
    texts = beats(filled(p.custom_prompt)) if p.custom_prompt.strip() else [""]
    wear = beats(filled(p.swap_wear))
    return p.model_copy(update={"extra_ref_roles": roles, "pins": ",".join(pins), "custom_prompt": texts[min(k, len(texts) - 1)].strip(), "swap_wear": wear[min(k, len(wear) - 1)].strip(),
                                "audio_lock_start": None, "audio_lock_end": None})


def _lock(p: SwapParams, x: dict) -> tuple[float, float] | None:
    """Which seconds of this part keep the clip's sound; None: none of it."""
    a, b = p.audio_lock_start, p.audio_lock_end
    whole = x["frames"] / FPS
    if a is None or b is None or not 0 <= float(a) < float(b):
        return 0.0, whole
    first = (x["a"] - x["ctx"]) / FPS
    lo, hi = max(0.0, float(a) - first), min(whole, float(b) - first)
    return (0.0 if x["ctx"] else lo, hi) if hi > lo else None


def same(old: dict, new: dict, size: str) -> bool:
    return all(old.get(k) == new[k] for k in ("a", "b", "hard", "ctx")) and old.get("size") == size and os.path.isfile(old.get("file") or "")


def landing(new: int, ctx: int, behind: dict) -> int:
    """How many frames of the part behind a new one ends on: what that one took over or a little more, so that all of it makes up
    17k+5 and every frame keeps its place; fewer when it is shorter than that. 0: they cannot be tied. Also in segments.ts."""
    if not behind["ctx"]:
        return 0
    n = grid_total(new, ctx, behind["ctx"]) - ctx - new
    while n > behind["b"] - behind["a"]:
        n -= 17
    return max(0, n) if n >= 5 else 0


def begin(parts: list[dict], kept: list[dict | None] | None, size: str, upto: int | None) -> tuple[list[dict | None], list[int]]:
    """(the finished parts by their place, the places still to be made). upto: nothing behind that many parts is made."""
    done: list[dict | None] = [x if x and same(x, parts[k], size) else None for k, x in enumerate((kept or [])[:len(parts)])]
    done += [None] * (len(parts) - len(done))
    return done, [k for k in range(len(parts)) if done[k] is None and (upto is None or k < upto)]


def so_far(done: list) -> list[dict]:
    """The finished parts from the first one on, without a gap."""
    return list(takewhile(bool, done))


def plan_segments(p: SwapParams, *, info: dict, size: str, ffmpeg: str, tmp_dir: Path, out: str, compile_part: Callable[..., Any],
                  kept: list[dict | None] | None = None, upto: int | None = None) -> dict[str, Any]:
    """Job fields. compile_part(params, out, guide, audio, media) -> Plan. kept: finished parts to use again, by their place. upto: see begin."""
    start, n = clip_range(p, info)
    parts = spans(p, info)
    w, h = map(int, size.split("x"))
    tag, stem = secrets.token_hex(3), Path(out).with_suffix("")
    source, clip = str(tmp_dir / f"source_{tag}.mp4"), str(Path(f"{stem}_source.mp4"))
    sound = bool(info.get("has_audio"))
    mode = p.audio_mode or "auto"
    if mode == "auto":
        mode = "forced" if sound else "generate"
    aac = ["-c:a", "aac", "-b:a", "192k"] if sound else ["-an"]
    enc = ["-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p"]
    tags = {**TELA_TAGS, "width": w, "height": h, "fps": FPS}
    crop = f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    pre = [[ffmpeg, "-y", *(["-ss", f"{start / FPS:.6f}"] if start else []), "-i", p.guide_video, "-vf", f"{crop},tpad=stop_mode=clone:stop=2", "-frames:v", str(n),
            "-t", f"{n / FPS + .005:.6f}", *enc, *(["-af", "apad", *aac] if sound else aac), source]]
    done, todo = begin(parts, kept, size, upto)

    def build(k: int) -> dict:
        x, new = parts[k], parts[k]["b"] - parts[k]["a"]
        ctx, behind = x["ctx"], done[k + 1] if k + 1 < len(parts) else None
        end = landing(new, ctx, parts[k + 1]) if behind else 0
        total = ctx + new + end if end else x["frames"]
        first, last, t = x["a"] - ctx, x["b"] + end, secrets.token_hex(3)
        q = part_params(p, x, k)
        seg, guide, beside = str(tmp_dir / f"seg_{t}.mp4"), str(tmp_dir / f"guide_{t}.mp4"), str(tmp_dir / f"beside_{t}.mp4")
        steps = [cut_command(ffmpeg, source, seg, first, last, sound=sound, info=tags, crf=10)]
        temp = [seg, guide, beside]
        plain = MO.kind(p) == "swap" and (mode == "none" or mode == "forced" and p.audio_lock_end is None) and (p.upscaler or "off").lower() in ("off", "none")
        if plain and MO.nobody(ffmpeg, p.motion_video, (start + x["a"]) / FPS - p.motion_from, new):           # nobody to replace: the clip as it is
            body = f"{stem}_p{k + 1}_{t}.mp4"

            def taken() -> None:
                done[k] = {**{y: x[y] for y in ("a", "b", "hard", "ctx")}, "size": size, "file": body, "seed": p.seed}
            return {"pre": steps, "command": [], "post": [cut_command(ffmpeg, seg, body, ctx, ctx + new, sound=sound and mode != "none", info=tags, crf=10), taken], "temp_files": temp}
        steps.append([ffmpeg, "-y", "-i", seg, "-vf", blurred(p, f"tpad=stop_mode=clone:stop={total - (last - first) + 2}"), "-frames:v", str(total), *enc,
                      *(["-af", "apad", "-t", f"{total / FPS + .005:.6f}"] if sound else []), *aac, guide])
        steps += MO.guides(p, ffmpeg, sound_of=seg, sound=sound, first=start + first, frames=total, size=size, guide=guide, beside=beside)
        if p.ref_mask.strip() and is_video(parse_ref(p.ref_mask)["path"]):       # it goes with the source: its frames are those of the source
            cut = str(tmp_dir / f"refmask_{t}.mp4")
            path = parse_ref(p.ref_mask)["path"]
            steps.append([ffmpeg, "-y", "-ss", f"{(start + first) / FPS:.6f}", "-i", path, "-vf", f"fps={FPS},tpad=stop_mode=clone:stop={total}", "-frames:v", str(total), "-an",
                          "-c:v", "libx264", "-crf", "4", "-pix_fmt", "yuv420p", cut])
            q = q.model_copy(update={"ref_mask": cut + p.ref_mask.strip()[len(path):]})
            temp.append(cut)
        span = _lock(p, {**x, "frames": total}) if mode == "forced" else None
        audio = mode if mode != "forced" else "generate" if span is None else "forced" if (p.audio_lock_end is None) else f"forced:{span[0]:g}s-{span[1]:g}s"
        media: list[str] = []
        if ctx or end:
            canvas, mask = str(tmp_dir / f"join_{t}.mp4"), str(tmp_dir / f"join_{t}_mask.mp4")
            audible = mode != "none"
            seen = {**tags, "has_audio": audible}
            head = tail = None
            if ctx:
                before = done[k - 1]
                assert before
                head = Source(before.get("raw") or before["file"], before["b"] - before["a"] - ctx, ctx, seen)
            if end:
                tail = Source(behind.get("raw") or behind["file"], 0, end, seen)
            steps.append(canvas_command(ffmpeg, canvas, head, tail, total, sound=audible, drive=guide if span else "", drive_start=ctx / FPS))
            steps.append(mask_command(ffmpeg, mask, w, h, [("black", ctx), ("white", total - ctx - end), ("black", end)]))
            temp += [canvas, mask]
            media = ["--canvas", canvas, "--mask", mask, "--denoise", "1"]
            held = span or ((0.0, ctx / FPS) if ctx else ((total - end) / FPS, total / FPS))         # one stretch is all tela holds: without a sound given, the beginning
            audio = "none" if not audible else f"{canvas.replace(chr(92), '/')}:{f'{round(held[0] * 1000)}ms' if held[0] else '0s'}-{round(held[1] * 1000)}ms"
        made = str(tmp_dir / f"made_{t}.mp4")
        plan, files = compile_part(q, made, guide, audio, media, beside if MO.kind(p) == "depth" else "", total)
        body = f"{stem}_p{k + 1}_{t}.mp4"
        cut_tags = {**TELA_TAGS}
        from .swap import match_clip, matches
        post: list = [(lambda f=f: match_clip(p, ffmpeg, seg, f, last - first, start + first, size)) for f in dict.fromkeys(f for f in (made, plan.stage2_out) if f.endswith(".mp4"))] if matches(p) else []
        post += [cut_command(ffmpeg, made, body, ctx, ctx + new, sound=mode != "none", info=cut_tags, crf=10)]
        raw, small = "", plan.stage2_out if plan.stage2_out.endswith(".mp4") else ""          # a latent file is no picture, and as large
        if plan.post_cmd and small or (p.upscaler or "off").lower() not in ("off", "none"):      # enlarged: the next part goes on from the picture as it was, or as large as it was
            raw = f"{stem}_p{k + 1}_{t}_raw.mp4"
            post.append(splice_command(ffmpeg, [(small or made, ctx, ctx + new, {**tags, "has_audio": mode != "none"})], (w, h), raw, crf=10))

        def finished() -> None:
            done[k] = {**{y: x[y] for y in ("a", "b", "hard", "ctx")}, "size": size, "file": body, "seed": p.seed, **({"raw": raw} if raw else {})}
        return {"pre": steps, "command": plan.cmd, "stage2": plan.post_cmd, "post": [*post, finished],
                "temp_files": [*temp, *files, made, *([plan.stage2_out, str(Path(plan.stage2_out).with_suffix(".json"))] if plan.stage2_out else [])]}

    joined = str(Path(f"{stem}_joined_{tag}.mp4"))

    def together() -> None:
        from .swap import matches
        here = so_far(done)
        whole = mode == "forced" and p.audio_lock_end is None            # all of the clip's own sound: straight from it, not in pieces
        join_parts(ffmpeg, here, parts[:len(here)], joined, out, tags=tags, crf=int(p.crf), sound=mode != "none", own=["-i", source] if whole else None, even=p.seg_level and not matches(p))

    return {"command": [], "pre": pre, "chain": [(parts[k]["frames"], (lambda k=k: build(k)), k) for k in todo], "of": len(parts),
            "post": [together, ["<replace>", source, clip]], "so_far": together, "temp_files": [source, joined], "done": done, "source_clip": clip, "size": size}


def run(cmd: list[str]) -> None:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, creationflags=seams.NO_WINDOW)
    if r.returncode:
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace").strip()[-400:] or "ffmpeg failed")


def join_parts(ffmpeg: str, done: list, parts: list[dict], joined: str, out: str, *, tags: dict, crf: int, sound: bool, own: list[str] | None, even: bool) -> None:
    """One file of the finished parts. own: ffmpeg input whose sound is used in place of the parts'. even: the colours are levelled over the seams."""
    soft = [bool(x["ctx"]) for x in parts]
    even = even and any(soft)
    lengths = [x["b"] - x["a"] for x in parts]
    run(splice_command(ffmpeg, [(done[k]["file"], 0, m, {**tags, "has_audio": sound}) for k, m in enumerate(lengths)], None, joined, crf=8 if even else crf))
    if even:
        level = f"{joined[:-4]}_level.mp4"
        try:
            if seams.level(ffmpeg, joined, level, lengths, soft, probe_like(ffmpeg, joined, tags, sound), crf=crf):
                os.replace(level, joined)
        finally:
            Path(level).unlink(missing_ok=True)
    run([ffmpeg, "-v", "error", "-y", "-i", joined, *(own or []), "-map", "0:v", *(["-map", "1:a?"] if own else ["-map", "0:a?"] if sound else ["-an"]),
         "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-t", f"{sum(lengths) / FPS + .005:.6f}", "-movflags", "+faststart", out])


def plan_edit(p, *, info: dict, canvas: str, mask: str, start: int, ffmpeg: str, tmp_dir: Path, out: str, part: Callable[[int, dict, str, str, str], dict],
              audio: str, crf: int, kept: list[dict | None] | None = None, upto: int | None = None) -> dict[str, Any]:
    """The same for a clip that is repainted: every part gets its stretch of the canvas and of the mask, with the last frames of the part before in front,
    which the mask holds, and behind it the first ones of the next if that stays. part(k, span, canvas, mask, made) -> the job fields of that render. start: the canvas's frame the parts count from.
    audio: own (the canvas's) | parts (what the renders bring) | none."""
    parts, w, h = spans(p, info), int(info["width"]), int(info["height"])
    size, stem, tag = f"{w}x{h}", Path(out).with_suffix(""), secrets.token_hex(3)
    src = parse_ref(canvas)["path"]
    tags = {**TELA_TAGS, "fps": FPS}
    done, todo = begin(parts, kept, size, upto)
    has = bool(info.get("has_audio"))

    def build(k: int) -> dict:
        x, t = parts[k], secrets.token_hex(3)
        behind, new = done[k + 1] if k + 1 < len(parts) else None, x["b"] - x["a"]
        end = landing(new, x["ctx"], parts[k + 1]) if behind else 0
        ctx, first, n = x["ctx"], x["a"] - x["ctx"], new + x["ctx"] + end
        clip, hole, made = (str(tmp_dir / f"{name}_{t}.mp4") for name in ("edit", "editmask", "made"))
        temp = [clip, made]
        at = ["-ss", f"{(start + first) / FPS:.6f}", "-t", f"{n / FPS + .005:.6f}", "-i", src]
        fit = f"fps={FPS},tpad=stop_mode=clone:stop=3"
        enc = ["-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p"]
        if ctx or end:
            before = done[k - 1] if ctx else None
            assert before or not ctx
            count = before["b"] - before["a"] if before else 0
            held = audio == "parts" and ctx                               # sound made here goes on from what the part before ended with
            files, me = [["-i", x["file"]] for x in (before, behind if end else None) if x], 1 if ctx else 0
            files.insert(me, at)
            fits = f"scale={w}:{h}:flags=lanczos,setsar=1"
            graph = ";".join([*([f"[0:v]trim=start_frame={count - ctx},setpts=PTS-STARTPTS,{fits}[a]"] if ctx else []),
                              f"[{me}:v]{fit},trim=start_frame={ctx}:end_frame={ctx + new},setpts=PTS-STARTPTS,setsar=1[b]",
                              *([f"[{me + 1}:v]trim=end_frame={end},setpts=PTS-STARTPTS,{fits}[c]"] if end else []),
                              f"{'[a]' if ctx else ''}[b]{'[c]' if end else ''}concat=n={len(files)}:v=1,setpts=N/{FPS}/TB[v]"])
            sound = ["-map", "0:a?", "-af", f"atrim=start={(count - ctx) / FPS:.6f},asetpts=PTS-STARTPTS,apad"] if held else ["-map", f"{me}:a?", "-af", "apad"] if has else []
            run([ffmpeg, "-v", "error", "-y", *(a for f in files for a in f), "-filter_complex", graph, "-map", "[v]", *sound, "-frames:v", str(n), "-t", f"{n / FPS + .005:.6f}", *enc, "-c:a", "aac", "-b:a", "256k", clip])
        else:
            run([ffmpeg, "-v", "error", "-y", *at, "-vf", fit, "-frames:v", str(n), *(["-af", "apad", "-t", f"{n / FPS + .005:.6f}", "-c:a", "aac", "-b:a", "256k"] if has else ["-an"]), *enc, clip])
        where = parse_ref(mask)["path"] if mask.strip() else ""
        if where or ctx or end:
            still = where and not is_video(where)
            given = ["-loop", "1", "-r", str(FPS), "-i", where] if still else [*at[:4], "-i", where] if where else ["-f", "lavfi", "-i", f"color=white:s={w}x{h}:r={FPS}"]
            vf = ",".join([*([fit] if where and not still else []), f"scale={w}:{h}", "format=gray", *(["negate"] if where and p.mask_invert else []), f"drawbox=t=fill:color=black:enable='lt(n,{ctx})+gte(n,{n - end})'", "format=yuv420p"])
            run([ffmpeg, "-v", "error", "-y", *given, "-vf", vf, "-frames:v", str(n), "-an", "-c:v", "libx264", "-crf", "0", hole])
            temp.append(hole)
        else:
            hole = ""
        steps = part(k, {**x, "b": x["b"] + end}, clip, hole, made)
        body = f"{stem}_p{k + 1}_{t}.mp4"

        def finished() -> None:
            done[k] = {**{y: x[y] for y in ("a", "b", "hard", "ctx")}, "size": size, "file": body, "seed": p.seed}
        return {**steps, "post": [*(steps.get("post") or []), cut_command(ffmpeg, made, body, ctx, ctx + new, sound=audio != "none", info=tags, crf=10), finished], "temp_files": [*(steps.get("temp_files") or []), *temp]}

    joined = f"{stem}_joined_{tag}.mp4"
    own = ["-ss", f"{start / FPS:.6f}", "-i", src] if audio == "own" else None

    def together() -> None:
        here = so_far(done)
        join_parts(ffmpeg, here, parts[:len(here)], joined, out, tags=tags, crf=crf, sound=audio != "none", own=own, even=False)
    return {"command": [], "pre": [], "chain": [(parts[k]["frames"], (lambda k=k: build(k)), k) for k in todo], "of": len(parts),
            "post": [together], "so_far": together, "temp_files": [joined], "done": done}


def probe_like(ffmpeg: str, path: str, tags: dict, sound: bool) -> dict:
    """What seams.level needs to know of a clip put together here; enlarged parts have another size than was planned."""
    said = subprocess.run([ffmpeg, "-hide_banner", "-i", path], capture_output=True, creationflags=seams.NO_WINDOW).stderr.decode("utf-8", "replace")
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", said)
    return {**tags, "has_audio": sound, **({"width": int(m[1]), "height": int(m[2])} if m else {})}


def blurred(p: SwapParams, vf: str) -> str:
    from .swap import BLUR
    if p.blur_mode not in BLUR:
        return vf
    bw, bh, bx, by, r = BLUR[p.blur_mode]
    return f"split[main][tmp];[tmp]crop=iw*{bw}:ih*{bh}:iw*{bx}:ih*{by},avgblur={r}[blur];[main][blur]overlay=W*{bx}:H*{by},{vf}"
