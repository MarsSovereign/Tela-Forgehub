from types import SimpleNamespace as N

from forgehub_core.pace import Pace, like


def job(took=0, status="done", **p):
    return N(kind="tela", meta={}, light=False, status=status, started=100, finished=100 + took, params={"checkpoint": "a/m.safetensors", "aspect": "custom", "size": "640x320", "seconds": 5, "steps": 4, **p})


def test_time_goes_by_jobs_like_it_on_this_pc(tmp_path):
    pace = Pace(tmp_path / "pace.json")
    assert pace.expect(job()) == 0
    for took in (60, 62, 300, 61, 59):                     # one was slow for another reason
        pace.note(job(took))
    pace.note(job(900, "failed"))
    pace.note(job(20, seconds=0, megapixels="4mp", aspect="16:9"))
    again = Pace(tmp_path / "pace.json")
    assert again.expect(job()) == 61 and again.expect(job(seconds=10)) == round(61 * 1.7, 1)
    assert again.expect(job(checkpoint="other.safetensors")) == 0
    assert again.expect(job(seconds=0, megapixels="4mp", aspect="16:9")) == 20


def test_every_sort_of_job_has_a_size():
    assert like(N(kind="ace", meta={}, params={"duration": 30}))[1] == 30
    assert like(N(kind="voice", meta={}, params={})) == ("voice|", 1.0)
    assert like(job(aspect="16:9", megapixels="0.98", size=""))[1] > 0
