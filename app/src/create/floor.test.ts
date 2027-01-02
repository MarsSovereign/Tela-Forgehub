import { expect, test } from "vitest";
import { addMark, camAt, depthRange, fovOf, legsOf, markOf, newActor, newCam, newItem, notesOf, PLACES, poseAt, seen, spanOf, THINGS, wordsOf, type Actor, type Floor } from "./floor";
import { guideOf, withDepth, withGuide, withoutGuide } from "./useFloor";
import { framesFor, planFor } from "./windows";

const actor = (...marks: Partial<Actor["marks"][number]>[]): Actor => ({ id: "p1", name: "A", color: "#4a78e0", height: 1.7, marks: marks.map((m) => ({ t: 0, x: 0, z: 0, stay: 0, act: "stand", ...m })) });
const floor = (x: Partial<Floor> = {}): Floor => ({ id: "g1", name: "", grade: "grey", seconds: 5, size: "864x480", items: [], actors: [], cams: [], ...x });

test("people walk from mark to mark and turn on the short way", () => {
  const a = actor({ t: 0 }, { t: 3, x: 3, face: 0, stay: 1 }, { t: 6, x: 3, z: 2 });
  expect(legsOf(a).map((w) => [w.from, w.to, Math.round(w.dir)])).toEqual([[0, 3, 90], [4, 6, 0]]);
  expect(poseAt(a, 0)).toMatchObject({ x: 0, face: 90, walk: 0 });
  const mid = poseAt(a, 1.5); expect(mid.x).toBeCloseTo(1.5); expect(mid.walk).toBe(1);
  const there = poseAt(a, 3.8); expect(there.x).toBeCloseTo(3); expect(there.face).toBeCloseTo(0); expect(there.walk).toBe(0);
  for (let t = 0; t < 6; t += 1 / 24) expect(Math.hypot(poseAt(a, t + 1 / 24).x - poseAt(a, t).x, poseAt(a, t + 1 / 24).z - poseAt(a, t).z)).toBeLessThan(.08);          // nobody jumps
  const s = actor({ act: "sit", stay: 2 }, { t: 5, x: 2 }); expect(poseAt(s, 0)).toMatchObject({ act: "sit", much: 1 }); expect(poseAt(s, 2.5).much).toBe(0);
  const twice = poseAt(actor({ t: 0 }, { t: 3, x: 1 }, { t: 3, x: 2 }), 4); expect(twice.x).toBe(2); expect(Number.isFinite(twice.dist)).toBe(true);
  expect(addMark(actor({}), 2.4, 0, 5).map((m) => m.t)).toEqual([0, 2]);
  expect(addMark(actor({ t: 0 }, { t: 4, x: 4, stay: 1 }), 4, 3.6, 5).map((m) => [m.t, m.stay])).toEqual([[0, 0], [2.4, .6], [4.8, 0]]);
});

test("camera moves do what they are called", () => {
  const f = floor({ actors: [actor({ t: 0 }, { t: 4, x: 2 })] }), c = { ...newCam(f, "1", [[0, 1, 5], [0, 1, 0], 32]), from: 0, to: 4 }, end = (x: object) => camAt({ ...c, ...x }, 5, f);
  expect(end({ move: "in", amount: 2 }).pos[2]).toBeCloseTo(3);
  expect(end({ move: "right", amount: 1 })).toMatchObject({ pos: [1, 1, 5], aim: [1, 1, 0] });
  const o = end({ move: "orbitR", amount: 90 }).pos; expect(o[0]).toBeCloseTo(5); expect(o[2]).toBeCloseTo(0);
  expect(end({ move: "panR", amount: 90 }).aim[0]).toBeCloseTo(5); expect(end({ move: "panL", amount: 90 }).aim[0]).toBeCloseTo(-5);
  expect(end({ move: "track", follow: "p1" }).pos[0]).toBeCloseTo(2); expect(end({ move: "track", follow: "p1" }).aim[0]).toBeCloseTo(2);
  expect(end({ follow: "p1" })).toMatchObject({ pos: [0, 1, 5] }); expect(end({ follow: "p1" }).aim[0]).toBeCloseTo(2);
  expect(seen([0, 1, 0], c, 1.8)[0]).toBeCloseTo(0); expect(seen([1, 1, 0], c, 1.8)[0]).toBeGreaterThan(0); expect(seen([0, 2, 0], c, 1.8)[1]).toBeGreaterThan(0); expect(seen([0, 1, 9], c, 1.8)[2]).toBeLessThan(0);
  expect(fovOf(36, 1)).toBeCloseTo(53.13, 1); expect(fovOf(36, .5)).toBeCloseTo(53.13, 1);
});

test("the notes find what goes wrong", () => {
  const c = newCam(floor(), "1", [[0, 1.5, 5], [0, 1, 0], 32]), what = (f: Floor, k = c) => notesOf(f, k).map((n) => n.what);
  expect(what(floor({ actors: [actor({ t: 0 }, { t: 3, x: 1.5 })] }))).toEqual([]);
  expect(what(floor({ actors: [actor({ t: 0, x: -1 }, { t: .3, x: 1 })] }))).toEqual(["fast"]);
  expect(what(floor({ actors: [actor({ x: 20 })] }))).toEqual(["out"]);
  expect(what(floor({ actors: [actor({ z: -25 })] }))).toEqual(["small"]);
  expect(what(floor({ items: [newItem("wall", 0, 5)] }))).toEqual(["wall"]);
  expect(what(floor({ seconds: 9 }))).toEqual(["long"]);
});

test("the words name every person, every kind of thing and the camera", () => {
  const f = floor({ items: [newItem("stool"), newItem("stool", 1), { ...newItem("counter"), name: "bar" }], actors: [{ ...actor({ t: 0 }, { t: 3, x: 3, act: "reach" }), character: "c1" }] });
  const c = { ...newCam(f, "1", [[0, 1, 5], [0, 1, 0], 32]), move: "in" as const, amount: 1 }, w = wordsOf(f, c, "<Video 1>", () => "Zhou");
  expect(w).toContain("The blue mannequin is @Zhou:"); expect(w.match(/the stool/g)).toHaveLength(1); expect(w).toContain("the bar");
  expect(w).toContain("from 0 to 3 seconds walks"); expect(w).toContain("at 3 seconds reaches"); expect(w).toContain("moves slowly closer"); expect(w).not.toContain("undefined");
});

test("every place and thing can be used as it is", () => {
  for (const [k, p] of Object.entries(PLACES)) {
    const f = floor({ items: p.items.map((i, n) => ({ id: String(n), ...i })) }); f.actors = [newActor(f, "A", p.walk)];
    expect([k, notesOf(f, newCam(f, "1", p.cam)).map((n) => n.what)]).toEqual([k, []]);
  }
  for (const [k, [, size, name, parts]] of Object.entries(THINGS)) { expect(size.every((x) => x > 0), k).toBe(true); expect(name && parts.length, k).toBeTruthy(); }
});

test("a camera films its stretch, and a shot that goes on shows the frames it takes over as well", () => {
  const f = floor({ seconds: 10, actors: [actor({ t: 0 }, { t: 9, x: 9, act: "wave" })] }), c = newCam(f, "1", [[0, 1, 5], [0, 1, 0], 32]);
  expect(spanOf(f, c)).toEqual({ at: 0, frames: 243, lead: 0, tail: 0, seconds: 10 });
  const s = spanOf(f, { ...c, cut: [4, 9.2] }); expect(s).toMatchObject({ at: 4, frames: 124 }); expect(framesFor(s.seconds)).toBe(124);
  const on = spanOf(f, { ...c, cut: [0, 5] }, 124 / 24, 22); expect(on.at).toBeCloseTo(102 / 24);                                   // its first frame is the 22nd before the end of the last one
  expect(on.seconds).toBeCloseTo(5.17); expect(spanOf(f, { ...c, cut: [0, 2] }, 2, 22).seconds).toBeCloseTo(2.33);                 // as long again, or to the end of the stage
  const go = spanOf(f, c, 124 / 24, 22); expect(go.frames).toBe(planFor({ seconds: go.seconds }, [22, 0]).total);                    // exactly as long as what is rendered
  const both = spanOf(f, { ...c, cut: [0, 5] }, 2, 22, 22); expect(both.frames).toBe(planFor({ seconds: both.seconds }, [22, 22]).total); expect(spanOf(f, c, undefined, 0, 22).frames).toBe(planFor({ seconds: spanOf(f, c, undefined, 0, 22).seconds }, [0, 22]).total);
  const w = wordsOf(f, { ...c, follow: "p1" }, "<Video 1>", () => "", s); expect(w).toContain("from 0 to 5 seconds walks"); expect(w).toContain("at 5 seconds raises");
  expect(wordsOf(f, { ...c, move: "in", amount: 1, from: 0, to: 3 }, "<Video 1>", () => "", s)).toContain("does not move");
  expect(markOf(f, c)).toBe(markOf({ ...f, name: "x" }, { ...c, name: "y" })); expect(markOf(f, c)).not.toBe(markOf(f, { ...c, lens: 50 }));
});

test("a shot takes the guide, and a newer one in its place", () => {
  const f = floor(), c = newCam(f, "1", [[0, 1, 5], [0, 1, 0], 32]), one = withGuide({ prompt: "snow", ref_items: ["a.png"] }, f, c, "g1.mp4", () => "");
  expect(one.ref_items).toEqual(["a.png", "g1.mp4"]); expect(one.prompt).toMatch(/^<Video 1> is only[\s\S]*\n\nsnow$/); expect(one).toMatchObject({ size: "864x480", seconds: 5 });
  const two = withGuide({ ...one, prompt: `${one.prompt} falls`, size: "1344x768", ref_items: ["g1.mp4", "a.png"] }, { ...f, seconds: 3 }, { ...c, move: "in", amount: 1 }, "g2.mp4", () => "");
  expect(two.ref_items).toEqual(["g2.mp4", "a.png"]); expect(two.prompt.match(/is only the staging/g)).toHaveLength(1); expect(two.prompt).toContain("closer"); expect(two.prompt).toMatch(/snow falls$/); expect(two.size).toBeUndefined();
  // numbered anew since, and with a size behind it: still found
  const moved = withGuide({ ...one, prompt: String(one.prompt).split("<Video 1>").join("<Video 2>"), ref_items: ["v.mp4", "g1.mp4:768"] }, f, { ...c, move: "up", amount: 1 }, "g3.mp4", () => "", spanOf(f, c), "", ["shared.mp4"]);
  expect(moved.ref_items).toEqual(["v.mp4", "g3.mp4:768"]); expect(moved.prompt.match(/is only the staging/g)).toHaveLength(1); expect(moved.prompt).toMatch(/^<Video 3> is only/);
  const fine = withGuide({ prompt: "x", ref_items: [] }, f, c, "w.mp4", () => "", spanOf(f, c), "e.png"); expect(fine.ref_items).toEqual(["e.png", "w.mp4"]); expect(fine.prompt).toContain("The place is the one in <Picture 1>. <Video 1> was filmed there"); expect(fine.brief_ref).toBe(""); { const shot = withGuide({ prompt: "x", ref_items: [] }, f, c, "w.mp4", () => "", spanOf(f, c), "real.png", [], "real"); expect(shot.brief_ref).toBe("w.mp4"); expect(shot.prompt).toMatch(/^The place is a real one and looks as in <Picture 1>/); expect(guideOf(shot)?.[1]).toBe("x"); expect(withoutGuide(shot).brief_ref).toBe(""); expect(withGuide(shot, f, { ...c, guide: "clay" }, "k.mp4", () => "", spanOf(f, c), "real.png", [], "clay")).toMatchObject({ brief_ref: "", ref_items: ["real.png", "k.mp4"] }); } expect(fine.prompt).not.toContain("is only the staging guide");
  const again = withGuide(fine, f, c, "w2.mp4", () => "", spanOf(f, c), "e2.png"); expect(again.ref_items).toEqual(["e2.png", "w2.mp4"]); expect(withGuide(again, f, c, "g.mp4", () => "").ref_items).toEqual(["g.mp4"]);
});

test("a depth video steers through the net, and giving the grey one again takes that back", () => {
  const f = floor({ items: [newItem("table", 0, -2)], actors: [{ ...actor({ x: -1 }), name: "A" }, { ...actor({ x: 1 }), id: "p2", character: "c1" }] }), c = newCam(f, "1", [[0, 1.2, 4], [0, 1, 0], 32]), s = spanOf(f, c);
  const [near, far] = depthRange(f, c, s); expect(near).toBeGreaterThan(2.5); expect(near).toBeLessThan(4); expect(far).toBeGreaterThan(6); expect(depthRange(floor(), c, s)).toEqual([1, 20]);
  const grey = withGuide({ prompt: "dusk <Picture 1>", ref_items: ["g.png"] }, f, c, "g.mp4", () => "Zhou"), deep = withDepth(grey, f, c, "d.mp4", () => "Zhou", s, "union.safetensors");
  expect(deep).toMatchObject({ ref_items: ["g.png"], control_media: "d.mp4", controlnet: "union.safetensors", controlnet_start: 0, controlnet_end: .5 });
  expect(deep.prompt).toContain("Person 1 starts on the left; @Zhou starts on the right."); expect(deep.prompt).toContain("In the picture: the table."); expect(deep.prompt).not.toMatch(/mannequin|staging|Video/); expect(deep.prompt).toMatch(/\n\ndusk <Picture 1>$/); expect(deep.prompt).toContain("The camera does not move.");
  const back = withGuide({ ...grey, ...deep }, f, c, "g2.mp4", () => "Zhou"); expect(back).toMatchObject({ ref_items: ["g.png", "g2.mp4"], control_media: "", controlnet: "off", controlnet_end: 1 }); expect(back.prompt.match(/starts on/g)).toBeNull(); expect(back.prompt).toMatch(/dusk <Picture 1>$/);
  expect(withDepth({ prompt: "" }, floor(), c, "d.mp4", () => "", s, "").prompt).toBe("The camera does not move.");
});

test("the user's own control comes back, and a block changed by hand is still replaced", () => {
  const f = floor({ items: [newItem("table", 0, -2)], actors: [actor({ x: -1 })] }), c = newCam(f, "1", [[0, 1.2, 4], [0, 1, 0], 32]), s = spanOf(f, c), no = () => "";
  const mine = { prompt: "dusk", ref_items: [], control_media: "pose.mp4", controlnet: "u", controlnet_strength: .7, controlnet_start: 0, controlnet_end: .8 };
  const deep = withDepth(mine, f, c, "d.mp4", no, s, "u"), deeper = withDepth({ ...mine, ...deep }, f, c, "d2.mp4", no, s, "u"), back = withGuide({ ...mine, ...deep, ...deeper }, f, c, "g.mp4", no);
  expect(deeper).toMatchObject({ control_media: "d2.mp4", controlnet_end: .5 }); expect(back).toMatchObject({ control_media: "pose.mp4", controlnet_strength: .7, controlnet_end: .8 });
  const edited = { ...back, prompt: String(back.prompt).replace("real human being", "real old man") }, next = withGuide(edited, f, c, "g2.mp4", no);
  expect(next.prompt.match(/is only the staging guide/g)).toHaveLength(1); expect(next.prompt).toMatch(/\n\ndusk$/);
  expect(withDepth(edited, f, c, "d3.mp4", no, s, "u").prompt).not.toMatch(/mannequin|Video/);
});
