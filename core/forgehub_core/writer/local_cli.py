"""Other AI programs of the command line as writing models: Codex, Gemini CLI and Qwen Code, each signed in by itself.

Like claude_code.py, which came first: the address is only a marker, no network is involved. They run in an empty folder and
are not allowed to change anything. The request goes in on stdin; pictures lie beside it as files.
"""
from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from . import claude_code
from .claude_code import MIN_TIMEOUT, _response

# host -> (program, name)
PROGRAMS = {"codex.local": ("codex", "Codex"), "gemini-cli.local": ("gemini", "Gemini CLI"), "qwen-code.local": ("qwen", "Qwen Code")}
OWN = "default"                            # the model the program is set to
ANSWER = "Answer the request above. Use no tools and ask nothing back: the answer alone."


def _host(url: str) -> str:
    return (urlparse(url.strip()).hostname or "").lower()


def handles(url: str) -> bool:
    return _host(url) in PROGRAMS


def installed() -> list[dict[str, str]]:
    """Those on this computer, Claude Code among them."""
    rows = [{"base": claude_code.BASE_URL, "name": "Claude Code", "model": "sonnet"}] if claude_code._find_cli() else []
    return rows + [{"base": f"http://{h}", "name": name, "model": OWN} for h, (exe, name) in PROGRAMS.items() if shutil.which(exe)]


def _write_out(messages: list[dict], folder: Path) -> tuple[str, list[Path]]:
    """(the whole request as one text, its pictures as files)"""
    texts, pictures = [], []
    for m in messages:
        parts = [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"] or []
        said = []
        for x in parts:
            if x.get("type") == "text":
                said.append(x["text"])
            elif x.get("type") == "image_url":
                got = re.match(r"data:image/([\w.+-]+);base64,(.+)", x["image_url"]["url"], flags=re.S)
                if not got:
                    raise ValueError("only base64 data: images are supported")
                f = folder / f"picture_{len(pictures) + 1}.{'jpg' if got[1] == 'jpeg' else got[1]}"
                f.write_bytes(base64.b64decode(got[2]))
                pictures.append(f)
                said.append(f"[attached picture {len(pictures)}]")
        body = "\n".join(said)
        texts.append(body if m["role"] != "assistant" else f"(Your answer before:)\n{body}")
    return "\n\n".join(texts), pictures


def _command(exe: str, program: str, model: str, pictures: list[Path], answer: Path) -> tuple[list[str], str]:
    """(command, what is added to the request)"""
    chosen = [] if model in ("", OWN) else ["-m", model]
    if program == "codex":
        seen = [x for p in pictures for x in ("--image", p.name)]
        return [exe, "exec", *seen, *chosen, "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "--color", "never", "-o", str(answer), "-"], f"\n\n{ANSWER}"
    seen = "".join(f"\n[attached picture {i}]: @{p.name}" for i, p in enumerate(pictures, 1))
    return [exe, *chosen, "--output-format", "text", "-p", ANSWER], seen


def complete(url: str, payload: dict[str, Any], timeout: float) -> requests.Response:
    program, name = PROGRAMS[_host(url)]
    exe = shutil.which(program)
    if not exe:
        raise RuntimeError(f"{name} not found on this computer")
    with tempfile.TemporaryDirectory(prefix="forgehub_llm_") as cwd:
        text, pictures = _write_out(payload["messages"], Path(cwd))
        answer = Path(cwd) / "answer.txt"
        cmd, more = _command(exe, program, str(payload.get("model") or ""), pictures, answer)
        try:
            r = subprocess.run(cmd, input=(text + more).encode("utf-8"), cwd=cwd, capture_output=True, timeout=max(timeout, MIN_TIMEOUT),
                               env={**os.environ, "NO_COLOR": "1"}, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except subprocess.TimeoutExpired as e:
            raise requests.exceptions.Timeout(f"{name} timed out") from e
        out, err = (x.decode("utf-8", errors="replace").strip() for x in (r.stdout, r.stderr))
        said = answer.read_text(encoding="utf-8", errors="replace").strip() if answer.is_file() else out
    if r.returncode or not said:
        return _response(502, (err or out)[-400:] or f"{program} exited with {r.returncode}")
    return _response(200, {"model": str(payload.get("model") or name), "choices": [{"message": {"role": "assistant", "content": said}}]})
