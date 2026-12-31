"""Going on from a clip of its own ("视频续写"), without a neighbour on the timeline.

tela's --extend takes the FIRST frames of the file it is given and refuses most lengths once there is sound. So the frames next to
the seam are cut out first, and unless "soft" is asked for they are held the way joined shots are (continuity.hold_join): the same
result at the seam, any length, and the second pass still works. `seconds` is the length of the new part.
"""
from __future__ import annotations

import json
import secrets
import sys
from pathlib import Path

from .continuity import TELA_TAGS, ContinuityError, Hold, Source, clip_frames, cut_command, grid_total, hold_join, snap_carry, splice_command

JOIN_SCRIPT = str(Path(__file__).resolve().parents[1] / "scripts" / "join_clip.py")
KNOWN = ("width", "height", "fps", "duration", "has_audio", "color_space")
AUTO = 22                                                    # fewer frames do not show how things move


def spec(clip: str, frames: int = 0, at: int | None = None, no_audio: bool = False, soft: bool = False) -> str:
    """<path>[:<frames>][:at=<idx>][:no-audio][:soft]"""
    return clip + (f":{frames}" if frames > 0 else "") + (f":at={at}" if at is not None else "") + (":no-audio" if no_audio else "") + (":soft" if soft else "")


def in_the_middle(p) -> bool:
    """Placed at a frame of its own choice: tela gets the clip as it is."""
    return (p.extend_at or 0) > 0


def hold_clip(ffmpeg: str, tmp: Path, out: str, p, info: dict, new: int, size: str, sound: tuple[str, str, float]) -> Hold:
    """`new` frames that go on from the end of p.extend_clip or, placed at a negative index, lead up to its start."""
    have, before = clip_frames(info), (p.extend_at or 0) < 0
    if not have or not info.get("width"):
        raise ContinuityError("source_unreadable", file=p.extend_clip)
    n = snap_carry(p.extend_frames or (-p.extend_at if before else 0) or AUTO)
    if have < n:
        n = 17 * ((have - 5) // 17) + 5 if have >= 5 else 0
    if n < 5:
        raise ContinuityError("source_unreadable", file=p.extend_clip)
    w, h = map(int, size.split("x"))
    tag = secrets.token_hex(4)
    part = str(tmp / f"extend_{tag}.mp4")
    a = 0 if before else have - n
    cut = splice_command(ffmpeg, [(p.extend_clip, a, a + n, info)], (w, h), part, crf=8, crop=True)
    crf = min(12, int(p.crf))
    if p.extend_soft:
        total = grid_total(new, n)
        body = str(Path(out).with_name(f"{Path(out).stem}_body_{tag}.mp4"))
        first, last = (0, total - n) if before else (n, total)
        r = Hold(canvas="", mask="", audio="", total=total, pre=[cut], temp=[part, body], drop=("first_frame", "last_frame"),
                 media=["--extend", spec(part, n, -n if before else 0, p.extend_no_audio, True)],
                 post=[cut_command(ffmpeg, out, body, first, last, sound=p.audio_mode != "none", info=TELA_TAGS, crf=crf), ["<replace>", body, out]])
    else:
        src = Source(part, 0, n, {**TELA_TAGS, "width": w, "height": h, "fps": 24.0, "nb_frames": n,
                                  "has_audio": bool(info.get("has_audio")) and not p.extend_no_audio})
        mode, drive, start = sound
        r = hold_join(ffmpeg, tmp, out, head=None if before else src, tail=src if before else None, new=new, sound=mode, drive=drive, drive_start=start,
                      drive_end=float(p.audio_lock_end or 0) if p.audio_mode == "custom_file" else 0, crf=crf)
        if r.lead:                                           # only a cut on the timeline has a use for it
            r.lead, r.post = "", r.post[1:]
        r.pre.insert(0, cut)
        r.temp.append(part)
    if p.extend_join:
        whole = str(Path(out).with_name(f"{Path(out).stem}_whole_{tag}.mp4"))
        r.temp.append(whole)
        r.post += [[sys.executable, JOIN_SCRIPT, "--ffmpeg", ffmpeg, "--info", json.dumps({k: info[k] for k in KNOWN if k in info} | {"nb_frames": have}), "--crf", str(crf), *(["--before"] if before else []), p.extend_clip, out, whole],
                   ["<replace>", whole, out]]
    return r
