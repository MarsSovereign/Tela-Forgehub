"""Where the joints of the people in a grey body video are, moment by moment: kept inside the video file itself, so that it can be renamed, moved and passed on.

The 3D stage puts them on its mannequins (app/src/create/taken.ts). Points are in metres as the camera saw them: x to the right, y down, z away from it."""
from __future__ import annotations

import base64
import json
import re
import zlib

import numpy as np

MARK = "forgehub-figure:"
# of the 70 points of SAM 3D Body, in the order the window reads them
POINTS = {"nose": 0, "earL": 3, "earR": 4, "shL": 5, "shR": 6, "elL": 7, "elR": 8, "hipL": 9, "hipR": 10, "kneeL": 11, "kneeR": 12, "ankleL": 13, "ankleR": 14,
          "bigL": 15, "smallL": 16, "heelL": 17, "bigR": 18, "smallR": 19, "heelR": 20, "wristR": 41, "wristL": 62, "neck": 69}


def apart(masks: np.ndarray, same: float = .6) -> list[int]:
    """masks: (person, frame, height, width). Who of them is somebody of their own: one who was found twice is followed twice, and lies over themselves most of the time."""
    size, kept = masks.sum((2, 3)), []
    for k in sorted(range(len(masks)), key=lambda k: -int(size[k].sum())):
        twice = False
        for o in kept:
            both = (size[k] > 0) & (size[o] > 0)
            if both.sum() >= max(1, .3 * (size[k] > 0).sum()):
                over = [float((masks[k, t] & masks[o, t]).sum()) / min(size[k, t], size[o, t]) for t in np.nonzero(both)[0][::3]]
                twice |= float(np.median(over)) > same
        if not twice:
            kept.append(k)
    return sorted(kept)


def whole(x: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """Moments in which somebody was not seen are bridged from the one before to the one after."""
    at, seen = np.arange(len(x)), np.nonzero(ok)[0]
    flat = x.reshape(len(x), -1)
    return np.stack([np.interp(at, seen, flat[seen, i]) for i in range(flat.shape[1])], 1).reshape(x.shape)


def people(frames: list, there: np.ndarray) -> list[np.ndarray | None]:
    """frames: who was read on each one, in the order of those who are on it; there: (person, frame). None for somebody who is hardly ever seen."""
    out: list[np.ndarray | None] = []
    for k in range(len(there)):
        n = len(frames)
        x, ok = np.zeros((n, len(POINTS), 3), np.float32), np.zeros(n, bool)
        for t in range(n):
            i = int(there[:k, t].sum())
            if there[k, t] and i < len(frames[t]):
                p = frames[t][i]
                x[t] = (np.asarray(p["pred_keypoints_3d"], np.float32).reshape(-1, 3) + np.asarray(p["pred_cam_t"], np.float32).reshape(3))[list(POINTS.values())]
                ok[t] = np.isfinite(x[t]).all()
        out.append(whole(x, ok) if ok.sum() >= max(5, n * .2) else None)
    return out


def pack(who: list[np.ndarray | None], colors: list[str], fps: int) -> str:
    """Millimetres from where each began, so they fit into two bytes."""
    rows, raw = [], b""
    for k, x in enumerate(who):
        if x is None:
            continue
        begin = x[0].mean(0)
        x = np.clip(np.round((x - begin) * 1000), -32767, 32767).astype("<i2")
        rows.append({"n": k, "color": colors[k] if k < len(colors) else "", "frames": len(x), "start": [round(float(v), 3) for v in begin]})
        raw += x.tobytes()
    return MARK + json.dumps({"v": 1, "fps": fps, "points": list(POINTS), "people": rows}, separators=(",", ":")) + "|" + base64.b64encode(zlib.compress(raw, 9)).decode() if rows else ""


def as_metadata(text: str) -> str:
    """The file ffmpeg reads a comment from. It is too long for a command line."""
    return ";FFMETADATA1\ncomment=" + re.sub(r"([=;#\\])", r"\\\1", text) + "\n"


def unpack(text: str) -> dict | None:
    """{fps, points: their names, people: [{n, color, frames, start: metres from the camera, at: millimetres from there, all in one row}]}; None when there is nothing of it, or nothing that can be read."""
    if not text.startswith(MARK):
        return None
    try:
        head, _, body = text[len(MARK):].partition("|")
        d = json.loads(head)
        many = len(d["points"]) * 3
        x, at = np.frombuffer(zlib.decompress(base64.b64decode(body)), "<i2"), 0
        for p in d["people"]:
            p["at"] = x[at:at + p["frames"] * many].tolist()
            at += p["frames"] * many
            if p["frames"] < 1 or len(p["at"]) != p["frames"] * many:
                return None
        return {k: d[k] for k in ("fps", "points", "people")}
    except (ValueError, KeyError, TypeError, zlib.error):
        return None
