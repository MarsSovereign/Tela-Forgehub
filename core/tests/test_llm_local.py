"""Writing models on this computer: giving the graphics memory back, and the AI programs of the command line."""
import base64
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from forgehub_core.writer import llm, local_cli, local_models


@pytest.fixture
def serve():
    made = []

    def start(answers):
        """answers: {(method, path): body}; what was asked is kept in the list that comes back."""
        asked = []

        class H(BaseHTTPRequestHandler):
            def _go(self):
                n = int(self.headers.get("Content-Length") or 0)
                asked.append((self.command, self.path, json.loads(self.rfile.read(n)) if n else None))
                body = answers.get((self.command, self.path), {"error": "Unexpected endpoint"})       # LM Studio says 200 to anything
                data = json.dumps(body).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            do_GET = do_POST = _go

            def log_message(self, *a):
                pass
        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        made.append(s)
        return f"http://127.0.0.1:{s.server_port}/v1", asked
    yield start
    for s in made:
        s.shutdown()


def raw(base, model="writer"):
    return {"llm_services": [{"id": "a", "base": base, "key": "", "model": model}], "llm_default": "a", "llm_scenes": {"video": {"service": "", "model": "other:7b"}}}


def test_ollama_unloads_only_what_we_use(serve):
    base, asked = serve({("GET", "/api/ps"): {"models": [{"name": "writer:latest"}, {"name": "other:7b"}, {"name": "mine:latest"}]}, ("POST", "/api/generate"): {"done": True}})
    assert local_models.release(raw(base)) == {"freed": ["writer:latest", "other:7b"], "failed": []}
    assert [x[2] for x in asked if x[0] == "POST"] == [{"model": m, "keep_alive": 0, "stream": False} for m in ("writer:latest", "other:7b")]


def test_lm_studio(serve):
    base, asked = serve({("GET", "/api/v1/models"): {"models": [{"key": "writer", "loaded_instances": [{"id": "writer:2"}]}, {"key": "mine", "loaded_instances": [{"id": "mine"}]}, {"key": "other:7b", "loaded_instances": []}]},
                         ("POST", "/api/v1/models/unload"): {"instance_id": "writer:2"}})
    assert local_models.release(raw(base))["freed"] == ["writer:2"]
    assert asked[-1] == ("POST", "/api/v1/models/unload", {"instance_id": "writer:2"})


def test_others(serve):
    base, _ = serve({})
    assert local_models.release(raw(base))["failed"] == [base.removesuffix("/v1")]         # says so when it does not know the program
    assert local_models.release(raw("https://api.deepseek.com/v1")) == {"freed": [], "failed": []}
    assert local_models.release(raw("http://127.0.0.1:9/v1")) == {"freed": [], "failed": []}      # not running: holds nothing


FAKE = """import sys, pathlib
a = sys.argv[1:]
text = sys.stdin.buffer.read().decode("utf-8")
said = "|".join([*(x for x in a if not x.endswith("answer.txt")), text, *sorted(p.name for p in pathlib.Path().glob("picture_*"))])
if "-o" in a: pathlib.Path(a[a.index("-o") + 1]).write_bytes(said.encode("utf-8")); print("noise")
else: sys.stdout.buffer.write(said.encode("utf-8"))
sys.exit(3 if "FAIL" in text else 0)
"""


@pytest.fixture
def programs(tmp_path, monkeypatch):
    (tmp_path / "fake.py").write_text(FAKE, encoding="utf-8")
    for n in ("codex", "gemini"):
        (tmp_path / f"{n}.cmd").write_text(f'@"{sys.executable}" "{tmp_path / "fake.py"}" %*\n', encoding="ascii")
    monkeypatch.setattr(local_cli.shutil, "which", lambda n: str(f) if (f := tmp_path / f"{n}.cmd").is_file() else None)
    monkeypatch.setattr(local_cli.claude_code, "_find_cli", lambda: "")


PIC = "data:image/jpeg;base64," + base64.b64encode(b"x").decode()


def ask(host, text="写一段", model="default"):
    return llm._post_chat_completion(llm._llm_chat_url(f"http://{host}"), headers={}, timeout=5, payload={"model": model, "messages": [
        {"role": "system", "content": "规则"}, {"role": "user", "content": [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": PIC}}]}]})


@pytest.mark.skipif(sys.platform != "win32", reason=".cmd files")
def test_programs(programs):
    assert [x["name"] for x in local_cli.installed()] == ["Codex", "Gemini CLI"]
    said = ask("codex.local").json()["choices"][0]["message"]["content"]
    assert said.startswith("exec|--image|picture_1.jpg|--sandbox|read-only|") and "规则\n\n写一段\n[attached picture 1]" in said and "noise" not in said and "-m" not in said.split("|")
    said = ask("gemini-cli.local", model="pro").json()["choices"][0]["message"]["content"]
    assert said.startswith("-m|pro|--output-format|text|-p|") and "@picture_1.jpg" in said
    r = ask("codex.local", "FAIL")
    assert r.status_code == 502 and "noise" in r.text
    with pytest.raises(RuntimeError, match="Qwen Code not found"):
        ask("qwen-code.local")


def test_localhost_is_asked_where_it_answers():
    s = socket.create_server(("127.0.0.1", 0))
    port = s.getsockname()[1]
    assert local_models.reach(f"http://localhost:{port}/v1/models") == f"http://127.0.0.1:{port}/v1/models"
    s.close()
    assert local_models.reach("https://api.deepseek.com/v1") == "https://api.deepseek.com/v1"
