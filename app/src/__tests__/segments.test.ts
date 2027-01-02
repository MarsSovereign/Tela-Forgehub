import { describe, expect, it } from "vitest";
import { byShot, cutList, GRID, joinedAt, landing, moveCut, newClip, rolesIn, segPatch, type Seg } from "../create/segments";
import { sharedParts } from "../create/story";
import type { Project, Shot } from "../create/model";

const seg = (a: number, b: number, ctx = 0, hard = false): Seg => ({ a, b, ctx, hard, frames: b - a + ctx, from: a / 24, to: b / 24 });

describe("a clip in parts", () => {
  const list = [seg(0, 68), seg(68, 131, 22), seg(131, 194, 0, true)];
  it("parts belong to the shot they are cut from", () => {
    expect(byShot(list).map((x) => x.map((y) => y.a))).toEqual([[0, 68], [131]]);
  });
  it("cuts stay between their neighbours and are found again", () => {
    const cuts = cutList(list);
    expect(cuts.map((c) => c.hard)).toEqual([false, true]);
    expect(moveCut(cuts, 0, 99, 0, 8)).toBeCloseTo(cuts[1].at - .25);
    expect(moveCut(cuts, 0, -3, 0, 8)).toBe(.25);
    expect([joinedAt(cuts, 2.9), joinedAt(cuts, 4)]).toEqual([0, null]);
    expect([0, 5, 22, 39, 56, 73, 40].map(GRID)).toEqual([true, true, true, true, true, true, false]);
  });
  it("a painted frame belongs to the part it lies in", () => {
    expect(list.map((x) => rolesIn(["bg", "keyframe:0", "keyframe:100"], x))).toEqual([["bg", "keyframe:0", "other"], ["bg", "other", "keyframe:54"], ["bg", "other", "other"]]);
  });
  it("a part made again lands on the one behind it, as the core has it", () => {
    const at = (a: number, b: number, ctx: number) => ({ a, b, ctx });
    expect([landing(at(0, 102, 22), at(102, 192, 22)), landing(at(0, 100, 22), at(100, 190, 22)), landing(at(0, 51, 0), at(51, 141, 22)), landing(at(0, 46, 22), at(46, 136, 22))]).toEqual([34, 36, 22, 22]);
    expect([landing(at(0, 102, 22), at(102, 192, 0)), landing(at(0, 102, 22), at(102, 122, 22)), landing(at(0, 102, 22), at(102, 112, 5))]).toEqual([0, 17, 0]);
  });
  it("a divided clip is made whole; another clip starts afresh", () => {
    expect(segPatch({ seg_mode: "fixed", seg_seconds: 5 }, list).duration_mode).toBe("full");
    expect(segPatch({ seg_mode: "off" }, [seg(0, 194)])).not.toHaveProperty("duration_mode");
    expect(newClip({ seg_mode: "manual" })).toMatchObject({ seg_mode: "off", guide_in: 0, guide_out: null });
    expect(newClip({ seg_mode: "fixed" })).not.toHaveProperty("seg_mode");
  });
});

it("the scene's video goes on from shot to shot, as the core has it", () => {
  const shot = (id: string, params = {}): Shot => ({ id, scene: "c", name: id, params: { _shared: true, seconds: 5, ...params }, carry: false, takes: [], active: "" });
  const project = { scenes: [{ id: "c", name: "", settings: { ref_items: ["v.mp4", "a.png"], audio_file: "s.wav" } }], assets: [{ file: "v.mp4", duration: 12 }, { file: "s.wav", duration: 100 }],
    shots: { a: shot("a"), b: shot("b"), c: shot("c") } } as unknown as Project;
  const route = { id: "r", ids: ["a", "b", "c"] } as never, part = (id: string) => sharedParts(project, route, id, (s) => s.params);
  expect(["a", "b", "c"].map((x) => part(x)["v.mp4"])).toEqual([[0, 5], [5, 10], [10, null]]);
  project.shots.a.params.shared_trims = { "v.mp4": [1, 3] };
  project.shots.b.params.shared_trims = { "v.mp4": "all" };
  expect([part("a")["v.mp4"], part("b")["v.mp4"], part("c")["v.mp4"], part("c")["s.wav"]]).toEqual([[1, 3], [0, null], [3, 8], [10, 15]]);
});
