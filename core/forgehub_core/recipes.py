"""Recipes: saved parameter sets.

Forgehub stores recipes in its own format. For M1 it can also read the recipes
saved in Tela WebUI's studio_recipes.json (a user data file), so existing
setups carry over.
"""
from __future__ import annotations

import json
import re
from pathlib import Path, PureWindowsPath

from .engines.params import ImageParams, VideoParams
from .engines.shot_render import from_m2
from .engines.tela import GenParams, LoraSpec
from .safe_files import read_json, write_json

# WebUI names latent upscalers by variant; these are the files behind them.
WEBUI_LATENT_ALIASES = {
    "lms_v01": "h3_upscaler_lms_v0.1.safetensors",
    "3d_conv_v1": "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors",
}


def _num(v, default):
    try:
        return type(default)(v)
    except (TypeError, ValueError):
        return default


def from_webui_recipe(r: dict) -> dict:
    """WebUI recipe -> VideoParams fields (prompt is left to the caller)."""
    p = r.get("params") or {}
    loras: list[LoraSpec] = []
    if p.get("lora"):
        loras.append(LoraSpec(name=p["lora"], strength=_num(p.get("lora_strength"), 1.0),
                              mode=p.get("lora_mode") or "auto", enabled=bool(p.get("lora_enabled", True))))
    if p.get("lora2"):
        loras.append(LoraSpec(name=p["lora2"], strength=_num(p.get("lora2_strength"), 1.0),
                              mode=p.get("lora_mode") or "auto", enabled=bool(p.get("lora2_enabled", False))))
    for x in p.get("extra_loras") or []:
        mode = x.get("mode") if x.get("mode") in ("fold", "branch") else "auto"
        loras.append(LoraSpec(name=x.get("file", ""), strength=_num(x.get("strength"), 1.0),
                              mode=mode, enabled=bool(x.get("enabled", True))))
    out = {
        "checkpoint": p.get("checkpoint", ""),
        "loras": [l.model_dump() for l in loras],
        "text_encoder": p.get("text_encoder", ""),
        "sampler": p.get("sampler") or "lcm",
        "steps": _num(p.get("steps"), 0),
        "cfg": _num(p.get("cfg"), 1.0),
        "shift": str(p.get("shift") or ""),
        "dit_quant": p.get("dit_quant") or "int8",
        "attn_quant": p.get("attn_quant") or "int8",
        "spark": p.get("spark_mode") if p.get("spark_mode") in ("on", "off") else "auto",
        "step_cache": p.get("step_cache") or "off",
    }
    # WebUI keeps the exact knots it computed from its scheduler preset.
    if p.get("knots"):
        out["scheduler"], out["knots"] = "custom", p["knots"]
    elif p.get("scheduler_preset") in ("beta57", "beta"):
        out["scheduler"] = p["scheduler_preset"]
    else:
        out["scheduler"] = "simple"
    size = str(p.get("size") or "")
    if "x" in size:
        w, h = size.lower().split("x", 1)
        out["width"], out["height"] = _num(w, 320), _num(h, 576)
    # Second pass: WebUI's size is the output size and stage 1 runs at size x ratio,
    # which is how Forgehub reads it too.
    fields = p.get("fields") or r.get("fields") or {}
    try:
        lat = json.loads(fields.get("__latent") or "{}")
    except (TypeError, ValueError):
        lat = {}
    if lat.get("mode") in ("split", "refine", "same"):
        out["latent"] = {"mode": lat["mode"], "model": WEBUI_LATENT_ALIASES.get(lat.get("latentUpscaler", ""), lat.get("latentUpscaler", "")),
                         "ratio": _num(lat.get("ratio"), 0.5), "s2": _num(lat.get("s2"), 2),
                         "denoise": _num(lat.get("denoise"), 0.45), "steps": _num(lat.get("steps"), 0),
                         "sampler": lat.get("sampler") or ""}
    return out


CONTENT = {"prompt", "prompt_neg", "seed", "ref_image", "ref_items", "first_frame", "last_frame", "mid_frames", "material", "explain", "brief_ref", "face_motion", "canvas_path", "mask_path", "dub_video", "dub_voices", "dub_out", "stop_after", "ref_mask",
           "audio_file", "control_media", "extend_clip", "extend_frames", "extend_at", "extend_no_audio", "extend_soft", "extend_join", "window_mode", "shots", "video_submode", "out_name", "batch_count", "seconds"}

STILL = {"image_submode", "ref_images", "outpaint", "box_edit", "layout_boxes", "refmods"}          # what belongs to one picture


def fields_from_webui(r: dict) -> dict:
    """A WebUI recipe as today's fields: the same names, minus what belongs to the shot; "auto" choices are left to the user."""
    p = r.get("params") or {}
    out = {k: v for k, v in p.items() if k in VideoParams.model_fields and k not in CONTENT and v is not None}
    for k in ("checkpoint", "text_encoder"):
        if out.get(k) == "auto":
            out[k] = ""
    if out.get("lora") in ("auto", ""):
        out["lora"] = "none"
    out["spark_mode"] = "off" if p.get("spark_mode") == "off" else "on"
    out["scheduler_preset"] = p.get("scheduler_preset") or ("custom" if p.get("knots") else "")
    old = from_webui_recipe(r)
    if "latent" in old and out.get("latent_upscaler", "off") == "off":
        out |= {k: v for k, v in from_m2({"mode": "", "latent": old["latent"]}).items() if k.startswith("latent_")}
    out["latent_upscaler"] = WEBUI_LATENT_ALIASES.get(out.get("latent_upscaler", "off"), out.get("latent_upscaler", "off"))
    return out


MODEL = re.compile(r"\.(safetensors|gguf|pt|pth|ckpt|sft|bin)$", re.I)


def _each_model(fields: dict, change=lambda name: name) -> tuple[dict, list[str]]:
    """(the fields with every model file's name put through `change`, the names). A LoRA that is switched off is not one of the names."""
    names: list[str] = []

    def go(v, off=False):
        if isinstance(v, str) and MODEL.search(v):
            if not off:
                names.append(v)
            return change(v)
        if isinstance(v, dict):
            return {k: go(x, off or v.get("enabled") is False) for k, x in v.items()}
        return [go(x, off) for x in v] if isinstance(v, list) else v
    out = {k: go(v, k in ("lora", "lora2") and fields.get(f"{k}_enabled") is False) for k, v in fields.items()}
    return out, list(dict.fromkeys(names))


def _file(name: str) -> str:
    return PureWindowsPath(name).name


def absent(fields: dict, here: set[str]) -> list[str]:
    """Models a recipe names that are not on this computer. here: the names known."""
    return [n for n in _each_model(fields)[1] if n not in here and not (Path(n).is_absolute() and Path(n).is_file())]


def from_file(raw, here: set[str]) -> list[dict]:
    """The recipes in a file: Forgehub's own, or the WebUI's list. A model that lies in another folder here is found by its file name."""
    rows = raw if isinstance(raw, list) else (raw.get("recipes") or [raw]) if isinstance(raw, dict) else []
    by_file = {_file(n).lower(): n for n in sorted(here, reverse=True)}
    out = []
    for r in rows:
        if not isinstance(r, dict) or not (isinstance(r.get("fields"), dict) or isinstance(r.get("params"), dict)):
            raise ValueError("not a recipe file")
        fields = r["fields"] if isinstance(r.get("fields"), dict) and "__latent" not in r["fields"] else fields_from_webui(r)
        out.append({"name": str(r.get("name") or "").strip()[:80] or "recipe", "fields": _each_model(fields, lambda n: n if n in here else by_file.get(_file(n).lower(), n))[0]})
    if not out:
        raise ValueError("not a recipe file")
    return out


# Something to begin with, chosen by the user like any other recipe: (name, main models from the best to the smallest, its LoRA).
STARTERS = (
    ("入门 Starter · 文字、首尾帧 Text & frames · Pika 6", ("minimax-h3-fl2va-nvfp4.safetensors", "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "minimax-h3-fl2va-int4.safetensors"), "pika_h3_flex_fl2va_v1_bf16.safetensors"),
    ("入门 Starter · 参考图、角色 References · Pika 6", ("minimax-h3-ref2va-nvfp4.safetensors", "Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors", "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
                                                "minimax-h3-ref2va-int4.safetensors"), "pika_h3_flex_ref2va_v1_bf16.safetensors"),
)
# The same with a short second pass, for a swap that goes by a depth video: the first small, the second only mends faces and detail.
DEPTH = ("推荐 · 深度换人 Depth swap · Pika 6 + 2", STARTERS[1][1], STARTERS[1][2], "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors")
BLURRED = ("推荐 · 打码换人 Blurred swap · Pika 6 + 2", *DEPTH[1:])
PIKA6 = "1,0.972973,0.923077,0.8,0.571429,0.333333,0"


def starters(here: set[str]) -> list[dict]:
    """With the models that are here; what is missing is named by the smallest that runs on every card."""
    by_file = {_file(n).lower(): n for n in sorted(here, reverse=True)}
    out = []
    for name, mains, lora in STARTERS:
        main = next((by_file[m.lower()] for m in mains if m.lower() in by_file), mains[-1])
        out.append({"name": name, "source": "builtin", "fields": {"checkpoint": main, "lora": by_file.get(lora.lower(), lora), "lora_strength": 1.0, "lora_mode": "auto", "lora_enabled": True, "lora_when": [], "lora_blocks": "",
                                                                  "lora2": "", "extra_loras": [], "dwd_adapter": "", "sampler": "lcm", "steps": 6, "scheduler_preset": "pika6", "knots": PIKA6, "cfg": 1.0, "shift": "",
                                                                  "latent_upscaler": "off", "spectral": "off", "step_cache": "off", "spark_mode": "on", "stop_after": 0, "relay": False}})
    bigger, first = DEPTH[3], out[1]["fields"]
    for name, way in ((BLURRED[0], "swap"), (DEPTH[0], "depth")):
        out.append({"name": name, "source": "builtin", "fields": {**first, "swap_engine": "ref2va", "motion": way, "latent_upscaler": by_file.get(bigger.lower(), bigger), "latent_upscaler_mode": "refine",
                                                                  "latent_upscaler_ratio": .68, "latent_upscaler_denoise": .571, "latent_upscaler_steps": 2, "latent_upscaler_sampler": "lcm", "latent_upscaler_checkpoint": "",
                                                                  "latent_upscaler_loras": None}})
    return out


class RecipeStore:
    def __init__(self, path: Path, webui_file: Path | None = None):
        self.path = path
        self.webui_file = webui_file

    def _own(self) -> list[dict]:
        return read_json(self.path, list, [])

    def list(self) -> list[dict]:
        items = [dict(r, source="forgehub", fields=r.get("fields") or {k: v for k, v in from_m2(r["params"]).items() if k not in CONTENT})
                 for r in self._own()]
        if self.webui_file and self.webui_file.exists():
            try:
                raw = json.loads(self.webui_file.read_text(encoding="utf-8-sig"))
            except ValueError:
                raw = []
            rows = raw if isinstance(raw, list) else raw.get("recipes", [])
            for r in rows:
                if isinstance(r, dict) and r.get("params", {}).get("checkpoint"):
                    items.append({"name": r.get("name", "?"), "source": "webui", "fields": fields_from_webui(r),
                                  "params": from_webui_recipe(r)})
        return items

    def save_fields(self, name: str, fields: dict) -> None:
        still = "image_submode" in fields
        keep = {k: v for k, v in (ImageParams if still else VideoParams)(**fields).model_dump().items() if k not in CONTENT | (STILL if still else set())}
        self._write([*(r for r in self._own() if r.get("name") != name), {"name": name, "params": {}, "fields": keep, **({"kind": "image"} if still else {})}])

    def to_file(self, name: str, path: Path) -> None:
        r = next((r for r in self.list() if r["name"] == name), None)
        if r is None:
            raise ValueError("no such recipe")
        # folders of this computer mean nothing elsewhere
        fields = _each_model(r["fields"], lambda n: _file(n) if PureWindowsPath(n).is_absolute() else n)[0]
        write_json(path, {"forgehub_recipes": 1, "recipes": [{"name": name, "fields": fields, **({"kind": r["kind"]} if r.get("kind") else {})}]}, indent=2)

    def take_in(self, raw, here: set[str]) -> list[str]:
        """Adds the recipes of a file and says their names; one that is taken gets a number."""
        rows, names = from_file(raw, here), []
        for r in rows:                                            # all of them are looked at before the first is kept
            (ImageParams if "image_submode" in r["fields"] else VideoParams)(**r["fields"])
        for r in rows:
            taken, name, n = {x["name"] for x in self.list()}, r["name"], 2
            while name in taken:
                name, n = f"{r['name']} {n}", n + 1
            self.save_fields(name, r["fields"])
            names.append(name)
        return names

    def rename(self, name: str, new: str) -> None:
        own = self._own()
        if new and new != name and not any(r.get("name") == new for r in own):
            self._write([{**r, "name": new} if r.get("name") == name else r for r in own])

    def delete(self, name: str) -> None:
        self._write([r for r in self._own() if r.get("name") != name])

    def _write(self, rows: list[dict]) -> None:
        write_json(self.path, rows, indent=2)

    def save(self, name: str, params: dict) -> None:
        own = [r for r in self._own() if r.get("name") != name]
        params = {k: v for k, v in params.items() if k not in ("prompt", "negative", "seed")}
        keep = GenParams(prompt="", **params).model_dump(
            exclude={"prompt", "negative", "seed", "first_frame", "last_frame", "refs", "canvas", "mask"})
        own.append({"name": name, "params": keep})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.path, own, indent=2)
