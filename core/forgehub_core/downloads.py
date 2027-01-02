"""Model files from Hugging Face, its mirror or ModelScope: many ranges at once, and going on where a download stopped.

After the WebUI's fast_hf_downloader.py; here it runs inside a job, so cancelling is a flag instead of a killed process.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Callable

import requests

CATALOG: list[dict] = json.loads((Path(__file__).parent / "assets" / "catalog.json").read_text(encoding="utf-8"))
SOURCES = ("auto", "modelscope", "hf_mirror", "huggingface")
HOSTS = {"modelscope": "https://modelscope.cn", "hf_mirror": "https://hf-mirror.com", "huggingface": "https://huggingface.co"}
# The catalogue by what it is for, in the order of the page: (name, must one of it be there, ids).
SECTIONS: list[tuple[str, bool, tuple[str, ...]]] = [
    ("text", True, ("qwen3vl_int4", "qwen3vl_nvfp4_awq", "qwen3vl_int8")),
    ("decoders", True, ("video_vae_int8", "audio_vae_fp32")),
    ("main", True, ("dit_singularity_int8", "dit_ref2va_int8", "dit_fl2va_int8", "dit_fasth3_omni_int8", "dit_ref2va_int4", "dit_fl2va_int4", "dit_ref2va_nvfp4", "dit_fl2va_nvfp4")),
    ("fast", False, ("lora_pika_ref2va_6step", "lora_anyflow2_ref2va_4step", "lora_lightx2v_fl2va_8step", "lora_pika_fl2va_6step", "lora_anyflow2_t2va_4step", "adapter_pih3_4step_dwd", "lora_codecopsd")),
    ("image", False, ("dit_image_int4", "dit_image_nvfp4", "image_vae_2d", "lora_ideogram_outpaint")),
    ("swap", False, ("lora_character_swap", "lora_motion_transfer", "lora_image_swap_color")),
    ("viggle", False, ("dit_viggle_remake_swap_int4", "dit_viggle_remake_swap_nvfp4", "dit_viggle_remake_swap_int8", "dit_viggle_remake_edit_int4", "dit_viggle_remake_edit_nvfp4", "dit_viggle_remake_edit_int8", "lora_reframe_video")),
    ("face", False, ("lora_face_motion_384p", "lora_face_motion_512p")),
    ("control", False, ("controlnet_union_v2_int8",)),
    ("latent", False, ("latent_upscaler_3d_conv", "latent_upscaler_lms_v01")),
    ("upscale", False, ("relayvsr_x2_dit", "relayvsr_x2_vae", "relayvsr_x4_dit", "relayvsr_x4_vae", "seedvr2_3b_dit", "seedvr2_7b_sharp_dit", "seedvr2_ema_vae", "refvsr_upsampler", "refvsr_adapter")),
    ("other", False, ("video_vae_fp16",)),
]
CHUNK, THREADS, TRIES, STALL = 16 << 20, 8, 6, 30
SLOW, WAIT, AGAIN = 100 << 10, 12, 10          # a connection below this many bytes a second for this many seconds is made anew, so often for a piece
AGENT = {"User-Agent": "Tela-Forgehub", "Accept-Encoding": "identity"}


class Stopped(Exception):
    pass


def urls(item: dict, source: str) -> list[tuple[str, str]]:
    """[(source, address)] to try in turn."""
    out = []
    for s in (SOURCES[1:] if source == "auto" else (source,)):
        repo, path = (item["ms_repo"], item["ms_path"]) if s == "modelscope" else (item["hf_repo"], item["hf_path"])
        if repo and path:
            out.append((s, f"{HOSTS[s]}/models/{repo}/resolve/master/{urllib.parse.quote(path)}" if s == "modelscope" else f"{HOSTS[s]}/{repo}/resolve/main/{urllib.parse.quote(path)}"))
    return out


def _headers(url: str) -> dict:
    token = os.environ.get("HF_TOKEN", "").strip()
    return {**AGENT, **({"Authorization": f"Bearer {token}"} if token and url.startswith(HOSTS["huggingface"]) else {})}   # requests drops it when sent on to another host


def fetch(url: str, dst: Path, report: Callable[[int, int, float], None] = lambda done, total, speed: None, stop: Callable[[], bool] = lambda: False) -> None:
    """The file at `url` as `dst`. What is there of it stays in dst.part, with a list of the finished pieces next to it."""
    with requests.get(url, headers={**_headers(url), "Range": "bytes=0-0"}, stream=True, timeout=30) as r:
        r.raise_for_status()
        ranged = r.status_code == 206
        size = int(r.headers["Content-Range"].rsplit("/", 1)[1]) if ranged else int(r.headers.get("Content-Length") or 0)
        tag = r.headers.get("X-Linked-Etag") or r.headers.get("ETag") or ""
    part, note = dst.with_name(dst.name + ".part"), dst.with_name(dst.name + ".part.json")
    dst.parent.mkdir(parents=True, exist_ok=True)
    pieces = -(-size // CHUNK) if ranged and size else 0
    have: set[int] = set()
    if pieces:
        try:
            old = json.loads(note.read_text(encoding="utf-8"))
            if part.stat().st_size == size and old["size"] == size and old["chunk"] == CHUNK and old["tag"] in (tag, ""):
                have = set(old["have"])
        except (OSError, ValueError, KeyError):
            pass
        if not have:
            with part.open("wb") as f:
                f.truncate(size)
    lock, end, began = threading.Lock(), threading.Event(), time.time()
    got = [sum(min(CHUNK, size - i * CHUNK) for i in have)]
    first = got[0]

    def halted() -> bool:
        return end.is_set() or stop()

    def told(n: int) -> None:
        with lock:
            got[0] += n

    def piece(i: int) -> int:
        a, b = i * CHUNK, min(size, (i + 1) * CHUNK)
        at, attempt, anew = a, 0, 0
        while attempt < TRIES:
            try:
                with requests.get(url, headers={**_headers(url), "Range": f"bytes={at}-{b - 1}"}, stream=True, timeout=(20, STALL)) as r, part.open("r+b") as f:
                    r.raise_for_status()
                    if r.status_code != 206:
                        raise OSError("the server sent no range")
                    f.seek(at)
                    was, since, slow = at, time.time(), False
                    for block in r.iter_content(1 << 16):
                        if halted():
                            raise Stopped
                        f.write(block[: b - at])
                        n = min(len(block), b - at)
                        at += n
                        told(n)
                        if (passed := time.time() - since) >= WAIT:
                            if slow := anew < AGAIN and at < b and (at - was) / passed < SLOW:
                                break                        # others to the same host are often many times as fast
                            was, since = at, time.time()
                if at == b:
                    return i
                if slow:
                    anew += 1
                    continue
            except (requests.RequestException, OSError):
                if attempt == TRIES - 1:
                    raise
            attempt += 1
            if end.wait(min(8, 2 ** (attempt - 1) * .5)) or stop():
                raise Stopped
        raise OSError("the connection keeps breaking off")

    def say() -> None:
        report(got[0], size, (got[0] - first) / max(.1, time.time() - began))
    if not pieces:                                             # no ranges: from the start in one go
        with requests.get(url, headers=_headers(url), stream=True, timeout=(20, STALL)) as r, part.open("wb") as f:
            r.raise_for_status()
            for block in r.iter_content(1 << 20):
                if stop():
                    raise Stopped
                f.write(block)
                told(len(block))
                say()
        if size and got[0] != size:
            raise OSError("the file came incomplete")
    else:
        pool = ThreadPoolExecutor(THREADS)
        try:
            todo = {pool.submit(piece, i) for i in range(pieces) if i not in have}
            while todo:
                ready, todo = wait(todo, timeout=.5, return_when=FIRST_COMPLETED)
                for x in ready:
                    have.add(x.result())
                if ready:
                    note.write_text(json.dumps({"size": size, "chunk": CHUNK, "tag": tag, "have": sorted(have)}), encoding="utf-8")
                say()
                if stop():
                    raise Stopped
        finally:
            end.set()
            pool.shutdown(wait=True, cancel_futures=True)
    os.replace(part, dst)
    note.unlink(missing_ok=True)


def installed(roots: list[str]) -> dict[str, str]:
    """{catalogue id: file} of what is in the model folders, at any depth below its kind."""
    there: dict[tuple[str, str], str] = {}
    for root in reversed(roots):
        for kind in {x["category"] for x in CATALOG}:
            base = Path(root) / kind
            if base.is_dir():
                there |= {(kind, f.name.lower()): str(f) for f in base.rglob("*") if f.suffix in (".safetensors", ".pth")}
    return {x["id"]: hit for x in CATALOG if (hit := next((there[k] for n in (x["filename"], *x["alt_filenames"]) if (k := (x["category"], n.lower())) in there), ""))}


def whole(path: Path) -> bool:
    """A safetensors file whose header fits its length."""
    try:
        with path.open("rb") as f:
            n = int.from_bytes(f.read(8), "little")
            head = json.loads(f.read(n)) if n < 1 << 28 else {}
        return path.stat().st_size == 8 + n + max((v["data_offsets"][1] for k, v in head.items() if k != "__metadata__"), default=-1)
    except (OSError, ValueError, KeyError):
        return False


def bundle(precision: str, uses: list[str]) -> list[str]:
    """What a precision (nvfp4 | int4 | int8) needs for the chosen uses (swap | image | video | remake)."""
    p = precision if precision in ("nvfp4", "int4", "int8") else "int8"
    ids = [{"nvfp4": "qwen3vl_nvfp4_awq", "int4": "qwen3vl_int4", "int8": "qwen3vl_int8"}[p], "video_vae_int8", "audio_vae_fp32", "image_vae_2d"]
    more = {"swap": ["dit_singularity_int8" if p == "int8" else f"dit_ref2va_{p}", "lora_pika_ref2va_6step"],      # without its LoRA a main model needs 25 steps and more, and nobody is told so by a first broken clip
            "image": ["dit_image_nvfp4" if p == "nvfp4" else "dit_image_int4"],
            "video": [f"dit_fl2va_{p}", "lora_pika_fl2va_6step"], "remake": [f"dit_viggle_remake_swap_{p}", f"dit_viggle_remake_edit_{p}"]}
    return ids + [x for u in uses for x in more.get(u, [])]
