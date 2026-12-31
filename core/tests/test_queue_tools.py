import json
import sys
import threading
import time

import pytest
from forgehub_core.after_queue import AfterQueue, toast_script
from forgehub_core.engines.comfy_import import NotAWorkflow, parse_workflow
from forgehub_core.jobs import Job, JobQueue
from forgehub_core.media_tools import compare_command
from test_core import _client, roots  # noqa: F401


def job(tmp_path, name, code="pass"):
    out = tmp_path / f"{name}.txt"
    return Job(kind="t", title=name, params={}, env={}, output=str(out), command=[sys.executable, "-c", f"{code}; open(r'{out}','w').write('x')"])


def wait(cond, sec=15):
    end = time.time() + sec
    while not cond():
        assert time.time() < end, "timed out"
        time.sleep(0.02)


def test_pause_reorder_retry_and_clear(tmp_path):
    ran = []
    q = JobQueue(lambda l: None, lambda j: ran.append(j.title))
    q.pause(True)
    a, b, c = (q.submit(job(tmp_path, n)) for n in "abc")
    a.remake = lambda: job(tmp_path, "a2")
    time.sleep(0.2)
    assert not ran and q.state()["order"] == [a.id, b.id, c.id]
    q.reorder([c.id, "gone", a.id])
    assert q.state()["order"] == [c.id, a.id, b.id]
    q.cancel(b.id)
    q.pause(False)
    wait(lambda: len(ran) == 2)
    assert ran == ["c", "a"]
    assert q.retry(c.id) is None and q.retry(a.id).title == "a2"
    wait(lambda: len(ran) == 3)
    q.pause(True)
    q.submit(job(tmp_path, "d"))
    q.forget_finished()
    assert [j["title"] for j in q.list()] == ["d"]
    assert q.cancel_waiting() == 1
    q.shutdown()


class Machine:
    def __init__(self):
        self.cmds, self.said = [], []
        self.told = threading.Event()

    def after(self, **settings):
        s = type("S", (), {"language": "en", "notify_sound": True, "notify_desktop": True, **settings})()
        return AfterQueue(lambda: s, lambda ev: None, run=lambda c: (self.cmds.append(c), (True, ""))[1], chime=lambda: (True, ""),
                          toast=lambda t, l: (self.said.append((t, l)), self.told.set(), (True, ""))[2])


def test_shutdown_only_when_armed_and_called_off_by_new_work():
    m = Machine()
    a = m.after()
    a.on_submit(); a.on_finished("done", 0)
    assert not m.cmds and m.told.wait(5) and m.said[0][0] == "Queue finished"
    a.arm(True, 60)
    a.on_submit(); a.on_finished("done", 1)
    assert not m.cmds
    a.on_finished("failed", 0)
    assert m.cmds[-1][:4] == ["shutdown", "/s", "/t", "60"] and a.state()["left"] > 50
    a.on_submit()
    assert m.cmds[-1] == ["shutdown", "/a"] and not a.state()["due"]
    a.on_finished("canceled", 0)                       # stopped by hand: stay on
    assert m.cmds[-1] == ["shutdown", "/a"]
    a.on_submit(); a.on_finished("done", 0)
    a.arm(False)
    assert m.cmds[-1] == ["shutdown", "/a"] and not a.state()["armed"]


def test_toast_text_is_escaped():
    import base64, re
    xml = base64.b64decode(re.search(r"FromBase64String\('(.+?)'\)", toast_script("a<b", "c&d'"))[1]).decode()
    assert "a&lt;b" in xml and "c&amp;d'" in xml


def ui(*nodes, links=()):
    return json.dumps({"nodes": [{"id": i + 1, "mode": 0, **n} for i, n in enumerate(nodes)], "links": list(links)})


MODELS = {"checkpoint": [{"name": "h3/main_int8.safetensors"}], "lora": [{"name": "H3/turbo.safetensors"}], "text_encoder": []}


def test_workflow_takes_the_first_pass_and_reports_what_is_missing():
    r = parse_workflow(ui(
        {"type": "ManualSigmas", "widgets_values": ["0.9035, 0.6, 0"]}, {"type": "ManualSigmas", "widgets_values": ["1.0, 0.9, 0.5, 0.0"]},
        {"type": "KSamplerSelect", "widgets_values": ["sa_solver"]}, {"type": "UNETLoader", "widgets_values": ["X\\main_int8.safetensors", "default"]},
        {"type": "LoraLoaderModelOnly", "widgets_values": ["turbo.safetensors", 0.6]}, {"type": "LoraLoaderModelOnly", "widgets_values": ["other.safetensors", 1]},
        {"type": "LoraLoaderModelOnly", "mode": 4, "widgets_values": ["bypassed.safetensors", 1]},
        {"type": "ResolutionSelector", "widgets_values": ["16:9 (Widescreen)", 0.4, 32]}, {"type": "BlockSparseAttention", "widgets_values": ["vsa", 10, 0.2, 1, "", 12288]},
        {"type": "PrimitiveInt", "widgets_values": [243]}, {"type": "MiniMaxH3ReferenceToVideo", "widgets_values": ["a long enough prompt", 1344, 768, 124, "match"],
         "inputs": [{"name": "width", "link": 7}, {"name": "length", "link": 9}]}, links=[[7, 8, 0, 11, 0, "INT"], [9, 10, 0, 11, 1, "INT"]]), MODELS)
    f = r["fields"]
    assert f["knots"] == "1,0.9,0.5,0" and f["steps"] == 3 and f["scheduler_preset"] == "custom"
    assert f["checkpoint"] == "h3/main_int8.safetensors" and f["lora"] == "H3/turbo.safetensors" and f["lora_strength"] == 0.6
    assert "sampler" not in f and "spark_tau" not in f and f["spark_warmup"] == 0.2
    assert f["aspect"] == "16:9" and f["mp"] == "0.4" and f["seconds"] == 10.12 and r["prompt"] == "a long enough prompt"
    assert [(n["code"], n.get("name")) for n in r["notes"]] == [("passes", None), ("sampler", "sa_solver"), ("noLora", "other.safetensors")]


def test_workflow_api_format_and_scheduler():
    r = parse_workflow(json.dumps({"1": {"class_type": "BasicScheduler", "inputs": {"scheduler": "beta", "steps": ["2", 0], "denoise": 1}},
                                   "2": {"class_type": "PrimitiveInt", "inputs": {"value": 8}}, "3": {"class_type": "CFGGuider", "inputs": {"cfg": 2}}}), MODELS)
    assert r["fields"] == {"steps": 8, "scheduler_preset": "beta_comfy", "cfg": 2.0}
    for bad in ("{", "[]", "{}", '{"nodes": []}'):
        with pytest.raises(NotAWorkflow):
            parse_workflow(bad, MODELS)


def test_compare_command_scales_to_the_result():
    c = compare_command("ffmpeg", "a.mp4", "b.mp4", "o.mp4", info_a={"has_audio": True}, info_b={"width": 641, "height": 360, "kind": "video", "fps": 24})
    assert "scale=640:360" in c[c.index("-filter_complex") + 1] and "[0:a:0]apad" in c[c.index("-filter_complex") + 1]
    assert "-frames:v" in compare_command("ffmpeg", "a.png", "b.png", "o.png", info_a={}, info_b={"width": 64, "height": 64, "kind": "image"}, layout="stack")


def test_batch_gives_each_version_its_seed(tmp_path, roots):
    c = _client(tmp_path, roots)
    c.app.state.queue.pause(True)
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/ops", json={"op": "add_shot", "args": {"params": {"prompt": "x", "checkpoint": "H3/ckpt.safetensors", "seed": 7, "batch_count": 3, "batch_seed_mode": "increment"}}}).json()["result"]
    assert c.post(f"/api/projects/{pid}/shots/{sid}/render", json={}).json()["count"] == 3
    assert [j["params"]["seed"] for j in c.get("/api/jobs").json()] == [7, 8, 9]
    first = c.get("/api/jobs").json()[0]
    assert first["can_retry"] and c.post(f"/api/jobs/{first['id']}/retry").json()["params"]["seed"] == 7
    assert c.post("/api/queue", json={"clear": "waiting"}).json()["order"] == []


def test_rename_recipe(tmp_path, roots):
    c = _client(tmp_path, roots)
    c.post("/api/recipes/fields", json={"name": "a", "params": {"checkpoint": "m"}})
    assert [r["name"] for r in c.put("/api/recipes/a", json={"name": "b"}).json() if r["source"] != "builtin"] == ["b"]


def test_working_files_do_not_pile_up(tmp_path):
    import os
    import time

    from forgehub_core.app import create_app
    from forgehub_core.jobs import Job
    old, new = tmp_path / "tmp" / "old.txt", tmp_path / "tmp" / "new.txt"
    old.parent.mkdir(parents=True)
    old.write_text("a")
    new.write_text("b")
    os.utime(old, (time.time() - 90000,) * 2)
    q = create_app(tmp_path, "t").state.queue
    for _ in range(100):
        if not old.exists():
            break
        time.sleep(.05)
    assert not old.exists() and new.exists()                   # what a crash left a day ago goes
    q.pause(True)
    job = q.submit(Job(kind="image", title="x", command=["x"], params={}, env={}, output=str(tmp_path / "o.png"), temp_files=[str(new)]))
    assert q.cancel(job.id) and not new.exists()                # one that never ran takes its files along
    q.shutdown()


def test_a_full_gpu_says_who_is_on_it(tmp_path, monkeypatch):
    from forgehub_core.app import create_app
    from forgehub_core.audio.programs import Programs
    monkeypatch.setattr(Programs, "beside", lambda self: ["ACE Music"])
    monkeypatch.setattr(Programs, "make_room", lambda self, kind: None)
    queue = create_app(tmp_path / "data", "t").state.queue
    said = queue.explain("tela: GPU 0 (X) out of memory: 1.6 / 16.0 GiB free (14.2 GiB used) [preflight]")
    assert said.startswith("gpu_full:ACE Music:1.6:tela:") and queue.explain("tela: no such file") == "tela: no such file"


def test_all_that_failed_is_tried_again_once(tmp_path):
    q = JobQueue(lambda l: None, lambda j: None)
    q.pause(True)

    def gone():
        raise ValueError("no such shot")
    a, b, c, d = (q.submit(job(tmp_path, n)) for n in "abcd")
    for x, make in ((a, lambda: job(tmp_path, "a2")), (b, gone), (c, lambda: job(tmp_path, "c2"))):
        q.cancel(x.id)
        x.status, x.remake = "failed", make
    assert q.retry_failed() == 2 and q.retry_failed() == 0
    assert [j["title"] for j in q.list()] == ["b", "d", "a2", "c2"] and b.error == "no such shot"
    q.cancel_waiting()
    q.shutdown()
