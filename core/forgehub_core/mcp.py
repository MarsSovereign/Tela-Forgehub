"""The tools for other programs: Model Context Protocol over HTTP, on a port of its own, with a token of its own."""
from __future__ import annotations

import base64
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import threading
from typing import Callable

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from . import __version__
from .api_storyboard import NO_WINDOW
from .tools import TOOLS, Desk, ToolError

VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
RULE = "Tela Forgehub MCP"


def addresses() -> list[str]:
    """This computer's addresses in the local network."""
    found = set()
    try:
        found |= {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    return sorted(a for a in found if (ip := ipaddress.ip_address(a)).is_private and not ip.is_loopback and not ip.is_link_local)


def _host_ok(host: str, lan: bool) -> bool:
    """Only names and addresses that are ours: a web page cannot reach the port under a name of its own."""
    name = host.rsplit(":", 1)[0].strip("[]").lower()
    if name in ("127.0.0.1", "localhost", "::1"):
        return True
    return lan and (name in addresses() or name == socket.gethostname().lower())


class Asks:
    """Renders another program wants. The user allows them in the window; until then nothing starts."""

    def __init__(self, on: Callable[[], bool], tell: Callable[[dict], None], wait: float = 50):
        self.on, self.tell, self.wait = on, tell, wait
        self.free = False                                                   # allowed until the program ends
        self._open: dict[str, dict] = {}
        self._lock = threading.Lock()

    def public(self) -> list[dict]:
        with self._lock:
            return [{k: x[k] for k in ("id", "tool", "args")} for x in self._open.values() if x["yes"] is None]

    def run(self, name: str, args: dict, do: Callable[[], object]) -> object:
        if TOOLS.get(name) is None or TOOLS[name].kind != "heavy" or self.free or not self.on():
            return do()
        key = json.dumps([name, args], sort_keys=True, ensure_ascii=False)
        with self._lock:
            x = self._open.setdefault(key, {"id": secrets.token_hex(4), "tool": name, "args": args, "yes": None, "said": threading.Event()})
        self.tell({"type": "asks", "items": self.public()})
        if not x["said"].wait(self.wait):
            raise ToolError("Not started yet: the user is asked in the Forgehub window and has not answered. Tell them, and call the same tool with the same arguments again to go on waiting.")
        with self._lock:
            first = self._open.pop(key, None) is not None                   # the same call twice at once: it starts only once
        if not x["yes"]:
            raise ToolError("The user said no. Do not try again; ask them what they would like instead.")
        if not first:
            raise ToolError("Already started by the same call.")
        return do()

    def decide(self, id: str, yes: bool, always: bool = False) -> None:
        with self._lock:
            self.free = self.free or yes and always
            for x in self._open.values():
                if x["yes"] is None and (x["id"] == id or yes and always):
                    x["yes"] = yes
                    x["said"].set()
        self.tell({"type": "asks", "items": self.public()})


def mcp_app(desk: Desk, token: Callable[[], str], lan: Callable[[], bool], asks: Asks | None = None) -> FastAPI:
    tools = {k: t for k, t in TOOLS.items() if t.kind != "plan"}
    app = FastAPI(title="Tela Forgehub MCP", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin", "")
        if not _host_ok(request.headers.get("host", ""), lan()) or (origin and not _host_ok(origin.split("//", 1)[-1], lan())):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        mine, got = token(), request.headers.get("authorization", "")
        if not mine or not secrets.compare_digest(got.encode(), f"Bearer {mine}".encode()):
            return JSONResponse({"error": "bad token"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
        return await call_next(request)

    def answer(m: dict) -> dict | None:
        rid, method, params = m.get("id"), m.get("method"), m.get("params") or {}
        if "id" not in m:
            return None                                                    # a notice
        ok = lambda result: {"jsonrpc": "2.0", "id": rid, "result": result}  # noqa: E731
        if method == "initialize":
            want = params.get("protocolVersion")
            return ok({"protocolVersion": want if want in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}}, "serverInfo": {"name": "tela-forgehub", "version": __version__},
                       "instructions": "Makes videos, pictures and sound in Tela Forgehub. Call read_guide with topic start first, then with the topic of your task: it says how to work here and what gives good results. Renders, songs and exports start only when the user allows them in the Forgehub window: talk the plan through with them first. They are jobs: they return ids, list_jobs tells how far they are. Files are fetched from /file?project=ID&file=FILE with the same token."})
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": [{"name": t.name, "description": t.about, "inputSchema": t.schema(), "annotations": {"readOnlyHint": t.kind == "read"}} for t in tools.values()]})
        if method == "tools/call":
            try:
                name, args = str(params.get("name")), params.get("arguments") or {}
                if name not in tools:
                    raise ToolError(f"no such tool: {name}")
                got = asks.run(name, args, lambda: desk.run(name, args)) if asks else desk.run(name, args)
                content = [{"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(x).decode()} for x in got] if params.get("name") == "look" else [{"type": "text", "text": got if isinstance(got, str) else json.dumps(got, ensure_ascii=False)}]
                return ok({"content": content, "isError": False})
            except ToolError as e:
                return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
            except Exception as e:  # noqa: BLE001 - e.g. an argument of the wrong type
                return ok({"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True})
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"no such method: {method}"}}

    @app.post("/mcp")
    async def rpc(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}}, status_code=400)
        many = body if isinstance(body, list) else [body]
        if not many or not all(isinstance(m, dict) for m in many):
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a request"}}, status_code=400)
        out = [a for m in many if (a := await run_in_threadpool(answer, m))]
        return JSONResponse(out if isinstance(body, list) else out[0]) if out else Response(status_code=202)

    @app.get("/file")
    def file(project: str, file: str):
        try:
            p = desk.projects.get(desk.pid({"project": project}))
            path = p.abs(file)
            if not path.is_file() or not p.owns(path):
                raise ToolError("no such file")
        except (ToolError, ValueError, OSError) as e:
            return JSONResponse({"error": str(e)}, status_code=404)
        return FileResponse(path)
    return app


class McpServer:
    """Runs beside the core while it is switched on."""

    def __init__(self, desk: Desk, settings: Callable, tell: Callable[[dict], None] = lambda e: None):
        self.settings = settings
        self.asks = Asks(lambda: settings().mcp_ask, tell)
        self.app = mcp_app(desk, lambda: settings().mcp_token, lambda: settings().mcp_lan, self.asks)
        self.error, self._server, self._at = "", None, None
        self._lock = threading.Lock()

    def sync(self) -> None:
        """As the settings say: on, off, or somewhere else."""
        s = self.settings()
        want = ("0.0.0.0" if s.mcp_lan else "127.0.0.1", s.mcp_port) if s.mcp_enabled else None
        with self._lock:
            if want == self._at:
                return
            self.stop()
            self.error = ""
            if want is None:
                return
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(want)
            except OSError as e:
                sock.close()
                self.error = str(e)
                return
            server = uvicorn.Server(uvicorn.Config(self.app, log_level="warning", lifespan="off", loop="none"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, name="mcp", daemon=True)
            thread.start()
            self._server, self._at = (server, thread, sock), want

    def stop(self) -> None:
        if self._server:
            server, thread, sock = self._server
            server.should_exit = True
            thread.join(5)
            sock.close()
        self._server = self._at = None

    def state(self) -> dict:
        s = self.settings()
        return {"running": self._at is not None, "error": self.error, "urls": [f"http://{h}:{s.mcp_port}/mcp" for h in ("127.0.0.1", *(addresses() if s.mcp_lan else ()))], "tools": [{"name": t.name, "about": t.about} for t in TOOLS.values() if t.kind != "plan"], "asks": self.asks.public()}


def firewall(port: int, on: bool) -> None:
    """Lets the local network through to the port, or takes that back. Windows asks for the administrator."""
    drop = f"Remove-NetFirewallRule -DisplayName '{RULE}' -ErrorAction SilentlyContinue"
    script = f"{drop}; New-NetFirewallRule -DisplayName '{RULE}' -Direction Inbound -Protocol TCP -LocalPort {int(port)} -RemoteAddress LocalSubnet -Action Allow -ErrorAction Stop | Out-Null" if on else drop
    coded = base64.b64encode(script.encode("utf-16-le")).decode()
    outer = f"$ErrorActionPreference='Stop'; $p = Start-Process powershell.exe -ArgumentList '-NoProfile','-EncodedCommand','{coded}' -Verb RunAs -WindowStyle Hidden -PassThru -Wait; exit $p.ExitCode"
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", outer], capture_output=True, timeout=90, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ToolError(str(e)) from None
    if r.returncode:
        raise ToolError("Windows did not change the firewall")


__all__ = ["McpServer", "firewall", "mcp_app", "addresses"]
