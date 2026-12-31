"""Where this computer has tela, ACE Music, VoiceStudio and the model folders. Nothing found: empty, and the user points to it."""
from __future__ import annotations

import json
import locale
import os
import re
import shutil
from pathlib import Path

EXE = ".exe" if os.name == "nt" else ""


def _first(paths) -> str:
    return next((str(p) for p in paths if p and Path(p).is_file()), "")


def _program_dirs(name: str) -> list[Path]:
    """Folders of the installed programs with this name, from the list Windows keeps for uninstalling."""
    if os.name != "nt":
        return []
    import winreg
    out = []
    for hive, view in ((winreg.HKEY_CURRENT_USER, 0), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)):
        try:
            top = winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall", 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with top:
            for i in range(winreg.QueryInfoKey(top)[0]):
                try:
                    with winreg.OpenKey(top, winreg.EnumKey(top, i)) as k:
                        def value(n: str) -> str:
                            try:
                                return str(winreg.QueryValueEx(k, n)[0]).strip()
                            except OSError:
                                return ""
                        if not re.match(rf"{re.escape(name)}\b", value("DisplayName"), re.I):
                            continue
                        folder, icon = value("InstallLocation").strip('"'), re.sub(r",-?\d+$", "", value("DisplayIcon")).strip('"')
                        out += [Path(folder)] if folder else []
                        out += [Path(icon).parent] if icon else []
                except OSError:
                    continue
    return out


def tela(home: Path) -> str:
    """The one in the program's own folder, else one that is installed on this computer."""
    env = os.environ
    if own := _first([home / "tela" / "bin" / f"tela{EXE}"]):
        return own
    homes = [env.get("TELA_INSTALL_DIR"), Path(env["TELA_MODELS"]).parent if env.get("TELA_MODELS") else None, Path(env["LOCALAPPDATA"]) / "tela" if env.get("LOCALAPPDATA") else None]
    return shutil.which("tela") or _first(Path(h) / "bin" / f"tela{EXE}" for h in homes if h)


def model_roots(home: Path) -> list[str]:
    """`models` in the program's own folder, which receives downloads; then what is already here: tela's folder, a ComfyUI's."""
    told = os.environ.get("TELA_MODELS") or str(Path.home() / ".tela" / "models")
    comfy = os.environ.get("COMFYUI_MODELS") or str(Path.home() / "ComfyUI" / "models")
    return [str(home / "models")] + ([told] if Path(told).is_dir() else []) + ([comfy] if comfy.lower() != "off" and Path(comfy).is_dir() else [])


def ace() -> str:
    return shutil.which("acemusic") or _first(d / f"acemusic{EXE}" for d in _program_dirs("ACE Music"))


def voice() -> str:
    return _first(d / "resources" / "cli" / f"voicestudio{EXE}" for d in _program_dirs("VoiceStudio")) or shutil.which("voicestudio") or ""


def language() -> str:
    """The interface language that suits the system's."""
    if os.name == "nt":
        import ctypes
        name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    else:
        name = locale.getlocale()[0] or ""
    if not name.lower().startswith("zh"):
        return "en"
    return "zh-TW" if name[3:5].upper() in ("TW", "HK", "MO") else "zh-CN"


# ---- VoiceStudio's own environment and models -------------------------------------------------------------------
def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _voice_home() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "VoiceStudio"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "VoiceStudio"


def voice_python() -> str:
    """The python VoiceStudio runs on: the one chosen in it, else the environment it made for itself."""
    home = _voice_home()
    chosen = _read(home / "python-runtime-selection.json").get("pythonPath")
    runtime = Path(_read(home / "runtime-location.json").get("root") or home / "runtime")
    own = runtime / "project" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return _first((chosen, own))


def voice_caches() -> list[Path]:
    """Folders where VoiceStudio keeps downloaded models, in Hugging Face's cache layout."""
    root, env = _read(_voice_home() / "runtime-location.json").get("root"), os.environ
    try:
        told = re.search(r"^\s*OMNIVOICE_CACHE_DIR\s*=\s*(.+?)\s*$", (Path.home() / ".config" / "omnivoice" / "env").read_text(encoding="utf-8"), re.M)
    except OSError:
        told = None
    places = [told and told[1].strip("\"'"), env.get("OMNIVOICE_CACHE_DIR"), root and Path(root) / "models", env.get("HF_HUB_CACHE"),
              env.get("HF_HOME") and Path(env["HF_HOME"]) / "hub", Path.home() / ".cache" / "huggingface" / "hub"]
    return [Path(p) for p in places if p and Path(p).is_dir()]


def voice_whisper() -> str:
    """The listening model VoiceStudio downloaded; of several, the largest."""
    for cache in voice_caches():
        found = [m for m in cache.glob("models--*faster-whisper*/snapshots/*/model.bin") if m.is_file()]
        if found:
            return str(max(found, key=lambda m: m.stat().st_size).parent)
    return ""
