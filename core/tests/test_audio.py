"""The sound workspace: command lines, what engines answer, and jobs against stand-in programs."""
import json
import subprocess
import shutil
import sys
import time

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core.app import create_app
from forgehub_core.audio import ace, local, voice
from forgehub_core.audio.programs import EngineError, Programs, error_text, last_json

H = {"X-Forgehub-Token": "t"}

FAKE_ACE = r'''
import json, sys, pathlib
log = pathlib.Path(__file__).with_name("ace.log"); up = pathlib.Path(__file__).with_name("up")
a = sys.argv[1:]; log.open("a", encoding="utf-8").write(json.dumps(a) + "\n")
if a[0] == "ps": print(json.dumps({"running": up.exists(), "generating": []}, indent=1))
elif a[:2] == ["service", "start"]: up.write_text("1")
elif a[:2] == ["service", "stop"]: up.unlink(missing_ok=True)
elif a[0] in ("run", "retake"):
    print('Plan: {"duration": 4}'); print("Audio: 2.0 s")
    out = a[a.index("-o") + 1]; pathlib.Path(out).write_bytes(b"x")
    if "--score-output" in a: pathlib.Path(a[a.index("--score-output") + 1]).write_text("X:1")
    print(json.dumps({"id": "s1", "seed": 7, "plan": {"bpm": 80}}, indent=1))
elif a[0] == "upload": print(json.dumps({"id": "u1"}))
elif a[0] == "score": pathlib.Path(a[a.index("-o") + 1]).write_text("score")
elif a[0] == "plan": pathlib.Path(a[a.index("-o") + 1]).write_text("# note\nbpm: 90\ncaption: calm: very\n", encoding="utf-8")
'''
FAKE_VOICE = r'''
import json, sys, pathlib
log = pathlib.Path(__file__).with_name("voice.log"); a = sys.argv[1:]
body = json.loads(pathlib.Path(a[a.index("--file") + 1]).read_text(encoding="utf-8")) if "--file" in a else None
log.open("a", encoding="utf-8").write(json.dumps([a, body], ensure_ascii=False) + "\n")
if a[0] == "status": print("VoiceStudio is not running."); sys.exit(1)
if a[:2] == ["voices", "list"]: print(json.dumps([{"id": "v1", "name": "Lin"}]))
elif a[0] == "speak":
    if "bad" in pathlib.Path(a[a.index("--text-file") + 1]).read_text(encoding="utf-8"): print(json.dumps({"error": {"message": "no such voice"}}, indent=1), file=sys.stderr); sys.exit(2)
    pathlib.Path(a[a.index("-o") + 1]).write_bytes(b"x")
elif a[:2] == ["dub", "upload"]: print(json.dumps({"job_id": "j1"}))
elif a[:2] == ["dub", "transcribe"]: print(json.dumps({"segments": [{"id": "0", "start": 0, "end": 1.5, "text": "你好"}]}, ensure_ascii=False, indent=1))
elif a[:2] == ["dub", "translate"]: print(json.dumps({"translated": [{"id": "0", "text": "hello"}]}))
elif a[:2] == ["dub", "generate"]: print("{}")
elif a[:2] == ["dub", "export"]: pathlib.Path(a[a.index("-o") + 1]).write_bytes(b"x")
'''


@pytest.fixture
def core(tmp_path):
    for name, src in (("ace", FAKE_ACE), ("voice", FAKE_VOICE)):
        (tmp_path / f"{name}.py").write_text(src, encoding="utf-8")
        (tmp_path / f"{name}.cmd").write_text(f'@"{sys.executable}" -X utf8 "%~dp0{name}.py" %*\n')
    app = create_app(tmp_path / "data", "t")
    with TestClient(app, headers=H) as c:
        c.put("/api/settings", json={"ace_exe": str(tmp_path / "ace.cmd"), "voice_exe": str(tmp_path / "voice.cmd")})
        pid = c.post("/api/projects", json={"name": "歌"}).json()["id"]
        yield c, pid, tmp_path


def wait(c, job):
    for _ in range(200):
        j = next(x for x in c.get("/api/jobs").json() if x["id"] == job["id"])
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise AssertionError("still running")


def calls(tmp, name):
    return [json.loads(x) for x in (tmp / f"{name}.log").read_text(encoding="utf-8").splitlines()]


def test_song_command_passes_only_what_is_set():
    p = ace.MusicParams(prompt="calm piano")
    assert ace.song_command("a", p, "o.flac") == ["a", "run", "calm piano", "--json", "-o", "o.flac"]
    p = ace.MusicParams(prompt="x", duration=30, seed=5, abc=True, cover="c.wav")
    cmd = ace.song_command("a", p, "o.flac", lyrics_file="l", plan_file="p", score_out="o.abc")
    assert cmd == ["a", "run", "x", "--lyrics-file", "l", "--duration", "30", "--plan", "p", "--cover", "c.wav", "--abc", "--seed", "5", "--score-output", "o.abc", "--json", "-o", "o.flac"]
    assert ace.song_command("a", ace.MusicParams(song="s1", at=12.5), "o")[:5] == ["a", "retake", "s1", "--at", "12.5"]
    assert ace.start_options(ace.MusicParams()) == []
    assert ace.start_options(ace.MusicParams(model="yue2", lora="l.st", lora_scale=0.5)) == ["--model", "yue2", "--lora", "l.st", "--lora-scale", "0.5"]
    assert ace.start_options(ace.MusicParams(lora="l.st", dit_lora="d.st", dit_lora_scale=0.8)) == ["--lora", "l.st", "--dit-lora", "d.st", "--dit-lora-scale", "0.8"]


def test_a_song_carries_its_cover_into_the_saved_file(core):
    c, pid, tmp = core
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("no ffmpeg")
    pr = Path(c.get(f"/api/projects/{pid}").json()["folder"])
    (pr / "assets").mkdir(exist_ok=True)
    subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=1", str(pr / "assets/s.flac")], check=True)
    subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=2000x1501", "-frames:v", "1", str(pr / "assets/p.png")], check=True)
    op = lambda name, **a: c.post(f"/api/projects/{pid}/ops", json={"op": name, "args": a})  # noqa: E731
    op("add_assets", items=[{"name": "歌", "file": "assets/s.flac"}])
    a = c.get(f"/api/projects/{pid}").json()["assets"][0]
    assert op("update_asset", id=a["id"], cover="assets/p.png").status_code == 200
    assert c.get(f"/api/projects/{pid}").json()["assets"][0]["cover"] == "assets/p.png"
    save = lambda ext: c.post("/api/export", json={"src": str(pr / "assets/s.flac"), "dst": str(tmp / f"out{ext}"), "cover": str(pr / "assets/p.png"), "title": "歌"}).json()  # noqa: E731
    for ext in (".flac", ".mp3", ".m4a"):
        assert save(ext)["cover"] is True
        got = subprocess.run([ff, "-hide_banner", "-i", str(tmp / f"out{ext}")], capture_output=True).stderr.decode("utf-8", "replace")
        assert "attached pic" in got and "Audio:" in got and "歌" in got, got
    assert save(".wav")["cover"] is False and (tmp / "out.wav").is_file()


def test_plan_file_keeps_only_fixed_fields():
    assert ace.plan_text({"bpm": 90, "caption": "", "other": 1}) == "bpm: 90\n"
    assert ace.read_plan("# x\nbpm: 90\ncaption: calm: very\n") == {"bpm": "90", "caption": "calm: very"}


def test_answers():
    assert last_json(["log {", "done", "{", '"a": 1', "}"]) == {"a": 1}
    with pytest.raises(EngineError, match="nope"):
        last_json(["nope"])
    assert error_text('x\n{"error": {"message": "gone"}}') == "gone"
    assert error_text("Error: No song") == "No song"
    assert local.subtitles([{"text": "a", "start": 0.5, "end": 61.25}]) == "1\n00:00:00,500 --> 00:01:01,250\na\n"
    assert voice.voices_of({"voices": [{"id": 1, "name": "x"}]})[0]["id"] == "1"


def test_conversion_says_what_language_it_hears():
    assert "language=zh" in voice.convert_command("v", "a.wav", "v1", "o.wav", lang="zh")
    plain, keep = (voice.convert_command("v", "a.wav", "v1", "o.wav", k) for k in (False, True))
    assert "language=und" in plain and "keep_delivery=true" not in plain and "keep_delivery=true" in keep


def test_score_of_any_recording(core):
    c, pid, tmp = core
    (tmp / "song.wav").write_bytes(b"x")
    a = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp / "song.wav")]}).json()[0]
    j = wait(c, c.post(f"/api/projects/{pid}/audio/transcribe", json={"file": a["file"]}).json())
    assert j["status"] == "done", j["error"]
    kept = next(x for x in c.get(f"/api/projects/{pid}").json()["assets"] if x["file"] == a["file"])
    assert set(kept["params"]["scores"]) == {"abc", "midi", "musicxml"}


def test_song_lands_in_the_project_with_its_scores(core):
    c, pid, tmp = core
    js = c.post(f"/api/projects/{pid}/audio/music", json={"params": {"prompt": "calm", "lyrics": "[Verse]\n月亮", "abc": True}}).json()
    j = wait(c, js[0])
    assert j["status"] == "done", j["error"]
    a = c.get(f"/api/projects/{pid}").json()["assets"][0]
    assert a["kind"] == "audio" and a["label"] == "music" and a["seed"] == 7 and a["params"]["song"] == "s1"
    assert set(a["params"]["scores"]) == {"abc", "midi", "musicxml"}
    assert [x[0] for x in calls(tmp, "ace")] == ["ps", "service", "run", "score", "score"]


def test_the_engine_restarts_only_for_other_options_and_leaves_for_others(core):
    c, pid, tmp = core
    for body in ({"prompt": "a"}, {"prompt": "b"}, {"prompt": "c", "model": "yue2"}):
        wait(c, c.post(f"/api/projects/{pid}/audio/music", json={"params": body}).json()[0])
    starts = [x for x in calls(tmp, "ace") if x[0] == "service"]
    assert starts == [["service", "start"], ["service", "stop"], ["service", "start", "--model", "yue2"]]
    assert c.get("/api/engines").json()["ace"]["loaded"]
    wait(c, c.post(f"/api/projects/{pid}/audio/speak", json={"params": {"text": "hi", "voice": "v1"}}).json()[0])
    assert not c.get("/api/engines").json()["ace"]["loaded"]
    assert calls(tmp, "ace")[-1] == ["service", "stop"]


def test_a_service_the_user_opened_is_left_alone(core):
    c, pid, tmp = core
    (tmp / "up").write_text("1")
    wait(c, c.post(f"/api/projects/{pid}/audio/music", json={"params": {"prompt": "a"}}).json()[0])
    c.post("/api/engines/release")
    assert (tmp / "up").exists() and not any(x[0] == "service" for x in calls(tmp, "ace"))


def test_plan_comes_back_for_editing(core):
    c, pid, _ = core
    j = wait(c, c.post(f"/api/projects/{pid}/audio/plan", json={"params": {"prompt": "a"}}).json())
    assert j["meta"]["result"] == {"bpm": "90", "caption": "calm: very"}
    assert c.get(f"/api/projects/{pid}").json()["assets"] == []


def test_missing_inputs_and_missing_programs(core):
    c, pid, tmp = core
    assert c.post(f"/api/projects/{pid}/audio/music", json={"params": {}}).json()["detail"]["missing"] == ["prompt"]
    assert c.post(f"/api/projects/{pid}/audio/speak", json={"params": {"text": "x"}}).json()["detail"]["missing"] == ["voice"]
    c.put("/api/settings", json={"ace_exe": str(tmp / "none.exe")})
    assert c.post(f"/api/projects/{pid}/audio/music", json={"params": {"prompt": "a"}}).json()["detail"] == "missing:ace"


def test_speech_and_its_errors(core):
    c, pid, _ = core
    assert c.get("/api/voices").json()[0]["name"] == "Lin"
    j = wait(c, c.post(f"/api/projects/{pid}/audio/speak", json={"params": {"text": "你好", "voice": "v1"}}).json()[0])
    assert j["status"] == "done", j["error"]
    j = wait(c, c.post(f"/api/projects/{pid}/audio/speak", json={"params": {"text": "bad", "voice": "v1"}}).json()[0])
    assert j["status"] == "failed" and j["error"] == "no such voice"


def test_dub_translation_by_the_own_model_and_its_failures(tmp_path, monkeypatch):
    from forgehub_core.writer import split
    said = []

    def run(cmd):
        said.append(cmd[2])
        return 0, [json.dumps({"upload": {"job_id": "j"}, "transcribe": {"segments": [{"id": "x", "start": 0, "end": 1, "text": "你好"}]},
                               "translate": {"translated": [{"id": "x", "text": "你好", "error": "TooManyRequests"}]}}[cmd[2]])]
    d = voice.Dubbing("v", run, tmp_path)
    with pytest.raises(EngineError, match="TooManyRequests"):
        d.words(voice.DubParams(src="a.wav", target="en"), False)
    monkeypatch.setattr(split, "chat", lambda *a, **k: '{"lines": [{"id": 0, "text": "hello"}]}')
    said.clear()
    assert d.words(voice.DubParams(src="a.wav", target="en", provider="llm"), False)[1][0]["text"] == "hello" and "translate" not in said
    monkeypatch.setattr(split, "chat", lambda *a, **k: '{"lines": []}')
    with pytest.raises(EngineError):
        d.words(voice.DubParams(src="a.wav", target="en", provider="llm"), False)


def test_dub_can_stop_for_editing_and_go_on(core):
    c, pid, tmp = core
    (tmp / "talk.wav").write_bytes(b"x")
    a = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp / "talk.wav")]}).json()
    file = a[0]["file"]
    j = wait(c, c.post(f"/api/projects/{pid}/audio/dub", json={"params": {"src": file, "target": "en"}, "words": True}).json())
    got = j["meta"]["result"]
    assert got["segments"][0]["text"] == "hello" and got["segments"][0]["original"] == "你好"
    again = wait(c, c.post(f"/api/jobs/{j['id']}/retry").json())
    assert j["can_retry"] and again["id"] != j["id"] and again["output"] != j["output"] and again["meta"]["result"]["segments"][0]["text"] == "hello"
    got["segments"][0]["text"] = "hi there"
    j = wait(c, c.post(f"/api/projects/{pid}/audio/dub", json={"params": {"src": file, "target": "en", "segments": got["segments"]}, "job": got["job"]}).json())
    assert j["status"] == "done", j["error"]
    said = [b for x, b in calls(tmp, "voice") if x[:2] == ["dub", "generate"]]
    assert all(b["auto_fit_overflow"] is True for b in said)
    assert said[0]["segments"][0]["text"] == "hi there" and sum(x[:2] == ["dub", "upload"] for x, _ in calls(tmp, "voice")) == 2


def test_idle_engine_waits_for_the_queue():
    p = Programs(lambda: None, lambda: True)
    p.ours["ace"] = ()
    p._leave()
    assert "ace" in p.ours


def test_language_of_what_was_heard():
    from forgehub_core.films.timing import language_of
    said = {"zh": "早上好 ,今天我们去看灯塔", "ja": "今日はいい天気です", "ru": "Доброе утро", "en": "we are going to see the lighthouse", "fr": "nous allons voir le phare dans une heure",
            "de": "wir gehen heute zu dem Turm und das ist schön", "es": "vamos a ver el faro en la mañana", "": "Mmm 123"}
    assert {k: language_of(v) for k, v in said.items()} == {k: k for k in said}
