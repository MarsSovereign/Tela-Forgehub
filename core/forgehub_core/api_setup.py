"""What a render cannot do without, by kind and not by file: any main model will do, any text encoder that fits.
Nothing here keeps anybody from working; the interface only says what is missing."""
from __future__ import annotations

import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import requests
from fastapi import FastAPI

from . import downloads as D, hardware, repair

CUDA_LEAST = (12, 8)                        # what the older of tela's two builds asks of the driver
BIG_ENCODER = 10 << 30                      # H3 reads the 32B encoder; the 8B one is Ideogram's
HOSTS = {"ModelScope": "https://modelscope.cn", "hf-mirror": "https://hf-mirror.com", "Hugging Face": "https://huggingface.co", "GitHub": "https://github.com"}


def _vae(models: dict, word: str) -> bool:
    return any(word in m["name"].lower() for m in models.get("vae", []))


def need(models: dict, tela: bool, ffmpeg: bool) -> list[dict]:
    """[{id, ok}] in the order they are got."""
    main = models.get("checkpoint", [])
    h3 = [m for m in main if m.get("family") == "h3"]
    moving = not main or any(m.get("role") != "image" for m in h3)          # nothing yet: a video is what most come for
    texts = [m for m in models.get("text_encoder", []) if m.get("family") == "qwen3vl"]
    any_size = bool(models.get("plato_key")) or (main and not h3)
    out = [("tela", tela), ("ffmpeg", ffmpeg), ("model", bool(main)), ("text", any(any_size or m["size"] >= BIG_ENCODER for m in texts))]
    if moving:
        out += [("video_vae", _vae(models, "video_vae")), ("audio_vae", _vae(models, "audio_vae"))]
    elif h3:
        out += [("image_vae", _vae(models, "image_vae") or _vae(models, "video_vae"))]
    return [{"id": k, "ok": bool(ok)} for k, ok in out]


def fill(models: dict, precision: str, uses: list[str]) -> list[str]:
    """What is still to be got for these uses; a kind that is here in another precision counts as here."""
    have = {x["id"] for x in need(models, True, True) if x["ok"]}
    main = [m for m in models.get("checkpoint", []) if m.get("family") == "h3"]
    names = [m["name"].lower() for m in main]
    remake = [m["name"].lower() for m in main if m.get("role") == "remake"]

    fast = [m["name"].lower() for m in models.get("lora", []) if re.search(r"pika|turbo|lightx2v|anyflow|distill|\dstep", m["name"], re.I)]

    def there(i: str) -> bool:
        if i.startswith("lora_pika"):                        # any LoRA for few steps that fits the model
            return any(re.search("ref2v" if "ref2va" in i else "fl2v|t2v", n) for n in fast)
        if i.startswith("qwen3vl"):
            return "text" in have
        if i == "video_vae_int8":
            return _vae(models, "video_vae")
        if i == "audio_vae_fp32":
            return _vae(models, "audio_vae")
        if i == "image_vae_2d":
            return "image" not in uses or _vae(models, "image_vae")
        if i.startswith("dit_viggle"):
            return any(("edit" if "_edit_" in i else "swap") in n for n in remake)
        if i.startswith("dit_image"):
            return any(m.get("role") == "image" for m in main)
        if i.startswith("dit_fl2va"):
            return any("fl2va" in n or "fasth3" in n for n in names)
        return any(x in n for n in names if n not in remake for x in ("ref2va", "singularity", "omniref"))
    return [i for i in D.bundle(precision, uses) if not there(i)] if uses else []


def add_setup_routes(app: FastAPI, *, settings: Callable, models: Callable[..., dict]) -> None:
    def tools() -> tuple[bool, bool]:
        s = settings()
        ff = shutil.which(s.resolved_ffmpeg()) or ""
        return Path(s.tela_exe or "-").is_file(), bool(ff) and (Path(ff).with_name("ffprobe" + Path(ff).suffix).is_file() or bool(shutil.which("ffprobe")))

    @app.get("/api/need")
    def needed():
        items = need(models(), *tools())
        return {"ok": all(x["ok"] for x in items), "items": items}

    @app.post("/api/need/fill")
    def filled(body: dict):
        """{precision, uses}: ids of the catalogue."""
        return fill(models(), str(body.get("precision") or ""), [str(x) for x in body.get("uses") or []])

    @app.get("/api/setup/pc")
    def pc():
        """The computer, before anything is downloaded: ok false says that rendering will not work, null that it is only told."""
        s = settings()
        cards, h = hardware.gpus(), hardware.host()
        card = cards[s.gpu_device] if s.gpu_device < len(cards) else None
        m = re.search(r"CUDA (?:UMD )?Version:\s*(\d+)\.(\d+)", repair._out(["nvidia-smi"])) if card else None
        cuda = (int(m[1]), int(m[2])) if m else None
        at = next((x for x in (Path(s.model_roots[0]), *Path(s.model_roots[0]).parents) if x.is_dir()), None) if s.model_roots else None

        def reach(url: str) -> bool:
            try:
                return requests.head(url, headers=D.AGENT, timeout=5).status_code < 500
            except requests.RequestException:
                return False
        with ThreadPoolExecutor(len(HOSTS)) as pool:
            net = dict(zip(HOSTS, pool.map(reach, HOSTS.values())))
        return {"gpu": {"ok": bool(card), "name": card["name"] if card else "", "gb": round(card["mem_total"] / 1024, 1) if card else 0},
                "driver": {"ok": bool(cuda and cuda >= CUDA_LEAST), "cuda": ".".join(map(str, cuda)) if cuda else "", "least": ".".join(map(str, CUDA_LEAST))},
                "ram": {"ok": None, "gb": round(h["ram_total"] / 1024, 1)},
                "disk": {"ok": None, "gb": round(shutil.disk_usage(at).free / 2**30, 1) if at else 0, "at": s.model_roots[0] if s.model_roots else ""},
                "net": {"ok": any(net.values()), "hosts": net}}
