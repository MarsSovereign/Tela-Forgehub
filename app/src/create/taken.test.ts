import { afterEach, expect, test } from "vitest";
import { direct, standing } from "./direct";
import { legsOf, notesOf, perform, performAll, poseAt, rigAt, wordsOf, newCam, RIG, type Actor, type Floor, type V3 } from "./floor";
import { eulerOf, fit, groupOf, mixed, momentOf, quatOf, roam, secondsOf, TAKEN, times, turned, type Quat, type Raw } from "./taken";
import { movesOf } from "./useFloor";
import type { Project } from "./model";

const P = ["nose", "earL", "earR", "shL", "shR", "elL", "elR", "hipL", "hipR", "kneeL", "kneeR", "ankleL", "ankleR", "bigL", "smallL", "heelL", "bigR", "smallR", "heelR", "wristR", "wristL", "neck"];
type Body = Record<string, V3>;
/** Somebody who stands and looks at the camera: their left is to the right of the picture. */
const stand = (): Body => { const out: Body = { nose: [0, 1.57, .12], neck: [0, 1.45, 0] }; for (const [s, k] of [["L", 1], ["R", -1]] as const) Object.assign(out, { [`ear${s}`]: [.07 * k, 1.61, .02], [`sh${s}`]: [.18 * k, 1.42, 0], [`el${s}`]: [.2 * k, 1.14, 0], [`wrist${s}`]: [.21 * k, .9, .02], [`hip${s}`]: [.09 * k, .92, 0], [`knee${s}`]: [.09 * k, .5, .01], [`ankle${s}`]: [.09 * k, .09, 0], [`big${s}`]: [.08 * k, .015, .18], [`small${s}`]: [.13 * k, .015, .15], [`heel${s}`]: [.09 * k, .02, -.05] }); return out; };
const spin = (b: Body, deg: number): Body => Object.fromEntries(Object.entries(b).map(([k, v]) => [k, turned(quatOf(0, deg * Math.PI / 180, 0), v)]));
const moved = (b: Body, d: V3, which: (k: string) => boolean = () => true): Body => Object.fromEntries(Object.entries(b).map(([k, v]) => [k, which(k) ? [v[0] + d[0], v[1] + d[1], v[2] + d[2]] as V3 : v]));
/** As the camera saw it: millimetres, y down and z away. tilt: how far it looked down. */
const film = (frames: Body[], tilt = 0): Raw => ({ fps: 24, points: P, people: [{ n: 0, color: "", frames: frames.length, at: frames.flatMap((b) => P.flatMap((k) => { const v = turned(quatOf(tilt * Math.PI / 180, 0, 0), b[k]); return [v[0], -v[1], -v[2]].map((x) => Math.round(x * 1000)); })) }] });
const many = (n: number, f: (t: number) => Body) => Array.from({ length: n }, (_, t) => f(t));
const actor = (...marks: Partial<Actor["marks"][number]>[]): Actor => ({ id: "p1", name: "A", color: "#4a78e0", height: 1.7, marks: marks.map((m) => ({ t: 0, x: 0, z: 0, stay: 0, act: "stand", ...m })) });
const floor = (x: Partial<Floor> = {}): Floor => ({ id: "g1", name: "", grade: "grey", seconds: 5, size: "864x480", items: [], actors: [], cams: [], ...x });
/** Where a point of the mannequin is, in the place. */
const at = (a: Actor, t: number, joint: string, p: V3 = [0, 0, 0]): V3 => { const r = rigAt(a, t) as Record<string, number[]>; let out = p; for (let j = joint; j; j = (RIG.joints as Record<string, [string, V3]>)[j][0]) { const v = r[j]; out = turned(quatOf(v[3], v[4], v[5]), out).map((x, i) => x + v[i]) as V3; } return out; };
const near = (a: number[], b: number[], n = .02) => a.forEach((v, i) => expect(Math.abs(v - b[i]), `${a} / ${b}`).toBeLessThan(n));
const put = (raw: Raw, key = "x#0") => { const c = fit(raw, 0)!; TAKEN.set(key, c); return c; };
afterEach(() => TAKEN.clear());

test("turns are written and read as three.js does", () => {
  for (const e of [[.3, -.8, 1.2], [-2, .4, .1], [0, 1.5, 0]] as V3[]) { const q = quatOf(...e), f = eulerOf(q), v: V3 = [.2, .5, -.7]; near(turned(quatOf(...f), v), turned(q, v), 1e-6); }
  // x first, then y, then z, each round its own turned axis
  near(turned(quatOf(Math.PI / 2, 0, Math.PI / 2), [1, 0, 0]), [0, 0, 1], 1e-9); near(turned(times(quatOf(.3, 0, 0), times(quatOf(0, .4, 0), quatOf(0, 0, .5))), [1, 2, 3]), turned(quatOf(.3, .4, .5), [1, 2, 3]), 1e-9);
  near(mixed([0, 0, 0, 1], quatOf(0, 1, 0), .5), quatOf(0, .5, 0), 1e-6);
});

test("somebody who stands, stands; whichever way the camera looked", () => {
  for (const tilt of [0, 20]) {
    const c = put(film(many(30, stand), tilt)), a = actor({ act: "taken", clip: "x#0", face: 0 });
    expect(roam(c)).toBeLessThan(.02); expect(c.up[10]).toBeGreaterThan(.85); expect(c.up[10]).toBeLessThan(.92);
    const head = at(a, .5, "head"), foot = at(a, .5, "kneeL", [0, -.42, 0]); near([head[0], head[2]], [0, 0], .04); near([foot[1]], [.05], .03); expect(at(a, .5, "elR", [0, -.29, 0])[0]).toBeLessThan(-.15);          // their right is on the other side
    near(turned(quatOf(...(rigAt(a, .5).head.slice(3, 6) as V3)), [0, 0, 1]), [0, 0, 1], .12);                       // looks straight ahead
  }
});

test("a raised hand goes up, on the right side", () => {
  put(film(many(30, () => ({ ...stand(), elR: [-.2, 1.7, 0], wristR: [-.2, 1.95, 0] })))); const a = actor({ act: "taken", clip: "x#0", face: 90 });
  const hand = at(a, .5, "elR", [0, -.29, 0]), other = at(a, .5, "elL", [0, -.29, 0]); expect(hand[1]).toBeGreaterThan(1.7); expect(other[1]).toBeLessThan(1.1);
  expect(hand[2]).toBeGreaterThan(.1); near([at(a, .5, "kneeR", [0, -.42, .2])[0]], [.2], .06);                  // who looks along +x has the right hand towards the viewer
});

test("a turn is a turn, a jump a jump, and a camera that sinks is neither", () => {
  const t = put(film(many(48, (n) => spin(stand(), n * 360 / 47)))); expect(t.turn[47]).toBeGreaterThan(330);
  const j = put(film(many(60, (n) => moved(stand(), [0, n > 24 && n < 36 ? .4 * Math.sin(((n - 24) / 12) * Math.PI) : 0, 0])))); expect(Math.max(...j.up) - j.up[5]).toBeGreaterThan(.22); expect(j.up[50] - j.up[5]).toBeLessThan(.02);
  const s = put(film(many(72, (n) => moved(stand(), [n * .02, n * .012, 0])))); expect(Math.max(...s.up) - Math.min(...s.up)).toBeLessThan(.03); expect(roam(s)).toBeLessThan(.03);          // it was the camera that went
});

test("who sits on something low has the hips there", () => {
  const c = put(film(many(30, () => { const b = moved(stand(), [0, -.47, -.42], (k) => !/ankle|big|small|heel|knee/.test(k)); return b; }))); expect(c.up[10]).toBeLessThan(.62); expect(c.up[10]).toBeGreaterThan(.38);
});

test("steps lead away, on the foot that carries, and the next walk starts there", () => {
  // three steps to their left: one foot goes while the other one stands
  const half = 8, step = .3, frames = many(48, (n) => { const k = Math.floor(n / half), u = (n % half) / half, l = (Math.floor((k + 1) / 2) + (k % 2 ? 0 : u)) * step, r = (Math.floor(k / 2) + (k % 2 ? u : 0)) * step, b = stand(), lift = .12 * Math.sin(u * Math.PI), body = (l + r) / 2;
    return Object.fromEntries(Object.entries(b).map(([q, v]) => { const leg = /ankle|big|small|heel/.test(q), left = q.endsWith("L"), mine = leg ? (left ? l : r) : /knee/.test(q) ? ((left ? l : r) + body) / 2 : body, up = leg && left === !(k % 2) ? lift : 0; return [q, [v[0] + mine, v[1] + up, v[2]] as V3]; })); });
  const c = put(film(frames)); expect(c.path[47][0]).toBeGreaterThan(.5); expect(Math.abs(c.path[47][1])).toBeLessThan(.1);
  const a = actor({ act: "taken", clip: "x#0", stay: 2, face: 0 }, { t: 5, x: 3, z: 0 }), [w] = legsOf(a), end = c.path[47][0];
  expect(w.x).toBeCloseTo(end, 1); expect(w.far).toBeCloseTo(3 - end, 1); expect(legsOf({ ...a, height: .85 })[0].x).toBeCloseTo(end / 2, 1);
  for (let t = 0; t < 5; t += 1 / 24) { const p = poseAt(a, t), q = poseAt(a, t + 1 / 24); expect(Math.hypot(p.x - q.x, p.z - q.z), `${t}`).toBeLessThan(.09); }          // nobody jumps
  expect(poseAt(a, 5).x).toBeCloseTo(3);
  const b = actor({ act: "taken", clip: "x#0", stay: 2, face: 90 }, { t: 2, act: "wave" }); expect(poseAt(b, 1.99).z).toBeCloseTo(-end, 1);          // their left, when they look along +x
  expect(poseAt(actor({ act: "taken", clip: "x#0", seat: true, face: 0 }), 1.9).x).toBe(0);
});

test("who turned on the way goes on from there", () => {
  put(film(many(48, (n) => spin(stand(), n * 90 / 47)))); const a = actor({ act: "taken", clip: "x#0", stay: 2, face: 0 }, { t: 2, act: "taken", clip: "y#0" }, { t: 4, act: "talk" });
  expect(poseAt(a, 1.95).face).toBeGreaterThan(75); expect(poseAt(a, 3).face).toBeGreaterThan(75); expect(poseAt({ ...a, marks: a.marks.slice(0, 1) }, 9).face).toBeGreaterThan(75);
});

test("a mark takes it, and what comes after waits", () => {
  const c = put(film(many(97, stand))); expect(secondsOf(c)).toBe(4);
  const f = floor({ actors: [actor({ stay: .5 }, { t: 2.5, x: 2 }, { t: 4, x: 2, act: "wave" })] }), p = perform(f, "p1", 0, "x#0");
  expect(p.actors![0].marks.map((m) => [m.t, m.stay, m.act])).toEqual([[0, 4, "taken"], [6, 0, "stand"], [7.5, 0, "wave"]]); expect(p.seconds).toBe(7.5);
  expect(perform(floor({ actors: [actor({})] }), "p1", 0, "x#0").seconds).toBeUndefined();
  put(film(many(49, () => spin(stand(), 180)))); const k = newCam(f, "1", [[4, 1.5, 0], [0, 1, 0], 32]), face = (m: object) => perform(floor({ actors: [actor(m)] }), "p1", 0, "x#0", k).actors![0].marks[0].face;          // in the video they had their back to the camera
  expect(Math.abs(face({})!)).toBe(90); expect(Math.sin(face({})! * Math.PI / 180)).toBeCloseTo(-1); expect(face({ face: 30 })).toBe(30); expect(face({ act: "sit" })).toBeUndefined();
  put(film(many(97, stand)));
  const g = floor({ actors: p.actors }), what = (x: Floor) => notesOf(x, undefined).map((n) => n.what); expect(what({ ...g, seconds: 8 })).toEqual([]); expect(what({ ...g, seconds: 3 })).toEqual(["short"]);
  TAKEN.clear(); expect(what(g)).toEqual([]); TAKEN.set("x#0", null); expect(what(g)).toEqual(["gone"]); expect(poseAt(g.actors[0], 1).clip).toBeUndefined();
});

test("the words name it, and the plan can use it", () => {
  put(film(many(49, stand))); const f = floor({ actors: [actor({ act: "taken", clip: "x#0", said: "dances hip hop." })] }), c = newCam(f, "1", [[0, 1.5, 5], [0, 1, 0], 32]);
  expect(wordsOf(f, c, "<Video 1>", () => "")).toContain("dances hip hop, just as the mannequin does"); expect(wordsOf({ ...f, actors: [actor({ act: "taken", clip: "x#0" })] }, c, "<Video 1>", () => "")).toContain("moves just as the mannequin does");
  const d = direct({ seconds: 5, people: [{ who: "A", steps: [{ do: "taken", clip: "Hip Hop" }, { do: "wave" }, { do: "taken", clip: "nothing" }] }], cameras: [{ on: "A" }] }, floor({ actors: [actor({})] }), undefined, { cam: (n) => `${n}`, moves: [{ key: "x#0", name: "hip hop" }] });
  expect(d.actors[0].marks.map((m) => [m.t, m.act, m.clip])).toEqual([[0, "taken", "x#0"], [2, "wave", undefined]]); expect(d.lost).toEqual(["nothing"]);
  const s = { things: [], area: [-3, 3, -3, 3] as [number, number, number, number], closed: false, high: 3 }; expect(standing(f, s, [{ key: "x#0", name: "hip hop" }])).toContain('does "hip hop"'); expect(standing(f, s)).not.toContain("does");
});

test("the grey videos that carry movement are found", () => {
  const a = (id: string, figures?: number[], kind = "video") => ({ id, name: id, kind, file: id, params: { figures } }), p = { assets: [a("one", [0]), a("two", [0, 2]), a("old"), a("pic", [0], "image")] } as unknown as Project;
  expect(movesOf(p).map((m) => [m.key, m.name])).toEqual([["one#0", "one"], ["two#0", "two \u00b7 red"], ["two#2", "two \u00b7 green"]]);
});

test("people of one video stand as they stood", () => {
  const two = (d: number): Raw => { const a = film(many(20, stand)), b = film(many(20, () => spin(stand(), 90))); return { ...a, people: [{ ...a.people[0], start: [-.6, 0, 3] }, { ...b.people[0], n: 1, start: [.6, 0, 3 + d] }] }; }, put2 = (r: Raw) => [0, 1].forEach((n) => TAKEN.set(`g#${n}`, fit(r, n)));
  put2(two(1)); const c = { ...newCam(floor(), "1", [[0, 1.5, 5], [0, 1, 0], 32]) }, p = performAll(floor({ actors: [actor({ x: 1, z: 1 })] }), ["g#0", "g#1"], c, (n) => `P${n}`), [a, b] = p.actors!;
  expect(a.id).toBe("p1"); expect(b.name).toBe("P2"); expect(b.marks[0].x - a.marks[0].x).toBeCloseTo(1.2); expect(b.marks[0].z - a.marks[0].z).toBeCloseTo(-1); expect((a.marks[0].x + b.marks[0].x) / 2).toBeCloseTo(1);          // the right one further back
  expect(Math.abs(a.marks[0].face! - Math.atan2(-a.marks[0].x, 5 - a.marks[0].z) * 180 / Math.PI)).toBeLessThan(3);
  const side = performAll(floor(), ["g#0", "g#1"], { ...c, pos: [5, 1.5, 0] }, String).actors!; expect(side[1].marks[0].z - side[0].marks[0].z).toBeCloseTo(-1.2); expect(side[1].marks[0].x - side[0].marks[0].x).toBeCloseTo(-1);
  expect(Math.hypot(...groupOf([{ start: [0, 0, 3] }, { start: [0, 0, 3] }] as never[])[0])).toBeGreaterThan(.2); expect(Math.max(...groupOf([{ start: [0, 0, 3] }, { start: [0, 0, 30] }] as never[]).map((x) => Math.hypot(...x)))).toBeLessThanOrEqual(3.01);
});

test("a straight arm does not flicker between two moments", () => {
  const c = put(film(many(30, (n) => ({ ...stand(), elL: [.46, 1.42, 0], wristL: [.72, 1.42, n % 2 ? .003 : -.003] })))), hand = (s: number) => { const m = momentOf(c, s); return turned(times(m.rot.body as Quat, times(m.rot.shL as Quat, m.rot.elL as Quat)), [0, -.3, 0]); };
  for (let s = 0; s < 1; s += .01) near(hand(s), hand(s + .01), .03);
});
