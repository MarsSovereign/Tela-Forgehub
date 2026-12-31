import { timeLeft } from "../create/Queue";
import { describe, expect, it } from "vitest";
import type { Project, Route, Shot } from "../create/model";
import { childrenOf, forRoute, lay, redoSpan, totalFrames, under } from "../create/story";

const shot = (id: string, frames = 48): Shot => ({ id, scene: "sc1", name: id, params: { prompt: id }, carry: true, active: `${id}1`, takes: [{ id: `${id}1`, no: 1, file: "a.mp4", kind: "video", stage: "draft", parent: "", from: "", params: {}, seed: 1, size: "", seconds: 0, trim: null, created: 0, frames }] });
const route = (id: string, ids: string[], x: Partial<Route> = {}): Route => ({ id, name: id, scene: "sc1", ids, loop: false, overrides: {}, ...x });
const project = (routes: Route[], ids: string[]): Project => ({ id: "p", name: "p", folder: "", scenes: [], routes, current_route: routes[0].id, shots: Object.fromEntries(ids.map((i) => [i, shot(i)])), assets: [], bins: [], stars: [], can_undo: false, can_redo: false });

describe("route view", () => {
  it("shows the route's own version, settings and trim", () => {
    const p = project([route("r", ["a"]), route("q", ["a"], { overrides: { a: { params: { prompt: "x" }, trims: { a1: { in: 0, out: 1 } } } } })], ["a"]);
    expect(forRoute(p, "q").shots.a.params.prompt).toBe("x");
    expect(forRoute(p, "q").shots.a.takes[0].trim).toEqual({ in: 0, out: 1 });
    expect(forRoute(p, "r").shots.a.params.prompt).toBe("a");
  });
  it("lays shots out like the export: speed and transitions count", () => {
    const p = project([route("r", ["a", "b", "c"], { overrides: { a: { edit: { speed: 2 } }, c: { edit: { transition: { type: "fade", dur: 0.5 } } } } })], ["a", "b", "c"]);
    const cards = lay(p, p.routes[0]);
    expect(cards.map((c) => c.start)).toEqual([0, 24, 60]);
    expect(totalFrames(cards)).toBe(108);
    expect(under(cards, 12)).toMatchObject({ time: 1, card: { index: 0 } });
  });
});

it("widens a redo to the model's steps like the core", () => {
  expect(redoSpan(30, 50, 124)).toEqual([22, 56]);
  expect(redoSpan(110, 124, 124)).toEqual([107, 124]);
});

it("counts versions made from a version", () => {
  const p = project([route("r", ["a", "b"])], ["a", "b"]);
  p.shots.b.takes[0].srcs = [{ shot: "a", take: "a1", dir: "prev", at: 48, ctx: 22 }];
  expect(childrenOf(p, "a1")).toBe(1);
});

describe("the time the queue still takes", () => {
  const jobs = [{ id: "a", status: "running", started: 100 }, { id: "b", status: "queued", started: 0 }, { id: "c", status: "queued", started: 0 }, { id: "d", status: "done", started: 0 }] as const;
  it("adds up what is left; an unknown sort counts as the average", () => {
    expect(timeLeft([...jobs], { expect: { a: 60, b: 40, c: 0, d: 50 } }, 130)).toBe(30 + 40 + 50);
    expect(timeLeft([...jobs], { expect: { a: 20, b: 40 } }, 130)).toBe(3 + 40);
    expect(timeLeft([...jobs], { expect: { a: 0, b: 0 } }, 130)).toBe(0);
    expect(timeLeft([...jobs], {}, 130)).toBe(0);
  });
});
