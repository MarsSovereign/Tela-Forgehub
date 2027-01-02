"""Face motion: a shot that follows the head of a performance."""
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from forgehub_core import api_face_motion as A, routes as R
from forgehub_core.app import create_app
from forgehub_core.engines.compile_video import Ctx, compile_video, missing_inputs
from forgehub_core.engines.continuity import Hold
from forgehub_core.engines.face_motion import fit, held
from forgehub_core.engines.params import VideoParams

FACE = {"mesh": "head.mp4", "seconds": 4, "lora": "face_motion_384p.safetensors", "strength": 1.2}
CTX = Ctx(tela_exe="tela", resolve=lambda kind, name: "", probe=lambda f: {"nb_frames": 96, "fps": 24})


def shot(**more):
    return VideoParams(**{"checkpoint": "m", "prompt": "x", "video_submode": "multiref", "ref_items": ["a.png:match"], "face_motion": FACE, "seconds": 5, "spark_mode": "off", **more})


def after(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def test_the_head_guides_the_shot_and_brings_its_lora(tmp_path):
    p, pre, temp = fit(shot(), "ffmpeg", tmp_path, "1344x768", 124, {"nb_frames": 96, "fps": 24})
    assert held(96) == 90 and p.face_motion["frames"] == 90 and temp == [p.face_motion["mesh"]]
    assert "pad=1344:768" in " ".join(pre[0]) and "90" in pre[0]                       # black at the sides, not cropped
    cmd = compile_video(p, CTX, "o.mp4").cmd
    assert after(cmd, "--extend") == [f"{temp[0]}:90:at=0:soft:no-audio"]
    assert after(cmd, "--lora") == ["face_motion_384p.safetensors:1.2"] and after(cmd, "--ref") == ["a.png:match"]


def test_it_starts_after_the_frames_taken_from_the_shot_before():
    hold = Hold(canvas="c.mp4", mask="m.mp4", audio="generate", total=141, begin=22)
    assert after(compile_video(shot(), CTX, "o.mp4", hold=hold).cmd, "--extend") == ["head.mp4:at=22:soft:no-audio"]


def test_other_ways_of_rendering_leave_it_alone():
    cmd = compile_video(shot(video_submode="standard", ref_items=[]), CTX, "o.mp4").cmd
    assert not after(cmd, "--extend") and after(cmd, "--lora") == ["none"]
    assert R.mode_of({"face_motion": FACE}) == "multiref" and R.mode_of({"face_motion": {}}) == "standard"
    assert "ref_items" not in missing_inputs(shot(ref_items=[]))


def test_what_pip_is_asked_for():
    gpu, cpu = A.packages(True, "auto"), A.packages(False, "hf_mirror")
    assert "torch==2.14.1+cu130" in gpu[0] and gpu[0][1].startswith("https://pypi.org")
    assert "torch==2.14.1" in cpu[0] and "tsinghua" in cpu[0][1] and "--extra-index-url" not in cpu[0]


FAKE = """import json,sys,shutil,os
a=json.load(open(sys.argv[1],encoding='utf-8'))
print('P 0.5 tracking')
if a['do']=='people': open(a['out'],'w').write('[{"score":1,"shape":[[[0,0],[1,0],[1,1]]]}]'); sys.exit()
if a['do']=='cut': open(a['out'],'wb').write(b'x'); sys.exit()
assert a['frames']==36
if a['scale']==2: print('E face_none'); sys.exit(3)
os.makedirs(a['work'],exist_ok=True)
json.dump(a,open(a['work']+'/asked.json','w'))
for k in ('mesh','over'): shutil.copy(a['src'],a[k])
"""


@pytest.fixture
def desk(tmp_path, monkeypatch):
    app = create_app(tmp_path / "data", "t")
    with TestClient(app, headers={"x-forgehub-token": "t"}) as c:
        c.put("/api/settings", json={"model_roots": [str(tmp_path / "models")]})
        pid = c.post("/api/projects", json={"name": "p"}).json()["id"]
        clip = tmp_path / "act.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=128x96:r=24:d=2", "-pix_fmt", "yuv420p", str(clip)], check=True)
        yield c, pid, clip, tmp_path, monkeypatch


def wait(c, jid):
    for _ in range(200):
        j = next(x for x in c.get("/api/jobs").json() if x["id"] == jid)
        if j["status"] in ("done", "failed", "canceled"):
            return j
        time.sleep(.05)
    raise AssertionError("still running")


def test_extract_then_import(desk):
    c, pid, clip, tmp, mp = desk
    ask = {"file": str(clip), "start": .5, "seconds": 9, "look": "per_person", "scale": 1}
    r = c.post(f"/api/projects/{pid}/face/extract", json=ask)
    assert r.status_code == 409 and r.json()["detail"] == "face_parts"
    was = c.get("/api/face").json()
    assert not was["libraries"] and not was["models"] and not was["job"] and not any(x["here"] for x in was["parts"].values())

    site = tmp / "data" / "tools" / "face" / "site"
    site.mkdir(parents=True)
    (site / "forgehub.json").write_text('{"kind": "cpu"}')
    for f in A.WEIGHTS:
        w = tmp / "models" / "gnm_v4" / f
        w.parent.mkdir(parents=True, exist_ok=True)
        w.write_bytes(b"x")
    fake = tmp / "worker.py"
    fake.write_text(FAKE)
    mp.setattr(A, "WORKER", fake)
    j = wait(c, c.post(f"/api/projects/{pid}/face/extract", json=ask).json()["job"]["id"])
    assert j["status"] == "done", j["error"]
    made = j["meta"]["result"]
    assert c.get("/media", params={"path": made["over"], "token": "t"}).status_code == 200
    again = c.post(f"/api/projects/{pid}/face/extract", json=ask).json()               # made before: at once
    assert again["job"] is None and again["result"] == made
    a = c.post(f"/api/projects/{pid}/face/import", json={"mesh": made["mesh"], "name": "act", "made": {"src": "act.mp4", "scale": 1}}).json()
    assert a["label"] == "face" and a["params"]["face"] == {"src": "act.mp4", "scale": 1}
    assert c.post(f"/api/projects/{pid}/face/import", json={"mesh": str(clip)}).status_code == 400      # nothing from elsewhere
    bad = wait(c, c.post(f"/api/projects/{pid}/face/extract", json={**ask, "scale": 2}).json()["job"]["id"])
    assert bad["status"] == "failed" and bad["error"] == "face_none"
    assert not any(h["id"] == j["id"] for h in c.get("/api/history").json())
    # ---- people picked by hand, their bodies, a picture without its background
    P, picks = f"/api/projects/{pid}/face", [{"who": 1, "at": .5, "shape": [[[0, 0], [1, 0], [1, 1]]]}]
    more = {**ask, "who": "P", "picks": picks, "body": "gnm", "guide": "video", "look": "photo"}
    assert c.post(f"{P}/extract", json={**more, "picks": []}).json()["detail"] == "face_pick"
    assert c.post(f"{P}/extract", json=more).status_code == 409                                       # the models for that are not there
    for x in A.PARTS.values():
        f = tmp / "models" / "somewhere" / x[0][0]
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"x")
    assert all(x["here"] for x in c.get("/api/face").json()["parts"].values())
    j = wait(c, c.post(f"{P}/extract", json=more).json()["job"]["id"])
    assert j["status"] == "done", j["error"]
    import json
    from pathlib import Path
    asked = json.loads((Path(j["meta"]["result"]["mesh"]).parent / "asked.json").read_text())
    assert asked["picks"][0]["who"] == 0 and asked["look"] == "per_person" and all(asked[k].endswith("s") or asked[k].endswith("z") for k in ("sam", "sam3d", "gnm_body"))
    told = []
    mp.setattr(c.app.state.queue, "on_finished", lambda status, waiting: told.append(status))
    found = wait(c, c.post(f"{P}/people", json={"file": str(clip), "at": 1}).json()["job"]["id"])["meta"]["result"]
    for _ in range(100):                                       # the job is done a moment before that is told
        if told:
            break
        time.sleep(.02)
    assert told == [""]                                                                                # no notice, and no switching off after it
    assert len(found["people"]) == 1 and found["at"] == 1 and c.post(f"{P}/people", json={"file": str(clip), "at": 1}).json()["result"] == found
    cut = wait(c, c.post(f"{P}/cutout", json={"file": str(clip), "back": "white"}).json()["job"]["id"])["meta"]["result"]
    assert c.post(f"{P}/import", json={"picture": cut["file"], "name": "ref"}).json()["kind"] == "image"
    assert c.post(f"{P}/extract", json={**ask, "shape": "photo"}).json()["detail"] == "face_photos"


def test_over_the_real_picture_it_fills_the_frame(tmp_path):
    _, pre, _ = fit(shot(face_motion={**FACE, "guide": "video"}), "ffmpeg", tmp_path, "1344x768", 124, {"nb_frames": 96, "fps": 24})
    assert "crop=1344:768" in " ".join(pre[0]) and "pad=" not in " ".join(pre[0])


def test_the_moments_a_writer_sees():
    import numpy as np

    from forgehub_core.writer.face import moments
    still = np.zeros((100, 36, 64), np.uint8)
    still[60:] = 200
    assert moments(still)[0] == 0 and moments(still)[-1] == 99 and len(moments(still)) == 6 and moments(still[:3]) == [0, 1, 2]


def test_the_prompt_is_written_from_pictures_and_video(desk):
    c, pid, clip, tmp, mp = desk
    from forgehub_core.writer import face, llm
    asked = []

    class Answer:
        ok, status_code = True, 200

        def json(self):
            return {"choices": [{"message": {"content": "Picture 1: a man" if len(asked) == 1 else "face_motion:\nsubject_definitions:"}}]}
    mp.setattr(llm, "_llm_configured", lambda cfg: True)
    mp.setattr(face.L, "_post_chat_completion", lambda url, headers, payload, timeout: (asked.append(payload), Answer())[1])
    old = llm.use
    mp.setattr(llm, "use", lambda scene: type("U", (), {"cfg": {**old(scene).cfg, "llm_model": "m", "llm_api_base": "http://x/v1"}, "system": lambda self, a, b: a})())
    pic = tmp / "a.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=64x64", "-frames:v", "1", str(pic)], check=True)
    r = c.post(f"/api/projects/{pid}/face/write", json={"file": str(clip), "start": 0, "seconds": 2, "pictures": [str(pic)], "text": "in a park"})
    assert r.status_code == 200 and r.json()["prompt"].startswith("face_motion:"), r.text
    said = asked[1]["messages"][1]["content"]
    assert sum(x["type"] == "image_url" for x in said) == 7 and "in a park" in said[0]["text"] and "Picture 1: a man" in said[0]["text"]


def test_a_redone_moment_keeps_the_performance_of_its_version(tmp_path):
    from forgehub_core.engines.continuity import hold_redo
    info = {"nb_frames": 124, "fps": 24, "width": 512, "height": 512}
    hold = hold_redo("ffmpeg", tmp_path, str(tmp_path / "o.mp4"), src="take.mp4", info=info, a=39, b=73, strength=1, size=(512, 512))
    p, _, temp = fit(shot(), "ffmpeg", tmp_path, "512x512", hold.total - hold.begin, {"nb_frames": 124, "fps": 24})
    cmd = compile_video(p, CTX, "o.mp4", hold=hold).cmd
    assert after(cmd, "--extend") == [f"{temp[0]}:124:at=0:soft:no-audio"] and after(cmd, "--canvas") == ["take.mp4"]


def test_a_redone_moment_gets_the_light_of_before(tmp_path):
    import shutil
    import subprocess

    import numpy as np
    import pytest

    from forgehub_core.engines.seams import as_before
    ff = shutil.which("ffmpeg")
    if not ff:
        pytest.skip("no ffmpeg")
    y, x = np.mgrid[:64, :96]
    clip = np.stack([np.dstack([90 + x * .8 + 3 * np.sin(k / 4 + y / 9)] * 3) for k in range(40)])
    dark = clip.copy()
    dark[10:30] = dark[10:30] * .92 - 5

    def save(a, name):
        subprocess.run([ff, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "96x64", "-r", "24", "-i", "-", "-c:v", "libx264", "-qp", "4", "-pix_fmt", "yuv420p", str(tmp_path / name)],
                       input=np.clip(a, 0, 255).astype(np.uint8).tobytes(), check=True)

    def load(name):
        raw = subprocess.run([ff, "-v", "error", "-i", str(tmp_path / name), "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 64, 96).astype(float)
    save(clip, "a.mp4")
    save(dark, "b.mp4")
    assert as_before(ff, str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4"), str(tmp_path / "c.mp4"), 10, 30, {"width": 96, "height": 64})
    a, b, c = load("a.mp4"), load("b.mp4"), load("c.mp4")
    assert len(c) == 40 and abs((b - a)[10:30].mean()) > 8 and abs((c - a)[10:30]).mean() < 1.5 and abs((c - b)[:10]).mean() < .6 and abs((c - b)[30:]).mean() < .6
