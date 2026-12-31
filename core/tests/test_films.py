"""Films: words on their times, cuts, prompts, and the shots a film makes."""
import contextlib
import json
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_films
from forgehub_core.app import create_app
from forgehub_core.films import build as B
from forgehub_core.films import lipsync, shots, timing as T

LYRICS = "[Verse]\n海风吹过旧码头\nHello my dear\n[Chorus]\nここで笑うなら"
WORDS = [{"word": "海风吹过", "start": 1, "end": 2}, {"word": "旧码头", "start": 2, "end": 3}, {"word": "Hello", "start": 4, "end": 4.5},
         {"word": "dear", "start": 5, "end": 5.6}, {"word": "ここで笑うなら", "start": 9, "end": 11}]
PLAN = {"style": "warm film", "scenes": [{"id": "x", "name": "码头", "place": "an old pier"}, {"id": "y", "name": "灯塔", "place": "a lighthouse"}],
        "sections": {"Verse": {"scene": "x", "mood": "calm"}, "Chorus": {"scene": "y", "mood": "bright"}}, "broll": {"x": "waves"}}


def test_words_get_times_from_what_was_heard():
    lines = T.align(T.parse_lines(LYRICS), WORDS, 12)
    assert [x["section"] for x in lines] == ["Verse", "Verse", "Chorus"]
    assert (lines[0]["start"], lines[0]["end"]) == (1, 3) and lines[0]["heard"] == 1
    mine = lines[1]["words"]
    assert mine[1]["heard"] is False and mine[0]["end"] <= mine[1]["start"] <= mine[2]["start"]     # "my" sits between its neighbours
    assert T.language_of(LYRICS) == "ja" and T.language_of("旧码头") == "zh" and T.language_of("한국") == "ko" and T.language_of("hello") == ""


def test_lines_go_onto_phrases_when_nothing_is_made_out():
    out = T.align_by_phrases(T.parse_lines("一二三四\n五六"), [[1, 3], [4, 5]])
    assert [(x["start"], x["end"]) for x in out] == [(1, 3), (4, 5)]
    assert T.voiced([0, 0, 1, 1, 1, 0, 0], .2) == [[.4, 1.0]]


def test_cuts_cover_everything_and_stay_out_of_words():
    lines = T.align(T.parse_lines(LYRICS), WORDS, 12)
    cuts = T.cut(lines, 12, 3, 6)
    assert sum(c["frames"] for c in cuts) == 288 and cuts[0]["start"] == 0
    for c in cuts[1:]:
        assert not any(w["start"] + .05 < c["start"] < w["end"] - .05 for x in lines for w in x["words"])
    beats = [i * .7 for i in range(18)]
    assert all(min(abs(c["start"] - b) for b in beats) < .05 for c in T.cut([], 12, 2, 5, beats))
    assert len(T.cut([], 1, 3, 6)) == 1                          # shorter than the shortest shot


@pytest.mark.parametrize("joined", [False, True])
def test_a_render_is_never_shorter_than_the_film_needs(joined):
    for n in range(12, 300):
        f = round(T.render_seconds(n, joined) * 24)
        body = 17 * -(-(f + 22 - 5) // 17) + 5 - 22 if joined else f
        assert (f - 5) % 17 == 0 and body >= n


def test_lipsync_prompt_numbers_what_is_there():
    d = lipsync.direction(PLAN, ["Verse", "Chorus"], "auto")
    cards = lipsync.assign(T.cut(T.align(T.parse_lines(LYRICS), WORDS, 12), 12, 3, 6), d, "empty")
    assert not cards[0]["joined"] and any(c["place"] == "B" for c in cards)
    sing = next(c for c in cards if c["kind"] == "sing")
    text = lipsync.prompt(sing, 0, d, "a young man", faces=1, picture=True, spoken="zh")
    assert "<d>[Chinese] 海风吹过旧码头.</d>" in text and "the place in <Picture 2>" in text and " his mouth" in text
    assert "<Picture" not in lipsync.prompt(sing, 0, d, "", faces=0, picture=False, spoken="zh")
    empty = lipsync.prompt({**sing, "kind": "empty"}, 0, d, "", faces=2, picture=True, spoken="")
    assert "<Picture 1>" in empty and "No person" in empty
    assert lipsync.direction({}, ["Song"], "auto") == {}
    lines = T.align(T.parse_lines(LYRICS), WORDS, 12)
    assert "Hello my dear" in "".join(p.split("}")[-1] for p in lipsync.karaoke(lines, 1080, 1920).split("Dialogue")[2].split("{"))


def test_left_out_shots_go_on_from_the_one_before(monkeypatch):
    segs = [{"frames": 100, "section": "", "lines": [], "start": i} for i in range(5)]
    answer = {"style": "s", "places": [{"id": "A", "text": "a room"}], "shots": [{"n": n, "place": "A", "join": "continue", "prompt": f"p{n}"} for n in (1, 2, 4, 5)]}
    monkeypatch.setattr(shots, "chat", lambda *a, **k: json.dumps(answer))
    got = shots.write("mood", idea="x", segments=segs, cast=[], refs=0, lo=2, hi=5, seconds=0)["shots"]
    assert [s["prompt"] for s in got] == ["p1", "p2", "p2", "p4", "p5"] and [s["joined"] for s in got] == [False, True, True, True, True]


@pytest.fixture
def core(tmp_path, monkeypatch):
    app = create_app(tmp_path / "data", "t")
    monkeypatch.setattr(api_films.local, "worker", lambda *a, **k: [])
    monkeypatch.setattr(api_films.local, "separate", lambda run, s, src, v, r: [open(x, "wb").write(b"x") for x in (v, r)])
    monkeypatch.setattr(api_films.local, "read", lambda run, s, task, src, out, **k: {"words": WORDS, "lines": [], "language": "ja"} if task == "listen" else
                        {"beats": [], "bpm": 90, "rms": [1] * 100, "hop": .1})
    monkeypatch.setattr("forgehub_core.app.media_info", lambda *a: {"duration": 12.0, "width": 320, "height": 576, "fps": 24, "nb_frames": 288, "has_audio": True})
    monkeypatch.setattr(api_films, "chat", lambda *a, **k: json.dumps(PLAN, ensure_ascii=False))
    with TestClient(app, headers={"X-Forgehub-Token": "t"}) as c:
        pid = c.post("/api/projects", json={"name": "片"}).json()["id"]
        (tmp_path / "song.wav").write_bytes(b"x")
        song = c.post(f"/api/projects/{pid}/import", json={"paths": [str(tmp_path / "song.wav")]}).json()[0]["file"]
        yield c, pid, song


def op(c, pid, _op, **args):
    r = c.post(f"/api/projects/{pid}/ops", json={"op": _op, "args": args})
    assert r.status_code == 200, r.text
    return r.json().get("result")


def run(c, pid, fid, *steps, **more):
    r = c.post(f"/api/projects/{pid}/films/{fid}/run", json={"steps": steps, **more})
    if r.status_code != 200 or "job" not in r.json():
        return r
    for _ in range(200):
        j = next(x for x in c.get("/api/jobs").json() if x["id"] == r.json()["job"]["id"])
        if j["status"] in ("done", "failed"):
            assert j["status"] == "done", j["error"]
            return j
        time.sleep(.05)
    raise AssertionError("too slow")


def test_a_song_becomes_shots_on_a_route(core):
    c, pid, song = core
    who = op(c, pid, "add_character", name="小雨", desc="a young woman", refs=["face.png"])
    fid = op(c, pid, "add_film", kind="lipsync", name="夜航", cast=[who])
    assert run(c, pid, fid, "direct").json()["detail"]["missing"] == ["song"]
    op(c, pid, "update_film", id=fid, song=song, lyrics=LYRICS, max=6, settings={"checkpoint": "m.safetensors", "aspect": "9:16"})
    run(c, pid, fid, "listen", "direct")
    p = c.get(f"/api/projects/{pid}").json()
    f = p["films"][0]
    route = next(r for r in p["routes"] if r["id"] == f["route"])
    assert p["current_route"] == f["route"] and f["timing"]["language"] == "ja" and list(f["cards"]) == route["ids"]
    assert route["sounds"][0]["file"] == song and all(route["overrides"][s]["edit"]["volume"] == 0 for s in route["ids"])
    first = p["shots"][route["ids"][0]]["params"]
    vocals = next(a["file"] for a in p["assets"] if a.get("label") == "vocals")
    assert first["audio_file"] == vocals and first["ref_items"] == ["face.png"] and first["_fit"]["frames"] == f["cards"][route["ids"][0]]["frames"]
    assert next(s for s in p["scenes"] if s["id"] == f["scene"])["settings"]["params"]["checkpoint"] == "m.safetensors"

    # a picture of the place goes into its shots; a prompt that was changed stays
    ids = [s for s in route["ids"] if f["cards"][s]["place"] == "A"]
    op(c, pid, "update_shot", id=ids[0], params={"prompt": "mine"})
    assert c.post(f"/api/projects/{pid}/films/{fid}/look", json={"place": "A", "picture": "pier.png"}).status_code == 200
    p = c.get(f"/api/projects/{pid}").json()
    assert p["shots"][ids[0]]["params"]["prompt"] == "mine" and p["shots"][ids[0]]["params"]["ref_items"] == ["face.png", "pier.png"]
    if len(ids) > 1:
        assert "the place in <Picture 2>" in p["shots"][ids[1]]["params"]["prompt"]

    # once more: shots that were never rendered make way; the voice is not split again
    scenes, sounds = len(p["scenes"]), sum(a.get("label") == "vocals" for a in p["assets"])
    op(c, pid, "update_film", id=fid, lyrics=LYRICS + "\n再见")
    run(c, pid, fid, "direct")
    p = c.get(f"/api/projects/{pid}").json()
    assert len(p["scenes"]) == scenes and sum(a.get("label") == "vocals" for a in p["assets"]) == sounds
    assert not [s for s in p["shots"].values() if s["id"] in ids]


def test_a_story_sets_its_own_lengths(core, monkeypatch):
    c, pid, song = core
    answer = {"style": "noir", "places": [{"id": "A", "name": "站台", "text": "a platform"}],
              "shots": [{"title": "到站", "seconds": 4, "place": "A", "join": "cut", "prompt": "@小雨 waits"}, {"title": "上车", "seconds": 99, "place": "A", "join": "continue", "prompt": "she boards"}]}
    monkeypatch.setattr(shots, "chat", lambda *a, **k: json.dumps(answer, ensure_ascii=False))
    fid = op(c, pid, "add_film", kind="story", idea="末班车", song=song, max=8)
    assert run(c, pid, fid, "render").json()["detail"]["missing"] == ["checkpoint"]
    run(c, pid, fid, "direct")
    p = c.get(f"/api/projects/{pid}").json()
    f, r = p["films"][0], p["routes"][-1]
    a, b = (p["shots"][s] for s in r["ids"])
    assert f["timing"] is None and a["params"]["audio_mode"] == "generate" and [x["frames"] for x in f["cards"].values()] == [96, 192]
    assert r["overrides"][b["id"]]["join"]["head"] == 22 and r["sounds"][0]["volume"] == .35 and r["sounds"][0]["out"] == 12
    assert B.shot_volume(f) == 1 and "volume" not in (r["overrides"].get(a["id"], {}).get("edit") or {})
    assert next(s for s in p["scenes"] if s["id"] == f["scene"])["settings"]["style"] == "noir" and a["params"]["prompt"].startswith("noir\n")
    op(c, pid, "delete_film", id=fid)
    assert not c.get(f"/api/projects/{pid}").json()["films"]


def test_section_tag_before_the_words():
    assert T.parse_lines("[Verse] Paper boat\n[Chorus]\nCarry me") == [{"section": "Verse", "text": "Paper boat"}, {"section": "Chorus", "text": "Carry me"}]


def test_a_new_film_goes_on_with_the_projects_settings(tmp_path):
    from forgehub_core.projects import ProjectStore
    store = ProjectStore(tmp_path)
    p = store.get(store.create("x").id)
    assert p.film(store.apply(p.id, "add_film", {"kind": "mood"}))["settings"] == {}
    p.data["films"].clear()
    p.data["scenes"][0]["settings"]["params"] = {"steps": 4}
    first = store.apply(p.id, "add_film", {"kind": "mood"})
    assert p.film(first)["settings"] == {"steps": 4}
    store.apply(p.id, "update_film", {"id": first, "settings": {"steps": 8}})
    assert p.film(store.apply(p.id, "add_film", {"kind": "story"}))["settings"] == {"steps": 8} and p.data["scenes"][0]["settings"]["params"] == {"steps": 4}


def test_sentences_get_a_line_each():
    assert T.sentences("雪停了。她回来了！“走吧。”他说，3.5 元？！好。") == "雪停了。\n她回来了！\n“走吧。”\n他说，3.5 元？！\n好。"
    assert T.sentences('Mr. Li waits. "Come in." She does.') == 'Mr. Li waits.\n"Come in."\nShe does.'


def test_a_story_with_a_narrator_has_shots_of_its_own():
    word = lambda a, b: [{"start": a, "end": b, "from": 0, "to": 1, "heard": True}]      # noqa: E731
    lines = [{"text": "一", "section": "", "heard": 1, "start": .2, "end": 2.2, "words": word(.2, 2.2)}, {"text": "二", "section": "", "heard": 1, "start": 2.6, "end": 7, "words": word(2.6, 7)}]
    shots_ = [{"frames": 72, "tell": []}, {"frames": 72, "tell": [1]}, {"frames": 72, "tell": [2]}, {"frames": 72}]
    laid, told = T.lay(shots_, lines, 8)
    assert [s["frames"] for s in laid][:2] == [72, 72] and laid[2]["frames"] >= 4.8 * 24 and laid[3]["frames"] == 72
    assert [x["at"] for x in told] == [3.3, 6.3] and (told[0]["out"], told[1]["in"]) == (2.4, 2.45)
    film = [T.moved(x) for x in told]
    assert T.segment(film, 72, 144)["lines"][0]["text"] == "一" and T.segment(film, 0, 72)["lines"] == []
    assert T.lay([{"frames": 24, "tell": [2, 1]}], lines, 3) is None                    # no room
    assert [x["at"] for x in T.lay([{"frames": 24}], lines, 9)[1]] == [.3, 2.75]         # nothing said where: from the start
    f = {**B.FILM0, "kind": "story", "narration": "n.wav", "laid": told, "cards_new": laid}
    assert [(x["start"], x["in"], x["out"]) for x in B.sounds(f, {"n.wav": 7.2})] == [(3.3, .05, 2.4), (6.3, 2.45, 7.2)]
    assert '"tell"' in shots.VOICED and "- A narrator" in shots.fixed(shots.STORY.format(people="", most=6, lo=2, hi=8) + shots.VOICED)


def test_a_narration_is_spoken_again_when_its_words_change(core, monkeypatch):
    c, pid, song = core
    fid = op(c, pid, "add_film", kind="story", narration_text="一。二。", voice="v1")
    said = []

    def speak(exe, p, text, out):
        said.append((p.voice, open(text, encoding="utf-8").read()))
        open(out, "wb").write(b"x")
        return ["x"]
    monkeypatch.setattr(api_films.voice, "speak_command", speak)
    monkeypatch.setattr("forgehub_core.audio.programs.Programs.exe", lambda self, k: "x", raising=False)
    monkeypatch.setattr("forgehub_core.jobs.JobQueue.run_command", lambda self, job, cmd, *a, **k: 0)
    film = lambda: c.get(f"/api/projects/{pid}").json()["films"][0]      # noqa: E731
    run(c, pid, fid, "listen")
    first = film()["narration"]
    run(c, pid, fid, "listen")
    assert len(said) == 1 and film()["narration"] == first
    op(c, pid, "update_film", id=fid, narration_text="一。三。")
    run(c, pid, fid, "listen")
    assert said[-1] == ("v1", "一。三。") and film()["narration"] != first
    op(c, pid, "update_film", id=fid, narration=song)                    # a recording of the user's own stays
    op(c, pid, "update_film", id=fid, narration_text="四。")
    run(c, pid, fid, "listen")
    assert len(said) == 2 and film()["narration"] == song


def test_a_story_without_music_gets_some_behind_its_shots(core, monkeypatch):
    c, pid, song = core
    monkeypatch.setattr(shots, "chat", lambda *a, **k: json.dumps({"shots": [{"title": "a", "seconds": 4, "prompt": "x"}]}))
    monkeypatch.setattr("forgehub_core.audio.programs.Programs.exe", lambda self, k: "x")
    made = []
    state = c.app.state
    monkeypatch.setattr(state, "score", lambda pid, rid, body, needs: made.append((rid, body, needs)) or api_films.Job(kind="ace", title="m", command=["cmd"], env={}, output="", params={}, meta={"project": pid}), raising=False)
    monkeypatch.setattr("forgehub_core.render_jobs.Renderer.route_jobs", lambda self, pid, body: [api_films.Job(kind="tela", title="s", command=["cmd"], env={}, output="", params={}, meta={"project": pid, "shot": "s1", "scores": ""})])
    monkeypatch.setattr("forgehub_core.jobs.JobQueue.submit", lambda self, j: j)
    fid = op(c, pid, "add_film", kind="story", idea="末班车", score={"model": "m"}, settings={"checkpoint": "x"})
    op(c, pid, "update_film", id=fid, route=c.get(f"/api/projects/{pid}").json()["routes"][0]["id"])
    assert run(c, pid, fid, "render").json()["count"] == 2 and made[0][1] == {"params": {"model": "m"}, "volume": .35} and made[0][2] == ["s1"]
    op(c, pid, "update_film", id=fid, song=song)                                   # it has music
    assert run(c, pid, fid, "render").json()["count"] == 1


def test_known_words_are_lined_up_and_not_guessed(core, monkeypatch):
    c, pid, song = core
    asked, sure = [], [.9, .1]

    def read(run, s, task, src, out, **k):
        asked.append(task)
        if task == "align":
            assert Path(k["text"]).read_text(encoding="utf-8").splitlines() == ["雪落下", "灯亮了"]
            return {"sure": sure, "lines": [], "language": k["lang"], "words": [{"word": "雪落", "start": 5, "end": 6}, {"word": "下", "start": 6, "end": 7}]}
        return {"words": [], "lines": [], "language": "zh"} if task == "listen" else {"beats": [], "bpm": 90, "rms": [0, 1] * 50, "hop": .1}
    monkeypatch.setattr(api_films.local, "read", read)
    fid = op(c, pid, "add_film", kind="mood", song=song, lyrics="雪落下\n灯亮了")
    film = lambda: c.get(f"/api/projects/{pid}").json()["films"][0]["timing"]      # noqa: E731
    run(c, pid, fid, "listen")
    assert film()["method"] == "text" and film()["lines"][0]["start"] == 5 and "listen" not in asked
    sure[0] = .1                                                                    # these words are not in it
    op(c, pid, "update_film", id=fid, lyrics="雪落下\n灯亮了\n")
    run(c, pid, fid, "listen")
    assert "listen" in asked and film()["method"] == "level"


def test_a_long_film_is_written_in_parts_with_one_style_and_its_places(monkeypatch):
    asked = []

    def chat(system, text, **k):
        asked.append(text)
        n = len(re.findall(r"^\d+\. ", text, re.M)) or 3
        return json.dumps({"style": f"s{len(asked)}", "places": [{"id": "A", "text": "a room"}, *([{"id": "B", "text": "a hill"}] if len(asked) > 1 else [])],
                           "shots": [{"n": i, "place": "B" if len(asked) > 1 else "A", "join": "cut", "seconds": 5, "prompt": f"p{i}"} for i in range(1, n + 1)]})
    monkeypatch.setattr(shots, "chat", chat)
    segs = [{"frames": 96, "section": "", "lines": [], "start": i * 4} for i in range(130)]
    got = shots.write("told", idea="x", segments=segs, cast=[], refs=0, lo=2, hi=6, seconds=0)
    assert len(asked) == 3 and [s["start"] for s in got["shots"]] == [i * 4 for i in range(130)]
    assert got["style"] == "s1" and [p["id"] for p in got["places"]] == ["A", "B"] and got["shots"][-1]["place"] == "B" and "A = a room" in asked[1]
    asked.clear()
    got = shots.write("story", idea="他走了很远的路。\n" * 900, segments=[], cast=[], refs=0, lo=2, hi=6, seconds=300)
    assert len(asked) >= 2 and len(got["shots"]) == 3 * len(asked)
    assert abs(sum(float(re.search(r"about ([0-9.]+) seconds", x)[1]) for x in asked) - 300) < 2


def test_a_film_goes_on_in_the_style_of_its_characters(monkeypatch):
    told = []
    answer = {"style": "s", "places": [{"id": "A", "text": "a room"}], "shots": [{"n": 1, "place": "A", "join": "cut", "prompt": "p"}]}
    monkeypatch.setattr(shots, "chat", lambda system, text, **k: told.append(text) or json.dumps(answer))
    segs = [{"frames": 48, "section": "", "lines": []}]
    cast = [{"name": "a", "style": "hand-painted 2D."}, {"name": "b", "style": "hand-painted 2D"}, {"name": "c"}]
    for who in (cast, cast[2:]):
        shots.write("mood", idea="x", segments=segs, cast=who, refs=0, lo=2, hi=5, seconds=0)
    assert told[0].count("hand-painted 2D") == 1 and "style" not in told[1]


def test_music_without_a_voice_is_not_listened_to(core, monkeypatch):
    c, pid, song = core
    voice = [.002]

    def read(run, s, task, src, out, **k):
        if task == "listen":
            return {"words": [{"word": "Thank you.", "start": 1, "end": 2}], "lines": [{"text": "Thank you.", "start": 1, "end": 2}], "language": "en"}
        return {"beats": [1, 2], "bpm": 90, "rms": (voice if Path(src).name.startswith("sound_") else [.25]) * 50, "hop": .1}
    monkeypatch.setattr(api_films.local, "read", read)
    monkeypatch.setattr(api_films.local, "heard", lambda run, ff, src, tmp: contextlib.nullcontext(src))
    fid = op(c, pid, "add_film", kind="mood", song=song)
    film = lambda: c.get(f"/api/projects/{pid}").json()["films"][0]["timing"]      # noqa: E731
    run(c, pid, fid, "listen")
    assert film()["lines"] == [] and film()["beats"] == [1, 2]
    voice[0] = .2
    op(c, pid, "update_film", id=fid, idea="x")
    run(c, pid, fid, "listen")
    assert [x["text"] for x in film()["lines"]] == ["Thank you."]


def test_a_line_that_was_not_heard_is_not_cut_inside():
    line = lambda t, a, b, heard: {"section": "", "text": t, "start": a, "end": b, "heard": heard, "words": [{"start": a + i * (b - a) / 4, "end": a + (i + 1) * (b - a) / 4} for i in range(4)]}      # noqa: E731
    assert T.cut_cost(5, [line("abcd", 3, 7, 0)]) > T.cut_cost(5, [line("abcd", 3, 7, 1)])


def test_a_film_that_broke_off_keeps_its_shots(core, monkeypatch):
    c, pid, song = core
    asked = []
    monkeypatch.setattr(shots, "chat", lambda *a, **k: asked.append(1) or json.dumps({"shots": [{"title": "a", "seconds": 4, "prompt": "x"}]}))
    monkeypatch.setattr("forgehub_core.render_jobs.Renderer.route_jobs", lambda self, pid, body: [])
    fid = op(c, pid, "add_film", kind="story", idea="末班车", settings={"checkpoint": "x"})
    state = lambda: c.get(f"/api/projects/{pid}").json()      # noqa: E731
    run(c, pid, fid, "listen", "direct", "render")
    first = list(state()["films"][0]["cards"])
    op(c, pid, "update_shot", id=first[0], params={"prompt": "my own words"})
    assert run(c, pid, fid, "listen", "direct", "render").json()["count"] == 0
    assert len(asked) == 1 and state()["shots"][first[0]]["params"]["prompt"] == "my own words"
    op(c, pid, "update_film", id=fid, idea="首班车")                                 # another story: other shots
    run(c, pid, fid, "listen", "direct", "render")
    assert len(asked) == 2 and list(state()["films"][0]["cards"]) != first
    run(c, pid, fid, "direct")                                                      # asked for by itself: always
    assert len(asked) == 3
