"""The character room: written, drawn and given a voice inside the program."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_cast
from forgehub_core import characters as C
from forgehub_core import routes as R
from forgehub_core.app import create_app
from forgehub_core.projects import ProjectStore
from forgehub_core.writer import cast

H = {"x-forgehub-token": "t"}


@pytest.fixture
def desk(tmp_path):
    root = tmp_path / "models"
    from test_core import fake_safetensors
    (root / "diffusion_models").mkdir(parents=True)
    fake_safetensors(root / "diffusion_models" / "ideogram_4.6.safetensors")
    exe = tmp_path / "tela.exe"
    exe.write_bytes(b"")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"tela_exe": str(exe), "model_roots": [str(root)], "update_check": False}), encoding="utf-8")
    app = create_app(tmp_path / "data", "t")
    app.state.queue.pause(True)
    with TestClient(app) as c:
        c.headers.update(H)
        yield c, app


def test_the_lines_of_a_prompt_are_found():
    from forgehub_core.audio.voice import said_in
    people = [{"id": "1", "name": "老头"}, {"id": "2", "name": "Ann"}]
    p = "@老头 (S1) says: <d>[Chinese] 来啦</d>\n@Ann (S2) laughs and says: <d>[English] Hi  there</d>\n(S1) says: <d>[Chinese] 坐</d>\nSomebody shouts: <d>[Chinese] 喂</d>"
    assert [(x["who"], x["text"]) for x in said_in(p, people)] == [("老头", "来啦"), ("Ann", "Hi there"), ("老头", "坐"), ("", "喂")]
    assert said_in("@Ann walks", people) == []


def test_recordings_come_first_and_drive_their_shots(desk, tmp_path, monkeypatch):
    import wave

    from forgehub_core.audio.programs import Programs
    c, app = desk
    monkeypatch.setattr(Programs, "exe", lambda self, kind: "voice.exe")
    monkeypatch.setattr(Programs, "voice_mark", lambda self: None)
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    op = lambda what, **a: c.post(f"/api/projects/{pid}/ops", json={"op": what, "args": a}).json()["result"]        # noqa: E731
    cid = op("add_character", name="Ann", desc="a girl")
    one = op("add_shot", params={"prompt": "@Ann (S1) says: <d>[English] Hello there</d>", "seconds": 1})
    two = op("add_shot", params={"prompt": "an empty street", "seconds": 5})
    one, two = ((x["id"] if isinstance(x, dict) else x) for x in (one, two))
    rid = c.get(f"/api/projects/{pid}").json()["current_route"]
    url = f"/api/projects/{pid}/routes/{rid}/voices"
    assert "no_voice:Ann" in c.post(url, json={}).text
    assert "no_lines" in c.post(url, json={"shots": [two]}).text
    op("update_character", id=cid, voice_id="v1")
    r = c.post(url, json={})
    assert r.status_code == 200, r.text
    job, used = app.state.queue.jobs[r.json()[0]["id"]], []

    def fake(j, cmd, parse=False, on_line=None):
        used.append(cmd)
        out = next(x for x in cmd if str(x).endswith(".wav") and "say_" in str(x)) if cmd[0] == "voice.exe" else cmd[-1]
        with wave.open(out, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000), w.writeframes(b"\0\0" * 96000)
        return 0
    monkeypatch.setattr(app.state.queue, "run_command", fake)
    job.work(job, lambda *a: None)
    app.state.drive(job)
    p = c.get(f"/api/projects/{pid}").json()["shots"][one]["params"]
    assert p["audio_mode"] == "custom_file" and p["seconds"] == 3 and p["audio_lock_end"] is None
    with wave.open(str(app.state.projects.get(pid).folder / p["audio_file"])) as w:
        assert w.getnframes() == 4 * 48000
    assert "v1" in used[0]


def test_people_are_read_from_what_the_model_says(monkeypatch):
    monkeypatch.setattr(cast, "chat", lambda *a, **k: 'Sure:\n{"people": [{"name": "@Old Li", "desc": "a man  in his seventies"}, {"name": "x"}, {"name": "OldLi", "desc": "twice"}, 5]}')
    assert cast.write_cast("script", many=True) == [{"name": "OldLi", "desc": "a man in his seventies", "style": "", "voice": "", "line": ""}]
    monkeypatch.setattr(cast, "chat", lambda *a, **k: '{"name": "Ann", "desc": "a girl"}')
    assert cast.write_cast("one")[0]["name"] == "Ann"
    monkeypatch.setattr(cast, "chat", lambda *a, **k: '{"people": []}')      # everybody in the script is there already
    assert cast.write_cast("script", many=True) == []


def test_pictures_are_queued_and_the_later_ones_go_by_the_first(desk, tmp_path):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    cid = c.post(f"/api/projects/{pid}/ops", json={"op": "add_character", "args": {"name": "Ann", "desc": "a girl in a red coat", "style": "Photograph"}}).json()["result"]
    url = f"/api/projects/{pid}/characters/{cid}/make"
    assert c.post(url, json={"views": ["face"], "image": {}}).json()["detail"]["missing"] == ["image_model"]
    assert c.post(url, json={"voice": True}).json()["detail"]["missing"] == ["voice_say", "line"]
    r = c.post(url, json={"views": ["body", "face"], "image": {"checkpoint": "ideogram_4.6.safetensors", "_song": "x", "ref_images": ["zzz.png"], "prompt": "old"}})
    assert r.status_code == 200, r.text
    jobs = [app.state.queue.jobs[j["id"]] for j in r.json()]
    assert [j.meta["character"]["view"] for j in jobs] == ["face", "body"]           # the portrait first, whatever the order asked for
    tmp = tmp_path / "data" / "tmp"
    assert not list(tmp.glob("img_*"))                                              # the test run leaves nothing behind
    first = jobs[0].build()
    assert Path(first["temp_files"][0]).read_text(encoding="utf-8").startswith("Photograph. Close-up portrait")
    Path(first["output"]).write_bytes(b"png")
    for k, v in first.items():
        setattr(jobs[0], k, v)
    store = app.state.projects if hasattr(app.state, "projects") else None
    assert store is not None
    api_cast.attach(store, jobs[0])
    who = store.get(pid).data["characters"][0]
    assert who["looks"]["face"] == who["refs"][0]
    second = jobs[1].build()
    text = Path(second["temp_files"][0]).read_text(encoding="utf-8")
    assert "a girl in a red coat from the first image" in text.lower() and str(Path(first["output"])) in " ".join(map(str, second["command"])).replace("/", "\\")


def test_a_view_drawn_again_takes_its_old_place(tmp_path):
    s = ProjectStore(tmp_path)
    pid = s.create("p").id
    cid = s.apply(pid, "add_character", {"name": "A", "refs": ["media/own.png"]})
    who = lambda: s.get(pid).data["characters"][0]      # noqa: E731
    for view, f in (("body", "b1"), ("face", "f1"), ("body", "b2"), ("sheet", "s1")):
        s.apply(pid, "attach_look", {"id": cid, "view": view, "file": f}, undoable=False)
    assert who()["refs"] == ["f1", "media/own.png", "b2", "s1"]
    s.apply(pid, "update_character", {"id": cid, "refs": ["media/own.png", "b2"]})
    assert who()["looks"] == {"body": "b2"}
    s.apply(pid, "attach_look", {"id": cid, "view": "voice", "file": "v.wav", "voice_id": "77"}, undoable=False)
    s.undo(pid)
    assert who()["voice"] == "v.wav" and who()["voice_id"] == "77"


def test_a_dialogue_is_read_line_by_line(tmp_path):
    from forgehub_core.audio.voice import join_wavs, said
    rows = said("阿明（小声）：走吧\n\n@小雨: Go: now!\n再见\n旁边没有冒号")
    assert [(r["who"], r["how"], r["text"]) for r in rows] == [("阿明", "小声", "走吧"), ("小雨", "", "Go: now!"), ("小雨", "", "再见"), ("小雨", "", "旁边没有冒号")]
    import wave
    files = []
    for i, n in enumerate((48000, 24000)):
        f = str(tmp_path / f"{i}.wav")
        with wave.open(f, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
            w.writeframes(b"\1\0" * n)
        files.append(f)
    assert join_wavs(files, str(tmp_path / "o.wav"), .5) == [(0, 1), (1.5, 2)]


def test_a_shot_waits_for_the_character_it_names(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "w"}).json()["id"]
    op = lambda what, **a: c.post(f"/api/projects/{pid}/ops", json={"op": what, "args": a}).json()["result"]      # noqa: E731
    cid = op("add_character", name="Ann", desc="a girl")
    image = {"checkpoint": "ideogram_4.6.safetensors"}
    c.post(f"/api/projects/{pid}/characters/{cid}/make", json={"views": ["face"], "image": image})
    renderer_job = c.post(f"/api/projects/{pid}/images/render", json={"params": {**image, "prompt": "x"}}).json()[0]["id"]
    sid = op("add_shot", params={"checkpoint": "ideogram_4.6.safetensors", "prompt": "@Ann runs", "seconds": 5, "size": "640x352", "aspect": "custom"})
    r = c.post(f"/api/projects/{pid}/shots/{sid}/render", json={"confirmed": True})
    assert r.status_code == 200, r.text
    q = app.state.queue
    shot = next(j for j in q.jobs.values() if j.meta.get("shot") == sid)
    assert shot.meta["cast"] == [cid] and shot.build and not shot.command
    q.reorder([shot.id, renderer_job])
    face = next(j for j in q.jobs.values() if j.meta.get("character"))
    assert q._after(shot, face) and not q._after(q.jobs[renderer_job], face)


def test_a_portrait_uses_the_head_as_long_as_the_description_stands():
    from forgehub_core.api_cast import view_prompt
    c = {"name": "Ann", "desc": "a girl in red shoes", "head": {"text": "a girl with braids", "of": "a girl in red shoes"}}
    assert "braids" in view_prompt(c, "face", False) and "shoes" not in view_prompt(c, "face", False).split("nothing below")[0]
    assert "red shoes" in view_prompt(c, "body", False)
    assert "blue hat" in view_prompt({**c, "desc": "a girl in a blue hat"}, "face", False)


def test_the_assistant_makes_characters(desk):
    from forgehub_core.tools import TOOLS, ToolError
    c, app = desk
    pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
    d = app.state.assistant.desk
    TOOLS["add_character"].run(d, {"project": pid, "name": "Ann", "desc": "a girl", "voice": "young, bright", "line": "Hello there."})
    jobs = TOOLS["make_character"].run(d, {"project": pid, "character": "@Ann", "views": ["face"], "settings": {"checkpoint": "ideogram_4.6.safetensors"}})["jobs"]
    assert app.state.queue.jobs[jobs[0]].meta["character"]["view"] == "face"
    TOOLS["update_character"].run(d, {"project": pid, "character": "Ann", "style": "clay"})
    assert app.state.projects.get(pid).data["characters"][0]["style"] == "clay"
    with pytest.raises(ToolError):
        TOOLS["make_character"].run(d, {"project": pid, "character": "Bob"})


def test_voices_stay_out_where_the_sound_is_given(desk, tmp_path):
    from forgehub_core.engines.params import VideoParams
    c, app = desk
    pid = c.post("/api/projects", json={"name": "v"}).json()["id"]
    c.post(f"/api/projects/{pid}/ops", json={"op": "add_character", "args": {"name": "Ann", "desc": "a girl", "voice": "takes/v.wav"}})
    pr = app.state.projects.get(pid)

    def refs(joined, mode):
        return app.state.renderer.cast(pr, joined)(VideoParams(prompt="@Ann sings", audio_mode=mode)).ref_items
    assert len(refs(False, "generate")) == 1
    assert refs(True, "generate") == refs(False, "custom_file") == []
    p = VideoParams(prompt="x", ref_items=["a.png", "b.wav"], video_submode="multiref")
    assert app.state.renderer.cast(pr, True)(p).ref_items == ["a.png"]


def test_music_made_for_a_film_lands_on_its_track(desk, tmp_path):
    from forgehub_core.jobs import Job
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pr = app.state.projects.get(pid)
    rid = pr.data["current_route"]
    out = pr.folder / "takes" / "m.flac"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(b"x")
    job = Job(kind="ace", title="M", params={}, command=[], env={}, output=str(out), work=lambda *a: None,
              meta={"project": pid, "asset": {"label": "music"}, "underscore": {"route": rid, "length": 20, "volume": .5, "lines": [{"start": 5, "end": 7, "text": "x"}]}})
    job.status = "done"
    app.state.queue.on_done(job)
    assert not job.error
    s = pr.route(rid)["sounds"][0]
    assert (s["track"], s["file"], s["out"], s["volume"]) == ("music", "media/软件生成/声音/m.flac", 20, .5) and min(v for _, v in s["curve"]) == .35


def test_the_music_waits_for_the_shots(desk, monkeypatch):
    from forgehub_core.audio.programs import Programs
    from forgehub_core.jobs import JobQueue
    c, app = desk
    monkeypatch.setattr(Programs, "exe", lambda self, kind: "ace.exe")
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    rid = c.get(f"/api/projects/{pid}").json()["current_route"]
    monkeypatch.setattr(app.state.renderer, "route_jobs", lambda pid, body: [type("J", (), {"meta": {"project": pid, "shot": s}})() for s in ("a", "b")])
    a, b, music = app.state.route_jobs(pid, rid, {"score": {}})
    assert music.meta["needs"] == ["a", "b"] and JobQueue._after(music, a) and JobQueue._after(music, b)
    assert len(app.state.route_jobs(pid, rid, {})) == 2


def test_the_assistant_goes_from_shots_to_a_scored_film(desk, monkeypatch):
    from forgehub_core.tools import TOOLS
    c, app = desk
    seen = []
    d = app.state.assistant.desk
    pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
    TOOLS["set_scene_settings"].run(d, {"project": pid, "settings": {"checkpoint": "m.safetensors", "size": "576x320"}})
    TOOLS["add_shots"].run(d, {"project": pid, "look": "warm", "shots": [{"name": "one", "prompt": "a cat"}]})
    assert TOOLS["get_shot"].run(d, {"project": pid, "shot": "1"})["checkpoint"] == "m.safetensors"
    monkeypatch.setattr(type(d), "call", property(lambda self: lambda m, path, body=None: seen.append((path.rsplit("/", 1)[1], body)) or ([{"id": "j"}] if path.endswith("voices") else {"id": "j", "path": "x", "job": {"id": "j"}})), raising=False)
    monkeypatch.delitem(d.__dict__, "call")
    TOOLS["render_shots"].run(d, {"project": pid, "voices_first": True, "music": True})
    TOOLS["score_film"].run(d, {"project": pid})
    TOOLS["export_film"].run(d, {"project": pid, "path": "C:/x/f.mp4", "subtitles": "both", "names": True})
    assert [x[0] for x in seen] == ["voices", "score", "film"]
    assert seen[0][1]["render"]["which"] == "stale" and seen[0][1]["render"]["score"] == {}
    assert seen[2][1]["captions"] == {"how": "both", "names": True, "lang": "", "both": False}


def test_stills_are_written_once_drawn_and_put_on_their_shots(desk, monkeypatch):
    from forgehub_core.api_boards import board_size
    from forgehub_core.writer import boards
    c, app = desk
    assert board_size({"aspect": "custom", "size": "576x320"}, {"megapixels": "1mp", "aspect": "16:9"}).split("x")[0] > "1"
    w, h = (int(x) for x in board_size({"aspect": "custom", "size": "576x320"}, {"megapixels": "1mp", "aspect": "9:16"}).split("x"))
    assert w > h and abs(w / h - 1.8) < .08
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    op = lambda what, **a: c.post(f"/api/projects/{pid}/ops", json={"op": what, "args": a}).json()["result"]        # noqa: E731
    ids = [op("add_shot", params={"prompt": x}) for x in ("a door opens", "rain on a roof")]
    rid = c.get(f"/api/projects/{pid}").json()["current_route"]
    url, image = f"/api/projects/{pid}/routes/{rid}/boards", {"checkpoint": "ideogram_4.6.safetensors", "megapixels": "1mp", "aspect": "1:1"}
    assert "image_model" in c.post(url, json={}).text
    asked = []
    monkeypatch.setattr(boards, "chat", lambda s, u, **k: asked.append(u) or '{"boards": [{"n": 1, "prompt": "A closed door."}]}')
    def fake(job, cmd, *a, **k):
        Path(job.output).parent.mkdir(parents=True, exist_ok=True)
        Path(job.output).write_bytes(b"png")
        return 0
    monkeypatch.setattr(app.state.queue, "_exec", fake)
    r = c.post(url, json={"image": image, "use": True})
    assert r.status_code == 200 and r.json()["count"] == 2, r.text
    app.state.queue.pause(False)
    import time
    for _ in range(100):
        if all(app.state.queue.jobs[i].status in ("done", "failed") and not app.state.queue.jobs[i].saving for i in r.json()["ids"]):
            break
        time.sleep(.05)
    jobs = [app.state.queue.jobs[i] for i in r.json()["ids"]]
    assert [j.error for j in jobs] == ["", ""] and len(asked) == 1
    assert "A closed door." in jobs[0].params["prompt"] and "rain on a roof" in jobs[1].params["prompt"]          # none written for it: the shot's own words
    p = c.get(f"/api/projects/{pid}").json()
    assert all(p["shots"][s]["board"] and p["shots"][s]["params"]["first_frame"] == p["shots"][s]["board"] for s in ids)
    assert {a["board"] for a in p["assets"]} == set(ids)
    from forgehub_core.tools import TOOLS
    d = app.state.assistant.desk
    assert TOOLS["use_stills"].run(d, {"project": pid, "on": False}) == "2 shots"
    assert not any(x["params"].get("first_frame") for x in app.state.projects.get(pid).data["shots"].values())
    assert len(TOOLS["draw_stills"].run(d, {"project": pid, "shots": ["1"], "count": 2})["jobs"]) == 2           # with the settings of the last picture
    assert c.post(url.replace("boards", "voices"), json={"quiet": True}).json() == [] and "no_lines" in c.post(url.replace("boards", "voices"), json={}).text
    assert "no_shot_text" in c.post(url, json={"image": image}).text                                             # every shot has one


def test_a_still_makes_room_for_characters_drawn_later(desk):
    from PIL import Image
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pr = app.state.projects.get(pid)
    for n in ("b", "ann"):
        Image.new("RGB", (64, 36)).save(pr.folder / "media" / f"{n}.png")
    op = lambda what, **a: c.post(f"/api/projects/{pid}/ops", json={"op": what, "args": a}).json()["result"]        # noqa: E731
    s = op("add_shot", params={"prompt": "@Ann waits", "checkpoint": "ideogram_4.6.safetensors", "size": "576x320", "aspect": "custom"})
    who = op("add_character", name="Ann", desc="a girl")
    op("set_board", shot=s, file="media/b.png", use=True)
    flags = lambda **o: c.post(f"/api/projects/{pid}/shots/{s}/command", json={"overrides": o}).json()["commands"][0]        # noqa: E731
    assert "--first-frame" in flags() and "--ref" not in flags()
    op("update_character", id=who, refs=["media/ann.png"])
    now = flags()
    assert "--first-frame" not in now and "--ref" in now and now[now.index("--pins") + 1].split(",")[-1] == "0" and "--extend" not in now, now
    assert "--first-frame" in flags(_mode="fl2va")                                   # asked for: stays


def test_a_picture_with_characters_has_the_size_it_was_asked_for(desk):
    from PIL import Image
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    Image.new("RGB", (300, 400)).save(app.state.projects.get(pid).folder / "media" / "ann.png")
    c.post(f"/api/projects/{pid}/ops", json={"op": "add_character", "args": {"name": "Ann", "desc": "a girl", "refs": ["media/ann.png"]}})
    cmd = lambda **p: app.state.renderer.image_job(pid, {"params": {"checkpoint": "ideogram_4.6.safetensors", "aspect": "16:9", "megapixels": "1mp", **p}}).command        # noqa: E731
    sat = cmd(prompt="@Ann sits")
    assert "--ref" in sat and sat[sat.index("--snapback") + 1] == "off" and "--size" in sat
    edit = cmd(prompt="make it night", ref_images=["media/ann.png"])
    assert "--size" not in edit and "--snapback" not in edit                          # an edit keeps the size of its picture


def test_places_and_objects_come_back_like_characters(desk, monkeypatch):
    from forgehub_core import characters as C
    from forgehub_core.api_cast import view_prompt
    from forgehub_core.writer import cast, split
    said = """{"people": [{"kind": "person", "name": "Ann", "desc": "a girl", "voice": "bright", "line": "Hi."},
      {"kind": "place", "name": "the stall", "desc": "a small noodle stall", "voice": "x", "line": "x"}, {"kind": "prop", "name": "Bowl", "desc": "a blue bowl"}]}"""
    asked = []
    monkeypatch.setattr(cast, "chat", lambda system, user, **k: asked.append(user) or said)
    ann, stall, bowl = cast.write_cast("a story", many=True)
    assert "kind" not in ann and ann["voice"] and (stall["kind"], stall["name"], stall["voice"]) == ("place", "thestall", "") and bowl["kind"] == "prop"
    assert "every place" in asked[0]
    cast.write_cast("a bowl", kind="prop")
    assert "this one object" in asked[1]
    note = split.cast_note([ann, stall])
    assert "@thestall (place)" in note and "@Ann (character)" in note

    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    add = lambda **a: c.post(f"/api/projects/{pid}/ops", json={"op": "add_character", "args": a})       # noqa: E731
    assert add(name="Nook", kind="castle").status_code == 400
    sid = add(name="Stall", kind="place", desc="a small noodle stall", refs=["media/b.png"], voice="media/x.wav").json()["result"]
    row = lambda: next(x for x in app.state.projects.get(pid).data["characters"] if x["id"] == sid)       # noqa: E731
    text, refs, _ = C.put_in("at @Stall. Rain on @Stall.", [], [row()], kind=lambda f: "audio" if f.endswith("wav") else "image", absolute=lambda f: f)
    assert text == "at the place from <Picture 1>. Rain on the place from <Picture 1>." and refs == ["media/b.png"]
    app.state.projects.apply(pid, "attach_look", {"id": sid, "view": "wide", "file": "media/w.png"})
    assert row()["refs"] == ["media/w.png", "media/b.png"]                            # what a visitor sees first comes first
    assert "Nobody in it" in view_prompt(row(), "reverse", True) and view_prompt(row(), "reverse", True).startswith("@Stall")
    r = c.post(f"/api/projects/{pid}/characters/{sid}/make", json={"views": ["face", "wide"], "image": {"checkpoint": "ideogram_4.6.safetensors"}})
    assert [j["meta"]["character"]["view"] for j in r.json()] == ["wide"] and r.json()[0]["meta"]["asset"]["bin"] == "场景"


def test_a_version_knows_when_someone_in_it_has_changed(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    projects = app.state.projects
    do = lambda op, **a: projects.apply(pid, op, a)       # noqa: E731
    ann, bob = do("add_character", name="Ann", desc="a girl", refs=["media/a.png"], voice="media/a.wav"), do("add_character", name="Bob", desc="a man")
    sid = do("add_shot", params={"prompt": "@Ann waits", "seconds": 5, "checkpoint": "h3.safetensors"})
    d = projects.get(pid).data
    rid = d["current_route"]
    (projects.get(pid).folder / "media" / "a.png").write_bytes(b"x")
    (projects.get(pid).folder / "media" / "a.wav").write_bytes(b"x")
    job = app.state.renderer.shot_job(pid, sid, {"confirmed": True})
    assert list(job.meta["who"]) == [ann] and all(job.meta["who"][ann])
    do("add_take", shot=sid, take={"file": "takes/x.mp4", "kind": "video", "stage": "draft", "params": {}, "size": "64x64", "seed": 1, "seconds": 0, "duration": 5, "frames": 124, "sig": job.meta["sig"], "who": job.meta["who"]})
    state = lambda: R.states(projects.get(pid).data, projects.get(pid).route(rid))[sid]       # noqa: E731
    assert state() == "ok"
    do("update_character", id=bob, desc="an old man")
    do("update_character", id=ann, name="Anna", line="Hello.")
    assert projects.get(pid).data["shots"][sid]["params"]["prompt"] == "@Anna waits" and state() == "ok"      # another name is no other look
    do("update_character", id=ann, refs=["media/b.png"])
    assert state() == "cast"
    do("update_character", id=ann, refs=["media/a.png"], voice="media/b.wav")
    assert state() == "cast"


def test_a_film_goes_by_the_places_and_objects_too():
    from forgehub_core.films import build, shots
    cast = [{"id": "p", "name": "Stall", "kind": "place", "desc": "a stall", "refs": ["w.png"]}, {"id": "a", "name": "Ann", "desc": "a girl", "refs": ["a.png"]}, {"id": "o", "name": "Watch", "kind": "prop", "desc": ""}]
    text = shots.people(cast, 0)
    assert "@Ann (a girl)" in text.split("These places")[0] and "@Stall" not in text.split("These places")[0]
    assert "@Stall (a stall)" in text and "where they are seen: @Watch" in text
    assert "describe everyone by their looks" in shots.people(cast[:1], 0)
    assert build.singer({"cast": ["p", "a"], "looks": "", "refs": []}, cast) == ("a girl", ["a.png"])


def test_more_references_than_ideogram_reads_are_made_smaller(tmp_path):
    from PIL import Image

    from forgehub_core.engines.compile_image import REF_AREA, fit_refs
    size = {"wide": (2560, 1440), "face": (1728, 2304), "body": (1536, 2720), "small": (512, 512)}
    for n, wh in size.items():
        Image.new("RGB", wh).save(tmp_path / f"{n}.png")
    at = lambda *names: [str(tmp_path / f"{n}.png") for n in names]       # noqa: E731
    few, stem = at("wide", "face", "body"), str(tmp_path / "t")
    assert fit_refs(few, stem) == (few, [])
    out, made = fit_refs([*few, *at("small"), *few], stem)
    assert out[3] == at("small")[0] and len(made) == 6 and all(Path(f).is_file() for f in made)
    area = [Image.open(f).width * Image.open(f).height for f in out]
    assert .9 * REF_AREA < sum(area) <= REF_AREA
    w, h = Image.open(out[0]).size
    assert abs(w / h - 16 / 9) < .01
    assert fit_refs([*few, *few], stem, whole=True)[0][0] == few[0]


def test_the_reverse_view_says_what_lies_the_other_way():
    c = {"name": "Stall", "kind": "place", "desc": "a stall", "head": {"text": "the backs of two stools and the dark street.", "of": "a stall"}}
    text = api_cast.view_prompt(c, "reverse", True)
    assert "Reverse angle of @Stall" in text and "It now sees the backs of two stools and the dark street." in text
    assert "backs of two stools" not in api_cast.view_prompt({**c, "desc": "a bar"}, "reverse", True) and "backs of" not in api_cast.view_prompt(c, "wide", True)


def test_a_shot_that_opens_on_its_still_takes_it_as_a_reference(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    projects, pr = app.state.projects, app.state.projects.get(pid)
    for n in ("a", "w", "still"):
        (pr.folder / "media" / f"{n}.png").write_bytes(b"x")
    projects.apply(pid, "add_character", {"name": "Ann", "desc": "a girl", "refs": ["media/a.png"]})
    projects.apply(pid, "add_character", {"name": "Stall", "kind": "place", "desc": "a stall", "refs": ["media/w.png"]})
    from forgehub_core.engines.params import VideoParams
    ask = VideoParams(prompt="@Ann at @Stall", mid_frames=[{"file": "media/still.png", "at": 0}])
    run = app.state.renderer.cast(pr)
    got = run(ask)
    assert [Path(x).name for x in got.ref_items] == ["a.png", "still.png"] and got.video_submode == "multiref"
    assert got.prompt.startswith("The shot opens on <Picture 2>") and got.prompt.endswith("a girl from <Picture 1> at a stall")
    ask.mid_frames = [{"file": "media/still.png", "at": 2}]
    got = run(ask)
    assert [Path(x).name for x in got.ref_items] == ["a.png", "w.png"] and "opens on" not in got.prompt


def test_a_still_goes_by_one_picture_of_each_person():
    both = {"refs": ["f.png", "b.png", "mine.png"], "looks": {"face": "f.png", "body": "b.png"}}
    assert C.one_view(both) == ["b.png", "mine.png"]
    assert C.one_view({**both, "looks": {"face": "f.png"}}) == both["refs"] and C.one_view({"refs": ["x.png", "y.png"]}) == ["x.png", "y.png"]


def test_a_shot_is_shown_from_where_it_has_left_its_still():
    import numpy as np
    from forgehub_core.checks import settled
    assert settled(np.array([3.7, 18.5, 17, 1.4, 2.5, 2.6, 2.7, 2.9, 3.9, 4.8, .4, 6.1, 1.1, 5.3])) == 3
    assert settled(np.array([29.5, .7, .6, .6, 1.2, .9, 1.1, 1.1, 1.5, 1.2, 1.2, 1.2, 1.5, 1.3])) == 1
    assert settled(np.array([5.3, 6.4, 4.4, 5.5, 5.1, 4.8, 4.4, 4.9, 4.8, 5.2, 4.9, 5.4, 4.7, 4.7])) == 0
    assert settled(np.array([13.5, 11.6, 8.9, 11.8, 9.3, 12.1, 9.7, 12.9, 10.5, 14.3, 11.6, 15.4, 12.5, 16.6])) == 0 and settled(np.zeros(2)) == 0      # quick all along; hardly a clip


def test_a_still_is_out_of_date_when_its_text_or_someone_in_it_changes():
    from forgehub_core import routes as R
    ann = {"id": "c1", "name": "Ann", "desc": "a tall woman", "refs": ["a.png"]}
    data = {"shots": {"s1": {"id": "s1", "board": "b.png", "params": {"prompt": "@Ann waits"}, "takes": []}, "s2": {"id": "s2", "params": {"prompt": "x"}, "takes": []}},
            "assets": [{"file": "b.png", "drawn": C.drawn("@Ann waits", [ann])}], "characters": [ann], "scenes": []}
    route = {"id": "r1", "ids": ["s1", "s2"], "overrides": {}, "cards": {}}
    assert R.old_stills(data, route) == []
    ann["voice"] = "v.wav"                                            # not to be seen
    ann["name"], data["shots"]["s1"]["params"]["prompt"] = "Anna", "@Anna  waits"          # called something else
    assert R.old_stills(data, route) == []
    data["shots"]["s1"]["params"]["prompt"] = "@Anna runs"
    assert R.old_stills(data, route) == ["s1"]
    data["shots"]["s1"]["params"]["prompt"] = "@Anna waits"
    ann["refs"] = ["new.png"]
    assert R.old_stills(data, route) == ["s1"]
    data["assets"][0].pop("drawn")                                    # a picture chosen by hand has no such thing
    assert R.old_stills(data, route) == []


def test_a_character_brings_what_was_chosen():
    c = {"id": "1", "name": "Ann", "refs": ["f.png", "s.png", "own.png"], "looks": {"four": "s.png", "face": "f.png"}, "refmods": [{"file": "a", "strength": 1, "of": ["s.png"]}]}
    got = lambda **k: (lambda x: (x["refs"], [m["file"] for m in x["refmods"]]))(C.brought({**c, **k}))      # noqa: E731
    assert got() == (["s.png"], [])                                           # nothing chosen: the four views, pictures only
    assert got(main=["own.png", "f.png"]) == (["f.png", "own.png"], []) and got(main=["gone.png"]) == (["s.png"], [])
    assert got(bring="refmod") == ([], ["a"]) and got(bring="both") == (["s.png"], ["a"]) and got(bring="refmod", refmods=[]) == (["s.png"], [])
    assert C.main_of({"refs": ["x.png", "y.png"]}) == ["x.png"] and C.main_of({"refs": []}) == [] and C.main_of({"kind": "place", "refs": ["w", "r"], "looks": {"wide": "w", "reverse": "r"}}) == ["w", "r"]
    for how in ("refs", "refmod", "both"):
        once = C.brought({**c, "bring": how})
        assert C.brought(once) == once                                        # asked twice it stays the same


def test_the_four_views_and_the_refmod_become_the_characters(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    op = lambda what, **a: app.state.projects.apply(pid, what, a)        # noqa: E731
    cid = op("add_character", name="Ann", desc="a girl", refs=["media/own.png"])
    me = lambda: app.state.projects.get(pid).data["characters"][0]       # noqa: E731
    op("attach_look", id=cid, view="four", file="media/s.png")
    assert me()["refs"] == ["media/s.png", "media/own.png"] and C.main_of(me()) == ["media/s.png"]
    op("update_character", id=cid, main=["media/s.png", "gone.png"])
    op("attach_look", id=cid, view="four", file="media/s2.png")
    assert me()["main"] == ["media/s2.png"]                                    # drawn again it keeps its place
    op("attach_look", id=cid, view="face", file="media/f.png")
    assert me()["refs"][0] == "media/s2.png"
    op("attach_refmod", id=cid, file="Ann.safetensors", refs=["media/s2.png"])
    op("attach_refmod", id=cid, file="Ann.safetensors", refs=["media/f.png"])
    assert me()["refmods"] == [{"strength": 1, "file": "Ann.safetensors", "of": ["media/f.png"]}]


def test_views_go_by_the_words_and_the_pictures(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pr = app.state.projects.get(pid)
    (pr.folder / "media" / "own.png").write_bytes(b"x")
    a = app.state.projects.apply(pid, "add_character", {"name": "Ann", "desc": "a girl"})
    b = app.state.projects.apply(pid, "add_character", {"name": "Bea", "desc": "a woman", "refs": ["media/own.png"]})
    make = lambda cid, v: c.post(f"/api/projects/{pid}/characters/{cid}/make", json={"views": [v], "image": {"checkpoint": "ideogram_4.6.safetensors"}}).json()[0]["params"]      # noqa: E731
    p = make(a, "four")
    assert p["size"] == "2560x1280" and p["aspect"] == "custom" and "A girl." in p["prompt"] and "reference sheet" in p["prompt"] and not p["ref_images"]
    p = make(b, "face")
    assert "same person as in the first image" in p["prompt"] and [Path(x).name for x in p["ref_images"]] == ["own.png"]


def test_a_character_without_a_voice(monkeypatch):
    asked = []
    monkeypatch.setattr(cast, "chat", lambda s, u, **k: asked.append(u) or json.dumps({"people": [{"name": "Ann", "desc": "a girl", "voice": "high", "line": "Hi"}]}))
    got = cast.write_cast("a girl", voice=False)[0]
    assert got["voice"] == got["line"] == "" and "No voice is wanted" in asked[0] and cast.write_cast("a girl")[0]["voice"] == "high"


def test_a_finished_refmod_joins_the_character_it_was_made_for(desk):
    from forgehub_core.jobs import Job
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    cid = app.state.projects.apply(pid, "add_character", {"name": "Ann", "refs": ["media/a.png"]})
    job = Job(kind="tela", title="x", params={}, command=[], env={}, output="Ann.safetensors", meta={"rescan": True, "project": pid, "refmod": "Ann.safetensors", "refmod_for": {"id": cid, "refs": ["media/a.png"]}})
    job.status = "done"
    app.state.queue.on_done(job)
    assert app.state.projects.get(pid).data["characters"][0]["refmods"] == [{"strength": 1, "file": "Ann.safetensors", "of": ["media/a.png"]}] and not job.error


def test_ideogram_gets_the_pictures_whatever_was_chosen(desk):
    from forgehub_core.engines.params import ImageParams
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    app.state.projects.apply(pid, "add_character", {"name": "Ann", "desc": "a girl", "refs": ["media/a.png", "media/b.png"], "bring": "refmod", "refmods": [{"file": "m", "strength": 1}]})
    cast_ = app.state.renderer.cast_image(app.state.projects.get(pid))
    got = cast_(ImageParams(prompt="@Ann", checkpoint="ideogram_4.6.safetensors"))
    assert [Path(x).name for x in got.ref_images] == ["a.png"] and got.refmods == []
    got = cast_(ImageParams(prompt="@Ann", checkpoint="h3_image.safetensors"))
    assert got.ref_images == [] and [m["file"] for m in got.refmods] == ["m"]


def test_shelf_and_undo_keep_what_goes_into_a_render(desk):
    c, app = desk
    pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
    pr, op = app.state.projects.get(pid), lambda what, **a: app.state.projects.apply(pid, what, a)        # noqa: E731
    for n in ("w", "r", "x"):
        (pr.folder / "media" / f"{n}.png").write_bytes(n.encode())
    cid = op("add_character", name="Stall", kind="place", desc="a stall", refs=["media/x.png"])
    op("attach_look", id=cid, view="wide", file="media/w.png")
    op("attach_look", id=cid, view="reverse", file="media/r.png")
    op("add_shot", params={"prompt": "x"})
    app.state.projects.apply(pid, "attach_refmod", {"id": cid, "file": "m", "refs": ["media/w.png", "media/r.png"]}, undoable=False)
    app.state.projects.undo(pid)
    assert pr.data["characters"][0]["refmods"][0]["file"] == "m"
    c.post(f"/api/projects/{pid}/characters/{cid}/shelve")
    other = c.post("/api/projects", json={"name": "q"}).json()["id"]
    r = c.post(f"/api/projects/{other}/characters/take", json={"id": c.get("/api/characters").json()[0]["id"]})
    assert r.status_code == 200, r.text
    got = app.state.projects.get(other).data["characters"][0]
    assert len(C.main_of(got)) == 2 and got["refmods"][0]["of"] == C.main_of(got) and set(C.main_of(got)) <= set(got["refs"])
