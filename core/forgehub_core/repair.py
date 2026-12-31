"""What the program needs from the computer: tela, its CUDA files, ffmpeg. Finding what is missing, and getting it."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Callable

import requests

from .downloads import AGENT, fetch

FFMPEG = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
          "https://gh-proxy.com/https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
          "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip")
TELA = ("https://github.com/sfumato-ai/tela/releases/latest/download", "https://gh-proxy.com/https://github.com/sfumato-ai/tela/releases/latest/download")
CUDA = {"cudart64_{v}.dll": "nvidia-cuda-runtime{s}", "cublasLt64_{v}.dll": "nvidia-cublas{s}"}      # since CUDA 13 without the suffix
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _out(cmd: list[str], env: dict | None = None, timeout: float = 60) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, env={**os.environ, **(env or {})})
        return (r.stdout or b"").decode("utf-8", "replace") or (r.stderr or b"").decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def cuda_missing(tela: str) -> list[tuple[str, str]]:
    """[(file, package)] tela needs and Windows would not find."""
    exe = Path(tela)
    if os.name != "nt" or not exe.is_file():
        return []
    raw = b"".join(f.read_bytes().lower() for f in (exe, exe.with_name("tela.dll")) if f.is_file())
    v = next((x for x in ("13", "12") if any(f.format(v=x).lower().encode() in raw for f in CUDA)), "")
    if not v:
        return []
    places = [exe.parent, *(Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p)]
    names = [(f.format(v=v), pkg.format(s="-cu12" if v == "12" else "")) for f, pkg in CUDA.items() if f.format(v=v).lower().encode() in raw]
    return [(n, p) for n, p in names if not any((d / n).is_file() for d in places)]


def doctor(tela: str, env: dict, ffmpeg: str, device: int = 0) -> dict:
    """tela's own report, plus what we check ourselves. ok: nothing here keeps a render from starting."""
    raw = _out([tela, "doctor", "--json", "--device", str(device)], env) if Path(tela).is_file() else ""
    try:
        d = json.loads(raw[raw.index("{"):])
    except ValueError:
        d = {}
    ff = shutil.which(ffmpeg) or ""
    codecs = _out([ff, "-hide_banner", "-encoders"]) if ff else ""
    probe = bool(ff) and (Path(ff).with_name("ffprobe" + Path(ff).suffix).is_file() or bool(shutil.which("ffprobe")))
    missing = [n for n, _ in cuda_missing(tela)]
    g, h = d.get("gpu") or {}, d.get("host") or {}
    checks = [("tela", bool(d), str(d.get("abi_version") or "") and f"abi v{d['abi_version']}"),
              ("cuda", not missing, ", ".join(missing) or str((d.get("build") or {}).get("cuda_toolkit") or "")),
              ("gpu", bool(g.get("ok", True)) and g.get("support") != "unsupported" and bool(g.get("kernel_image_ok", True)),
               str(g.get("kernel_image_error") or "") or f"{g.get('name', '')} · {round((g.get('vram_free_mb') or 0) / 1024, 1)} / {round((g.get('vram_total_mb') or 0) / 1024, 1)} GB"),
              ("ffmpeg", bool(ff) and probe and "libx264" in codecs, " · ".join(x for x in (ff, "libx264" * ("libx264" in codecs), "NVENC" * ("h264_nvenc" in codecs)) if x)),
              ("ram", True, f"{round((h.get('ram_avail_mb') or 0) / 1024, 1)} / {round((h.get('ram_total_mb') or 0) / 1024, 1)} GB")]
    return {"checks": [{"name": n, "ok": ok, "note": note} for n, ok, note in checks], "ok": all(ok for _, ok, _ in checks), "raw": raw if not d else json.dumps(d, indent=1, ensure_ascii=False)}


def _unpack(archive: Path, want: Callable[[str], bool], into: Path) -> list[Path]:
    into.mkdir(parents=True, exist_ok=True)
    out = []
    with zipfile.ZipFile(archive) as z:
        for m in z.infolist():
            name = Path(m.filename).name
            if name and want(name.lower()):
                with z.open(m) as src, (into / name).open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                out.append(into / name)
    return out


def get_ffmpeg(folder: Path, report: Callable, stop: Callable[[], bool], sources: tuple[str, ...] = FFMPEG) -> str:
    """ffmpeg and ffprobe into `folder`; returns ffmpeg's path."""
    last: Exception = OSError("no source")
    archive = folder / "ffmpeg.zip"
    for url in sources:
        try:
            fetch(url, archive, report, stop)
            _unpack(archive, lambda n: n in ("ffmpeg.exe", "ffprobe.exe"), folder)
            exe = folder / "ffmpeg.exe"
            if exe.is_file() and (folder / "ffprobe.exe").is_file():
                return str(exe)
        except (requests.RequestException, OSError, zipfile.BadZipFile) as e:
            last = e
        finally:
            archive.unlink(missing_ok=True)
    raise OSError(f"ffmpeg: {last}")


def tela_build() -> str:
    """Which of tela's builds the graphics driver can run; the same rule as tela's own installer."""
    m = re.search(r"CUDA (?:UMD )?Version:\s*(\d+)\.", _out(["nvidia-smi"]))
    return "cu134" if m and int(m[1]) >= 13 else "cu128"


def _checksum(name: str, sources: tuple[str, ...]) -> str:
    last: Exception = OSError("no source")
    for base in sources:
        try:
            r = requests.get(f"{base}/SHA256SUMS.txt", headers=AGENT, timeout=30)
            r.raise_for_status()
            if m := re.search(rf"^([0-9a-f]{{64}})\s+\*?(?:\./)?{re.escape(name)}\s*$", r.text, re.M | re.I):
                return m[1].lower()
        except requests.RequestException as e:
            last = e
    raise OSError(f"tela: {last}")


def get_tela(folder: Path, tmp: Path, report: Callable, stop: Callable[[], bool], sources: tuple[str, ...] | None = None) -> str:
    """The newest tela into `folder`, over an older one; returns the program's path. Nothing in the folder changes before the whole archive is here and right."""
    sources = sources or TELA
    name = f"tela-windows-x86_64-{tela_build()}.zip"
    right, archive, new, exe = _checksum(name, sources), tmp / name, folder.with_name(folder.name + ".new"), folder / "bin" / "tela.exe"
    last: Exception = OSError("no source")
    try:
        for base in sources:
            try:
                fetch(f"{base}/{name}", archive, report, stop)
                with archive.open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != right:
                        raise OSError("the file came damaged")
                break
            except (requests.RequestException, OSError) as e:
                last = e
                archive.unlink(missing_ok=True)
        else:
            raise OSError(f"tela: {last}")
        shutil.rmtree(new, ignore_errors=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(new)
        if not (new / "bin" / "tela.exe").is_file():
            raise OSError("tela: no program in the archive")
        try:
            if exe.is_file():
                exe.open("r+b").close()                  # Windows refuses while it runs
            for f in [f for f in new.rglob("*") if f.is_file()]:
                to = folder / f.relative_to(new)
                to.parent.mkdir(parents=True, exist_ok=True)
                os.replace(f, to)
        except PermissionError:
            raise OSError("tela_in_use") from None
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(new, ignore_errors=True)
    return str(exe)


def _wheel(info: dict, major: str) -> str:
    """The newest one for Windows: not every version has any."""
    def key(v: str) -> tuple[int, ...]:
        return tuple(map(int, v.split("."))) if re.fullmatch(r"[\d.]+", v) else ()
    for v in sorted((v for v in info["releases"] if key(v)[:1] == (int(major),)), key=key, reverse=True):
        if url := next((x["url"] for x in info["releases"][v] if x["filename"].endswith("win_amd64.whl") and not x.get("yanked")), ""):
            return url
    raise OSError("cuda: no files for Windows")


def get_cuda(tela: str, folder: Path, report: Callable, stop: Callable[[], bool], index: str = "https://pypi.org/pypi") -> None:
    """NVIDIA's own files, taken from its Python packages, into `folder`, which goes on the search path."""
    missing = cuda_missing(tela)
    for package, major in dict.fromkeys((p, re.search(r"_(\d+)\.dll$", n)[1]) for n, p in missing):
        info = requests.get(f"{index}/{package}/json", headers=AGENT, timeout=30)
        info.raise_for_status()
        url = _wheel(info.json(), major)
        archive = folder / "package.zip"
        try:
            fetch(url, archive, report, stop)
            _unpack(archive, lambda n: n.endswith(".dll"), folder)
        finally:
            archive.unlink(missing_ok=True)
    on_path(folder)


def on_path(folder: Path) -> None:
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if folder.is_dir() and str(folder) not in parts:
        os.environ["PATH"] = os.pathsep.join([str(folder), *parts])
