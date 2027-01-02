import { expect, test } from "vitest";
import { givenSides, nearest, sidesOf, usual, withSides } from "./places";
import { guideOf, placed, withDepth, withGuide } from "./useFloor";
import { newActor, newCam, newItem, sizeLike, spanOf, type Floor } from "./floor";
import { namedIn, type Character, type Project, type Set3 } from "./model";

const view = (name: string, x: number, z: number) => ({ name, file: `sets/s31/ab/${name}.png`, pos: [0, 1, 0], aim: [x, 1, z], lens: 20 }) as Set3["views"][number];
const views = [view("desk", 1, 0), view("corner 1", -1, -1), view("corner 2", 1, -1), view("corner 3", 1, 1), view("corner 4", -1, 1)];
const c = { id: "c1", name: "study", kind: "place", grade: "fine", set: "s31", refs: ["a.png", "b.png"], desc: "", voice: "", refmods: [] } as Character;
const q = { sets: [{ id: "s31", views }], characters: [c], shots: {} } as unknown as Project;

test("a place gives the sides that were chosen, else the ones that show the most of it", () => {
  expect(usual(views)).toEqual(["corner 1", "corner 3", "corner 2"]);
  expect(usual(views.slice(0, 1))).toEqual(["desk"]);
  expect(givenSides(q, c, {})).toEqual(["corner 1", "corner 3", "corner 2"]);
  expect(givenSides(q, c, withSides({}, c, ["desk"]))).toEqual(["desk"]);
  expect(givenSides(q, c, withSides({}, c, []))).toEqual([]);
  expect(givenSides(q, c, withSides({}, c, ["gone"]))).toEqual(["corner 1"]);
  expect(givenSides(q, { ...c, grade: "" }, {})).toEqual(["a.png"]);
  expect(withSides({ place_views: { c1: ["x"], c2: ["y"] } }, c, null)).toEqual({ place_views: { c2: ["y"] } });
  expect([sizeLike(9, 16), sizeLike(1280, 720), sizeLike(1, 1)]).toEqual(["480x864", "864x480", "640x640"]);
});

test("what the stage wrote is kept apart from the user's own words, and the place comes with it", () => {
  const f: Floor = { id: "g1", name: "", grade: "grey", seconds: 5, size: "864x480", items: [newItem("table", 0, 0)], actors: [], cams: [], place: "c1" }; f.actors = [newActor(f, "A", [0, 0, 0, 0])];
  const cam = newCam(f, "1", [[0, 1, 4], [0, 1, 0], 32]), name = (id: string) => (id === "c1" ? "study" : ""), p = withGuide({ prompt: "She reads.\n\nRain." }, f, cam, "g.mp4", name);
  expect(p.prompt).toMatch(/^It happens at @study \.$/m);
  expect(guideOf(p)?.[1]).toBe("She reads.\n\nRain."); expect(guideOf({ prompt: "She reads." })).toBeNull(); expect(guideOf({ ...p, prompt: "x" })).toBeNull();
  expect(guideOf(withDepth({ prompt: "She reads." }, f, cam, "d.mp4", name, spanOf(f, cam), "u"))?.[1]).toBe("She reads.");
  expect(placed({}, p, c, true).place_views).toEqual({ c1: [] }); expect(placed({}, p, { ...c, main: ["b.png"] }, false).place_views).toEqual({ c1: ["b.png"] });
  expect(placed({ place_views: { c1: ["a.png"] } }, p, { ...c, main: ["b.png"] }, false).place_views).toBeUndefined(); expect(placed({}, p, undefined, true)).toBe(p);
});

test("a name inside a longer one is not meant", () => {
  const who = ["Ann", "Anna", "\u53a8\u623f", "\u53a8\u623f2", "C++"].map((name, i) => ({ ...c, id: String(i), name })), n = (x: string) => namedIn(x, who).map((y) => y.name);
  expect(n("@Anna in @\u53a8\u623f2\u91cc")).toEqual(["Anna", "\u53a8\u623f2"]); expect(n("@\u53a8\u623f\u91cc @Ann, @C++")).toEqual(["Ann", "\u53a8\u623f", "C++"]); expect(n("@Annie Ann")).toEqual([]);
});

test("photographs take the place of what was rendered, and a camera gets the nearest", () => {
  const made = views.map((v) => (v.name === "corner 4" ? v : { ...v, real: `real/${v.name}.png` })), s = { id: "s31", views: made, plain: ["desk"] } as unknown as Set3, r = { ...q, sets: [s] } as Project;
  expect(sidesOf(r, c).map((x) => x.file)).toEqual(["sets/s31/ab/desk.png", "real/corner 1.png", "real/corner 2.png", "real/corner 3.png", "sets/s31/ab/corner 4.png"]);
  expect(nearest(s, [{ pos: [0, 1, 0], aim: [1, 1, .9], lens: 30 }])).toBe("real/corner 3.png"); expect(nearest({ ...s, views }, [{ pos: [0, 1, 0], aim: [1, 1, 1], lens: 30 }])).toBe("");
  // a street stall: what stands before the camera counts, not where the picture was taken from
  const stall = { ...s, plain: [], views: [["front", [1, 1.5, 3.6], [-.7, 1.1, -.7], 32], ["tables", [3.9, 1.5, 2.7], [1.7, .8, -.3], 35], ["photo 2", [-.7, 1.5, 3.8], [-1, 1.2, -1.2], 32]].map(([name, pos, aim, lens]) => ({ name, pos, aim, lens, file: "", real: name })) } as unknown as Set3;
  expect(nearest(stall, [{ pos: [.1, 1.3, 3], aim: [1.1, 1, .8], lens: 38 }])).toBe("tables"); expect(nearest(stall, [{ pos: [-.5, 1.3, 2.5], aim: [-.7, 1, -1], lens: 38 }])).not.toBe("tables");
});
