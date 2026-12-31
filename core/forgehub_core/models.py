"""Find model files under the model roots, grouped by kind.

Folder names follow the ComfyUI layout, which tela also reads. Each file is
reported with its name relative to its kind folder (what the UI shows) and its
absolute path (what gets passed to tela, so lookup never depends on tela's own
search order).
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

KIND_FOLDERS: dict[str, tuple[str, ...]] = {
    "checkpoint": ("diffusion_models", "checkpoints", "unet"),
    "lora": ("loras",),
    "text_encoder": ("text_encoders", "clip"),
    "vae": ("vae",),
    "latent_upscaler": ("latent_upscale_models",),
    "upscaler": ("upscale_models",),
    "controlnet": ("controlnet", "model_patches"),
    "plato_key": ("plato_keys", "clip_projections"),
    "refmod": ("refmods",),
    "dial": ("dials",),
}
MODEL_EXTS = {".safetensors", ".gguf", ".pth", ".pt", ".ckpt"}
# Pixel upscalers live in diffusion_models/ too; tela picks them by name, so keep
# them out of the main-model list.
NOT_CHECKPOINTS = ("seedvr2", "relayvsr")


# Folders that hold one kind each; a folder without any of them is taken as a plain heap of files.
FLAT_KINDS = ("checkpoint", "lora", "text_encoder", "vae", "upscaler")


def _header(path: Path) -> dict | None:
    try:
        with path.open("rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            head = json.loads(f.read(n)) if n <= 64 * 1024 * 1024 else None
    except (OSError, ValueError, struct.error):
        return None
    return {k: v for k, v in head.items() if k != "__metadata__" and isinstance(v, dict)} if isinstance(head, dict) else None


def lora_family(path: Path) -> str:
    """Whose LoRA it is, by the width of its layers: H3 is 5376 wide, Ideogram 4608. "" = made for another model.
    "refvsr" goes with the RefVSR upscaler only, "dwd" (pi-H3 with its own decoder) with --dwd-adapter, "codecopsd" with the
    reference tokens; none of the three is an ordinary LoRA. What cannot be read stays in the list ("unknown")."""
    head = _header(path)
    if not head:
        return "unknown"
    wide = {n for v in head.values() for n in v.get("shape") or []}
    if wide & {5376, 18 * 5376}:                       # the second: its time modulation
        name = path.name.lower()
        if "dwd_adapter" in name or any("dwd_pixel_refiner" in k for k in head):
            return "dwd"
        if "codecopsd" in name:
            return "codecopsd"
        return "refvsr" if all(k.endswith((".lora_a", ".lora_b")) for k in head) else "h3"
    return "ideogram" if 4608 in wide else ""


def text_encoder_family(path: Path) -> str:
    """tela reads Qwen3-VL encoders (32B for H3, 8B for Ideogram, smaller ones with a Plato Key)."""
    head = _header(path)
    if not head:
        return "unknown"
    vocab = {(v.get("shape") or [0])[0] for k, v in head.items() if k.endswith("embed_tokens.weight")}
    return "qwen3vl" if 151936 in vocab and any("visual" in k for k in head) else ""


def _in_heap(kind: str, f: Path) -> bool:
    """In a plain folder nothing but the file itself says what it is."""
    if kind == "upscaler":
        return f.suffix.lower() == ".pth"
    if kind == "vae":
        return "vae" in f.name.lower()
    head = _header(f) or {}
    if kind == "lora":
        return any("lora" in k.lower() for k in head)
    return True


def checkpoint_family(path: Path) -> str:
    """Which model family a DiT file is, from its safetensors header only.

    "h3" (MiniMax-H3 and its finetunes, incl. H3-Image), "ideogram", or "" for
    anything tela cannot run (SDXL, Krea2, Qwen-Image, ...).
    """
    try:
        with path.open("rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            if n > 64 * 1024 * 1024:
                return ""
            header = json.loads(f.read(n))
    except (OSError, ValueError, struct.error):
        return ""
    tops = set()
    for k in header:
        if k == "__metadata__":
            continue
        for prefix in ("model.diffusion_model.", "model."):
            if k.startswith(prefix):
                k = k[len(prefix):]
                break
        tops.add(k.split(".", 1)[0])
    if "token_refiner" in tops:
        return "h3"
    if {"layers", "t_embedding", "final_layer"} <= tops:
        return "ideogram"
    return ""


def checkpoint_role(path: Path) -> str:
    """What an H3 model is for, told as the WebUI tells it: "remake" (Viggle), "image" (makes no sound) or "video"."""
    name = path.name.lower()
    if "viggle" in name or "remake" in name:
        return "remake"
    if any(x in name for x in ("ref2va", "singularity", "omniref", "fasth3", "fl2va")):
        return "video"
    try:
        with path.open("rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            head = json.loads(f.read(n)) if n <= 64 * 1024 * 1024 else {}
    except (OSError, ValueError, struct.error):
        head = {}
    steps = str((head.get("__metadata__") or {}).get("pdd_steps", ""))
    silent = not any("audio_proj" in k or "audio_out" in k for k in head)
    return "image" if "image" in name or (silent and steps.isdigit() and int(steps) > 1) else "video"


class FamilyCache:
    """Remembers checkpoint families by path, size and mtime."""

    def __init__(self, path: Path | None):
        self.path = path
        self.data: dict[str, str] = {}
        if path and path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}
        self.dirty = False

    def family(self, f: Path, kind: str = "checkpoint") -> str:
        st = f.stat()
        key = f"{f}|{st.st_size}|{int(st.st_mtime)}" + ("" if kind == "checkpoint" else "|lora2" if kind == "lora" else f"|{kind}")
        if key not in self.data:
            self.data[key] = {"lora": lora_family, "text_encoder": text_encoder_family, "role": checkpoint_role}.get(kind, checkpoint_family)(f)
            self.dirty = True
        return self.data[key]

    def save(self):
        if self.path and self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            self.dirty = False


def scan_models(roots: list[str], cache: FamilyCache | None = None) -> dict[str, list[dict]]:
    cache = cache or FamilyCache(None)
    found: dict[str, list[dict]] = {kind: [] for kind in KIND_FOLDERS}
    seen: dict[str, set[str]] = {kind: set() for kind in KIND_FOLDERS}
    for root in roots:
        base = Path(root)
        if not base.is_dir():
            continue
        heap = not any((base / x).is_dir() for folders in KIND_FOLDERS.values() for x in folders)
        for kind, folders in KIND_FOLDERS.items():
            for folder in (("",) if kind in FLAT_KINDS else ()) if heap else folders:
                kdir = base / folder
                if not kdir.is_dir():
                    continue
                for f in sorted(kdir.rglob("*")):
                    if f.suffix.lower() not in MODEL_EXTS or not f.is_file():
                        continue
                    if heap and not _in_heap(kind, f):
                        continue
                    name = f.relative_to(kdir).as_posix()
                    if kind == "checkpoint" and any(x in name.lower() for x in NOT_CHECKPOINTS):
                        continue
                    if name in seen[kind]:  # the earlier root wins, like tela
                        continue
                    entry = {"name": name, "path": str(f), "root": str(base), "size": f.stat().st_size}
                    if kind in ("checkpoint", "lora", "text_encoder"):
                        entry["family"] = cache.family(f, kind) if f.suffix.lower() == ".safetensors" else "" if kind == "checkpoint" else "unknown"
                        if not entry["family"]:
                            continue
                    if entry.get("family") == "h3" and kind == "checkpoint":
                        entry["role"] = cache.family(f, "role")
                    seen[kind].add(name)
                    found[kind].append(entry)
    for items in found.values():
        items.sort(key=lambda m: m["name"].lower())
    cache.save()
    return found


def resolve(models: dict[str, list[dict]], kind: str, name: str) -> str:
    """Absolute path for a model name; an absolute path passes through unchanged."""
    if not name:
        return ""
    if Path(name).is_absolute():
        return name
    for m in models.get(kind, []):
        if m["name"] == name:
            return m["path"]
    raise KeyError(f"{kind} not found: {name}")


# tela's pixel upscaler names and the files behind them. We pass tela the file:
# a ComfyUI folder named like the upscaler (e.g. "RelayVSR") would otherwise win
# its name lookup on a case-insensitive disk.
PIXEL_UPSCALER_FILES = {
    "relayvsr": "relayvsr_x2",
    "relayvsr-x4": "relayvsr_x4",
    "seedvr2": "seedvr2_3b",
    "seedvr2-7b": "seedvr2_7b",
}


def pixel_upscalers(roots: list[str]) -> list[dict]:
    found = []
    for name, stem in PIXEL_UPSCALER_FILES.items():
        hit = None
        for root in roots:
            base = Path(root) / "diffusion_models"
            if base.is_dir():
                hit = next((f for f in sorted(base.rglob(f"{stem}*.safetensors")) if f.is_file()), None)
            if hit:
                break
        if hit:
            found.append({"name": name, "path": str(hit), "root": root, "size": hit.stat().st_size})
    return found


def is_tela_taeh3(path: Path) -> bool:
    """tela's TAEH3 has 'decoder.*' keys; ComfyUI/kijai's 2D taeh3 does not and tela rejects it."""
    try:
        with path.open("rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            if n > 8_000_000:
                return False
            head = json.loads(f.read(n))
        return any(k.startswith("decoder.") for k in head if k != "__metadata__")
    except (OSError, ValueError, struct.error):
        return False


def preview_mode(roots: list[str]) -> str:
    """'on' (TAEH3 neural preview) when a decoder tela accepts is on disk, else 'linear',
    so tela never starts its HuggingFace auto-download (it stalls without a proxy)."""
    for root in roots:
        for sub in ("vae_approx", "vae"):
            d = Path(root) / sub
            if d.is_dir() and any(is_tela_taeh3(p) for p in d.glob("*taeh3*.safetensors")):
                return "on"
    return "linear"
