"""Downloads, repairs, equal files, results of all projects, tools, the MCP interface and the assistant."""
import hashlib
import http.server
import json
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from forgehub_core import api_manage, assistant as A, downloads as D, repair, storage
from forgehub_core.app import create_app
from forgehub_core.tools import TOOLS

BLOB = os.urandom(3_000_000)


class Server(http.server.BaseHTTPRequestHandler):
    ranges, broken, asked = True, 0, []

    def do_GET(self):
        data = {"/a.bin": BLOB, "/ff.zip": getattr(Server, "zip", b""), **getattr(Server, "more", {})}.get(self.path)
        if data is None:
            return self.send_error(404)
        a, b = 0, len(data) - 1
        rng = self.headers.get("Range")
        if rng and Server.ranges:
            a, b = (int(x) for x in rng[6:].split("-"))
            Server.asked.append((a, b))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        body = data[a:b + 1]
        if Server.broken and len(body) > 1000:
            Server.broken -= 1
            body = body[: len(body) // 2]
            self.close_connection = True
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(D, "CHUNK", 1 << 20)
    Server.ranges, Server.broken, Server.asked = True, 0, []
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_download_in_pieces_survives_a_broken_connection(web, tmp_path):
    Server.broken = 2
    D.fetch(f"{web}/a.bin", tmp_path / "a.bin")
    assert (tmp_path / "a.bin").read_bytes() == BLOB and sorted(p.name for p in tmp_path.iterdir()) == ["a.bin"]


def test_download_goes_on_where_it_stopped(web, tmp_path):
    dst, n = tmp_path / "a.bin", [0]
    with pytest.raises(D.Stopped):
        D.fetch(f"{web}/a.bin", dst, lambda done, total, speed: n.__setitem__(0, done), lambda: n[0] >= 1 << 20)
    note = json.loads((tmp_path / "a.bin.part.json").read_text())
    assert note["have"] and not dst.exists()
    Server.asked = []
    D.fetch(f"{web}/a.bin", dst)
    assert dst.read_bytes() == BLOB and not any(a // (1 << 20) in note["have"] for a, b in Server.asked if b > a)


def test_download_without_ranges(web, tmp_path):
    Server.ranges = False
    D.fetch(f"{web}/a.bin", tmp_path / "x" / "a.bin")
    assert (tmp_path / "x" / "a.bin").read_bytes() == BLOB


def test_ffmpeg_comes_out_of_the_archive(web, tmp_path):
    z = tmp_path / "ff.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("build/bin/ffmpeg.exe", b"one")
        f.writestr("build/bin/ffprobe.exe", b"two")
        f.writestr("build/bin/ffplay.exe", b"three")
    Server.zip = z.read_bytes()
    exe = repair.get_ffmpeg(tmp_path / "tools", lambda *a: None, lambda: False, (f"{web}/none.zip", f"{web}/ff.zip"))
    assert open(exe, "rb").read() == b"one" and sorted(os.listdir(tmp_path / "tools")) == ["ffmpeg.exe", "ffprobe.exe"]


def test_catalogue_and_bundles():
    ids = {x["id"] for x in D.CATALOG}
    for p in ("nvfp4", "int4", "int8"):
        assert set(D.bundle(p, ["swap", "image", "video", "remake"])) <= ids
    x = next(x for x in D.CATALOG if x["ms_repo"])
    assert [s for s, _ in D.urls(x, "auto")] == ["modelscope", "hf_mirror", "huggingface"] and len(D.urls(x, "huggingface")) == 1


def test_equal_files_share_their_place(tmp_path):
    for n, b in (("a", BLOB), ("b", BLOB), ("c", BLOB[:-1] + bytes([BLOB[-1] ^ 1])), ("d", BLOB)):
        (tmp_path / n).write_bytes(b)
    groups = storage.duplicates([tmp_path])
    assert [len(g) for g in groups] == [3]
    assert storage.share(groups) == (2, 2 * len(BLOB))
    assert storage.duplicates([tmp_path]) == [] and (tmp_path / "d").read_bytes() == BLOB


def test_newer_versions():
    assert api_manage.newer("v0.5.27", "sfumato tela 0.5.26 (abi v5)") and not api_manage.newer("v0.5.26", "0.5.26") and not api_manage.newer("", "0.5.26")


@pytest.fixture
def core(tmp_path):
    app = create_app(tmp_path / "data", "t")
    with TestClient(app, headers={"X-Forgehub-Token": "t"}) as c:
        yield app, c, c.post("/api/projects", json={"name": "片"}).json()["id"]


def wait(c, pid, ready):
    for _ in range(200):
        t = c.get(f"/api/projects/{pid}/assistant").json()
        if not t["busy"] and ready(t["items"]):
            return t["items"]
        time.sleep(.02)
    raise AssertionError(t)


def test_download_job_puts_the_model_in_its_folder(core, web, tmp_path, monkeypatch):
    _, c, _ = core
    head = json.dumps({"a": {"dtype": "U8", "shape": [4], "data_offsets": [0, 4]}}).encode()
    monkeypatch.setattr(D, "urls", lambda item, source: [("hf_mirror", f"{web}/none"), ("huggingface", f"{web}/ff.zip")])
    Server.zip = len(head).to_bytes(8, "little") + head + b"1234"
    c.put("/api/settings", json={"model_roots": [str(tmp_path / "m")]})
    j = c.post("/api/library/download", json={"ids": ["lora_codecopsd"]}).json()[0]
    for _ in range(200):
        now = next(x for x in c.get("/api/jobs").json() if x["id"] == j["id"])
        if now["status"] in ("done", "failed"):
            break
        time.sleep(.02)
    assert now["status"] == "done", now["error"]
    row = next(x for x in c.get("/api/library").json() if x["id"] == "lora_codecopsd")
    assert os.path.isfile(row["file"])
    assert c.get(f"/api/jobs/{j['id']}/log").json()["lines"]


def _tela_zip(tmp_path, version):
    f = tmp_path / f"{version}.zip"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("bin/tela.exe", version)
        z.writestr("assets/tok/vocab.json", version)
    return f.read_bytes()


def test_tela_comes_into_the_programs_folder(core, web, tmp_path, monkeypatch):
    app, c, _ = core
    name = "tela-windows-x86_64-cu134.zip"
    monkeypatch.setattr(repair, "tela_build", lambda: "cu134")
    monkeypatch.setattr(repair, "TELA", (f"{web}/none", web))
    home = Path(c.get("/api/settings/status").json()["own"]["tela"])
    webui = tmp_path / "webui"
    (webui / "bin").mkdir(parents=True)
    (webui / "bin" / "tela.exe").write_text("mine")
    (webui / "studio_recipes.json").write_text("[]")
    c.put("/api/settings", json={"tela_exe": str(webui / "bin" / "tela.exe")})

    def get(blob, said=None):
        Server.more = {f"/{name}": blob, "/SHA256SUMS.txt": f"{said or hashlib.sha256(blob).hexdigest()}  {name}\n".encode()}
        j = c.post("/api/repair", json={"what": "tela"}).json()
        for _ in range(300):
            now = next(x for x in c.get("/api/jobs").json() if x["id"] == j["id"])
            if now["status"] in ("done", "failed"):
                return now
            time.sleep(.02)
        raise AssertionError(now)
    now = get(_tela_zip(tmp_path, "one"))
    assert now["status"] == "done", now["error"]
    s = c.get("/api/settings").json()
    assert s["tela_exe"] == str(home / "bin" / "tela.exe") and s["webui_recipes"] == str(webui / "studio_recipes.json")
    assert (webui / "bin" / "tela.exe").read_text() == "mine"                    # the user's own stays
    (home / "presets").mkdir()
    (home / "presets" / "mine.txt").write_text("x")
    assert get(_tela_zip(tmp_path, "bad"), "0" * 64)["status"] == "failed"
    assert (home / "bin" / "tela.exe").read_text() == "one"                      # a damaged download changes nothing
    assert get(_tela_zip(tmp_path, "two"))["status"] == "done"
    assert (home / "bin" / "tela.exe").read_text() == "two" and (home / "presets" / "mine.txt").exists()
    assert not home.with_name("tela.new").exists()


def test_results_of_all_projects(core, tmp_path):
    _, c, pid = core
    other = c.post("/api/projects", json={"name": "另一个"}).json()["id"]
    for p, prompt in ((pid, "a red fox"), (other, "a blue whale")):
        c.post(f"/api/projects/{p}/ops", json={"op": "add_assets", "args": {"items": [{"name": "图", "file": "takes/x.png", "source": "generated", "params": {"prompt": prompt}}]}})
    got = c.get("/api/results").json()
    assert got["total"] == 2 and c.get("/api/results?q=whale").json()["items"][0]["project"] == other
    x = got["items"][0]
    assert c.post("/api/results/delete", json={"items": [x]}).json()["deleted"] == 1
    assert c.get("/api/results").json()["total"] == 1


def test_mcp_speaks_the_protocol_and_keeps_strangers_out(core):
    _, c, pid = core
    port = 18000 + os.getpid() % 900
    token = c.get("/api/mcp").json()["token"]
    c.put("/api/settings", json={"mcp_enabled": True, "mcp_port": port})
    state = c.get("/api/mcp").json()
    assert state["running"], state["error"]
    url = f"http://127.0.0.1:{port}/mcp"

    def rpc(method, params=None, **head):
        return requests.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers={"Authorization": f"Bearer {token}", **head}, timeout=10)
    for _ in range(50):
        try:
            assert rpc("ping").json()["result"] == {}
            break
        except requests.ConnectionError:
            time.sleep(.05)
    assert rpc("initialize", {"protocolVersion": "2025-03-26"}).json()["result"]["protocolVersion"] == "2025-03-26"
    assert {t["name"] for t in rpc("tools/list").json()["result"]["tools"]} == set(TOOLS) - {"propose_plan"}          # it has a talk of its own
    assert requests.post(url, json={}, timeout=5).status_code == 401
    assert rpc("ping", Host="evil.example").status_code == 403 and rpc("ping", Origin="http://evil.example").status_code == 403
    assert requests.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": f"Bearer {token}"}, timeout=5).status_code == 202

    def tool(_name, **args):
        r = rpc("tools/call", {"name": _name, "arguments": args}).json()["result"]
        return r["isError"], r["content"][0]["text"]
    bad, text = tool("add_shots", project="片", shots=[{"name": "开门", "prompt": "a door opens", "seconds": 4}, {"prompt": "she walks in", "continues": True}])
    assert not bad, text
    shots = json.loads(tool("get_project", project="片")[1])["shots"]
    assert [s["continues"] for s in shots] == [False, True] and shots[0]["seconds"] == 4
    assert tool("update_shot", project="片", shot="1", prompt="a red door opens")[0] is False
    assert json.loads(tool("get_shot", project="片", shot="开门")[1])["prompt"] == "a red door opens"
    c.put("/api/settings", json={"mcp_ask": False})                          # otherwise it waits for the user, see test_guides.py
    assert tool("render_shots", project="片")[0] and "checkpoint" in tool("render_shots", project="片")[1]
    assert tool("nothing")[0] and tool("get_shot", project="片")[1] == "missing: shot"
    up = tool("upload", project="片", name="a.png", data="aGVsbG8=")
    assert not up[0], up[1]
    file = json.loads(up[1])["file"]
    got = requests.get(f"http://127.0.0.1:{port}/file", params={"project": pid, "file": file}, headers={"Authorization": f"Bearer {token}"}, timeout=5)
    assert got.content == b"hello"
    assert requests.get(f"http://127.0.0.1:{port}/file", params={"project": pid, "file": "../../settings.json"}, headers={"Authorization": f"Bearer {token}"}, timeout=5).status_code == 404
    c.put("/api/settings", json={"mcp_enabled": False})
    assert not c.get("/api/mcp").json()["running"]


def test_assistant_edits_by_itself_and_asks_before_it_renders(core):
    app, c, pid = core
    said = iter(['好。\n```do\n[{"tool":"add_shots","args":{"shots":[{"name":"一","prompt":"a fox","seconds":3}]}}]\n```',
                 '加好了，要出片吗？\n```do\n[{"tool":"render_shots","args":{}},{"tool":"list_jobs","args":{}}]\n```', "好，先不出。", "行。"])
    seen = []
    app.state.assistant.ask = lambda text, images: seen.append(text) or next(said)
    c.post(f"/api/projects/{pid}/assistant", json={"text": "加一个狐狸镜头"})
    items = wait(c, pid, lambda x: x and x[-1]["role"] == "result" and x[-1]["tool"] == "list_jobs")
    assert [x["role"] for x in items] == ["user", "assistant", "result", "assistant", "card", "result"] and items[4]["state"] == "waiting"
    assert "RESULT add_shots" in seen[1]
    assert len(c.get(f"/api/projects/{pid}").json()["shots"]) == 1
    c.post(f"/api/projects/{pid}/assistant", json={"card": items[4]["id"], "yes": False})
    items = wait(c, pid, lambda x: x[-1]["role"] == "assistant")
    assert items[4]["state"] == "declined" and "declined" in seen[2]
    assert c.post(f"/api/projects/{pid}/assistant", json={"card": items[4]["id"], "yes": True}).status_code == 409
    c.post(f"/api/projects/{pid}/assistant", json={"clear": True})
    assert c.get(f"/api/projects/{pid}/assistant").json()["items"] == []


def test_assistant_card_that_cannot_start_goes_back_to_it(core):
    app, c, pid = core
    said = iter(['```do\n[{"tool":"make_pictures","args":{"prompt":"a cat"}}]\n```', "没有选模型。"])
    app.state.assistant.ask = lambda text, images: next(said)
    c.post(f"/api/projects/{pid}/assistant", json={"text": "画只猫"})
    items = wait(c, pid, lambda x: x[-1]["role"] == "card")
    c.post(f"/api/projects/{pid}/assistant", json={"card": items[-1]["id"], "yes": True})
    items = wait(c, pid, lambda x: x[-1]["role"] == "assistant" and len(x) == 4)
    assert items[2]["state"] == "failed" and "checkpoint" in items[2]["result"]


def test_what_the_assistant_writes_is_read_as_calls():
    assert A.parse("hi") == ("hi", [])
    assert A.parse('go\n```do\n{"tool":"look","args":{"shot":"1"}}\n```') == ("go", [{"tool": "look", "args": {"shot": "1"}}])
    assert A.parse("x\n```do\n[{]\n```")[1][0]["error"]
    assert "render_shots" in A.manual() and "HEAVY" in A.manual()


def test_big_pictures_have_a_small_still(core, tmp_path):
    import io

    import numpy as np
    from PIL import Image
    _, c, pid = core
    src = tmp_path / "big.png"
    Image.fromarray(np.random.randint(0, 255, (900, 1200, 3), "uint8")).save(src)
    file = c.post(f"/api/projects/{pid}/import", json={"paths": [str(src)]}).json()[0]["file"]
    path = c.get(f"/api/projects/{pid}").json()["folder"] + "/" + file
    small = c.get("/media", params={"path": path, "thumb": 1})
    assert Image.open(io.BytesIO(small.content)).size == (480, 360) and len(small.content) < src.stat().st_size
    assert len(c.get("/media", params={"path": path}).content) == src.stat().st_size
