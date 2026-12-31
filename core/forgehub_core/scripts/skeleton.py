"""People as skeletons on black, in the colours OpenPose gave them: what ControlNets were taught with. The points come from DWPose (133 of them: body, feet, face, hands)."""
import colorsys

import cv2
import numpy as np
import torch

SURE, IN = .3, (288, 384)
MEAN, STD = np.array([123.675, 116.28, 103.53], np.float32), np.array([58.395, 57.12, 57.375], np.float32)
# the 18 points of the drawing out of DWPose's; the neck (None) lies between the shoulders
BODY = (0, None, 6, 8, 10, 5, 7, 9, 12, 14, 16, 11, 13, 15, 2, 1, 4, 3)
LIMBS = ((1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10), (1, 11), (11, 12), (12, 13), (1, 0), (0, 14), (14, 16), (0, 15), (15, 17))
COLORS = ((255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0), (0, 255, 0), (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255), (0, 0, 255),
          (85, 0, 255), (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85))
FINGERS = [(0 if k == 0 else 4 * f + k, 4 * f + k + 1) for f in range(5) for k in range(4)]
FACE, HANDS = slice(23, 91), (slice(91, 112), slice(112, 133))


def box_of(m: np.ndarray) -> tuple[float, float, float, float] | None:
    """Middle and size of a person, with room around, in the shape the model looks at."""
    if m.sum() < 32:
        return None
    ys, xs = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
    w, h = (xs[-1] - xs[0] + 1) * 1.25, (ys[-1] - ys[0] + 1) * 1.25
    a = IN[0] / IN[1]
    w, h = (w, w / a) if w > h * a else (h * a, h)
    return (xs[0] + xs[-1] + 1) / 2, (ys[0] + ys[-1] + 1) / 2, w, h


def points(path: str, frames: np.ndarray, masks: np.ndarray, dev: torch.device, told) -> list[list[tuple[np.ndarray, np.ndarray]]]:
    """For every frame, for everyone who is seen in it: 133 places and how sure each is."""
    net = torch.jit.load(path, map_location=dev).eval()
    kind = next(net.parameters()).dtype
    jobs = [(t, b) for t in range(len(frames)) for m in masks[:, t] if (b := box_of(m))]
    out: list[list] = [[] for _ in frames]
    for i in range(0, len(jobs), 5):                                     # it was saved for five at a time
        part = jobs[i:i + 5]
        x = np.zeros((5, IN[1], IN[0], 3), np.float32)
        for k, (t, (cx, cy, w, h)) in enumerate(part):
            s = IN[0] / w
            near = cv2.warpAffine(frames[t], np.array([[s, 0, IN[0] / 2 - cx * s], [0, s, IN[1] / 2 - cy * s]], np.float32), IN, flags=cv2.INTER_AREA if s < .5 else cv2.INTER_LINEAR)
            x[k] = (near[..., ::-1] - MEAN) / STD
        with torch.inference_mode():
            px, py = (v.float().cpu().numpy() for v in net(torch.from_numpy(x.transpose(0, 3, 1, 2)).to(dev, kind)))
        for k, (t, (cx, cy, w, h)) in enumerate(part):
            at = np.stack([px[k].argmax(1), py[k].argmax(1)], 1) / 2 / IN * (w, h) + (cx - w / 2, cy - h / 2)
            out[t].append((at, np.minimum(px[k].max(1), py[k].max(1))))
        told(min(1.0, (i + 5) / len(jobs)))
    return out


def draw(people: list[tuple[np.ndarray, np.ndarray]], w: int, h: int) -> np.ndarray:
    x, k = np.zeros((h, w, 3), np.uint8), max(1.0, min(w, h) / 512)
    size = lambda v: max(1, round(v * k))                                # noqa: E731
    bodies = []
    for at, sure in people:
        neck = (at[5] + at[6]) / 2 if min(sure[5], sure[6]) >= SURE else None
        bodies.append([neck if i is None else at[i] if sure[i] >= SURE else None for i in BODY])
    for body in bodies:
        for (a, b), color in zip(LIMBS, COLORS):
            p, q = body[a], body[b]
            if p is not None and q is not None:
                (px, py), (qx, qy) = p, q
                cv2.ellipse(x, (round((px + qx) / 2), round((py + qy) / 2)), (round(np.hypot(px - qx, py - qy) / 2), size(4)), np.degrees(np.arctan2(py - qy, px - qx)), 0, 360, [round(c * .6) for c in color], -1)
    for body in bodies:
        for p, color in zip(body, COLORS):
            if p is not None:
                cv2.circle(x, (round(p[0]), round(p[1])), size(4), color, -1)
    for at, sure in people:
        for part in HANDS:
            spot, ok = at[part], sure[part] >= SURE
            for i, (a, b) in enumerate(FINGERS):
                if ok[a] and ok[b]:
                    cv2.line(x, tuple(np.round(spot[a]).astype(int).tolist()), tuple(np.round(spot[b]).astype(int).tolist()), [round(255 * c) for c in colorsys.hsv_to_rgb(i / len(FINGERS), 1, 1)], size(2))
            for p in spot[ok]:
                cv2.circle(x, (round(p[0]), round(p[1])), size(4), (0, 0, 255), -1)
        for p in at[FACE][sure[FACE] >= SURE]:
            cv2.circle(x, (round(p[0]), round(p[1])), size(3), (255, 255, 255), -1)
    return x


def video(path: str, frames: np.ndarray, masks: np.ndarray, dev: torch.device, told) -> np.ndarray:
    h, w = frames.shape[1:3]
    return np.stack([draw(p, w, h) for p in points(path, frames, masks, dev, told)])
