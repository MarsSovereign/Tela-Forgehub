"""SAM 3.1, SAM 3D Body and BiRefNet from their files, each on the card only while it is used."""
import json
import mmap
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

import fhm.ops
from fhm.model_management import get_torch_device
from fhm.utils import ProgressBar

TYPES = {"F16": torch.float16, "BF16": torch.bfloat16, "F32": torch.float32, "F64": torch.float64, "I64": torch.int64, "I32": torch.int32, "U8": torch.uint8, "BOOL": torch.bool}
SIDE = 1008


def tensors(path: str) -> dict[str, torch.Tensor]:
    """What is in a .safetensors file (mapped, not read yet)."""
    with open(path, "rb") as f:
        whole = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_COPY)
    n = int.from_bytes(whole[:8], "little")
    head = json.loads(whole[8:8 + n])
    out = {}
    for k, x in head.items():
        if k != "__metadata__":
            a, b = x["data_offsets"]
            out[k] = (torch.frombuffer(whole, dtype=TYPES[x["dtype"]], offset=8 + n + a, count=(b - a) // TYPES[x["dtype"]].itemsize) if b > a else torch.empty(0, dtype=TYPES[x["dtype"]])).reshape(x["shape"])
    return out


def filled(make, sd: dict[str, torch.Tensor], what: str):
    dev = get_torch_device()
    model = make(operations=fhm.ops.manual_cast, device=dev)
    lost = model.load_state_dict(sd, strict=False).missing_keys
    if lost:
        raise ValueError(f"{what}: not this model ({lost[0]} is missing)")
    return model.eval().to(dev)


class People:
    """SAM 3.1: who is in a frame, what lies under a click, and where that goes through the video."""

    def __init__(self, path: str):
        from fhm.ldm.sam3.detector import SAM3Model
        self.path, self.said, sd = path, {}, {}
        for k, v in tensors(path).items():
            if ("language_backbone" in k and "resizer" not in k) or ".attn.freqs_cis" in k:
                continue
            k = k.replace("tracker.model.", "tracker.", 1) if k.startswith("tracker.model.") else k
            if "sam_mask_decoder.transformer." in k:
                k = k.replace(".mlp.lin1.", ".mlp.0.").replace(".mlp.lin2.", ".mlp.2.").replace(".norm_final_attn.", ".norm_final.")
            if ".in_proj_" in k:
                base, kind = k.rsplit(".in_proj_", 1)
                for name, part in zip("qkv", v.chunk(3)):
                    sd[f"{base}.{name}_proj.{kind}"] = part
            else:
                sd[k] = v
        self.dev, self.kind = get_torch_device(), torch.float16 if get_torch_device().type == "cuda" else torch.float32
        self.net = filled(lambda **k: SAM3Model(dtype=self.kind, image_model="SAM31", **k), sd, Path(path).name)
        said = np.load(Path(__file__).with_name("person.npz"))
        self.word, self.mask = torch.from_numpy(said["emb"]).to(self.dev, self.kind), torch.from_numpy(said["mask"]).to(self.dev)

    def _in(self, frame: np.ndarray) -> torch.Tensor:
        x = torch.from_numpy(frame.copy())[None].permute(0, 3, 1, 2).float().div(255)
        return F.interpolate(x, size=(SIDE, SIDE), mode="bilinear").to(self.dev, self.kind)

    @torch.inference_mode()
    def _seg(self, x: torch.Tensor, size: tuple[int, int], **asked) -> np.ndarray:
        m = self.net.forward_segment(x, **asked)
        m = self.net.forward_segment(x, mask_inputs=m)
        return (F.interpolate(m.float(), size=size, mode="bilinear", align_corners=False)[0, 0] > 0).cpu().numpy()

    @torch.inference_mode()
    def named(self, frame: np.ndarray, text: str) -> list[tuple[float, np.ndarray]]:
        """The same for whatever the text names: one thing, or several with commas between them."""
        import words
        names = [x.strip() for x in text.replace("\uff0c", ",").split(",") if x.strip()][:8]
        said = self.said[tuple(names)] = self.said.get(tuple(names)) or words.read(self.path, names, self.dev)
        out = []
        for emb, mask in said:                               # above .7 it is nearly always there; below, only when there is nothing better
            hits = self.find(frame, .5, (emb.to(self.kind), mask))
            out += [x for x in hits if x[0] >= .7] or hits
        return out

    @torch.inference_mode()
    def find(self, frame: np.ndarray, sure: float = .3, said=None) -> list[tuple[float, np.ndarray]]:
        """(score, mask) of every person, from left to right. said: another word than "person", as words.read gives it."""
        h, w = frame.shape[:2]
        word, mask = said or (self.word, self.mask)
        r = self.net(self._in(frame), text_embeddings=word, text_mask=mask, boxes=None, threshold=sure, orig_size=(h, w))
        p = r["scores"][0].float().sigmoid()
        out: list[tuple[float, np.ndarray]] = []
        for i in p.argsort(descending=True).tolist():
            if p[i] <= sure or len(out) >= 24:
                break
            m = self._sharper(frame, r["masks"][0][i], r["boxes"][0][i].tolist())
            if m.mean() < .0005 or any((m & o).sum() > .8 * min(m.sum(), o.sum()) for _, o in out):
                continue
            out.append((float(p[i]), m))
        return sorted(out, key=lambda x: np.nonzero(x[1].any(0))[0].mean())

    def _sharper(self, frame: np.ndarray, rough: torch.Tensor, box: list[float]) -> np.ndarray:
        """A found mask once more, from close up."""
        h, w = frame.shape[:2]
        rough = rough[None, None].to(self.kind)
        whole = (F.interpolate(rough.float(), size=(h, w), mode="bilinear", align_corners=False)[0, 0] > 0).cpu().numpy()
        x0, y0, x1, y1 = box
        px, py = (x1 - x0) * .1, (y1 - y0) * .1
        x0, y0, x1, y1 = max(0, int(x0 - px)), max(0, int(y0 - py)), min(w, int(x1 + px)), min(h, int(y1 + py))
        mh, mw = rough.shape[-2:]
        part = rough[..., int(y0 / h * mh):int(y1 / h * mh), int(x0 / w * mw):int(x1 / w * mw)]
        if x1 <= x0 or y1 <= y0 or not part.numel():
            return whole
        near = self._in(frame[y0:y1, x0:x1])
        for _ in range(2):
            part = self.net.forward_segment(near, mask_inputs=F.interpolate(part, size=(SIDE, SIDE), mode="bilinear", align_corners=False))
        whole[y0:y1, x0:x1] |= (F.interpolate(part.float(), size=(y1 - y0, x1 - x0), mode="bilinear", align_corners=False)[0, 0] > 0).cpu().numpy()
        return whole

    def at(self, frame: np.ndarray, x: float, y: float) -> np.ndarray:
        """What lies under a point (0..1)."""
        return self._seg(self._in(frame), frame.shape[:2], point_inputs={"point_coords": torch.tensor([[[x * SIDE, y * SIDE]]], device=self.dev, dtype=self.kind),
                                                                         "point_labels": torch.ones((1, 1), dtype=torch.int32, device=self.dev)})

    @torch.inference_mode()
    def thing(self, frame: np.ndarray, x: float, y: float) -> np.ndarray:
        """The same, looked at once more from close up."""
        ask = {"point_coords": torch.tensor([[[x * SIDE, y * SIDE]]], device=self.dev, dtype=self.kind), "point_labels": torch.ones((1, 1), dtype=torch.int32, device=self.dev)}
        far = self._in(frame)
        m = self.net.forward_segment(far, mask_inputs=self.net.forward_segment(far, point_inputs=ask))
        on = (m[0, 0] > 0).float()
        if not on.any():
            return np.zeros(frame.shape[:2], bool)
        (h, w), (mh, mw) = frame.shape[:2], on.shape
        ys, xs = on.any(1).nonzero()[:, 0], on.any(0).nonzero()[:, 0]
        return self._sharper(frame, m[0, 0], [int(xs[0]) / mw * w, int(ys[0]) / mh * h, (int(xs[-1]) + 1) / mw * w, (int(ys[-1]) + 1) / mh * h])

    @torch.inference_mode()
    def follow(self, frames: np.ndarray, mask: np.ndarray, told=None) -> np.ndarray:
        """The mask of the first frame through all of them."""
        from fhm.ldm.sam3.tracker import unpack_masks
        n, h, w = frames.shape[:3]
        if n == 1:
            return mask[None]
        x = torch.from_numpy(frames.copy()).permute(0, 3, 1, 2)
        r = self.net.forward_video(images=Pictures(x), initial_masks=torch.from_numpy(mask.astype(np.float32))[None, None].to(self.dev, self.kind), max_objects=1,
                                   pbar=ProgressBar(n, told), target_device=self.dev, target_dtype=self.kind)
        if r["packed_masks"] is None:
            return np.zeros((n, h, w), bool)
        m = unpack_masks(r["packed_masks"][:, 0].clone())
        return np.concatenate([(F.interpolate(x[:, None].float(), size=(h, w), mode="bilinear", align_corners=False)[:, 0] > .5).numpy() for x in m.split(16)])

    def track(self, frames: np.ndarray, picks: list[tuple[int, np.ndarray]], told=None) -> np.ndarray:
        """Picks (frame, mask) of one person followed both ways, each up to halfway to the next one."""
        n = len(frames)
        out, picks = np.zeros(frames.shape[:3], bool), sorted(picks, key=lambda x: x[0])
        done, all_ = 0, n + len(picks)

        def tell(k: int):
            return (lambda x: told((done + x * k) / all_)) if told else None
        for i, (f, m) in enumerate(picks):
            lo = 0 if i == 0 else (picks[i - 1][0] + f) // 2 + 1
            hi = n - 1 if i == len(picks) - 1 else (f + picks[i + 1][0]) // 2
            out[f:hi + 1] = self.follow(frames[f:hi + 1], m, tell(hi + 1 - f))
            done += hi + 1 - f
            if lo < f:
                out[lo:f + 1] = self.follow(frames[lo:f + 1][::-1], m, tell(f + 1 - lo))[::-1]
                done += f + 1 - lo
        return out


class Pictures:
    """Frames that become 0..1 as they are taken, so the whole video never lies in memory as floats."""

    def __init__(self, x: torch.Tensor):
        self.x, self.shape, self.device, self.dtype = x, x.shape, x.device, torch.float32

    def __getitem__(self, i):
        return self.x[i].float().div(255)


@torch.inference_mode()
def bodies(path: str, frames: np.ndarray, masks: np.ndarray, told=None) -> dict:
    """Body, hands and fingers of every person (masks: person, frame, height, width) on every frame."""
    import body_run as B
    from fhm.ldm.sam3d_body.model.model import SAM3DBody
    skip = ("hand_cls_embed.weight", "hand_cls_embed.bias")
    sd = {k.replace(".layers.0.0.", ".layers.0."): v for k, v in tensors(path).items() if k not in skip and not k.startswith("face_landmarker.")}
    kind = torch.bfloat16 if get_torch_device().type == "cuda" else torch.float32
    net = filled(lambda **k: SAM3DBody(dtype=kind, **k), sd, Path(path).name)
    net.backbone_dtype = kind
    n, h, w = frames.shape[:3]
    one = len(masks) == 1
    groups: dict[int, list] = {}
    for t in range(n):
        boxes, cut = [], []
        for m in masks[:, t]:
            if m.sum() < 32:
                continue
            ys, xs = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
            px, py = (xs[-1] - xs[0]) * (.25 if one else .12), (ys[-1] - ys[0]) * (.25 if one else .12)
            boxes.append([max(0, xs[0] - px), max(0, ys[0] - py), min(w, xs[-1] + px), h if one and ys[-1] > .9 * h else min(h, ys[-1] + py)])
            cut.append(m)
        if boxes:
            groups.setdefault(len(boxes), []).append((t, torch.tensor(boxes, dtype=torch.float32), torch.from_numpy(np.stack(cut).astype(np.uint8))[..., None]))
    out: list[list[dict]] = [[] for _ in range(n)]
    done, size = 0, 16
    for count, rows in groups.items():
        for i in range(0, len(rows), max(1, size // count)):
            part = rows[i:i + max(1, size // count)]
            got = B.run_batched_frames(net, [torch.from_numpy(frames[t].copy()) for t, _, _ in part], [b for _, b, _ in part], None if one else [m for _, _, m in part], net.image_size, "full")
            for (t, _, _), people in zip(part, got):
                out[t] = [{k: v for k, v in p.items() if k in ("pred_vertices", "pred_cam_t", "focal_length", "pred_keypoints_3d", "pred_keypoints_2d", "global_rot")} for p in people]
            done += len(part)
            if told:
                told(done / n)
    return B.smooth({"frames": out, "faces": net.head_pose.faces_np(), "image_size": (h, w), "canonical_colors": B.compute_canonical_colors(net)}) if n else {}


@torch.inference_mode()
def matte(path: str, picture: np.ndarray) -> np.ndarray:
    """How much of each pixel belongs to what the picture shows (0..1)."""
    from fhm.background_removal.birefnet import BiRefNet
    sd = {k: v.float() if v.is_floating_point() else v for k, v in tensors(path).items()}
    net = filled(lambda **k: BiRefNet(dtype=torch.float32, lite=sd["bb.patch_embed.proj.weight"].shape[0] == 96, **k), sd, Path(path).name)
    h, w = picture.shape[:2]
    x = torch.from_numpy(picture.copy())[None].permute(0, 3, 1, 2).float().div(255).to(get_torch_device())
    x = F.interpolate(x, size=(1024, 1024), mode="bicubic", antialias=True).clamp(0, 1)
    mean, std = (torch.tensor(v, device=x.device).view(1, 3, 1, 1) for v in ([.485, .456, .406], [.229, .224, .225]))
    return F.interpolate(net((x - mean) / std).float(), size=(h, w), mode="bicubic").sigmoid()[0, 0].clamp(0, 1).cpu().numpy()


@torch.inference_mode()
def depth(path: str, frames: np.ndarray, told=None) -> np.ndarray:
    """How near everything is, 0..255 over the whole video (white is near): steady from frame to frame."""
    from depth.video_depth import VideoDepthAnything
    kinds = {"vits": (64, [48, 96, 192, 384]), "vitb": (128, [96, 192, 384, 768]), "vitl": (256, [256, 512, 1024, 1024])}
    kind = next((k for k in kinds if k in Path(path).name.lower()), "vitl")
    net = VideoDepthAnything(encoder=kind, features=kinds[kind][0], out_channels=kinds[kind][1])
    net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    dev = get_torch_device()
    d = net.to(dev).eval().infer_video_depth(frames, input_size=280, device=dev.type, fp32=dev.type != "cuda", pbar=told)
    lo, hi = float(d.min()), float(d.max())
    return np.stack([((x - lo) / max(hi - lo, 1e-6) * 255).astype(np.uint8) for x in d])
