"""Writing models that run on this computer (Ollama, LM Studio) give the graphics memory back.

Only models Forgehub itself is set to use are unloaded; whatever else the user has loaded there stays.
"""
from __future__ import annotations

import contextlib
import socket
from typing import Any
from urllib.parse import urlparse, urlunparse

import requests

ASK, UNLOAD = 2, 30                                      # seconds


def reach(url: str) -> str:
    """The address with "localhost" as the number that answers. Windows tries the one of IPv6 first and waits two seconds for it, each time."""
    u = urlparse(url)
    if (u.hostname or "").lower() != "localhost":
        return url
    port = u.port or (443 if u.scheme == "https" else 80)
    for ip in ("127.0.0.1", "::1"):
        with contextlib.suppress(OSError), socket.create_connection((ip, port), .5):
            return urlunparse(u._replace(netloc=f"{f'[{ip}]' if ':' in ip else ip}:{port}"))
    return url


def _root(base: str) -> str:
    """"" for a service that is not on this computer, or is a program of the command line."""
    u = urlparse(base.strip())
    return f"{u.scheme}://{u.netloc}" if (u.hostname or "").lower() in ("localhost", "127.0.0.1", "0.0.0.0", "::1") else ""


def used(raw: dict[str, Any]) -> list[tuple[str, str, set[str]]]:
    """(address, key, models) of each service on this computer."""
    out = []
    for s in raw.get("llm_services") or []:
        if root := _root(s.get("base") or ""):
            own = {x.get("model") for x in (raw.get("llm_scenes") or {}).values() if (x.get("service") or raw.get("llm_default")) == s["id"]}
            out.append((root, s.get("key") or "", {m for m in own | {s.get("model")} if m}))
    return out


def _json(method: str, url: str, key: str, timeout: float, **kw) -> dict:
    r = requests.request(method, url, headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=timeout, **kw)
    r.raise_for_status()
    got = r.json()
    if not isinstance(got, dict):
        raise ValueError("not the expected answer")
    return got


def _ollama(root: str, key: str, models: set[str]) -> list[str]:
    full = {m if ":" in m else f"{m}:latest" for m in models}
    here = [str(x.get("name")) for x in _json("GET", f"{root}/api/ps", key, ASK)["models"]]
    gone = [m for m in here if m in full]
    for m in gone:
        _json("POST", f"{root}/api/generate", key, UNLOAD, json={"model": m, "keep_alive": 0, "stream": False})
    return gone


def _lm_studio(root: str, key: str, models: set[str]) -> list[str]:
    gone = []
    for x in _json("GET", f"{root}/api/v1/models", key, ASK)["models"]:
        for one in x.get("loaded_instances") or []:
            if models & {x.get("key"), one["id"], x.get("selected_variant")}:
                _json("POST", f"{root}/api/v1/models/unload", key, UNLOAD, json={"instance_id": one["id"]})
                gone.append(one["id"])
    return gone


def release(raw: dict[str, Any]) -> dict[str, list[str]]:
    """{"freed": models that were unloaded, "failed": addresses that did not take it}. A service that is not running holds nothing."""
    freed: list[str] = []
    failed: list[str] = []
    for root, key, models in used(raw):
        try:
            root = reach(root)
            requests.get(root, timeout=ASK)
        except requests.RequestException:
            continue
        for way in (_ollama, _lm_studio):
            with contextlib.suppress(requests.RequestException, ValueError, KeyError, TypeError):
                freed += way(root, key, models)
                break
        else:
            failed.append(root)
    return {"freed": freed, "failed": failed}
