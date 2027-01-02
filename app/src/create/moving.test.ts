import { expect, test } from "vitest";
import { direct, planNow } from "./direct";
import { addWay, goes, itemAt, lightWords, markOf, newCam, newItem, poseAt, seen, spanOf, walkOf, wordsOf, type Actor, type Floor, type Item } from "./floor";
import { guideOf, withGuide } from "./useFloor";

const floor = (x: Partial<Floor> = {}): Floor => ({ id: "g1", name: "", grade: "grey", seconds: 5, size: "864x480", items: [], actors: [], cams: [], ...x });
const actor = (): Actor => ({ id: "p1", name: "Ann", color: "#4a78e0", height: 1.7, marks: [{ t: 0, x: 0, z: 2, stay: 0, act: "stand" }] });
const car = (x: Partial<Item> = {}): Item => ({ ...newItem("car", -6, 0), id: "car", turn: 90, ...x });
const front = (f: Floor) => newCam(f, "1", [[0, 1.5, 8], [0, 1, 0], 32]);

test("a thing goes its way, turns with the bends, and stands still before and after", () => {
  const i = car({ go: 1, way: [{ t: 3, x: 0, z: 0 }, { t: 5, x: 0, z: 4 }] });
  expect(itemAt(i, 0)).toEqual({ x: -6, y: 0, z: 0, turn: 90 }); expect(itemAt(i, 2).x).toBeCloseTo(-3, 0); expect(itemAt(i, 2).turn).toBe(90);
  const end = itemAt(i, 9); expect([end.x, end.z]).toEqual([0, 4]); expect(((end.turn % 360) + 360) % 360).toBeCloseTo(0);          // from along +x to along +z
  let was = itemAt(i, 0); for (let t = 0; t < 6; t += 1 / 24) { const p = itemAt(i, t); expect(Math.hypot(p.x - was.x, p.z - was.z)).toBeLessThan(.2); expect(Math.abs(p.turn - was.turn)).toBeLessThan(16); was = p; }
  expect(itemAt(car({ way: [{ t: 2, x: -6, z: 0 }] }), 1)).toEqual({ x: -6, y: 0, z: 0, turn: 90 });                     // to where it is
  const back = car({ way: [{ t: 2, x: -8, z: 0 }] }); expect(itemAt(back, 1).turn).toBe(90);                                         // backwards, when it was set up that way
  expect(goes(newItem("box"))).toBe(false); expect(itemAt(newItem("box", 1, 2), 3)).toMatchObject({ x: 1, z: 2, y: 0, turn: 0 });
});

test("up, down and round, all at once", () => {
  const i: Item = { ...newItem("box", 0, 0), y: .5, lift: { to: 2, from: 1, until: 2 }, spin: { by: 360, from: 0, until: 4 } };
  expect(itemAt(i, 0)).toMatchObject({ y: .5, turn: 0 }); expect(itemAt(i, 1.5).y).toBeCloseTo(1.25); expect(itemAt(i, 9)).toMatchObject({ y: 2, turn: 360 }); expect(itemAt(i, 1).turn).toBe(90);
  expect(addWay(car(), 2, 0, 5)).toEqual([{ t: 2, x: 2, z: 0 }]); expect(addWay(car({ way: [{ t: 2, x: 2, z: 0 }] }), 6, 0, 5)![1].t).toBe(3); expect(addWay(newItem("box"), 30, 0, 5)![0].t).toBe(5);
});

test("Blender is told where things are only when one of them moves", () => {
  const f = floor({ items: [newItem("box"), car({ way: [{ t: 2, x: 2, z: 0 }] })] }), c = front(f), w = walkOf(f, c, spanOf(f, c)); expect(w.frames[0].props).toEqual([[0, 0, 0, 0], [-6, 0, 0, 90]]); expect(w.frames[w.frames.length - 1].props![1][0]).toBe(2);
  expect(walkOf({ ...f, items: [newItem("box")] }, c, spanOf(f, c)).frames[0]).not.toHaveProperty("props");
});

test("the words tell what moves and where the light comes from, as the camera sees it", () => {
  const f = floor({ items: [car({ go: .5, way: [{ t: 3, x: 3, z: 0 }] })], actors: [actor()] }), c = front(f), say = (g: Floor, k = c) => wordsOf(g, k, "<Video 1>", () => "");
  expect(say(f)).toContain("The car moves to the right from 0.5 to 3 seconds and stops there, just as in <Video 1>."); expect(say(f)).toContain("the flat light of <Video 1>");
  expect(say(f, { ...c, pos: [0, 1.5, -8] })).toContain("moves to the left"); expect(say(floor({ items: [car({ x: 0, z: -6, way: [{ t: 3, x: 0, z: 4 }] })] }))).toContain("towards the camera");
  expect(say(floor({ items: [{ ...newItem("box"), lift: { to: 1, from: 0, until: 2 }, spin: { by: -90, from: 0, until: 2 } }] }))).toMatch(/rises from 0 to 2 seconds and turns round itself clockwise as seen from above, 90 degrees/);
  const lit = { ...f, light: { from: -90, high: 15, tone: "warm" as const, soft: false } }, w = (from: number, k = c) => lightWords({ ...f, light: { from, high: 45 } }, k, spanOf(f, k), "v");
  expect(say(lit)).toContain("Hard warm golden light comes from the left, very low"); expect(say(lit)).not.toContain("flat light"); expect(say(lit).split("\n").pop()).toMatch(/^The camera /);
  expect(w(90)).toContain("from the right"); expect(w(180)).toContain("against the camera"); expect(w(0)).toContain("from the camera's side"); expect(w(90, { ...c, pos: [0, 1.5, -8] })).toContain("from the left"); expect(w(-135)).toContain("from behind and the left");
  const p = withGuide({ prompt: "A quiet street." }, lit, c, "a.mp4", () => ""); expect(guideOf(p)?.[1]).toBe("A quiet street."); expect(String(withGuide(p, f, c, "b.mp4", () => "").prompt)).not.toContain("golden");
});

test("a car that comes in does not make the place larger, stops clear of her, and is in the picture", () => {
  const f = floor({ items: [car({ x: 2.6, z: -.9 })], actors: [{ ...actor(), marks: [{ t: 0, x: .3, z: 2.2, stay: 0, act: "stand" }] }], cams: [front(floor())] }), plan = { seconds: 5, people: [{ who: "Ann", steps: [{ do: "stand", to: "camera", for: 3 }, { do: "look", to: "car", for: 2 }] }], cameras: [{ shot: "full", on: "Ann", from: "front", watch: true }], things: [{ what: "car", do: "move", start: { side: "outside left" }, to: { at: "Ann", side: "back" }, until: 3 }] };
  const d = direct(plan, f), g = { ...f, ...d } as Floor, i = d.items[0], end = itemAt(i, 5), k = d.cams[0]; expect(i.x).toBeGreaterThan(-9); expect(Math.hypot(end.x - .3, end.z - 2.2)).toBeGreaterThan(2.3); expect(end.z).toBeLessThan(0); expect(k.pos[2]).toBeGreaterThan(3);
  for (const p of [[end.x, .7, end.z], [.3, 1.5, 2.2]] as [number, number, number][]) { const [x, , z] = seen(p, k, 16 / 9); expect(z).toBeGreaterThan(1); expect(Math.abs(x)).toBeLessThan(.95); }
  const again = direct({ ...plan, seconds: 5.1 }, { ...g, plan: d.plan } as Floor); expect(again.items[0].x).toBeCloseTo(i.x, 1);          // nor the next time
  expect(wordsOf(g, k, "v", () => "")).toMatch(/at 3 seconds turns round/);
});

test("said in words, and what was changed by hand since stays", () => {
  const f = floor({ items: [car({ x: 2, z: -2 }), newItem("box", -2, 1)], actors: [actor()], cams: [front(floor())] }), plan = { seconds: 4, people: [{ who: "Ann", steps: [{ do: "stand" }] }], cameras: [{ on: "Ann", from: "front", shot: "full" }], things: [{ what: "car", do: "move", start: { side: "outside left" }, to: { side: "outside right" }, from: 1, until: 5 }, { what: "box", do: "rise", metres: 1.5, until: 2 }, { what: "ship", do: "turn" }], light: { from: "left", height: "low", tone: "warm" } };
  const d = direct(plan, f), a = d.items[0]; expect(a.x).toBeLessThan(-4); expect(a.way![0].x).toBeGreaterThan(5); expect(a.way![0].t).toBe(5); expect(a.go).toBe(1); expect(Math.abs(a.turn - 90)).toBeLessThan(2); expect(d.items[1].lift).toMatchObject({ to: 1.5, until: 2 }); expect(d.lost).toEqual(["ship"]); expect(d.seconds).toBe(5);
  const g: Floor = { ...f, items: d.items, actors: d.actors, cams: d.cams, seconds: d.seconds, plan: d.plan, light: d.light }; expect(wordsOf(g, g.cams[0], "v", () => "")).toMatch(/warm golden light comes from the left, very low/); expect(planNow(g)?.plan.things).toHaveLength(3);
  const moved = { ...g, items: g.items.map((i) => (i.id === "car" ? { ...i, go: 2 } : i)) }, again = direct({ ...plan, cameras: [{ on: "Ann", from: "left" }] }, moved); expect(again.items[0].go).toBe(2); expect(again.light).toBeUndefined();          // nothing else was said about them
  const gone = direct({ ...plan, things: [] }, moved); expect(gone.items.some(goes)).toBe(false); expect(gone.items[0]).toMatchObject({ x: 2, z: -2, turn: 90 }); expect(gone.items[0]).not.toHaveProperty("home");          // back where it was
  expect(markOf(g, g.cams[0])).not.toBe(markOf({ ...g, light: { ...g.light, from: 1 } }, g.cams[0])); expect(markOf(f, f.cams[0])).toBe(markOf({ ...f, light: {} }, f.cams[0]));
  const b = direct({ people: [{ who: "Ann", steps: [{ do: "look", to: { at: "car" }, for: 2 }] }], things: [{ what: "car", do: "move", start: { side: "outside left" }, to: { at: "Ann", side: "behind" }, until: 3 }] }, f), at = poseAt(b.actors[0], 3), end = itemAt(b.items[0], 9), a_ = Math.atan2(end.x - at.x, end.z - at.z) * 180 / Math.PI, off = Math.abs((((a_ - at.face) % 360) + 540) % 360 - 180); expect(Math.hypot(end.x - at.x, end.z - at.z)).toBeGreaterThan(2.3); expect(off).toBeGreaterThan(120);
   expect(direct({ people: plan.people }, moved).items[0].go).toBe(2);
});
