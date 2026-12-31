import pytest

from forgehub_core import installed
from forgehub_core.after_queue import AfterQueue


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """Test queues run empty dozens of times: no real notices, chimes or shutdown commands on the computer they run on."""
    for k in ("run", "chime", "toast"):
        monkeypatch.setitem(AfterQueue.__init__.__kwdefaults__, k, lambda *a: (True, ""))


@pytest.fixture(autouse=True)
def bare_computer(monkeypatch, tmp_path):
    """Tests do not find what this computer has installed."""
    monkeypatch.setattr(installed.shutil, "which", lambda n, *a, _w=installed.shutil.which, **k: None if n in ("tela", "acemusic", "voicestudio") else _w(n, *a, **k))
    monkeypatch.setattr(installed, "_program_dirs", lambda name: [])
    monkeypatch.setattr(installed.Path, "home", lambda: tmp_path / "home")
    for k in ("TELA_MODELS", "TELA_INSTALL_DIR", "COMFYUI_MODELS", "OMNIVOICE_CACHE_DIR", "HF_HUB_CACHE", "HF_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
