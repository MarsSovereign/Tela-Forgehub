"""Program settings: where tela, the models and the outputs live.

Stored as JSON in the data folder. Unknown keys in the file are kept, so a newer
version's settings survive a downgrade.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from pydantic import BaseModel, Field

from . import installed
from .engines.compile_video import budget_arg
from .safe_files import read_json, write_json
from .set3d import blender
from .writer.scenes import CLAUDE, Scene, Service


class Settings(BaseModel):
    # Empty places are looked up on this computer when the program starts (installed.py).
    tela_exe: str = ""
    # First root is tela's own (TELA_MODELS); the rest are read-only fallbacks.
    model_roots: list[str] = Field(default_factory=list)
    ffmpeg: str = ""
    output_dir: str = ""
    webui_recipes: str = ""          # the WebUI's recipes, kept in sight when tela no longer runs from the WebUI's folder
    projects_dir: str = ""           # where new projects are made; empty: the program's own folder
    setup_done: bool = False         # the first steps were gone through, or put off
    language: str = ""               # empty: the system's
    vram_budget_gb: float = 0.0      # 0: tela sizes itself from the free VRAM it measures
    ram_budget_gb: float = 0.0       # 0: automatic
    spill_dir: str = ""              # where weights go that do not fit in memory; empty: the system's temp folder
    ace_exe: str = ""
    voice_exe: str = ""
    blender: str = ""                # builds finely made places in the background
    audio_python: str = ""           # empty: the one VoiceStudio runs on
    vocal_model: str = ""            # empty: Demucs, which VoiceStudio brings along
    whisper_model: str = ""          # empty: the one VoiceStudio downloaded
    gpu_device: int = 0
    gpu_limit: int = 0               # percent; 0: full speed. A shot's own value wins
    text_quant: str = "auto"
    video_codec: str = "libx264"     # libx264 | auto | h264_nvenc
    video_preset: str = "p4"         # p1 (fast) .. p7 (best), for h264_nvenc
    download_source: str = "auto"    # auto | modelscope | hf_mirror | huggingface
    update_check: bool = True        # say so when a newer tela is out
    theme: str = "dark"              # dark | light | auto
    mcp_enabled: bool = False
    mcp_port: int = 17870
    mcp_ask: bool = True             # other programs render only when the user allows it
    assistant_manner: str = "plan"   # ask: a plan before any change | plan: before larger ones | free: changes right away
    mcp_lan: bool = False            # also from other computers of this network
    mcp_token: str = ""
    notify_sound: bool = True        # when the queue has run empty
    notify_desktop: bool = True
    llm_services: list[Service] = Field(default_factory=list)
    llm_default: str = ""
    llm_auto_analyze: bool = True    # a character picture or clip put into the swap form is described right away
    llm_free_gpu: bool = False       # a writing model on this computer is unloaded when a job needs the GPU
    llm_scenes: dict[str, Scene] = Field(default_factory=dict)      # by writer.scenes.SCENES; one that is missing follows the default

    def ram_flags(self) -> list[str]:
        f = ["--ram-budget", budget_arg(self.ram_budget_gb)] if self.ram_budget_gb > 0 else []
        return f + (["--spill-dir", self.spill_dir.strip()] if self.spill_dir.strip() else [])

    def machine_flags(self) -> list[str]:
        """This computer's limits, for commands that are not built from a Ctx."""
        f = ["--device", str(self.gpu_device)] if self.gpu_device > 0 else []
        if self.vram_budget_gb > 0:
            f += ["--vram-budget", budget_arg(self.vram_budget_gb)]
        return f + self.ram_flags() + (["--gpu-limit", f"{self.gpu_limit}%"] if self.gpu_limit >= 10 else [])

    def resolved_ffmpeg(self) -> str:
        return self.ffmpeg or shutil.which("ffmpeg") or "ffmpeg"


class SettingsStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.path = data_dir / "settings.json"
        self._extra: dict = {}
        self.settings = self._load()

    def _load(self) -> Settings:
        raw: dict = read_json(self.path, dict, {})
        known = set(Settings.model_fields)
        if "llm_services" not in raw and raw.get("llm_api_base"):       # until December 2026 there was one service only
            base, own = raw["llm_api_base"], raw["llm_api_base"] == CLAUDE
            raw["llm_services"] = [{"id": "claude" if own else "first", "name": "Claude Code" if own else re.sub(r"^https?://|/.*$", "", base), "base": base,
                                    "key": raw.get("llm_api_key") or "", "model": raw.get("llm_model") or ""}]
            raw["llm_default"] = raw["llm_services"][0]["id"]
        self._extra = {k: v for k, v in raw.items() if k not in known}
        s = Settings(**{k: v for k, v in raw.items() if k in known})
        if not s.output_dir:
            s.output_dir = str(self.data_dir / "outputs")
        home = self.data_dir.resolve().parent                    # the program's folder: what is downloaded here lies in it
        for key, look in (("tela_exe", lambda: installed.tela(home)), ("model_roots", lambda: installed.model_roots(home)), ("ace_exe", installed.ace), ("voice_exe", installed.voice), ("blender", lambda: blender.find(home)), ("language", installed.language)):
            v = getattr(s, key)
            gone = v and key != "language" and not any(Path(x).exists() for x in ([v] if isinstance(v, str) else v))
            if not v or gone:                                   # the program's folder came from another computer
                setattr(s, key, look() or v)
        return s

    def update(self, patch: dict) -> Settings:
        merged = self.settings.model_dump() | {k: v for k, v in patch.items() if k in Settings.model_fields}
        self.settings = Settings(**merged)
        write_json(self.path, self._extra | self.settings.model_dump(), indent=2)
        return self.settings
