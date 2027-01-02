"""The joints that travel inside a grey body video."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from forgehub_core.scripts import figure as G


def frames(n, gone=(), people=1):
    def one(t, k):
        x = np.zeros((70, 3), np.float32)
        x[:, 0], x[:, 1] = t * .01 + k, np.arange(70) * .02
        return {"pred_keypoints_3d": x, "pred_cam_t": np.array([0, 0, 3.0])}
    there = np.array([[t not in gone or k > 0 for t in range(n)] for k in range(people)])
    return [[one(t, k) for k in range(people) if there[k, t]] for t in range(n)], there


def test_moments_without_somebody_are_bridged():
    got = G.people(*frames(20, gone=(8, 9, 10)))[0]
    assert got.shape == (20, len(G.POINTS), 3) and np.allclose(got[:, 0, 0], np.arange(20) * .01)
    assert G.people(*frames(40, gone=range(4, 40)))[0] is None
    two = G.people(*frames(20, gone=(3,), people=2))                      # who stands where in the list changes when one is gone
    assert np.allclose(two[1][:, 0, 0], np.arange(20) * .01 + 1)


def test_somebody_who_was_found_twice_is_one():
    m = np.zeros((4, 12, 20, 40), bool)
    for t in range(12):
        m[0, t, 5:15, 2 + 2 * t:8 + 2 * t] = True                    # goes to the right
        m[1, t, 5:15, 26 - 2 * t:32 - 2 * t] = True                  # and the other way: they pass in front of each other
        m[2, t, 6:14, 27 - 2 * t:32 - 2 * t] = True                  # the second once more
    assert G.apart(m) == [0, 1, 3] and G.apart(m[:2]) == [0, 1]          # nobody at all is not the same as somebody


def test_what_goes_in_comes_out():
    who = G.people(*frames(30, people=2))
    d = G.unpack(G.pack([who[0], None, who[1]], ["red", "blue", "green"], 24))
    assert d["fps"] == 24 and [(p["n"], p["color"], p["frames"]) for p in d["people"]] == [(0, "red", 30), (2, "green", 30)]
    x = np.array(d["people"][1]["at"]).reshape(30, -1, 3)
    assert abs(d["people"][1]["start"][0] - d["people"][0]["start"][0] - 1) < .01 and d["people"][0]["start"][2] == 3      # who stands where
    assert abs((x[29, 0, 0] - x[0, 0, 0]) - 290) <= 1 and G.pack([None], [], 24) == ""
    for bad in ("", "a film", G.MARK, G.MARK + "{}|", G.pack(who, [], 24)[:-40], G.MARK + "[1]|eJwDAAAAAAE="):
        assert G.unpack(bad) is None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_a_minute_of_four_people_fits_into_the_file(tmp_path):
    rng = np.random.default_rng(1)
    text = G.pack([np.cumsum(rng.normal(0, .01, (1440, len(G.POINTS), 3)), 0).astype(np.float32) for _ in range(4)], list("abcd"), 24)
    note, out, moved = tmp_path / "n.txt", tmp_path / "o.mp4", tmp_path / "m.mp4"
    note.write_text(G.as_metadata(text), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=s=64x64:r=24:d=1", "-f", "ffmetadata", "-i", str(note), "-map_metadata", "1", "-movflags", "+faststart", str(out)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-c", "copy", str(moved)], check=True)
    for f in (out, moved):                                  # also after it was copied by another program
        got = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment", "-of", "json", str(f)], capture_output=True, text=True, encoding="utf-8").stdout)["format"]["tags"]["comment"]
        assert got == text and len(G.unpack(got)["people"]) == 4
