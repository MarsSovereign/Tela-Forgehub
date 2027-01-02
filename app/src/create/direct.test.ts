import { expect, test } from "vitest";
import { direct, place, planNow, sceneOf, told, wayTo, type Plan } from "./direct";
import { camAt, jointsOf, legsOf, newActor, newCam, newId, poseAt, PLACES, spanOf, wordsOf, type Actor, type Floor, type Mark } from "./floor";
import { forCam } from "./useFloor";
import type { Character, Set3 } from "./model";

const floor = (of: string): Floor => { const f: Floor = { id: "g", name: "", grade: "grey", seconds: 5, size: "864x480", items: PLACES[of].items.map((i) => ({ id: newId("i"), ...i })), actors: [], cams: [] }; f.actors = [newActor(f, "Ann", PLACES[of].walk)]; f.cams = [newCam(f, "1", PLACES[of].cam)]; return f; };
const study = { id: "s3", name: "", picture: "", said: [], built: "x", views: [], plan: "", glb: "g", notes: [], spec: { room: { w: 4.2, d: 3.4, h: 2.7, openings: [{ kind: "door", wall: "front", at: 1.47, w: .85 }, { kind: "window", wall: "left", at: 0, w: 1.7 }] }, things: [{ id: "desk", turn: 90 }, { id: "desk_chair", turn: -90 }, { id: "rug" }] }, things: { desk: [-1.95, -1.25, 0, .8, -.62, .52], desk_chair: [-1.23, -.69, 0, .97, -.25, .29], bookcase: [-2.02, .82, 0, 2.34, -1.69, -1.33], rug: [-.8, .9, 0, .02, -1, 1.1], laptop: [-1.73, -1.47, .8, 1.1, -.18, .18] } } as unknown as Set3;
const actor = (marks: Partial<Mark>[]): Actor => ({ id: "a", name: "A", color: "#4a78e0", height: 1.7, marks: marks.map((m) => ({ t: 0, x: 0, z: 0, stay: 0, act: "stand", ...m })) });

test("a place is told in words, without a number for where", () => {
  const s = told(sceneOf({ ...floor("empty"), set: "s3" }, study));
  expect(s).toMatch(/^desk_chair — left.*a seat, at the desk$/m); expect(s).toMatch(/^laptop — .*on the desk$/m); expect(s).toMatch(/^door — front right, a door$/m); expect(s).not.toMatch(/rug|x:|z:/);
  const c = told(sceneOf(floor("cafe"))); expect(c).toMatch(/^chair 1 .* its front to the right, a seat, at the round table 1$/m); expect(c).toMatch(/^window 2 /m);
});

test("from the door to the desk, round the furniture and on to the chair", () => {
  const f = { ...floor("empty"), set: "s3", grade: "fine" as const }, plan: Plan = { seconds: 5, people: [{ who: "Ann", start: { at: "the door" }, steps: [{ do: "walk", to: { at: "desk_chair" } }, { do: "sit", on: "desk_chair" }, { do: "type", to: "laptop", for: 1 }] }], cameras: [{ shot: "medium", on: "Ann", from: "front left", move: { do: "in", to: "close" }, watch: true }] };
  const r = direct(plan, f, study), a = r.actors[0], end = poseAt(a, r.seconds), s = sceneOf(f, study);
  expect(a.id).toBe(f.actors[0].id); expect(r.cams[0].id).toBe(f.cams[0].id); expect(r.lost).toEqual([]);
  expect(a.marks[0].x).toBeCloseTo(1.47, 1); expect(Math.hypot(end.x + .96, end.z - .02)).toBeLessThan(.15); expect(end).toMatchObject({ act: "type" }); expect(end.seat).toBeCloseTo(1); expect(end.face).toBeCloseTo(-90);
  for (const l of legsOf(a).slice(0, -1)) for (let u = 0; u <= 1; u += .1) { const x = l.a.x + (l.b.x - l.a.x) * u, z = l.a.z + (l.b.z - l.a.z) * u; expect(x < -1.35 && x > -1.85 && z > -.5 && z < .4).toBe(false); }          // not through the desk
  for (const t of [0, 2, 5]) { const v = camAt(r.cams[0], t, { ...f, ...r }).pos; expect(Math.abs(v[0])).toBeLessThan(2.1); expect(Math.abs(v[2])).toBeLessThan(1.7); }          // and the camera stays in the room
  expect(wayTo([0, 0], [1, 1], s)).toEqual([[1, 1]]);
});

test("who sits at first sits from the start; one waits for the other; nobody ends up on the same spot", () => {
  const f = floor("cafe"), r = direct({ people: [{ who: "Ann", start: { at: "chair 3" }, steps: [{ do: "sit", on: "chair 3" }, { do: "look", to: "Bo", for: 1 }, { do: "stand", to: "Bo", for: 1 }] }, { who: "Bo", start: { at: "counter", side: "front" }, steps: [{ do: "walk", to: { at: "Ann" }, with: "carry" }, { do: "give", to: "Ann", for: 1 }] }] }, f);
  const [ann, bo] = r.actors, t = bo.marks.find((m) => m.act === "give")!.t, a = poseAt(ann, t + .5), b = poseAt(bo, t + .5), gap = Math.hypot(a.x - b.x, a.z - b.z);
  expect(ann.marks[0]).toMatchObject({ seat: true, t: 0 }); expect(poseAt(ann, 0).seat).toBe(1); expect(a.seat).toBe(0); expect(gap).toBeGreaterThan(.6); expect(gap).toBeLessThan(1.5); expect(bo.marks[0].along).toBe("carry"); expect(r.cams).toEqual(f.cams);
});

test("what was moved by hand stays as long as nothing else is asked of it", () => {
  const f = floor("room"), plan: Plan = { seconds: 5, people: [{ who: "Ann", start: { at: "door" }, steps: [{ do: "walk", to: { at: "sofa", side: "front" } }] }], cameras: [{ shot: "full", on: "Ann", from: "front", move: { do: "orbit right", degrees: 75 } }] };
  const one = { ...f, ...direct(plan, f) } as Floor; expect(one.cams[0]).toMatchObject({ move: "orbitR", amount: 75 });
  const moved = { ...one, actors: [{ ...one.actors[0], marks: one.actors[0].marks.map((m, i, l) => (i === l.length - 1 ? { ...m, x: m.x + 1 } : m)) }] };
  expect(direct({ ...plan, cameras: [{ ...plan.cameras![0], height: "low" }] }, moved).actors[0].marks).toEqual(moved.actors[0].marks);
  expect(direct({ ...plan, people: [{ ...plan.people![0], steps: [{ do: "walk", to: { at: "sofa", side: "front" }, pace: "slow" }] }] }, moved).actors[0].marks).not.toEqual(moved.actors[0].marks);
});

test("odd answers do no harm", () => {
  const f = floor("stall");
  for (const plan of [{}, { people: [{ who: "Ann", steps: [{ do: "fly" }, { do: "sit", on: "throne" }, { do: "walk", to: "moon" }, { do: "walk" }] }, { who: "" }] }, { people: [{ who: "Ann", start: { at: "Ann" }, steps: [{ do: "walk", to: { at: "Ann" } }, { do: "talk", to: "Ann", for: -3 }] }], cameras: [{}, { on: "nobody", shot: "?", from: "??", move: { do: "spin", degrees: 1e9 } }], put: [{ kind: "dragon" }, { kind: "chair", near: { at: "table" } }] }, { people: null, cameras: "x", put: {} }] as unknown as Plan[]) {
    const r = direct(plan, f); for (const a of r.actors) for (const m of a.marks) expect([m.t, m.x, m.z, m.stay].every(Number.isFinite)).toBe(true);
    for (const c of r.cams) expect([...c.pos, ...c.aim, c.lens, c.amount, c.from, c.to].every(Number.isFinite)).toBe(true); expect(r.seconds).toBeGreaterThan(0);
  }
  expect(place({ on: "all" }, { ...f, actors: [] }, sceneOf(f), new Set())).toMatchObject({ move: "still" });
});

test("corners are walked through, and the hands and the head have their own ways", () => {
  const a = actor([{}, { t: 2, x: 2 }, { t: 4, x: 2, z: 2 }]); expect(poseAt(a, 2).walk).toBe(1);
  let last = poseAt(a, 1.5); for (let t = 1.55; t < 2.5; t += .05) { const p = poseAt(a, t); expect(Math.hypot(p.x - last.x, p.z - last.z)).toBeGreaterThan(.035); last = p; }
  const s = actor([{ seat: true, act: "read", face: 0 }, { t: 2, seat: true, act: "sit", head: 60 }]); expect(poseAt(s, 2.3).seat).toBe(1); expect(poseAt(s, 4).look).toBeCloseTo(60); expect(poseAt(s, 1).look).toBe(0);
  for (const act of ["take", "give", "open", "read", "type"] as const) for (const t of [.2, 1, 3]) expect(Object.values(jointsOf(poseAt(actor([{ act }]), t), t)).flat().every(Number.isFinite)).toBe(true);
  expect(poseAt(actor([{ along: "phone", stay: .5 }, { t: 3, x: 3 }]), 2)).toMatchObject({ act: "phone", much: 1, walk: 1 });
});

test("anywhere to anywhere: quickly, without jumps, and nobody stands in the furniture", () => {
  const bad: string[] = []; const t0 = performance.now();
  for (const of of Object.keys(PLACES)) {
    const f = floor(of), s = sceneOf(f), names = s.things.filter((t) => t.name && t.y1 > .2).map((t) => t.name), solid = s.things.filter((t) => t.is !== "door" && t.is !== "window" && t.y0 < .5 && t.y1 > .2);
    names.forEach((a, i) => {
      const b = names[(i * 7 + 3) % names.length], r = direct({ people: [{ who: "Ann", start: { at: a }, steps: [{ do: "walk", to: { at: b }, with: "carry" }, { do: "look", to: a, for: 1 }, { do: "sit" }] }] }, f), x = r.actors[0], end = x.marks.find((_, n) => x.marks[n + 1]?.seat) ?? x.marks[x.marks.length - 1];
      if (!end.seat && solid.some((t) => { const k = Math.PI / 180 * t.turn, dx = end.x - t.x, dz = end.z - t.z; return Math.abs(dx * Math.cos(k) - dz * Math.sin(k)) < t.w / 2 && Math.abs(dx * Math.sin(k) + dz * Math.cos(k)) < t.d / 2; })) bad.push(`${of}: ${a} > ${b} in a thing`);
      let p = poseAt(x, 0); for (let t = 1 / 24; t < r.seconds; t += 1 / 24) { const q = poseAt(x, t), turn = Math.abs(((q.face - p.face) % 360 + 540) % 360 - 180); if (Math.hypot(q.x - p.x, q.z - p.z) > .2 || turn > 40 || Math.abs(q.look - p.look) > 25) { bad.push(`${of}: ${a} > ${b} jumps at ${t.toFixed(2)}: ${turn.toFixed(0)} ${(q.look - p.look).toFixed(0)}`); break; } p = q; }
    });
  }
  expect(bad.join("\n")).toBe(""); expect(performance.now() - t0).toBeLessThan(4000);
});

test("several people, and what was done to the stage in between", () => {
  const f = floor("room"), sit = { do: "sit", on: "sofa" }, both = direct({ people: [{ who: "Ann", steps: [sit] }, { who: "Bo", start: { at: "door" }, steps: [sit] }, { who: "Cy", start: { at: "door" }, steps: [{ do: "stand" }] }] }, f), [a, b, c] = both.actors, x = poseAt(a, 9), y = poseAt(b, 9);
  expect(Math.hypot(x.x - y.x, x.z - y.z)).toBeGreaterThan(.45); expect([x.seat, y.seat]).toEqual([1, 1]); expect(Math.hypot(b.marks[0].x - c.marks[0].x, b.marks[0].z - c.marks[0].z)).toBeGreaterThan(.5); expect(new Set(both.actors.map((p) => p.color)).size).toBe(3);
  // somebody the plan leaves out can be walked up to, and stays; without a start one begins where one stands
  const g = { ...f, actors: [f.actors[0], { ...newActor(f, "Bo", [-.5, 1, -.5, 1]), color: "#d8453c" }] }, r = direct({ people: [{ who: "Ann", steps: [{ do: "walk", to: { at: "Bo" } }, { do: "talk", to: "Bo" }] }] }, g), end = poseAt(r.actors[0], r.seconds);
  expect(r.lost).toEqual([]); expect(r.actors).toHaveLength(2); expect(Math.hypot(end.x + .5, end.z - 1)).toBeLessThan(1.5); expect([r.actors[0].marks[0].x, r.actors[0].marks[0].z]).toEqual([g.actors[0].marks[0].x, g.actors[0].marks[0].z]);
  // renamed and deleted since
  const plan: Plan = { people: [{ who: "Ann", steps: [{ do: "talk", to: "Bo" }] }, { who: "Bo", steps: [{ do: "stand" }] }], cameras: [{ shot: "close", on: "Ann" }, { shot: "close", on: "Bo" }], put: [{ kind: "stool", name: "stool" }] }, one = { ...g, ...direct(plan, g) } as Floor;
  const later = { ...one, actors: [{ ...one.actors[0], name: "Eve" }], cams: [{ ...one.cams[1], cut: [1, 3] as [number, number] }] }, now = planNow(later)!;
  expect(now.plan.people!.map((p) => p.who)).toEqual(["Eve"]); expect(now.cams).toEqual([one.cams[1].id]);
  const two = direct({ ...now.plan, cameras: [{ ...now.plan.cameras![0], height: "low" }], put: [{ kind: "stool", name: "stool" }, { kind: "stool", name: "stool" }] }, later);
  expect(two.actors.map((p) => p.name)).toEqual(["Eve"]); expect(two.cams[0]).toMatchObject({ id: one.cams[1].id, cut: [1, 3] }); expect(two.items.filter((i) => i.name === "stool")).toHaveLength(2);
  // an answer about the camera only
  expect(direct({ cameras: [{ shot: "wide", on: "all" }] }, one).actors.map((p) => p.name)).toEqual(["Ann", "Bo"]);
  expect(direct({ people: [{ who: "Ann", steps: [{ do: "sit", on: "throne" }] }] }, f).lost).toEqual(["throne"]);
});

test("round somebody while closing in, and a word only about who is in the picture", () => {
  const f = { ...floor("empty"), actors: [actor([{}])] }, r = direct({ people: [{ who: "A", steps: [{ do: "stand", for: 4 }] }], cameras: [{ shot: "full", on: "A", from: "back", move: [{ do: "in", to: "close" }, { do: "orbit right", degrees: 180 }] }] }, f), c = r.cams[0], g = { ...f, ...r } as Floor, at = (t: number) => camAt(c, t, g).pos;
  expect(c).toMatchObject({ move: "orbitR", amount: 180, also: { move: "in" } }); expect(at(0)[2]).toBeLessThan(-2); expect(at(5)[2]).toBeGreaterThan(.5); expect(Math.hypot(at(5)[0], at(5)[2])).toBeLessThan(Math.hypot(at(0)[0], at(0)[2]) * .5);
  const say = wordsOf(g, c, "<Video 1>", () => ""); expect(say).toMatch(/smooth arc to the right, and at the same time it moves slowly closer\./);
  const two = { ...g, actors: [g.actors[0], { ...actor([{ x: 6, z: 6 }]), id: "b", color: "#d8453c" }] }; expect(wordsOf(two, { ...newCam(f, "", [[0, 1.5, 2], [0, 1.3, 0], 50]) }, "<Video 1>", () => "")).not.toMatch(/red|mannequins/);
});

test("a camera that sees one of two gets words of its own", () => {
  const f = floor("empty"), cams = [{ shot: "close", on: "Ann", watch: true, text: "@Ann listens and looks out of the frame." }, { shot: "full", on: "all" }], g0 = { ...f, actors: [{ ...f.actors[0], character: "1" }, { ...newActor(f, "Bo", [0, 0, 0, 0]), character: "2" }] };
  const g = { ...g0, ...direct({ people: [{ who: "Ann", start: { at: "place" }, steps: [{ do: "stand", to: "Bo" }] }, { who: "Bo", start: { at: "Ann", side: "front" }, steps: [{ do: "talk", to: "Ann" }] }], cameras: cams }, g0) } as Floor, people = [["1", "Ann"], ["2", "Bo"], ["3", "Anna"]].map(([id, name]) => ({ id, name })) as Character[], say = (i: number, prompt: string) => forCam({ prompt }, g, g.cams[i], spanOf(g, g.cams[i]), people)?.now;
  expect(say(0, "@Ann talks with @Bo")).toBe(cams[0].text); expect(say(0, "@Ann waits")).toBeUndefined(); expect(say(1, "@Ann talks with @Bo")).toBeUndefined();
  const seated = { ...g, actors: [{ ...g.actors[0], marks: [{ t: 0, x: 0, z: 0, stay: 0, act: "sit" as const, seat: true }] }] }; expect(wordsOf(seated, newCam(f, "", [[0, 1.2, 1.6], [0, 1.15, 0], 70]), "<Video 1>", () => "")).toMatch(/mannequin is person 1/);
  const laid = direct({ put: ["a", "b", "c"].map((name) => ({ kind: "cup", name, near: { at: "round table 1" } })) }, floor("cafe")).items.slice(-3); expect(laid.every((a, i) => laid.every((b, j) => i === j || Math.hypot(a.x - b.x, a.z - b.z) > .2))).toBe(true);
});
