"""Subtitles of a film."""
import shutil
import subprocess
from pathlib import Path

import pytest

from forgehub_core import captions as K
from forgehub_core import film as F

FF = shutil.which("ffmpeg")


def test_long_lines_are_broken_where_one_would_breathe():
    assert K.pieces("放心，十分钟。") == ["放心，十分钟。"]
    a, b = K.pieces("爷爷，这只鞋的底掉了，能修好吗？今天下午我要上台跳舞。")
    assert a.endswith("？") and b.startswith("今天")
    text = "This is a rather long English sentence, and nobody could read it in a single row on the screen"
    got = K.pieces(text)
    assert " ".join(x.strip() for x in got) == text and all(len(x) <= K.ROW + 1 for x in got)
    assert "".join(K.pieces("啊" * 100)) == "啊" * 100


def test_rows_never_overlap_and_can_be_read():
    got = K.rows([{"text": "好", "start": 1, "end": 1.2}, {"text": "走吧", "start": 1.5, "end": 2, "who": "A"}])
    assert got[0]["end"] == 1.5 and got[1]["end"] == 2.5 and got[1]["who"] == "A"


def scene(tmp_path):
    info = {"has_audio": True, "duration": 5}
    (tmp_path / "2.mp4").write_bytes(b"x")
    take = lambda i, **p: {"id": f"t{i}", "params": p}       # noqa: E731
    say = "@Ann (S1) says: <d>[English] Hello there my friend</d>"
    data = {"characters": [{"id": "c", "name": "Ann"}],
            "assets": [{"file": "takes/v.wav", "label": "speech", "heard": {"lines": [{"text": "One", "who": "Ann", "start": .4, "end": 1.4}, {"text": "Late", "start": 4.5, "end": 5}]}}],
            "shots": {"1": {"params": {}, "takes": [take(1, audio_mode="custom_file", audio_file="G:/p/takes/v.wav", prompt=say)]},
                      "2": {"params": {"prompt": say}, "takes": [take(2, prompt=say)]}}}
    clips = [F.Clip("1", "t1", "a", str(tmp_path / "1.mp4"), 0, 96, info), F.Clip("2", "t2", "b", str(tmp_path / "2.mp4"), 24, 96, info, {"speed": 2})]
    return data, F.Film(clips, [], (640, 352), [{"file": "x/v.wav", "start": 3, "in": .4, "out": 1.2}], 0)


def test_times_follow_the_cut(tmp_path):
    data, film = scene(tmp_path)
    c = K.Captions(data, film, absolute=lambda x: x, keep=tmp_path / "heard")
    assert [x.shot for x in c.unheard()] == ["2"]
    asked = []

    def listen(clip, lang):
        asked.append(lang)
        return {"words": [{"word": w, "start": 2 + i * .5, "end": 2.4 + i * .5} for i, w in enumerate("hello there my friend".split())]}
    got = c.lines(listen)
    assert [(x["text"], x["start"]) for x in got] == [("One", .4), ("One", 3.0), ("Hello there my friend", 4.5)]     # 4 s of the first, then (2 s - 1 s) / 2
    assert got[2]["who"] == "Ann" and asked == [""] and not c.unheard()
    c.lines(listen)
    assert asked == [""]                                                # kept


@pytest.mark.skipif(not FF, reason="no ffmpeg")
def test_lyrics_of_a_song_are_subtitles_but_no_speech(tmp_path):
    line = lambda t: {"lines": [{"text": t, "start": 1, "end": 3}]}                        # noqa: E731
    data = {"characters": [], "shots": {"a": {"params": {}, "takes": [{"id": "t", "params": {"audio_mode": "none"}}]}},
            "assets": [{"file": "m/mine.flac", "label": "song", "heard": line("my own song")}],
            "films": [{"kind": "lipsync", "song": "m/song.mp3", "narration": "", "timing": line("la la")}, {"kind": "story", "song": "m/bed.mp3", "narration": "m/told.wav", "timing": line("once upon a time")},
                      {"kind": "mood", "song": "m/none.mp3", "timing": None}]}
    clip = F.Clip("a", "t", "A", "a.mp4", 0, 480, {"fps": 24})
    tracks = [{"file": f"m/{n}", "start": 4 * i} for i, n in enumerate(("song.mp3", "told.wav", "mine.flac", "bed.mp3"))]
    film = F.Film([clip], [], (64, 36), tracks, 0)
    said = lambda **k: [x["text"] for x in K.Captions(data, film, absolute=lambda x: x, keep=tmp_path, **k).lines(None)]        # noqa: E731
    assert said() == ["once upon a time"] and said(songs=True) == ["la la", "once upon a time", "my own song"]


def test_they_are_written_into_the_picture(tmp_path):
    odd = tmp_path / "it's [a], b; c 中文"
    odd.mkdir()
    sub = odd / "x.ass"
    sub.write_text(K.ass([{"text": "Hello {you}", "who": "Ann", "start": 0, "end": 1}], 320, 180, names=True, color="#ff0000"), encoding="utf-8")
    r = subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "color=black:s=320x180:d=0.2", "-vf", K.burn_filter(str(sub)), "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True)
    assert r.returncode == 0, r.stderr
    assert max(r.stdout[0::3]) > 120 and max(r.stdout[1::3]) < 60
    assert "Ann: Hello" in Path(sub).read_text(encoding="utf-8")


def test_music_steps_back_for_the_lines():
    say = lambda a, b: {"start": a, "end": b, "text": "x"}      # noqa: E731
    got = K.duck([say(2, 3), say(4, 5), say(9.9, 12)], 0, 10)
    assert got == [[0, 1], [1.7, 1], [2, .35], [5, .35], [5.6, 1], [9.6, 1], [9.9, .35], [10, .35], [10, .35]][:len(got)]
    assert K.duck([say(0, 2)], 0, 10)[0] == [0, .35] and K.duck([], 0, 10) == [[0, 1], [10, 1]]
    times = [t for t, _ in got]
    assert times == sorted(times)


def test_a_translation_is_asked_for_once(tmp_path, monkeypatch):
    from forgehub_core.audio import voice
    asked = []
    monkeypatch.setattr(voice, "translated", lambda rows, lang, how: asked.append(lang) or [x["text"].upper() for x in rows])
    lines = [{"who": "Ann", "text": "hi", "start": 0, "end": 1}, {"who": "", "text": "yo {x}", "start": 1, "end": 2}]
    assert [x["text"] for x in K.translate(lines, "en", tmp_path)] == ["HI", "YO {X}"]
    two = K.translate(lines, "en", tmp_path, both=True)
    assert asked == ["en"] and K.translate([], "en", tmp_path) == []
    assert "Ann: hi\nHI\n" in K.srt(two, True)
    assert "yo (x)\\N{\\fs" in K.ass(two, 320, 180) and "YO (X)" in K.ass(two, 320, 180)


def test_what_is_needed_for_publishing(monkeypatch):
    from forgehub_core.writer import lyrics
    monkeypatch.setattr(lyrics, "chat", lambda *a, **k: '{"titles": ["A", " B "], "text": "t", "tags": "#x, y", "cover": "@Ann smiles"}')
    got = lyrics.write_publish([{"name": "1", "text": "a"}])
    assert got == {"titles": ["A", "B"], "text": "t", "tags": ["x", "y"], "cover": "@Ann smiles"}
    assert lyrics.publish_text(got) == "A\nB\n\nt\n\n#x #y\n"


def test_rows_go_by_their_words_and_fill():
    text = "one two three four, five six seven eight nine ten eleven twelve thirteen fourteen"
    words, at = [], 0
    for i, w in enumerate(text.split(" ")):
        words.append({"start": i * 1.0 + (5 if i > 3 else 0), "end": i * 1.0 + .8 + (5 if i > 3 else 0), "from": at, "to": at + len(w)})
        at += len(w) + 1
    r = K.rows([K.placed({"text": text, "start": 0, "end": 18.8, "words": words}, lambda t: t + 1)])
    assert len(r) > 1 and all(x["text"][w["from"]:w["to"]] in text for x in r for w in x["words"])
    second = r[1]["text"].split()[0]
    assert r[1]["start"] == words[text.split(" ").index(second)]["start"] + 1
    made = K.ass(r, 640, 360, fill=True)
    assert made.count("\\kf") == len(words) and "&H0070D2FF,&H30FFFFFF" in made and "\\kf" not in K.ass(r, 640, 360)


def test_publishing_knows_the_song_and_the_narrator(monkeypatch):
    from forgehub_core.film import heard_over
    from forgehub_core.writer import lyrics
    song = {"id": "a", "name": "船歌", "file": "takes/s.flac", "label": "music", "params": {"lyrics": "[Verse]\n船还没有靠岸"}}
    data = {"assets": [song], "films": []}
    route = {"id": "r", "sounds": [{"file": "takes/s.flac"}]}
    assert "船歌" in heard_over(data, route) and "船还没有靠岸" in heard_over(data, route) and "[Verse]" not in heard_over(data, route)
    data["films"] = [{"route": "r", "kind": "mood", "song": "takes/s.flac", "lyrics": ""}]
    song["params"] = {"lyrics": "[Instrumental]"}
    assert heard_over(data, route).endswith("which has no words.")
    data["films"] = [{"route": "r", "kind": "story", "song": "takes/s.flac", "narration_text": "那年冬天"}]
    assert heard_over(data, route) == "A narrator tells over it:\n那年冬天"
    assert heard_over(data, {"id": "x", "sounds": []}) == ""
    told = []
    monkeypatch.setattr(lyrics, "chat", lambda system, text, **k: told.append(text) or '{"titles": ["x"]}')
    lyrics.write_publish([{"name": "1", "text": "a"}], heard="A narrator")
    assert "A narrator\n\nThe film:" in told[0]
