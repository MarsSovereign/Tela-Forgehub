import { describe, expect, it } from "vitest";
import type { Project, Route, Shot, Take } from "../create/model";
import { currentTake, lay } from "../create/story";
import { comingOf, growTree, parentOf, seamOf } from "../create/versions";

let clock = 0;
const ver = (id: string, x: Partial<Take> = {}): Take => ({ id, no: 1, file: `${id}.mp4`, kind: "video", stage: "draft", parent: "", from: "", params: {}, seed: 1, size: "", seconds: 0, trim: null, created: ++clock, frames: 124, ...x });
const on = (shot: string, take: string, at = 124) => ({ srcs: [{ shot, take, dir: "prev" as const, at, ctx: 22 }] });
const shot = (id: string, active: string, takes: Take[], x: Partial<Shot> = {}): Shot => ({ id, scene: "s", name: id, params: {}, carry: false, active, takes, ...x });
const film = (shots: Shot[], x: Partial<Project> = {}, r: Partial<Route> = {}): [Project, Route] => {
  const route: Route = { id: "r", name: "r", scene: "s", ids: shots.map((s) => s.id), loop: false, overrides: {}, ...r };
  return [{ id: "p", name: "p", folder: "", scenes: [], routes: [route], current_route: "r", shots: Object.fromEntries(shots.map((s) => [s.id, s])), assets: [], characters: [], bins: [], stars: [], can_undo: false, can_redo: false, ...x }, route];
};
const at = (g: ReturnType<typeof growTree>, id: string) => { const l = g.leaves.find((x) => x.id === id)!; return [l.col, l.row]; };

describe("the tree of versions", () => {
  it("gives every version its own card and a line to what it was made from", () => {
    const [p, r] = film([shot("a", "a1", [ver("a1")]), shot("b", "b3", [ver("b1", on("a", "a1")), ver("b2", on("a", "a1")), ver("b3")])]);
    const g = growTree(p, r);
    expect([at(g, "a1"), at(g, "b1"), at(g, "b2"), at(g, "b3")]).toEqual([[0, 0], [1, 0], [1, 1], [1, 2]]);
    expect(g.twigs.map((w) => [w.to, w.kind, w.on])).toEqual([["b1", "joined", false], ["b2", "joined", false], ["b3", "cut", true]]);
  });
  it("keeps the ends of two stories apart, and no two cards on one spot", () => {
    const [p, r] = film([shot("a", "a1", [ver("a1")]), shot("b", "b2", [ver("b1", on("a", "a1")), ver("b2", on("a", "a1"))]), shot("c", "c2", [ver("c1", on("b", "b1")), ver("c3", on("b", "b1")), ver("c2", on("b", "b2"))])]);
    const g = growTree(p, r);
    expect([at(g, "c1"), at(g, "c3"), at(g, "b2"), at(g, "c2")]).toEqual([[2, 0], [2, 1], [1, 2], [2, 2]]);
    expect(new Set(g.leaves.map((l) => `${l.col},${l.row}`)).size).toBe(g.leaves.length);
    expect(g.line).toEqual(["a1", "b2", "c2"]);
    const shut = growTree(p, r, { folded: new Set(["a1"]) });
    expect(shut.leaves.map((l) => l.id)).toEqual(["a1", "b2", "c2"]);                          // what is on show stays in sight
    expect(shut.leaves[0].hidden).toBe(3);
    expect(growTree(p, r, { only: true }).leaves.map((l) => l.id)).toEqual(["a1", "b2", "c2"]);
  });
  it("knows a cut by what was before it, and guesses only for versions from before that was kept", () => {
    const [p, r] = film([shot("a", "a1", [ver("a1"), ver("a2")]), shot("b", "b1", [ver("b1", { after: { shot: "a", take: "a1" } }), ver("b2")])]);
    expect(parentOf(p, r, p.shots.b, p.shots.b.takes[0]).take?.id).toBe("a1");
    expect(parentOf(p, r, p.shots.b, p.shots.b.takes[1]).take?.id).toBe("a2");
    p.shots.b.takes[1].srcs = [{ shot: "a", take: "gone", dir: "prev", at: 1, ctx: 22 }];
    expect(parentOf(p, r, p.shots.b, p.shots.b.takes[1])).toEqual({ take: null, lost: true });
  });
  it("draws the line on show also where the versions were made for others", () => {
    const [p, r] = film([shot("a", "a2", [ver("a1"), ver("a2")]), shot("b", "b1", [ver("b1", { ...on("a", "a1"), loose: ["a2"] })])]);
    expect(growTree(p, r).twigs).toMatchObject([{ from: "a1", to: "b1", kind: "joined", on: false }, { from: "a2", to: "b1", kind: "cut", on: true }]);
  });
  it("shows a version that lands on the next one, and where a shot goes past another", () => {
    const [p, r] = film([shot("a", "a1", [ver("a1")]), shot("n", "n1", [ver("n1", { srcs: [{ shot: "a", take: "a1", dir: "prev", at: 124, ctx: 22 }, { shot: "b", take: "b1", dir: "next", at: 0, ctx: 22 }] })]), shot("b", "b1", [ver("b1", on("a", "a1"))])]);
    const g = growTree(p, r);
    expect(g.twigs.filter((w) => w.on).map((w) => [w.from, w.to, w.kind])).toEqual([["a1", "n1", "joined"], ["n1", "b1", "lands"]]);
    p.shots.n.empty = true;
    expect(growTree(p, r).twigs.filter((w) => w.on).map((w) => [w.from, w.to])).toEqual([["a1", "b1"]]);
  });
  it("says when the version before was trimmed since, and where a shot leaves one in the middle", () => {
    const a = ver("a1"), b = ver("b1", on("a", "a1"));
    expect(seamOf(a, "a", b, "b")).toBe("joined");
    expect(seamOf({ ...a, trim: { in: 0, out: 2 } }, "a", b, "b")).toBe("old");
  });
  it("has a place for what is made next and for what this line lacks", () => {
    const [p, r] = film([shot("a", "a1", [ver("a1")]), shot("b", "b1", [ver("b1")], { empty: true }), shot("c", "", [])], { states: { r: { a: "ok", b: "none", c: "none" } } }, { overrides: { b: { empty: true } } });
    expect(currentTake(p.shots.b)).toBeNull();
    expect(comingOf(p, r, [], "b").map((c) => [c.id, c.kind, c.parent])).toEqual([["next:b", "next", "a1"], ["todo:c", "todo", "a1"]]);
    const g = growTree(p, r, { coming: comingOf(p, r, [{ id: "j", shot: "b", after: "a1" }], "a") });
    expect(g.leaves.filter((l) => l.coming).map((l) => l.id).sort()).toEqual(["job:j", "next:a", "todo:b", "todo:c"]);
    expect(new Set(g.leaves.map((l) => `${l.col},${l.row}`)).size).toBe(g.leaves.length);
  });
  it("leaves a shot the line does without out of the timeline", () => {
    const [p] = film([shot("a", "a1", [ver("a1")]), shot("n", "n1", [ver("n1")], { empty: true }), shot("b", "b1", [ver("b1", on("a", "a1"))])], { states: { r: { a: "ok", n: "skip", b: "ok" } }, joins: { r: [{ head: 0, tail: 0, redraw: 0, redraw_tail: 0, head_of: null, tail_of: null }, { head: 0, tail: 0, redraw: 0, redraw_tail: 0, head_of: null, tail_of: null }, { head: 22, tail: 0, redraw: 0, redraw_tail: 0, head_of: 0, tail_of: null }] } });
    expect(lay(p, p.routes[0]).map((c) => [c.shot.id, c.index, c.joined])).toEqual([["a", 0, false], ["b", 2, true]]);
  });
});
