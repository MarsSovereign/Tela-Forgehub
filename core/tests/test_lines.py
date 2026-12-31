"""Versions branch, shots stand in a row: see lines.py."""
import random

import pytest

from forgehub_core import lines as LN
from forgehub_core import routes as R
from forgehub_core.projects import ProjectError, ProjectStore


class Desk:
    """A project with a shorthand: a version is made the way a render makes one, from what is on show."""
    def __init__(self, tmp_path, n=3):
        self.store = ProjectStore(tmp_path)
        self.pid = self.store.create("p").id
        self.p = self.store.get(self.pid)
        self.ids = [self.op("add_shot", params={"prompt": f"text {i}"}) for i in range(n)]

    def op(self, what, **a):
        return self.store.apply(self.pid, what, a)

    @property
    def r(self):
        return self.p.route(self.p.data["current_route"])

    def order(self):
        """What a render keeps from the moment it is asked for."""
        def of(sid):
            i = self.r["ids"].index(sid)
            near = [{k: x[k] for k in ("shot", "take", "dir", "at", "ctx")} for x in R.neighbours(self.p.data, self.r, i)]
            assert all(x["take"] for x in near), "a neighbour has no version"
            k = R.beside(self.p.data, self.r, i, -1)
            b = R.take_of(self.p.data, self.r, self.r["ids"][k]) if k is not None else None
            return {"shot": sid, "live": self.p.shot(sid).get("picks", 0), "take": {
                "file": "x.mp4", "kind": "video", "frames": 124, "srcs": near, "snap": LN.settings_now(self.p.data, self.r, sid),
                "sig": R.signature(R.params_of(self.p.data, self.r, sid)), **({"after": {"shot": self.r["ids"][k], "take": R.src_name(b) if b else ""}} if k is not None else {})}}
        return of

    def make(self, sid, prompt=None, head=None, tail=None):
        if prompt:
            self.op("update_shot", id=sid, params={"prompt": prompt})
        if head is not None or tail is not None:
            self.op("set_join", route=self.r["id"], shot=sid, **({"head": head} if head is not None else {}), **({"tail": tail} if tail is not None else {}))
        return self.op("add_take", **self.order()(sid))

    def pick(self, sid, tid):
        return self.op("pick_take", shot=sid, take=tid)

    def on(self):
        return [(R.take_of(self.p.data, self.r, s) or {}).get("id") for s in self.r["ids"]]

    def text(self, sid):
        return self.p.shot(sid)["params"]["prompt"]

    def states(self):
        return list(R.states(self.p.data, self.r).values())

    def head(self, sid):
        return (R.look(self.r, sid).get("join") or {}).get("head")


@pytest.fixture
def d(tmp_path):
    return Desk(tmp_path)


def test_a_version_brings_its_text_settings_and_seam(d):
    a, b, _ = d.ids
    a1 = d.make(a)
    b1 = d.make(b, "she smiles", head=22)
    b2 = d.make(b, "she looks at the stars", head=0)
    assert d.on() == [a1, b2, None] and d.states()[:2] == ["ok", "ok"]
    d.pick(b, b1)
    assert d.text(b) == "she smiles" and d.head(b) == 22 and d.states()[:2] == ["ok", "ok"]
    d.pick(b, b2)
    assert d.text(b) == "she looks at the stars" and d.head(b) == 0


def test_versions_from_before_settings_were_kept(d):
    a, b, _ = d.ids
    a1 = d.make(a)
    old = lambda text, srcs: d.op("add_take", shot=b, take={"file": "x.mp4", "kind": "video", "frames": 124, "params": {"prompt": text, "seconds": 5}, "srcs": srcs})     # noqa: E731
    b1 = old("one", [{"shot": a, "take": a1, "dir": "prev", "at": 124, "ctx": 22}])
    old("two", [])
    d.pick(b, b1)
    assert d.text(b) == "one" and d.head(b) == 22


def test_what_was_typed_without_a_render_waits_on_its_version(d):
    a = d.ids[0]
    a1 = d.make(a, "one")
    a2 = d.make(a, "two")
    d.op("update_shot", id=a, params={"prompt": "two, better"})
    d.pick(a, a1)
    assert d.text(a) == "one"
    d.pick(a, a2)
    assert d.text(a) == "two, better"
    d.store.undo(d.pid)
    assert d.text(a) == "one" and d.on()[0] == a1


def test_two_stories_each_with_their_own_ending(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, "north", head=22), d.make(c, "snow", head=22)
    b2 = d.make(b, "south")
    assert d.on() == [a1, b2, None] and d.states() == ["ok", "ok", "none"]          # the snow belongs to the way north
    c2 = d.make(c, "beach", head=22)
    assert d.on() == [a1, b2, c2]
    d.pick(b, b1)
    assert d.on() == [a1, b1, c1] and [d.text(b), d.text(c)] == ["north", "snow"]
    d.pick(c, c2)                                                                   # the end brings the way to it along
    assert d.on() == [a1, b2, c2] and [d.text(b), d.text(c)] == ["south", "beach"]
    assert d.states() == ["ok"] * 3


def test_a_cut_stays_and_comes_back_as_it_was(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, "b one"), d.make(c, "c one")
    b2 = d.make(b, "b two")
    assert d.on() == [a1, b2, c1]                                                    # a shot that only cuts does not mind
    c2 = d.make(c, "c two")
    d.pick(b, b1)
    assert d.on() == [a1, b1, c1]                                                    # as it was with that one
    d.pick(b, b2)
    assert d.on() == [a1, b2, c2]
    d.pick(c, c1)
    assert d.on() == [a1, b2, c1]                                                    # a cut never moves what is before it


def test_an_empty_place_keeps_what_is_typed_there(d):
    a, b, c = d.ids
    d.make(a), d.make(b, "north", head=22), d.make(c, "snow", head=22)
    b1 = d.on()[1]
    b2 = d.make(b, "south")
    d.op("update_shot", id=c, params={"prompt": "beach, not rendered yet"})
    d.pick(b, b1)
    assert d.text(c) == "snow"
    d.pick(b, b2)
    assert d.on()[2] is None and d.text(c) == "beach, not rendered yet"


def test_a_shot_put_in_between_is_on_one_line_only(d):
    a, b, c = d.ids
    a1, b1 = d.make(a), d.make(b, head=22)
    a2 = d.make(a)
    b2 = d.make(b, head=22)
    n = d.op("add_shot", after=a, like=a, join={"head": 22, "tail": 22}, params={"prompt": "between"})
    assert [d.p.shot(x)["name"] for x in d.r["ids"]] == ["镜头 1", "镜头 2", "镜头 3", "镜头 4"] and d.r["ids"][1] == n
    n1 = d.make(n)
    assert d.on() == [a2, n1, b2, None] and d.states()[:3] == ["ok"] * 3
    js = R.joins(d.p.data, d.r)
    assert (js[1]["head_of"], js[1]["tail_of"], js[2]["head"]) == (0, 2, 0)
    d.pick(b, b1)
    assert d.on() == [a1, None, b1, None] and d.states()[:3] == ["ok", "skip", "ok"]
    js = R.joins(d.p.data, d.r)
    assert js[2]["head"] == 22 and js[2]["head_of"] == 0                             # it goes straight on from the first
    d.pick(n, n1)
    assert d.on() == [a2, n1, b2, None] and d.states()[:3] == ["ok"] * 3


def test_a_middle_made_again_keeps_what_follows(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, head=22), d.make(c, head=22)
    b2 = d.make(b, "again", tail=22)
    assert d.on() == [a1, b2, c1] and d.states() == ["ok"] * 3 and d.head(c) == 0
    d.pick(b, b1)
    assert d.on() == [a1, b1, c1] and d.states() == ["ok"] * 3 and d.head(c) == 22
    d.pick(b, b2)
    assert d.on() == [a1, b2, c1] and d.states() == ["ok"] * 3


def test_on_from_the_middle_leaves_the_whole_one_alone(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, head=22), d.make(c, head=22)
    cut = d.op("cut_take", shot=b, take=b1, at=3.0)
    assert d.on() == [a1, cut, None] and R.span_of(d.r, b, R.take_of(d.p.data, d.r, b)) == (0, 72)
    c2 = d.make(c, "another end", head=22)
    assert R.take_of(d.p.data, d.r, c)["srcs"][0]["at"] == 72 and d.states() == ["ok"] * 3
    d.pick(c, c1)
    assert d.on() == [a1, b1, c1] and R.span_of(d.r, b, R.take_of(d.p.data, d.r, b)) == (0, 124)
    d.pick(c, c2)
    assert d.on() == [a1, cut, c2]
    with pytest.raises(ProjectError):
        d.op("cut_take", shot=b, take=b1, at=9)


def test_two_versions_put_together_by_hand(d):
    a, b, c = d.ids
    a1, b1 = d.make(a), d.make(b, head=22)
    a2 = d.make(a)
    d.op("link_takes", first=a, first_take=a2, second=b, second_take=b1)
    assert d.on() == [a2, b1, None] and d.head(b) == 0 and d.states()[:2] == ["ok", "ok"]
    d.pick(a, a1)
    assert d.on()[:2] == [a1, b1] and d.head(b) == 22
    d.pick(a, a2)
    assert d.on()[:2] == [a2, b1] and d.head(b) == 0
    c1 = d.make(c)
    d.op("link_takes", first=a, first_take=a1, second=c, second_take=c1)             # what is between them is left out
    assert d.on() == [a1, None, c1] and d.states() == ["ok", "skip", "ok"]
    with pytest.raises(ProjectError):
        d.op("link_takes", first=c, first_take=c1, second=a, second_take=a1)


def test_a_shot_left_out_and_taken_in_again(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, head=22), d.make(c)
    d.op("leave_out", shot=b)
    assert d.on() == [a1, None, c1] and d.states()[1] == "skip"
    d.op("leave_out", shot=b, on=False)
    assert d.on() == [a1, b1, c1]


def test_deleted_versions(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, "north", head=22), d.make(c, head=22)
    b2 = d.make(b, "south")
    d.op("delete_take", shot=b, id=b2)
    assert d.on() == [a1, b1, c1] and d.text(b) == "north"                           # the one before it is back, and what went on from it
    d.op("delete_take", shot=b, id=b1)
    assert d.on() == [a1, None, None] and "empty" not in R.look(d.r, b)
    d.op("restore", kind="take", id=b1)
    assert d.on()[:2] == [a1, b1]
    d.op("delete_take", shot=a, id=a1, cascade=True)
    assert d.on() == [None] * 3 and not any(d.p.shot(x)["takes"] for x in d.ids)


def test_a_render_that_comes_back_to_another_line(d):
    a, b, c = d.ids
    a1, b1 = d.make(a), d.make(b, "north", head=22)
    b2 = d.make(b, "south")
    d.op("set_join", route=d.r["id"], shot=c, head=22)
    asked = d.order()(c)                                                             # goes on from the way south
    d.pick(b, b1)
    c1 = d.op("add_take", **asked)
    assert d.on() == [a1, b1, None]                                                  # not shown where it does not belong
    d.pick(b, b2)
    assert d.on() == [a1, b2, c1]


def test_typing_on_while_a_render_runs(d):
    a = d.ids[0]
    a1 = d.make(a, "one")
    d.op("update_shot", id=a, params={"prompt": "two"})
    asked = d.order()(a)
    d.op("update_shot", id=a, params={"prompt": "two and a half"})
    a2 = d.op("add_take", **asked)
    assert d.on()[0] == a2 and d.text(a) == "two and a half" and d.states()[0] == "changed"
    d.pick(a, a1)
    assert d.text(a) == "one"
    asked["take"]["snap"]["params"]["prompt"] = "three"                               # another version was picked meanwhile: this one brings its own text
    d.op("add_take", **asked)
    assert d.text(a) == "three"


def test_a_named_shot_keeps_its_name(d):
    a, b, _ = d.ids
    d.op("update_shot", id=b, name="开场")
    d.op("add_shot", before=a)
    assert [d.p.shot(x)["name"] for x in d.r["ids"]] == ["镜头 1", "镜头 2", "开场", "镜头 4"]
    d.op("update_route", id=d.r["id"], ids=[b, *[x for x in d.r["ids"] if x != b]])
    assert [d.p.shot(x)["name"] for x in d.r["ids"]] == ["开场", "镜头 2", "镜头 3", "镜头 4"]


@pytest.mark.parametrize("seed", range(40))
def test_whatever_is_done_the_versions_on_show_go_together(tmp_path, seed):
    rnd = random.Random(seed)
    d = Desk(tmp_path, 4)
    for step in range(70):
        sid = rnd.choice(d.r["ids"])
        s = d.p.shot(sid)
        what = rnd.random()
        if what < .42:
            i = d.r["ids"].index(sid)
            head, tail = rnd.choice([0, 22]), rnd.choice([0, 0, 0, 22])
            if i == 0:
                head = 0
            d.op("set_join", route=d.r["id"], shot=sid, head=head, tail=tail)
            if all(x["take"] for x in R.neighbours(d.p.data, d.r, i)):
                t = d.op("add_take", **d.order()(sid))
                assert R.take_of(d.p.data, d.r, sid)["id"] == t
        elif what < .8 and s["takes"]:
            t = rnd.choice(s["takes"])["id"]
            there = {k["id"] for y in d.p.data["shots"].values() for k in y["takes"]}
            whole = all(q["take"] in there for k in LN.shown(d.p.data, d.r).values() if k for q in k["srcs"])      # nothing on show whose source was deleted
            before, texts = d.on(), [d.text(x) for x in d.r["ids"]]
            now = R.take_of(d.p.data, d.r, sid)
            d.pick(sid, t)
            assert R.take_of(d.p.data, d.r, sid)["id"] == t
            if now and rnd.random() < .5:
                i = d.r["ids"].index(sid)
                d.pick(sid, now["id"])                                               # there and back again
                assert d.on()[i:] == before[i:] or not whole or d.on()[:i] != before[:i], (seed, step, before, d.on())
                assert [d.text(x) for x in d.r["ids"]][i:] == texts[i:] or not whole or d.on()[:i] != before[:i], (seed, step)
        elif what < .85 and s["takes"]:
            d.op("delete_take", shot=sid, id=rnd.choice(s["takes"])["id"], cascade=rnd.random() < .3)
        elif what < .9:
            d.op("update_shot", id=sid, params={"prompt": f"typed {step}"})
        elif what < .93 and len(d.r["ids"]) < 7:
            d.op("add_shot", after=sid, params={"prompt": f"new {step}"})
        elif what < .96 and s["takes"] and R.take_of(d.p.data, d.r, sid) and R.span_of(d.r, sid, R.take_of(d.p.data, d.r, sid))[1] > 40:
            d.op("cut_take", shot=sid, take=R.take_of(d.p.data, d.r, sid)["id"], at=1.5)
        elif what < .98:
            d.op("leave_out", shot=sid, on=rnd.random() < .5)
        now, there = LN.shown(d.p.data, d.r), {k["id"] for y in d.p.data["shots"].values() for k in y["takes"]}
        for x, t in now.items():
            if t and all(q["take"] in there for q in t["srcs"]):                      # one whose source was deleted is still shown when it is picked
                assert LN.fits(x, t, now), (seed, step, x)
        R.states(d.p.data, d.r)
        R.render_order(R.joins(d.p.data, d.r))


def test_a_shot_put_in_for_one_line_does_not_open_a_gap_in_the_others(d):
    a, b, c = d.ids
    a1, b1, c1 = d.make(a), d.make(b, head=22), d.make(c, head=22)
    b2 = d.make(b, "south")
    n = d.op("add_shot", after=b, like=b, join={"head": 22}, params={"prompt": "between"})
    d.pick(b, b1)
    assert d.on() == [a1, b1, None, c1] and d.states() == ["ok", "ok", "skip", "ok"]
    assert R.joins(d.p.data, d.r)[3]["head_of"] == 1
    d.pick(b, b2)
    assert d.states()[2] == "none" and d.text(n) == "between"                        # here it is still to be made
    n1 = d.make(n)
    d.pick(b, b1)
    assert d.on() == [a1, b1, None, c1] and d.states()[2] == "skip"
    d.pick(n, n1)
    assert d.on()[:3] == [a1, b2, n1]
