import { expect, test } from "vitest";
import { direct, type Plan } from "./direct";
import { handAt, itemAt, newCam, newItem, rigAt, spanOf, TOPS, walkOf, wordsOf, type Actor, type Floor, type Hold, type Item } from "./floor";

const floor = (x: Partial<Floor> = {}): Floor => ({ id: "g1", name: "", grade: "grey", seconds: 6, size: "864x480", items: [], actors: [], cams: [], ...x });
const actor = (id: string, x: number, z: number, more: Partial<Actor["marks"][number]>[] = [{}]): Actor => ({ id, name: id, color: "#4a78e0", height: 1.7, marks: more.map((m) => ({ t: 0, x, z, stay: 0, act: "stand", face: 0, ...m })) });
const cup = (...held: Partial<Hold>[]): Item => ({ ...newItem("cup", 1, 1), id: "cup", held: held.map((h) => ({ by: "A", hand: "R", from: 0, ...h })) });
const far = (a: { x: number; y: number; z: number }, b: number[]) => Math.hypot(a.x - b[0], a.y - b[1], a.z - b[2]);

test("what is held goes where the hand goes", () => {
  const A = actor("A", 0, 0, [{}, { t: 3, x: 3 }]), c = cup({ from: 1 }), f = floor({ actors: [A], items: [c] });
  expect(itemAt(c, .5, f)).toMatchObject({ x: 1, z: 1, y: 0 }); expect(itemAt(c, .5)).toMatchObject({ x: 1 });
  let was = itemAt(c, 1, f); for (let t = 1; t < 6; t += 1 / 24) { const p = itemAt(c, t, f); if (t > 1.5) expect(far(p, handAt(A, t, "R", f))).toBeLessThan(.1); expect(Math.hypot(p.x - was.x, p.y - was.y, p.z - was.z)).toBeLessThan(.32); was = p; }
  expect(handAt(A, 5, "R", f)[1]).toBeGreaterThan(.85); expect(handAt(A, 5, "R")[1]).toBeLessThan(.85);                          // a cup is not held at the thigh
  const small = { ...A, height: .85 }; expect(handAt(small, 5, "R")[1]).toBeCloseTo(handAt(A, 5, "R")[1] / 2, 2);
});

test("from hand to hand, and down on the table or the ground", () => {
  const A = actor("A", 0, 0, [{ face: 90 }]), B = actor("B", 1, 0, [{ face: -90 }]), table = { ...newItem("table", 1.5, 0), id: "t", turn: 30 }, c = cup({ from: 0, until: 2 }, { by: "B", from: 2, until: 4 }), f = floor({ actors: [A, B], items: [table, c] });
  expect(far(itemAt(c, 1.5, f), handAt(A, 1.5, "R", f))).toBeLessThan(.12); expect(far(itemAt(c, 3, f), handAt(B, 3, "R", f))).toBeLessThan(.12);
  for (let t = .5; t < 5; t += 1 / 24) { const p = itemAt(c, t, f), q = itemAt(c, t + 1 / 24, f); expect(Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z), `${t}`).toBeLessThan(.3); }
  expect(itemAt(c, 5, f).y).toBeCloseTo(.75); expect(itemAt(c, 5, { ...f, items: [c] }).y).toBe(0);
  const k = cup({ until: 1 }), g = floor({ actors: [A], items: [k], set: "s" }); TOPS.set("s", [[0, 1, .8, -.5, .5]]); expect(itemAt(k, 3, g).y).toBe(.8); TOPS.clear();
  expect(itemAt(cup({ by: "gone" }), 3, f)).toMatchObject({ x: 1, z: 1 });
});

test("a bag hangs, a box is carried in front, a sword is tipped", () => {
  const A = actor("A", 0, 0), at = (kind: string, hand: Hold["hand"]) => { const i: Item = { ...newItem(kind), held: [{ by: "A", hand, from: 0 }] }, f = floor({ actors: [A], items: [i] }); return [itemAt(i, 2, f), handAt(A, 2, "R", f)] as const; };
  const [bag, h] = at("bag", "R"); expect(bag.y + .46).toBeCloseTo(h[1], 1); expect(bag.y).toBeGreaterThan(.1);
  const [box] = at("box", "both"); expect(box.z).toBeGreaterThan(.4); expect(box.y).toBeGreaterThan(.5); expect(at("sword", "R")[0].pitch).toBe(50); expect(at("umbrella", "R")[0].y + .95).toBeGreaterThan(1.75);
  const i: Item = { ...newItem("sword"), held: [{ by: "A", hand: "R", from: 0 }] }, f = floor({ actors: [A], items: [i] }), c = newCam(f, "1", [[0, 1, 5], [0, 1, 0], 32]); expect(walkOf(f, c, spanOf(f, c)).frames[30].props![0]).toHaveLength(5);
});

test("the words say who has it", () => {
  const A = actor("A", 0, 0), B = actor("B", 1, 0), f = floor({ actors: [A, B], items: [cup({ from: 1, until: 3 }, { by: "B", from: 3, until: 5 })] }), c = newCam(f, "1", [[.5, 1.5, 6], [.5, 1, 0], 32]);
  expect(wordsOf(f, c, "v", () => "")).toContain("The cup: person 1 takes it up at 1 seconds and holds it in the right hand, and hands it over at 3 seconds; person 2 has it in the right hand from 3 seconds on, and puts it down at 5 seconds.");
});

test("a plan takes, hands over and puts down", () => {
  const f = floor({ actors: [actor("Ann", -1, 1.5), actor("Bob", 1.5, 1.5)], items: [{ ...newItem("table", 0, -1), id: "t" }, { ...newItem("cup", 0, -1), id: "cup", y: .75 }], cams: [newCam(floor(), "1", [[0, 1.5, 6], [0, 1, 0], 32])] });
  const plan: Plan = { people: [{ who: "Ann", steps: [{ do: "walk", to: { at: "table" } }, { do: "take", to: { at: "cup" } }, { do: "walk", to: { at: "Bob" } }, { do: "give", to: { at: "Bob" } }] }, { who: "Bob", steps: [{ do: "stand", for: 9 }, { do: "put", to: { at: "table" } }] }], cameras: [{ on: "all" }] };
  const d = direct(plan, f), h = d.items[1].held!, [a, b] = f.actors; expect(h.map((x) => x.by)).toEqual([a.id, b.id]); expect(h[0].until).toBe(h[1].from); expect(h[1].until).toBeGreaterThan(h[1].from);
  const g: Floor = { ...f, ...d, plan: d.plan } as Floor, t = h[0].from + 1; expect(far(itemAt(g.items[1], t, g), handAt(g.actors[0], t, "R", g))).toBeLessThan(.12);
  const mine: Floor = { ...g, items: g.items.map((i) => (i.id === "cup" ? { ...i, held: [{ by: b.id, hand: "L", from: 0 }] } : i)) }; expect(direct({ ...plan, cameras: [{ on: "Ann" }] }, mine).items[1].held).toEqual([{ by: b.id, hand: "L", from: 0 }]);          // only the camera was changed
  const none = direct({ ...plan, people: [{ who: "Ann", steps: [{ do: "wave" }] }] }, g); expect(none.items[1].held).toBeUndefined();
  const has = direct({ ...plan, people: [{ who: "Ann", has: "cup", steps: [{ do: "stand" }] }] }, f); expect(has.items[1].held).toMatchObject([{ by: a.id, from: 0 }]); expect(rigAt(has.actors[0], 1, { ...f, ...has } as Floor).elR[3]).toBeLessThan(-1);
});
