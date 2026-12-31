"""Start the core service.

    python -m forgehub_core --port 0 --token <secret> [--data-dir DIR] [--parent-pid PID]

Prints one line `FORGEHUB_READY port=<n>` once it is listening; the desktop
shell reads it to learn the port. With --parent-pid it watches that process: once
the window is gone it stops what it started (renders, music and voice programs) and exits.
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from .app import create_app

ROOT = Path(__file__).resolve().parents[2]


def _watch_parent(pid: int, close):
    if os.name == "nt":
        import ctypes
        SYNCHRONIZE = 0x00100000
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(SYNCHRONIZE, False, pid)
        if not h:
            os._exit(0)
        k32.WaitForSingleObject(h, 0xFFFFFFFF)
    else:
        import time
        while True:
            try:
                os.kill(pid, 0)
            except OSError:
                break
            time.sleep(1)
    end = threading.Timer(90, os._exit, (0,))          # never longer than this
    end.daemon = True
    end.start()
    try:
        close()
    finally:
        os._exit(0)


def main(argv: list[str] | None = None):
    ap = argparse.ArgumentParser(prog="forgehub_core")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--token", required=True)
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--webui-recipes", default="", help="recipes of a Tela WebUI; without it, those beside tela")
    ap.add_argument("--parent-pid", type=int, default=0)
    a = ap.parse_args(argv)

    if os.name == "nt":
        # Packed, Microsoft's C++ runtime lies beside Python: tela needs it too, and a fresh Windows has none. Last on the path, so an installed one comes first.
        if (here := Path(sys.executable).parent).joinpath("msvcp140.dll").is_file():
            os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), str(here)])
        # Jobs run in threads, so the selector loop is enough, and it avoids the
        # proactor's noisy ConnectionResetError when a socket closes abruptly.
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    app = create_app(Path(a.data_dir), a.token, Path(a.webui_recipes) if a.webui_recipes else None)
    if a.parent_pid:
        threading.Thread(target=_watch_parent, args=(a.parent_pid, app.state.close), daemon=True).start()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", a.port))
    print(f"FORGEHUB_READY port={sock.getsockname()[1]}", flush=True)
    # loop="none": follow the policy above; uvicorn's own choice is Proactor on Windows.
    config = uvicorn.Config(app, log_level="warning", loop="none")
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    sys.exit(main())
