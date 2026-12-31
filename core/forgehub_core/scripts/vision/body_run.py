"""The steps of ComfyUI's SAM 3D Body nodes: persons out of frames, and steadying them over time (their functions, unchanged)."""
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
from scipy.signal import savgol_coeffs
from tqdm import tqdm

import fhm.model_management
import fhm.utils
from fhm.ldm.sam3d_body.model.model import SAM3DBody
from fhm.ldm.sam3d_body.utils import prepare_batch

BATCHED_CROPS_PER_CHUNK = 64


def run_batched_single_chunk(inner: SAM3DBody, frames_rgb: List[torch.Tensor], per_frame_boxes: List[torch.Tensor],
    per_frame_masks: Optional[List[torch.Tensor]], image_size: Tuple[int, int], inference_type: str, K: int,
    cam_int: Optional[torch.Tensor] = None) -> List[List[Dict[str, Any]]]:
    """Run a SINGLE chunk of frames through run_inference in one forward."""
    N = len(frames_rgb)
    total = N * K

    boxes_stacked = torch.stack(
        [per_frame_boxes[f][k] for f in range(N) for k in range(K)], dim=0
    )
    img_per_crop = [frames_rgb[f] for f in range(N) for _ in range(K)]

    if per_frame_masks is not None:
        # One mask but multiple bboxes per frame → each bbox gets the same mask.
        flat_masks = []
        for f in range(N):
            mf = per_frame_masks[f]
            if mf.shape[0] == 1 and K > 1:
                mf = mf.repeat_interleave(K, dim=0)
            flat_masks.extend([mf[k] for k in range(K)])
        masks_stacked = torch.stack(flat_masks, dim=0)
        masks_score = torch.ones(total, dtype=torch.float32)
    else:
        masks_stacked = None
        masks_score = None

    batch = prepare_batch(
        img_per_crop, boxes_stacked,
        input_size=image_size,
        masks=masks_stacked, masks_score=masks_score, cam_int=cam_int,
    )
    device = fhm.model_management.get_torch_device()
    batch = {k: v.to(device) if isinstance(v, torch.Tensor) else v for k, v in batch.items()}

    outputs = inner.run_inference(
        img_per_crop,
        batch,
        inference_type=inference_type,
        thresh_wrist_angle=1.4,
    )

    if inference_type == "full":
        pose_output, batch_lhand, batch_rhand, _, _ = outputs
    else:
        pose_output = outputs
        batch_lhand = batch_rhand = None

    out = {k: v.float().cpu().numpy() for k, v in pose_output["mhr"].items()
           if v is not None and k != "faces"}

    # Snapshot batch['bbox'] to CPU before we release `batch` references
    batch_bbox_cpu = batch["bbox"][0].cpu().numpy()
    lhand_bboxes = rhand_bboxes = None
    if inference_type == "full" and batch_lhand is not None and batch_rhand is not None:
        lhand_bboxes = _bboxes_from_center_scale(batch_lhand)
        rhand_bboxes = _bboxes_from_center_scale(batch_rhand)

    del pose_output, batch, batch_lhand, batch_rhand, outputs

    frames_out: List[List[Dict[str, Any]]] = []
    for f in range(N):
        persons: List[Dict[str, Any]] = []
        for k in range(K):
            idx = f * K + k
            p: Dict[str, Any] = {
                "bbox": batch_bbox_cpu[idx],
                "focal_length": out["focal_length"][idx],
                "pred_keypoints_3d": out["pred_keypoints_3d"][idx],
                "pred_keypoints_2d": out["pred_keypoints_2d"][idx],
                "pred_vertices": out["pred_vertices"][idx],
                "pred_cam_t": out["pred_cam_t"][idx],
                "pred_pose_raw": out["pred_pose_raw"][idx],
                "global_rot": out["global_rot"][idx],
                "body_pose_params": out["body_pose"][idx],
                "hand_pose_params": out["hand"][idx],
                "scale_params": out["scale"][idx],
                "shape_params": out["shape"][idx],
                "expr_params": out["face"][idx],
                "mask": (per_frame_masks[f][k] if per_frame_masks[f].shape[0] > 1 else per_frame_masks[f][0])
                        if per_frame_masks is not None else None,
                "pred_joint_coords": out["pred_joint_coords"][idx],
                "pred_global_rots": out["joint_global_rots"][idx],
                "mhr_model_params": out["mhr_model_params"][idx],
                # 238 face landmarks from sapiens-308 (indices 70..308 of the pre-slice keypoint tensor).
                "pred_face_keypoints_3d": out["pred_face_keypoints_3d"][idx] if "pred_face_keypoints_3d" in out else None,
                "pred_face_keypoints_2d": out["pred_face_keypoints_2d"][idx] if "pred_face_keypoints_2d" in out else None,
            }
            if lhand_bboxes is not None:
                p["lhand_bbox"] = lhand_bboxes[idx]
                p["rhand_bbox"] = rhand_bboxes[idx]
            persons.append(p)
        frames_out.append(persons)
    return frames_out


def run_batched_frames(
    inner: SAM3DBody,
    frames_rgb: List[torch.Tensor],
    per_frame_boxes: List[torch.Tensor],
    per_frame_masks: Optional[List[torch.Tensor]],
    image_size: Tuple[int, int],
    inference_type: str,
    cam_int: Optional[torch.Tensor] = None,
    pbar: Optional[fhm.utils.ProgressBar] = None,
    crops_per_chunk: int = BATCHED_CROPS_PER_CHUNK,
) -> List[List[Dict[str, Any]]]:
    """Run the clip through chunked batched run_inference calls.

    Supports K persons per frame (K must be the same across frames — padded
    externally). Splits frames into chunks so chunk_frames * K <= budget; each
    chunk is one body forward + optional hand forwards over its person-crops
    """
    N = len(frames_rgb)
    assert N > 0, "empty frame list"
    K_set = {len(b) for b in per_frame_boxes}
    assert len(K_set) == 1, f"batched path requires same bbox count per frame, got {K_set}"
    K = K_set.pop()
    assert K >= 1, "need at least one bbox per frame"

    chunk_frames = max(1, crops_per_chunk // K)
    results: List[List[Dict[str, Any]]] = []
    with tqdm(total=N, desc="SAM3D body inference") as t:
        for start in range(0, N, chunk_frames):
            end = min(N, start + chunk_frames)
            sub_frames = frames_rgb[start:end]
            sub_boxes = per_frame_boxes[start:end]
            sub_masks = None if per_frame_masks is None else per_frame_masks[start:end]
            chunk_result = run_batched_single_chunk(
                inner, sub_frames, sub_boxes, sub_masks,
                image_size, inference_type, K,
                cam_int=cam_int,
            )
            results.extend(chunk_result)
            t.update(end - start)
            if pbar is not None:
                pbar.update(end - start)
    return results


def _bboxes_from_center_scale(batch) -> np.ndarray:
    centers = batch["bbox_center"].flatten(0, 1)
    half_scales = batch["bbox_scale"].flatten(0, 1) * 0.5
    return torch.cat([centers - half_scales, centers + half_scales], dim=1).float().cpu().numpy()


def compute_canonical_colors(model) -> Dict[str, np.ndarray]:
    """Canonical rest-pose data for shader color lookups: positions (Nv,3),
    norm (Nv,3 in [0,1]), face_mask, head_mask, and face_region_rgb
    (per-region painted color from the .safetensors)."""
    verts = model.head_pose.canonical_vertices().float().cpu().numpy()
    faces = model.head_pose.faces_np()

    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0).astype(np.float32)
    vn = np.zeros_like(verts, dtype=np.float32)
    np.add.at(vn, faces[:, 0], fn)
    np.add.at(vn, faces[:, 1], fn)
    np.add.at(vn, faces[:, 2], fn)
    ln = np.linalg.norm(vn, axis=1, keepdims=True)
    ln[ln < 1e-8] = 1.0
    vn = vn / ln
    norm_map = ((vn + 1.0) * 0.5).astype(np.float32)

    # Head: above jaw-neck (y>1.43) and narrower than shoulders (|x|<0.11).
    # Ears reach |x|≈0.09; shoulders start at |x|≈0.20.
    head_mask = (verts[:, 1] > 1.43) & (np.abs(verts[:, 0]) < 0.11)


    return {
        "positions": verts.astype(np.float32),
        "norm": norm_map,
        "head_mask": head_mask,
    }


def _smoothing_kernel(method: str, window: int) -> np.ndarray:
    window = max(1, int(window))
    if window % 2 == 0:
        window += 1
    if method == "savgol":
        order = 3 if window >= 5 else min(window - 1, 1)
        return savgol_coeffs(window, order).astype(np.float32)
    # gaussian (default)
    sigma = max(1.0, window / 5.0)
    x = np.arange(window) - (window - 1) / 2.0
    k = np.exp(-(x ** 2) / (2 * sigma ** 2))
    return (k / k.sum()).astype(np.float32)


def _apply_temporal_filter(stacked: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """stacked: (B, *feature_shape). Returns same shape, smoothed over axis 0."""
    B = stacked.shape[0]
    w = len(kernel)
    pad = w // 2
    flat = stacked.reshape(B, -1)                                    # (B, K)
    padded = np.concatenate(
        [np.repeat(flat[:1], pad, axis=0), flat, np.repeat(flat[-1:], pad, axis=0)],
        axis=0,
    )                                                                 # (B + 2*pad, K)
    out = np.zeros_like(flat)
    for i, k in enumerate(kernel):
        out += k * padded[i : i + B]
    return out.reshape(stacked.shape)


def _unwrap_pose_angles(key: str, values: np.ndarray) -> np.ndarray:
    out = values.copy()
    if key == "global_rot":
        out = np.unwrap(out, axis=0)
    elif key == "body_pose_params":
        out[..., :124] = np.unwrap(out[..., :124], axis=0)
    elif key == "mhr_model_params":
        out[..., 3:130] = np.unwrap(out[..., 3:130], axis=0)
    return out


def _project_rotation_matrices(values: np.ndarray) -> np.ndarray:
    shape = values.shape
    matrices = values.reshape(-1, 3, 3)
    u, _, vh = np.linalg.svd(matrices)
    rotations = u @ vh
    reflected = np.linalg.det(rotations) < 0
    u[reflected, :, -1] *= -1
    return (u @ vh).reshape(shape).astype(values.dtype, copy=False)


def smooth(mhr_pose_data, strength=1.0, method="savgol", window=7, rotation_threshold_degrees=30.0):
    if strength <= 0.0 or window <= 1:
        return mhr_pose_data

    frames = mhr_pose_data["frames"]
    B = len(frames)
    if B < 2:
        return mhr_pose_data
    max_p = max((len(f) for f in frames), default=0)
    if max_p == 0:
        return mhr_pose_data

    # Geometry keys rotate with the subject, so linear averaging during
    # fast spins flattens the mesh — these get per-frame adaptive strength.
    keys_geom = {
        "pred_vertices", "pred_keypoints_3d", "pred_joint_coords",
        "pred_global_rots", "mhr_model_params", "body_pose_params",
        "global_rot", "pred_pose_raw",
    }
    # Camera / appearance / 2D keys are safe to smooth linearly.
    keys_cam = {
        "pred_cam_t", "pred_keypoints_2d", "focal_length",
        "shape_params", "scale_params", "hand_pose_params", "expr_params",
    }
    all_keys = sorted(keys_geom | keys_cam)

    kernel = _smoothing_kernel(method, window)
    smoothed = [list(f) for f in frames]

    base_blend = float(strength)
    rot_thresh = float(np.deg2rad(max(0.0, rotation_threshold_degrees)))

    for pid in range(max_p):
        valid = np.array([pid < len(f) for f in frames], dtype=bool)
        if valid.sum() < 2:
            continue

        # Adaptive blend per frame from `global_rot` (euler ZYX);
        geom_blend = np.full(B, base_blend, dtype=np.float32)
        if rot_thresh > 0.0:
            root_rotmats = []
            valid_root = []
            for fi in range(B):
                if not valid[fi]:
                    root_rotmats.append(np.eye(3, dtype=np.float32))
                    valid_root.append(False)
                    continue
                gr = frames[fi][pid].get("global_rot")
                if gr is None:
                    root_rotmats.append(np.eye(3, dtype=np.float32))
                    valid_root.append(False)
                    continue
                eul = np.asarray(gr, dtype=np.float32).reshape(3)
                # ZYX convention: R = Rz @ Ry @ Rx
                cz, sz = np.cos(eul[0]), np.sin(eul[0])
                cy, sy = np.cos(eul[1]), np.sin(eul[1])
                cx, sx = np.cos(eul[2]), np.sin(eul[2])
                Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
                Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
                Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
                root_rotmats.append(Rz @ Ry @ Rx)
                valid_root.append(True)
            ang = np.zeros(B, dtype=np.float32)
            for fi in range(1, B):
                if valid_root[fi] and valid_root[fi - 1]:
                    R_delta = root_rotmats[fi] @ root_rotmats[fi - 1].T
                    cos_a = float(np.clip((np.trace(R_delta) - 1.0) / 2.0, -1.0, 1.0))
                    ang[fi] = abs(np.arccos(cos_a))
            # Peak-smear over ±window/2 — neighbors of a rotated frame
            # must back off too, or the temporal average pulls the rotated
            # pose in and flattens the mesh anyway.
            half = max(1, window // 2)
            ang_smooth = np.zeros_like(ang)
            for fi in range(B):
                lo = max(0, fi - half)
                hi = min(B, fi + half + 1)
                ang_smooth[fi] = ang[lo:hi].max() if hi > lo else 0.0
            # base_blend at no rotation, 0 at threshold.
            ratio = np.clip(ang_smooth / rot_thresh, 0.0, 1.0)
            geom_blend = base_blend * (1.0 - ratio)

        for key in all_keys:
            ref = None
            for fi in range(B):
                if valid[fi] and key in frames[fi][pid] and frames[fi][pid][key] is not None:
                    ref = np.asarray(frames[fi][pid][key])
                    break
            if ref is None or ref.dtype.kind not in "fiu":
                continue
            stacked = np.zeros((B,) + ref.shape, dtype=np.float32)
            for fi in range(B):
                if valid[fi] and key in frames[fi][pid] and frames[fi][pid][key] is not None:
                    stacked[fi] = np.asarray(frames[fi][pid][key], dtype=np.float32)
                else:
                    stacked[fi] = stacked[fi - 1] if fi > 0 else 0.0
            filter_input = _unwrap_pose_angles(key, stacked)
            filtered = _apply_temporal_filter(filter_input, kernel)
            blend_input = filter_input if key in {"global_rot", "body_pose_params", "mhr_model_params"} else stacked

            if key in keys_geom:
                b = geom_blend
                while b.ndim < stacked.ndim:
                    b = b[..., None]
                out = (1.0 - b) * blend_input + b * filtered
            else:
                out = (1.0 - base_blend) * blend_input + base_blend * filtered

            if key == "pred_global_rots":
                out = _project_rotation_matrices(out)

            for fi in range(B):
                if valid[fi]:
                    smoothed[fi][pid] = dict(smoothed[fi][pid])
                    smoothed[fi][pid][key] = out[fi].astype(ref.dtype)

    new_pose = dict(mhr_pose_data)
    new_pose["frames"] = smoothed
    return new_pose
