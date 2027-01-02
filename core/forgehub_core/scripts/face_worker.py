"""Face motion, the heavy part. One job file (json, see api_face_motion.py) says what to do:

act      follow one or two people through a video and draw their heads (or bodies) as a plain 3D mesh: the guide of the shot
people   who can be picked in one frame, or what lies under a click
cut      a picture on plain white or black
motion   what a video holds, as a video of its own: the people as grey 3D bodies or as skeletons, the depth of the picture, or somebody or something cut out

Runs with the libraries in `site`, apart from the program's own. Says "P <0..1> <stage>" as it goes and "E <code>" when it cannot.
What was tracked is kept in `work`, so another look or a stronger expression only needs the drawing.
"""
import hashlib
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path

LONG, FPS = 1024, 24


def say(x: float, stage: str) -> None:
    print(f"P {x:.3f} {stage}", flush=True)


def stop(code: str) -> None:
    print(f"E {code}", flush=True)
    sys.exit(3)


J = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
HERE = Path(__file__).resolve().parent
os.environ["GNM_CACHE_DIR"] = J.get("weights", "")
sys.path[:0] = [str(HERE / "vision"), J["site"], str(HERE)]
say(0, "starting")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402

import figure  # noqa: E402

DEV = torch.device("cuda" if torch.cuda.is_available() else "cpu")


def even(w: float, h: float, most: int = LONG) -> tuple[int, int]:
    k = min(1, most / max(w, h))
    return tuple(max(64, round(x * k / 2) * 2) for x in (w, h))


def frames_of(src: str, start: float, size: tuple[int, int], many: int) -> np.ndarray:
    w, h = size
    raw = subprocess.run([J["ffmpeg"], "-v", "error", "-ss", f"{start:.3f}", "-i", src, "-map", "0:v:0", "-vf", f"fps={FPS},scale={w}:{h}:flags=area,setsar=1", "-frames:v", str(many),
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE).stdout
    n = len(raw) // (w * h * 3)
    return np.frombuffer(raw, np.uint8, n * w * h * 3).reshape(n, h, w, 3)


def picture_of(path: str) -> np.ndarray:
    """RGB, upright; what was see-through is white."""
    x = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if x is None:
        stop("face_picture")
    if x.dtype != np.uint8:
        x = (x / 257).astype(np.uint8)
    if x.ndim == 3 and x.shape[2] == 4:
        a = x[..., 3:].astype(np.float32) / 255
        x = (x[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    else:
        x = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    return x[..., ::-1].copy()


def save_picture(path: str, x: np.ndarray) -> None:
    ok, raw = cv2.imencode(Path(path).suffix, x[..., ::-1])
    half = Path(f"{path}.part")
    half.write_bytes(raw.tobytes())
    os.replace(half, path)


def save_video(path: str, x: np.ndarray, sound: bool, note: str = "") -> None:
    """note: a text that stays in the file."""
    n, h, w = x.shape[:3]
    half, said = f"{path}.part.mp4", Path(f"{path}.part.txt")
    if note:
        said.write_text(figure.as_metadata(note), encoding="utf-8")
    code = subprocess.run([J["ffmpeg"], "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
                           *(["-ss", f"{J['start']:.3f}", "-t", f"{n / FPS:.3f}", "-i", J["src"], "-map", "0:v", "-map", "1:a:0?", "-c:a", "aac"] if sound else []),
                           *(["-f", "ffmetadata", "-i", str(said), "-map_metadata", "2" if sound else "1"] if note else []),
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                           "-color_range", "tv", "-movflags", "+faststart", half], input=np.ascontiguousarray(x).data).returncode
    said.unlink(missing_ok=True)
    if code:
        stop("face_save")
    os.replace(half, path)


def free() -> None:
    import gc
    gc.collect()
    torch.cuda.empty_cache()


# ---- shapes: masks as outlines, 0..1 --------------------------------------------------------------------------
def outlines(m: np.ndarray, holes: bool = False) -> list:
    """holes: they are outlines too (filled even-odd)."""
    h, w = m.shape
    found, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_CCOMP if holes else cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = [c for c in found if cv2.contourArea(c) >= max(12, .02 * max(cv2.contourArea(x) for x in found))]
    return [[[round(float(x) / w, 4), round(float(y) / h, 4)] for x, y in cv2.approxPolyDP(c, 1, True)[:, 0]] for c in big]


def filled(shape: list, h: int, w: int) -> np.ndarray:
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.round(np.array(c, np.float32) * [w, h]).astype(np.int32) for c in shape if len(c) > 2], 1)
    return m > 0


# ---- who is there ---------------------------------------------------------------------------------------------
def people() -> None:
    import models
    exact = bool(J.get("thing") or J.get("text"))                      # a part to be painted over, not a person to be followed
    size = even(J["width"], J["height"], 2 * LONG if exact else LONG)
    x = frames_of(J["src"], J["at"], size, 1)
    if not len(x):
        stop("face_short")
    say(.2, "finding")
    sam = models.People(J["sam"])
    if J.get("text"):
        found = sam.named(x[0], J["text"])
    elif J.get("thing"):
        m = sam.thing(x[0], *J["point"])
        found = [(1.0, m)] if m.any() else []
    elif J.get("point"):
        px, py = min(size[0] - 1, int(J["point"][0] * size[0])), min(size[1] - 1, int(J["point"][1] * size[1]))
        found = sorted((p for p in sam.find(x[0], .1) if p[1][py, px]), key=lambda p: p[1].sum())[:1]        # the whole person under it; a click alone may mean a face or a shirt
        if not found:
            m = sam.at(x[0], *J["point"])
            found = [(1.0, m)] if m.mean() > .0005 else []
    else:
        found = sam.find(x[0])
        save_picture(J["picture"], x[0])
    Path(J["out"]).write_text(json.dumps([{"score": round(s, 3), "shape": outlines(m, exact)} for s, m in found if m.any()]), encoding="utf-8")


def cut() -> None:
    import models
    x = picture_of(J["src"])
    say(.2, "cutout")
    a = models.matte(J["matte"], x)[..., None]
    save_picture(J["out"], np.clip(x * a + (255 if J["back"] == "white" else 0) * (1 - a) + .5, 0, 255).astype(np.uint8))


# ---- a performance --------------------------------------------------------------------------------------------
def act() -> None:
    from gnm import body as B, headcut, mfm_render as R
    from gnm.gnm_native import NativeGNMRunner

    work, home = Path(J["work"]), Path(J["work"]).parent
    work.mkdir(parents=True, exist_ok=True)
    w, h = even(J["width"], J["height"])
    frames = frames_of(J["src"], J["start"], (w, h), J["frames"])
    n = len(frames)
    if n < 5:
        stop("face_short")
    run, who, picks = NativeGNMRunner(lambda: home), J["who"], J["picks"]
    fine = ["--cal_steps", "300", "--temp_steps", "600", "--smoothing", "0.6", "--expr_freedom", "2"] if J["fine"] else ["--cal_steps", "150", "--temp_steps", "200", "--fast_landmarks"]
    heavy = bool(J["body"])                                 # the bodies take as long as the heads

    # the picked people through the video
    masks, kept = None, work / "masks.npz"
    if picks:
        if kept.is_file():
            masks = unpacked(kept)
        else:
            import models
            many = max(p["who"] for p in picks) + 1
            sam = models.People(J["sam"])
            masks = np.stack([sam.track(frames, [(min(n - 1, max(0, round((p["at"] - J["start"]) * FPS))), filled(p["shape"], h, w)) for p in picks if p["who"] == k],
                                        lambda x, k=k: say(.02 + .2 * (k + x) / many, "following")) for k in range(many)])
            del sam
            free()
            packed(kept, masks)
    many = len(masks) if picks else 2 if who != "1" else 1

    # their heads
    if not (work / "people.json").is_file():
        given, given_masks = work / "frames.npy", work / "given.npy"
        np.save(given, frames)
        if picks:
            np.save(given_masks, masks.astype(np.uint8) * 255)
        try:
            a, b = (.22 if picks else .03), (.55 if heavy else .88)
            run.run(["extract_multi", "--frames_npy", str(given), "--out_dir", str(work), "--fps", str(FPS), "--max_people", str(many), *fine, "--shot_cuts", *(["--masks_npy", str(given_masks)] if picks else [])],
                    True, lambda x: say(a + (b - a) * x, "tracking"))
        except ValueError as e:
            if any(x in str(e) for x in ("no face", "visible on fewer")):
                stop("face_none")
            raise
        finally:
            given.unlink(missing_ok=True)
            given_masks.unlink(missing_ok=True)
    found = len(json.loads((work / "people.json").read_text()))               # numbered from left to right, picked ones as picked
    if many == 2 and found < 2:
        stop("face_two")
    order = list(range(many)) if picks else {"1": [0], "L": [0], "R": [1], "LR": [0, 1], "RL": [1, 0]}[who]           # in the order of the pictures
    fits = [work / f"person_{k}.npz" for k in order]

    # the pictures' own heads, for their shape, their pose or their face
    def fit_of(path: str) -> tuple[Path, np.ndarray]:
        x = picture_of(path)
        x = cv2.resize(x, even(x.shape[1], x.shape[0]), interpolation=cv2.INTER_AREA)
        box = home / f"photo_{hashlib.sha1(x.tobytes()).hexdigest()[:16]}"
        out = box / "fit.npz"
        if not out.is_file():
            box.mkdir(exist_ok=True)
            np.save(box / "frames.npy", np.stack([x, x]))
            try:
                run.run(["extract", "--frames_npy", str(box / "frames.npy"), "--out_npz", str(box / "half.npz"), "--out_verts", str(box / "verts.npy"), "--fps", str(FPS), "--cal_steps", "300", "--temp_steps", "50",
                         "--max_width", "0"], True)
            except ValueError:
                stop("face_photo")
            finally:
                (box / "frames.npy").unlink(missing_ok=True)
                (box / "verts.npy").unlink(missing_ok=True)
            os.replace(box / "half.npz", out)
        os.utime(box)
        return out, x
    say(.56 if heavy else .89, "drawing")
    photos = [fit_of(x) for x in J["photos"]]
    if len(photos) < len(fits) and (J["shape"] == "photo" or J["look"] == "photo"):
        stop("face_photos")

    def posed(k: int) -> np.ndarray:
        out = work / "posed.npy"
        shape = {"original": ["--identity_mode", "original"], "clean": ["--identity_mode", "clean_prior", "--prior_std", "0.8", "--prior_seed", str(J["seed"] + k)]}.get(
            J["shape"]) or ["--identity_mode", "donor_npz", "--donor_npz", str(photos[k][0])]
        if J["pose"] == "photo":
            shape = ["--identity_mode", "original"] if J["shape"] == "photo" else ["--identity_mode", "driving"] if J["shape"] == "original" else shape
            run.run(["retarget", "--ref_npz", str(photos[0][0]), "--drive_npz", str(fits[k]), "--out_verts", str(out), "--expression_scale", str(J["scale"]), "--translation_scale", str(J["move"]), *shape], False)
        else:
            run.run(["rerender", "--in_npz", str(fits[k]), "--out_verts", str(out), "--expression_scale", str(J["scale"]), *shape], False)
        verts = np.load(out).astype(np.float32)
        out.unlink()
        if J["pose"] != "photo":
            gone = np.nonzero(~np.load(fits[k])["present"].astype(bool)[:len(verts)])[0]          # not in the picture: all on one point, so nothing is drawn
            verts[gone] = verts[gone].mean(axis=1, keepdims=True)
        return verts
    if J["pose"] == "photo":
        if not photos:
            stop("face_photos")
        fits = fits[:1]
    heads = [posed(k) for k in range(len(fits))]
    back = frames
    fx = float(np.load(fits[0])["intrinsics"][0, 0])
    if J["pose"] == "photo":                                # the size, place and framing of the picture
        still = photos[0][1]
        h, w = still.shape[:2]
        fx, back = float(np.load(photos[0][0])["intrinsics"][0, 0]), np.repeat(still[None], len(heads[0]), axis=0)
    head = R.MeshTopology.load(str(home / "topology.npz"))
    blue = J["look"] == "gnm_studio"
    opts = R.RenderOptions(head_cut="head", color_mode="gnm_studio" if blue else "silky_blue")
    colors = [head.vertex_colors(opts) if blue else R.person_vertex_colors(head, k) for k in range(len(heads))]          # blue is picture 1, red picture 2

    def draw(topo, verts, focal, o, bg, vcol=None, texture=None, per=0):
        """(mesh on black, mesh over bg); focal per frame."""
        r, focal = R.GNMRenderer(topo, o, DEV, texture, vertex_colors=vcol), np.round(np.broadcast_to(np.asarray(focal, np.float32), (len(verts),)), 2)
        mesh, over = np.empty_like(bg), np.empty_like(bg)
        for f in np.unique(focal):
            i = np.nonzero(focal == f)[0]
            a, b = r.render(torch.from_numpy(verts[i]), float(f), w, h, torch.from_numpy(bg[i].copy()), vertices_per_head=per)
            mesh[i], over[i] = a.cpu().numpy(), b.cpu().numpy()
        return mesh, over

    def draw_heads():
        return draw(R.repeat_topology(head, len(heads)), np.concatenate(heads, axis=1), fx, opts, back, None if blue else np.concatenate(colors), per=len(head.template))

    skins = []
    if J["look"] == "photo":
        from gnm import bake
        for k in range(len(heads)):
            fit, x = photos[k]
            run.run(["rerender", "--in_npz", str(fit), "--out_verts", str(work / "bare.npy"), "--identity_mode", "original"], False)
            skins.append(bake.bake(x, np.load(work / "bare.npy")[0], float(np.load(fit)["intrinsics"][0, 0]), head, 1024, True))
            (work / "bare.npy").unlink()

    alone = None                                            # the heads by themselves, to know what to erase
    if J["look"] == "wire":
        mesh, over = np.zeros_like(back), back.copy()
        for fit in fits:
            there = np.load(fit)["present"].astype(bool)
            for pic in (mesh, over):
                np.save(work / "under.npy", pic)
                run.run(["landmarks", "--in_npz", str(fit), "--bg_npy", str(work / "under.npy"), "--out_npy", str(work / "wire.npy"), "--style", "wireframe_confidence_turbo"], False)
                got = np.load(work / "wire.npy")
                pic[:len(got)][there[:len(got)]] = got[there[:len(got)]]
                (work / "wire.npy").unlink()
        (work / "under.npy").unlink(missing_ok=True)
        if J["guide"] == "erase":
            alone = draw_heads()[0]
    elif J["body"]:
        alone = draw_heads()[0] if J["guide"] == "erase" else None
        run.stop()
        free()
        pose = body_pose(work, frames, heads, fx, masks, order)
        say(.88, "drawing")
        if J["body"] == "gnm":
            from gnm import gnm_body as G
            net = G.load_gnm_body(Path(J["gnm_body"]).parent, DEV)
            tracks, bodies = G.match_mhr_tracks(pose, heads, fx, w, h), []
            for k, (fit, tr) in enumerate(zip(fits, tracks)):
                if not tr["valid"].any():
                    stop("face_body")
                shape = {"identity_mode": "clean_prior", "prior_std": .8, "prior_seed": J["seed"] + k} if J["shape"] == "clean" else {"identity_mode": "original"}
                bodies.append(G.fit_gnm_body(net, tr, w, h, head_npz_path=str(fit), head_verts_cam=heads[k], head_topo=head, expression_scale=J["scale"],
                                             progress=lambda x, k=k: say(.88 + .08 * (k + x) / len(fits), "drawing"), **shape)[0])
            mesh, over = (x.cpu().numpy() for x in G.draw_people_gnm_body(net, bodies, [t["focal"] for t in tracks], [t["valid"] for t in tracks], w, h, back.copy(), opts, person_colors=not blue, device=DEV))
        else:
            mesh, over = merged(B, R, pose, head, heads, colors, skins, fx, opts, back, draw)
    elif skins:                                             # one after the other: each has a face of its own
        mesh, over = np.zeros_like(back), back
        for v, s in zip(heads, skins):
            mesh, over = draw(head, v, fx, opts, mesh, texture=s)[1], draw(head, v, fx, opts, over, texture=s)[1]
    else:
        mesh, over = draw_heads()

    say(.96, "drawing")
    m = min(len(mesh), len(back))
    mesh, over, back = mesh[:m], over[:m], back[:m]
    guide = mesh
    if J["guide"] == "video":
        guide = over
    elif J["guide"] == "erase":
        alone = mesh if alone is None else alone[:m]
        flat = headcut.mesh_silhouette(alone)
        area = headcut.head_masks(flat, .06, J["hair"], .03)
        if J["long"]:
            longer(area, flat)
        if J["body"]:
            r = max(1, round(.015 * h))
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
            area = np.maximum(area, np.stack([cv2.dilate(x.astype(np.uint8), k) for x in headcut.mesh_silhouette(mesh)]).astype(np.float32))
        guide = headcut.compose(back, mesh, headcut.smooth_time(area, 2), J["fill"], 128, 4, 2)
    shown = guide if J["guide"] == "erase" else over
    if picks and J["pose"] != "photo":                      # who was followed
        shown = shown.copy()
        for k, c in enumerate(((90, 150, 255), (255, 90, 100))[:many]):
            for t in range(m):
                cv2.drawContours(shown[t], cv2.findContours(masks[k, t].astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], -1, c, 2)
    say(.98, "saving")
    save_video(J["mesh"], guide, False)
    save_video(J["over"], shown, True)


def longer(area: np.ndarray, flat: np.ndarray) -> None:
    """Long hair: every head's area once more, reaching further down (in heads)."""
    for t in range(len(area)):
        n, _, box, _ = cv2.connectedComponentsWithStats(flat[t].astype(np.uint8), connectivity=8)
        for x, y, w, h, many in box[1:n]:
            if many >= 20:
                cv2.ellipse(area[t], (int(x + w / 2), int(y + h * (1 + J["long"]) / 2)), (int(w * (1 + J["hair"]) / 2), int(h * (1 + J["long"]) / 2)), 0, 0, 360, 1, -1)


def packed(path: Path, masks: np.ndarray) -> None:
    np.savez(path, bits=np.packbits(masks), shape=masks.shape)


def unpacked(path: Path) -> np.ndarray:
    d = np.load(path)
    return np.unpackbits(d["bits"], count=int(np.prod(d["shape"]))).reshape(d["shape"]).astype(bool)


def body_pose(work: Path, frames: np.ndarray, heads: list, fx: float, masks, order: list) -> dict:
    """The bodies the heads belong to. Without a pick, the person under each head is the one."""
    import models
    kept = work / f"pose_{'picked' if masks is not None else ''.join(map(str, order))}.pkl"
    if kept.is_file():
        return pickle.loads(kept.read_bytes())
    n, h, w = frames.shape[:3]
    if masks is None:
        sam, out = models.People(J["sam"]), []
        for k, v in enumerate(heads):
            size = np.ptp(v, axis=1).max(axis=1)
            seen = np.nonzero(size > 1e-6)[0]
            t = int(seen[len(seen) // 2])                   # the middle: least far to follow
            c = v[t].mean(0)
            x, y = int(np.clip(w / 2 + fx * c[0] / c[2], 0, w - 1)), int(np.clip(h / 2 + fx * c[1] / c[2], 0, h - 1))
            under = [m for _, m in sam.find(frames[t]) if m[y, x]]
            m = min(under, key=lambda m: m.sum()) if under else sam.at(frames[t], x / w, y / h)
            out.append(sam.track(frames, [(t, m)], lambda x, k=k: say(.57 + .1 * (k + x) / len(heads), "following")))
        masks = np.stack(out)
        del sam
        free()
    pose = models.bodies(J["sam3d"], frames, masks, lambda x: say(.67 + .2 * x, "bodies"))
    free()
    half = kept.with_suffix(".part")
    half.write_bytes(pickle.dumps(pose))
    os.replace(half, kept)
    return pose


def merged(B, R, pose: dict, head, heads: list, colors: list, skins: list, fx: float, opts, back: np.ndarray, draw):
    """SAM 3D Body's body with the detailed head in place of its own, as one mesh: hands pass in front of the face."""
    from dataclasses import replace
    h, w = back.shape[1:3]
    hmask = np.asarray(pose["canonical_colors"]["head_mask"], bool)
    tracks = B.match_bodies(pose, heads, fx, w, h)
    if not all(v.any() for _, _, v in tracks):
        stop("face_body")
    body = B.body_topology(pose, drop_head=True, neck_cut=1.6)
    one = B.unified_topology(body, head, head.select_triangle_ids(replace(opts, head_cut="jaw")))
    nb, focal = len(body.template), tracks[0][1]
    blocks, cols = [], []
    for j, (bv, bf, valid) in enumerate(tracks):
        both = np.concatenate([bv, B.head_into_body_camera(heads[j][:len(bv)], fx, bv, bf, hmask)], axis=1)
        both[..., 2] *= (focal / bf)[:, None]
        gone = ~valid | (np.ptp(heads[j][:len(bv)], axis=1).max(axis=1) < 1e-6)
        both[gone] = both[gone].mean(axis=1, keepdims=True)
        blocks.append(both.astype(np.float32))
        skin = np.median(colors[j][head._group("skin")], axis=0) if J["look"] == "gnm_studio" else np.asarray(R.PERSON_PALETTES[j]["skin"], np.float32)
        cols.append(np.concatenate([np.tile(skin, (nb, 1)), colors[j]]).astype(np.float32))
    o = replace(opts, head_cut="head_and_neck", two_sided=True)
    if skins:
        mesh, over = np.zeros_like(back), back
        for v, s in zip(blocks, skins):
            tex = {"uv": s["uv"], "vcol": np.concatenate([np.tile(np.median(s["vcol"], axis=0), (nb, 1)), s["vcol"]])}
            mesh, over = draw(one, v, focal, o, mesh, texture=tex)[1], draw(one, v, focal, o, over, texture=tex)[1]
        return mesh, over
    return draw(R.repeat_topology(one, len(blocks)), np.concatenate(blocks, axis=1), focal, o, back, np.concatenate(cols), per=len(one.template))


def motion() -> None:
    """kind grey: everyone who is followed as a plain grey body on black, with the expression of the face where it is seen. kind depth: how near everything
    is; with `alone` only the people count, and `clip` is the same video with grey in place of all else. kind pose: skeletons on black, the way DWPose
    draws them. kind cut: those who are followed (as: thing, on the colour `back`), where they are (mask), or all but them (rest).
    pick: {at: frame, shapes}: who or what is meant, in place of the people that are found."""
    import models
    work = Path(J["work"])
    work.mkdir(parents=True, exist_ok=True)
    w, h = even(J["width"], J["height"], 2 * LONG if J["mesh"].endswith(".png") else LONG)
    frames = frames_of(J["src"], J["start"], (w, h), J["frames"])
    n, still = len(frames), J["mesh"].endswith(".png")
    if n < (1 if still else 5):
        stop("face_short")
    note = ""
    save = (lambda path, x: save_picture(path, x[0])) if still else (lambda path, x: save_video(path, x, False, note))
    kind, pick, masks, kept = J["kind"], J.get("pick"), None, work / "masks.npz"
    grey = kind == "grey"
    if J.get("role"):
        role_on_grey()
    if kind != "depth" or J["alone"]:
        if kept.is_file():
            masks = unpacked(kept)
        else:
            sam = models.People(J["sam"])
            say(.02, "finding")
            if pick:
                t, who = min(n - 1, max(0, pick["at"])), [m for x in pick["shapes"][:4] if (m := filled(x, h, w)).any()]
                if not who:
                    stop("motion_nobody")
                who.sort(key=lambda m: np.nonzero(m.any(0))[0].mean())
                seen = []
            else:
                seen = [(t, sorted((m for _, m in sam.find(frames[t])), key=lambda m: -m.sum())) for t in sorted({round(k * (n - 1) / 6) for k in range(7)})]
                if not any(x for _, x in seen):
                    stop("motion_nobody")
            if pick:
                pass
            elif J["who"] == "all":
                t, who = max(seen, key=lambda x: (min(len(x[1]), 4), -x[0]))                     # the first time most of them are there; numbered from left to right
                who = sorted(who[:4], key=lambda m: np.nonzero(m.any(0))[0].mean())
            else:
                t, who = max(((t, x[:1]) for t, x in seen if x), key=lambda x: x[1][0].sum())
            masks = np.stack([sam.track(frames, [(t, m)], lambda x, k=k: say(.05 + .2 * (k + x) / len(who), "following")) for k, m in enumerate(who)])
            del sam
            free()
            packed(kept, masks)
        if not pick and len(masks) > 1:
            alone = figure.apart(masks)
            if len(alone) < len(masks):                        # what was read before with them in it counts people differently
                masks, work = masks[alone], work / f"of{len(alone)}"
                work.mkdir(exist_ok=True)
    if J.get("part"):                                       # the others of this stretch are made on their own
        a, b = J["part"]
        frames, masks, work = frames[a:b], masks if masks is None else masks[:, a:b], work / f"p{a}_{b}"
        work.mkdir(exist_ok=True)
        J["start"] += a / FPS
    if grey:
        mesh, joints = grey_bodies(work, frames, masks)
        note = "" if still else figure.pack(joints, J.get("colors") or [], FPS)          # for the mannequins of the 3D stage
        Path(J["mesh"]).with_suffix(".json").write_text(json.dumps({"people": len(masks), "figures": [k for k, x in enumerate(joints) if x is not None] if note else []}), encoding="utf-8")
    elif kind == "pose":
        import skeleton
        mesh = skeleton.video(J["pose"], frames, masks, DEV, lambda x: say(.28 + .65 * x, "skeleton"))
    elif kind == "cut":
        on = heads(work / "heads.npz", frames, masks) if J.get("head_only") else masks.any(0)
        if J["as"] == "mask":
            mesh = np.repeat(np.where(on, np.uint8(255), np.uint8(0))[..., None], 3, axis=3)
        else:
            mesh, paint = np.empty_like(frames), np.array(BACKS[J["back"]], np.float32)
            for t, (x, m) in enumerate(zip(frames, on)):
                a = cv2.GaussianBlur((m if J["as"] == "thing" else ~m).astype(np.float32), (3, 3), 0)[..., None]       # an edge without steps
                mesh[t] = np.round(x * a + paint * (1 - a))
    else:
        if masks is not None:
            frames = np.where(masks.any(0)[..., None], frames, np.uint8(128))
            save(J["clip"], frames)
        mesh = np.repeat(models.depth(J["depth"], frames, lambda x: say(.28 + .65 * x, "depth"))[..., None], 3, axis=3)
    say(.97, "saving")
    save(J["mesh"], mesh)


HEAD = "face, hair, headwear"


def heads(kept: Path, frames: np.ndarray, masks: np.ndarray) -> np.ndarray:
    """Face and hair of those who are followed: looked for about once a second and followed in between, for from behind there is no face to find."""
    import models
    if kept.is_file():
        return unpacked(kept)[0]
    sam, whole, n = models.People(J["sam"]), masks.any(0), len(frames)
    reach, picks = np.ones((9, 9), np.uint8), []
    for t in sorted({*range(0, n, FPS), n - 1}):
        near = cv2.dilate(whole[t].astype(np.uint8), reach).astype(bool)
        found = [m for _, m in sam.named(frames[t], HEAD) if (m & near).sum() > .6 * m.sum()]
        if found:
            picks.append((t, np.any(found, axis=0)))
        say(.28 + .2 * t / n, "finding")
    if not picks:
        stop("motion_nobody")
    out = sam.track(frames, picks, lambda x: say(.5 + .4 * x, "following"))
    del sam
    free()
    packed(kept, out[None])
    return out


def role_on_grey() -> None:
    """The new character alone, so nothing behind them gets into the clip: everybody in the picture, for it may be a sheet of several views."""
    import models
    x = picture_of(J["role"])
    k = min(1, 2 * LONG / max(x.shape[:2]))
    x = cv2.resize(x, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else x
    sam = models.People(J["sam"])
    found = [m for _, m in (sam.named(x, HEAD) if J.get("head_only") else sam.find(x))]
    del sam
    free()
    if found:
        a = cv2.GaussianBlur(np.any(found, axis=0).astype(np.float32), (3, 3), 0)[..., None]
        x = np.round(x * a + 128 * (1 - a)).astype(np.uint8)
    save_picture(J["role_out"], x)                            # nobody found, a drawing perhaps: the picture as it is


BACKS = {"green": (0, 177, 64), "black": (0, 0, 0), "white": (255, 255, 255), "grey": (128, 128, 128)}
PAINT = {"grey": (.62, .60, .58), "red": (.70, .05, .04), "blue": (.04, .14, .75), "green": (.05, .48, .09), "yellow": (.80, .55, .03)}


def grey_bodies(work: Path, frames: np.ndarray, masks: np.ndarray) -> tuple[np.ndarray, list]:
    """The picture of them, and where their joints are."""
    import models
    from dataclasses import replace
    from gnm import body as B, mfm_render as R
    n, h, w = frames.shape[:3]
    many, there, kept = len(masks), masks.sum((2, 3)) >= 32, work / "pose.pkl"
    if kept.is_file():
        pose = pickle.loads(kept.read_bytes())
    else:
        pose = models.bodies(J["sam3d"], frames, masks, lambda x: say(.27 + .3 * x, "bodies"))
        free()
        half = kept.with_suffix(".part")
        half.write_bytes(pickle.dumps(pose))
        os.replace(half, kept)
    if not any(pose["frames"]):
        stop("face_body")

    # their faces: two at most can be read; without a face to be seen the body's own head stays
    fits: list = []
    if J["head"] and many <= 2 and not (work / "faceless").is_file():
        from gnm.gnm_native import NativeGNMRunner
        run = NativeGNMRunner(lambda: work.parent)
        if not (work / "people.json").is_file():
            given, cut = work / "frames.npy", work / "given.npy"
            np.save(given, frames)
            np.save(cut, masks.astype(np.uint8) * 255)
            try:
                run.run(["extract_multi", "--frames_npy", str(given), "--out_dir", str(work), "--fps", str(FPS), "--max_people", str(many), "--cal_steps", "150", "--temp_steps", "200", "--fast_landmarks",
                         "--shot_cuts", "--masks_npy", str(cut)], True, lambda x: say(.58 + .3 * x, "tracking"))
            except ValueError as e:
                if not any(x in str(e) for x in ("no face", "visible on fewer")):
                    raise
                (work / "faceless").touch()
            finally:
                given.unlink(missing_ok=True)
                cut.unlink(missing_ok=True)
        if (work / "people.json").is_file():
            fits = [f for k in range(many) if (f := work / f"person_{k}.npz").is_file()]
            if len(fits) != many:                                # whose face it is would be a guess
                fits = []
    say(.9, "drawing")
    whole, bare = B.body_topology(pose, drop_head=False), B.body_topology(pose, drop_head=True, neck_cut=1.6)
    nb = len(whole.template)
    skins = [np.float32(PAINT[k]) for k in J["colors"][:many]] if many > 1 else [np.float32(PAINT["grey"])]          # several: a colour each, to tell who is who
    face, heads, fx = None, [], 1.0
    if fits:
        face = R.MeshTopology.load(str(work.parent / "topology.npz"))
        fx = float(np.load(fits[0])["intrinsics"][0, 0])
        for f in fits:
            out = work / "posed.npy"
            run.run(["rerender", "--in_npz", str(f), "--out_verts", str(out), "--expression_scale", str(J["scale"]), "--identity_mode", "original"], False)
            heads.append((np.load(out).astype(np.float32), np.load(f)["present"].astype(bool)))
            out.unlink()
        run.stop()
        free()
    # one mesh per person: the body with its own head, the body without, the read head. Of the first two, one is shown on every frame.
    tris, templates, colors = [whole.triangles], [whole.template], [[np.tile(s, (nb, 1))] for s in skins]
    if face is not None:
        c = R.person_vertex_colors(face, 0).mean(1, keepdims=True)
        c = c / np.median(c[face._group("skin")])                                         # painted as the body, brows and lips still to be told; eyes and teeth stay as they are
        own = np.any([face._group(g) for g in ("scleras", "irises", "pupils", "teeth", "mouth_sock")], axis=0)
        for s, rows in zip(skins, colors):
            rows += [rows[0], np.clip(np.where(own[:, None], c * np.float32(PAINT["grey"]), c * s), 0, 1).astype(np.float32)]
        tris += [bare.triangles + nb, face.triangles[face.select_triangle_ids(R.RenderOptions(head_cut="jaw"))] + 2 * nb]
        templates = [*templates, whole.template, face.template]
    one = R.MeshTopology(triangles=np.concatenate(tris), template=np.concatenate(templates), groups={})
    hidden = np.asarray(pose["canonical_colors"]["head_mask"], bool) if face is not None else None

    blocks, focal = [], None
    for k in range(many):
        v, f, ok = np.zeros((n, nb, 3), np.float32), np.ones(n, np.float32), np.zeros(n, bool)
        for t in range(n):
            i = int(there[:k, t].sum())                          # a frame lists those who are on it
            if there[k, t] and i < len(pose["frames"][t]):
                p = pose["frames"][t][i]
                v[t] = np.asarray(p["pred_vertices"], np.float32).reshape(-1, 3) + np.asarray(p["pred_cam_t"], np.float32).reshape(3)
                f[t], ok[t] = float(np.asarray(p.get("focal_length", 5000.0)).reshape(-1)[0]), True
        seen = np.nonzero(ok)[0]
        for t in np.nonzero(~ok)[0]:                             # lost for a moment: held; gone for longer: not drawn
            j = seen[np.argmin(np.abs(seen - t))] if len(seen) else t
            if len(seen) and abs(int(j) - int(t)) <= 6:
                v[t], f[t] = v[j], f[j]
            else:
                v[t, :, 2] = 1
        parts = [v]
        if face is not None:
            hv, there_ = heads[k]
            m = min(n, len(hv))
            read = np.zeros(n, bool)
            read[:m] = there_[:m] & ok[:m]
            full = np.zeros((n, *hv.shape[1:]), np.float32)
            full[:m] = hv[:m]
            full[~read, :, 2] = 1
            full = B.head_into_body_camera(full, fx, np.where(ok[:, None, None], v, np.float32(1)), f, hidden)
            body = v.copy()
            v[read] = v[read].mean(1, keepdims=True)
            body[~read] = body[~read].mean(1, keepdims=True)
            full[~read] = full[~read].mean(1, keepdims=True)
            parts = [v, body, full]
        focal = f if focal is None else focal
        both = np.concatenate(parts, axis=1)
        both[..., 2] *= (focal / f)[:, None]
        blocks.append(both)
    topo, verts = R.repeat_topology(one, many), np.concatenate(blocks, axis=1)
    topo.select_triangle_ids = lambda opts: np.arange(len(topo.triangles))
    r = R.GNMRenderer(topo, replace(R.RenderOptions(), head_cut="full", color_mode="silky_blue", two_sided=True), DEV, None, vertex_colors=np.concatenate([x for rows in colors for x in rows]))
    out = np.zeros_like(frames)
    for t in range(n):
        a, _ = r.render(torch.from_numpy(verts[t:t + 1]), float(focal[t]), w, h, torch.zeros(1, h, w, 3, dtype=torch.uint8), vertices_per_head=0)
        out[t] = a.cpu().numpy()[0]
        if t % 24 == 0:
            say(.9 + .07 * t / n, "drawing")
    return out, figure.people(pose["frames"], there)


{"act": act, "people": people, "cut": cut, "motion": motion}[J["do"]]()
say(1, "done")
