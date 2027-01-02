// From a plan in words ("walk to the desk, sit down, camera in from the front left") to marks and cameras. The plan is written by the language model, see
// core/forgehub_core/writer/stage.py; it names things and sides and never gives coordinates. Here are the spots, the ways round the furniture, the times, and a place with a view.
import { secondsOf, TAKEN } from "./taken";
import { ACTS, addWay, camAt, newActor, newCam, newId, placeOf, poseAt, ratioOf, seen, resting, THINGS, WHEELS, fovOf, lengthOf, type Act, type Actor, type Cam, type Floor, type Hold, type Item, type Light, type Mark, type Move, type V3 } from "./floor";
import type { Set3 } from "./model";

type P2 = [number, number];
export interface Thing { name: string; x: number; z: number; w: number; d: number; turn: number; y0: number; y1: number; is: "thing" | "seat" | "door" | "window" | "wall"; /** which way one looks on it, where that is not square to the walls */ face?: number; /** the item it is, for one that can be moved */ id?: string }
/** What stands there and how far it goes. high: the ceiling. */
export interface Scene { things: Thing[]; area: [number, number, number, number]; closed: boolean; high: number }
export interface Place { at?: string; side?: string }
export interface Step { do?: string; /** "taken": which performance out of a video */ clip?: string; to?: Place | string; on?: string; for?: number; pace?: string; with?: string }
export interface Move1 { do?: string; degrees?: number; metres?: number; to?: string; when?: string }
export interface Shot { shot?: string; on?: string | string[]; from?: string; height?: string; move?: Move1 | string | (Move1 | string)[]; watch?: boolean; /** what its picture shows, where the shot's own words tell of more people than are in it */ text?: string }
export interface Plan { seconds?: number; people?: { who?: string; /** what they hold to begin with */ has?: string | string[]; start?: Place | string; steps?: Step[] }[]; cameras?: Shot[]; put?: { kind?: string; name?: string; near?: Place | string }[]; things?: Going[]; light?: { from?: string; height?: string; tone?: string; soft?: boolean } }
/** What a thing does by itself. */
export interface Going { what?: string; do?: string; start?: Place | string; to?: Place | string; metres?: number; degrees?: number; from?: number; until?: number }

const rad = Math.PI / 180, R = .24, SMALL = new Set(["bowls", "bowl", "cup", "book", "computer", "ball", "bottle", "phone", "letter", "flowers"]), CANOPY = new Set(["awning", "parasol", "busstop"]), SEATS = new Set(["chair", "stool", "sofa", "bed", "bench", "office_chair"]);
const round = (v: number) => Math.round(v * 100) / 100, clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v)), far = (a: P2, b: P2) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const dir = (deg: number): P2 => [Math.sin(deg * rad), Math.cos(deg * rad)], angle = (a: P2, b: P2) => Math.atan2(b[0] - a[0], b[1] - a[1]) / rad, off = (a: number, b: number) => Math.abs((((a - b) % 360) + 540) % 360 - 180);
/** A point as a thing has it: to its left and to its front, from its middle. */
const local = (p: P2, t: Thing): P2 => { const x = p[0] - t.x, z = p[1] - t.z, s = Math.sin(t.turn * rad), c = Math.cos(t.turn * rad); return [x * c - z * s, x * s + z * c]; };
const world = (p: P2, t: Thing): P2 => { const s = Math.sin(t.turn * rad), c = Math.cos(t.turn * rad); return [t.x + p[0] * c + p[1] * s, t.z - p[0] * s + p[1] * c]; };
const mid = (t: Thing): P2 => [t.x, t.z];

// ---- what is there ---------------------------------------------------------------------------------
export function sceneOf(f: Floor, set?: Set3): Scene {
  const things: Thing[] = [], count = new Map<string, number>(), many = new Map<string, number>(), called = (i: Item) => (i.name || (THINGS[i.kind]?.[2] ?? i.kind)).replace(/^(the|a|an)\s+/i, "").replace(/ (full of|with a|on) .*$/, "");
  const name = (n: string) => { const k = (count.get(n) ?? 0) + 1; count.set(n, k); return (many.get(n) ?? 1) > 1 ? `${n} ${k}` : n; };
  const room = set?.spec.room, boxes = Object.entries(set?.things ?? {}), list = ((set?.spec.things ?? []) as { id: string; turn?: number }[]);
  for (const i of f.items) many.set(called(i), (many.get(called(i)) ?? 0) + 1);
  for (const [id, [x0, x1, y0, y1, z0, z1]] of boxes) {
    const turn = Number(list.find((t) => t.id === id)?.turn) || 0, side = off(turn, 90) < 45 || off(turn, -90) < 45, w = x1 - x0, d = z1 - z0;          // the boxes lie along the walls; the front is the nearest side
    things.push({ name: name(id), x: (x0 + x1) / 2, z: (z0 + z1) / 2, w: side ? d : w, d: side ? w : d, turn: Math.round(turn / 90) * 90, face: turn, y0, y1, is: y0 < .2 && y1 < 1.5 && /chair|sofa|couch|stool|bench|seat|(^|_)bed($|_|\d)/.test(id) ? "seat" : "thing" });
  }
  const doors = ((room as { openings?: { kind: string; wall: string; at: number; w: number }[] } | null | undefined)?.openings ?? []);
  for (const k of ["door", "window"]) { const all = doors.filter((o) => o.kind === k); if (all.length) many.set(k, all.length); for (const o of all) {
    const at = { back: [o.at, -room!.d / 2, 0], front: [o.at, room!.d / 2, 180], left: [-room!.w / 2, o.at, 90], right: [room!.w / 2, o.at, -90] }[o.wall]; if (at) things.push({ name: name(k), x: at[0], z: at[1], w: o.w, d: .1, turn: at[2], y0: 0, y1: 2.1, is: k as "door" | "window" }); } }
  const grey = f.items.filter((i) => i.kind === "doorwall").length, panes = f.items.filter((i) => i.kind === "windowwall").length; if (grey) many.set("door", grey); if (panes) many.set("window", panes);
  const away = new Set<string>();                          // what is on its way: it is where it ends up, and does not make the place any larger
  for (const i of f.items) {
    if (i.way?.length) away.add(i.id); const end = i.way?.length ? placeOf(i, 1e3) : i;
    const [w, h, d] = i.size, base = { x: end.x, z: end.z, turn: end.turn, y0: i.y ?? 0, y1: (i.y ?? 0) + h }, t: Thing = { name: "", ...base, w, d, is: "thing" };
    if (i.kind === "doorwall") { for (const k of [-.33, .33]) { const [x, z] = world([k * w, 0], t); things.push({ ...t, name: "", x, z, w: w * .34, is: "wall" }); } things.push({ ...t, name: name("door"), w: w * .32, is: "door" }); continue; }
    if (i.kind === "windowwall") { things.push({ ...t, name: "", is: "wall" }, { ...t, name: name("window"), w: w * .44, is: "window" }); continue; }
    if (i.kind === "wall" && !i.name) { things.push({ ...t, is: "wall" }); continue; }
    things.push({ ...t, id: i.id, name: name(called(i)), is: SEATS.has(i.kind) ? "seat" : "thing", ...(CANOPY.has(i.kind) ? { y0: 2 } : {}) });
  }
  if (room) return { things, area: [-room.w / 2 + .05, room.w / 2 - .05, -room.d / 2 + .05, room.d / 2 - .05], closed: true, high: (room as { h?: number }).h ?? 2.7 };
  if (set?.spec.file && set.box) { const [w, h, d] = set.box; return { things, area: [-w / 2 + .15, w / 2 - .15, -d / 2 + .15, d / 2 - .15], closed: h > 2.2, high: h }; }
  const stays = things.filter((t) => !away.has(t.id ?? "")), homes = f.items.flatMap((i) => (i.way?.length ? [i.home ?? [i.x, i.z]] : [])), xs = [-2.5, 2.5, ...stays.flatMap((t) => [t.x - 1, t.x + 1]), ...homes.flatMap((h) => [h[0] - 1, h[0] + 1])], zs = [-2, 2.5, ...stays.flatMap((t) => [t.z - 1, t.z + 1]), ...homes.flatMap((h) => [h[1] - 1, h[1] + 1])];
  return { things, area: [Math.min(...xs) - .5, Math.max(...xs) + .5, Math.min(...zs) - .5, Math.max(...zs) + 1], closed: false, high: 20 };
}
const LOOKS: [number, string][] = [[0, "to the viewer"], [45, "to the front right"], [90, "to the right"], [135, "to the back right"], [180, "to the back"], [-135, "to the back left"], [-90, "to the left"], [-45, "to the front left"]];
/** The same for the model: one thing a line, in words. */
export function told(s: Scene): string {
  const [x0, x1, z0, z1] = s.area, part = (v: number, a: number, b: number, n: [string, string]) => { const k = (v - a) / (b - a); return k < .36 ? n[0] : k > .64 ? n[1] : ""; };
  const rows = s.things.filter((t) => t.name && t.y1 > .03).map((t) => {
    const at = [part(t.z, z0, z1, ["back", "front"]), part(t.x, x0, x1, ["left", "right"])].filter(Boolean).join(" ") || "middle", front = LOOKS.reduce((a, b) => (off(b[0], t.face ?? t.turn) < off(a[0], t.face ?? t.turn) ? b : a))[1];
    const near = s.things.filter((o) => o !== t && o.name && o.is === "thing" && o.y0 < .3 && o.y1 > .4 && far(mid(o), mid(t)) < (Math.max(o.w, o.d) + Math.max(t.w, t.d)) / 2 + .35).sort((a, b) => far(mid(a), mid(t)) - far(mid(b), mid(t)))[0], up = t.y0 > .3 && t.is === "thing";
    return `${t.name} — ${at}, ${t.is === "door" ? "a door" : t.is === "window" ? "a window" : `${t.w.toFixed(1)} m wide, ${(t.y1 - t.y0).toFixed(1)} m high, its front ${front}${t.is === "seat" ? ", a seat" : ""}`}${near ? `, ${up && into(mid(t), near, .02) ? "on" : "at"} the ${near.name}` : up ? ", hanging" : ""}`;
  });
  return `${s.closed ? `A room, ${(x1 - x0).toFixed(1)} m wide and ${(z1 - z0).toFixed(1)} m deep.` : "Open to the front."}\n${rows.slice(0, 60).join("\n")}`;
}

/** Where everybody is to begin with, so that "stay where you are" means something. */
export const standing = (f: Floor, s: Scene, moves: { key: string; name: string }[] = []) => f.actors.map((a) => { const p: P2 = [a.marks[0]?.x ?? 0, a.marks[0]?.z ?? 0], o = s.things.filter((t) => t.name && t.y0 < .5 && t.y1 > .2).sort((x, y) => far(mid(x), p) - far(mid(y), p))[0], does = a.marks.flatMap((m) => moves.filter((x) => m.act === "taken" && x.key === m.clip).map((x) => JSON.stringify(x.name))); return `${a.name} is now ${o && far(mid(o), p) < 2.5 ? `near the ${o.name}` : "in the middle of the place"}${does.length ? ` and does ${does.join(" and ")} (step "taken"; keep it unless the user wants something else)` : ""}.`; }).join("\n");

// ---- where one can stand, and the way there --------------------------------------------------------
const solid = (t: Thing) => t.is !== "door" && t.is !== "window" && t.y0 < .5 && t.y1 > .2;
const into = (p: P2, t: Thing, r: number) => { const q = local(p, t); return Math.abs(q[0]) < t.w / 2 + r && Math.abs(q[1]) < t.d / 2 + r; };
const within = (p: P2, s: Scene, m = .2) => p[0] > s.area[0] + m && p[0] < s.area[1] - m && p[1] > s.area[2] + m && p[1] < s.area[3] - m;
const free = (p: P2, s: Scene, r = R) => within(p, s) && !s.things.some((t) => solid(t) && into(p, t, r));
/** The nearest free spot. */
function nearest(p: P2, s: Scene): P2 { if (free(p, s)) return p; for (let r = .1; r < 4; r += .1) for (let a = 0; a < 360; a += 20) { const d = dir(a), q: P2 = [p[0] + d[0] * r, p[1] + d[1] * r]; if (free(q, s)) return q; } return p; }
const clear = (a: P2, b: P2, s: Scene) => { const n = Math.ceil(far(a, b) / .08); for (let i = 1; i < n; i++) if (!free([a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n], s)) return false; return true; };
/** The corners of a way from a to b round what stands there, without a itself. A spot inside something is left and reached straight. */
export function wayTo(a: P2, b: P2, s: Scene): P2[] {
  if (clear(a, b, s)) return [b];
  const g = .12, [x0, x1, z0, z1] = [Math.min(s.area[0], a[0], b[0]), Math.max(s.area[1], a[0], b[0]), Math.min(s.area[2], a[1], b[1]), Math.max(s.area[3], a[1], b[1])], W = Math.ceil((x1 - x0) / g) + 1, H = Math.ceil((z1 - z0) / g) + 1;
  const at = (k: number): P2 => [x0 + (k % W) * g, z0 + Math.floor(k / W) * g], of = (p: P2) => clamp(Math.round((p[0] - x0) / g), 0, W - 1) + clamp(Math.round((p[1] - z0) / g), 0, H - 1) * W, goal = of(b), from = of(a);
  const cost = new Float64Array(W * H).fill(Infinity), prev = new Int32Array(W * H).fill(-1), bad = new Uint8Array(W * H), shut = new Uint8Array(W * H), open: [number, number][] = [[0, from]];
  for (let k = 0; k < W * H; k++) bad[k] = free(at(k), s) ? 1 : 30;
  cost[from] = 0;
  while (open.length) {
    const [, k] = open.pop()!; if (k === goal) break; if (shut[k]) continue; shut[k] = 1;
    const cx = k % W, cz = Math.floor(k / W);
    for (let dx = -1; dx <= 1; dx++) for (let dz = -1; dz <= 1; dz++) {
      const x = cx + dx, z = cz + dz, n = x + z * W; if ((!dx && !dz) || x < 0 || z < 0 || x >= W || z >= H) continue;
      const c = cost[k] + Math.hypot(dx, dz) * bad[n]; if (c >= cost[n] - 1e-6) continue;
      cost[n] = c; prev[n] = k; const f = c + far(at(n), b) / g; let lo = 0, hi = open.length; while (lo < hi) { const m = (lo + hi) >> 1; if (open[m][0] > f) lo = m + 1; else hi = m; } open.splice(lo, 0, [f, n]);
    }
  }
  const way: P2[] = []; for (let k = goal; k !== from && k >= 0; k = prev[k]) way.unshift(at(k));
  way[Math.max(0, way.length - 1)] = b;
  const out: P2[] = []; let here = a, i = 0;
  while (i < way.length) { let j = i; for (let n = way.length - 1; n > i; n--) if (clear(here, way[n], s)) { j = n; break; } if (j === i && free(way[i], s) === false) while (j < way.length - 1 && !free(way[j], s)) j++; here = way[j]; out.push(here); i = j + 1; }
  return out.filter((p, n) => n === out.length - 1 || far(p, n ? out[n - 1] : a) > .15);
}

const SIDES: Record<string, number> = { front: 0, left: 90, right: -90, back: 180, behind: 180, "front left": 45, "front right": -45, "back left": 135, "back right": -135 };
const sideOf = (x?: string) => SIDES[String(x ?? "").toLowerCase().replace(/^(the|in|on|at|to|from)\s+/g, "").replace(/[-_]/g, " ").replace(/^(left|right) (front|back)$/, "$2 $1").trim()];
/** A free spot beside a thing. Without a side the one that is nearest to where they come from. */
function beside(t: Thing, side: string | undefined, from: P2, s: Scene, walks = false): P2 {
  if (t.is === "door" || t.is === "window") {
    const c: P2 = [(s.area[0] + s.area[1]) / 2, (s.area[2] + s.area[3]) / 2], n = dir(t.turn), k = (c[0] - t.x) * n[0] + (c[1] - t.z) * n[1] < 0 ? -1 : 1, out = (side === "back" || side === "behind") && !s.closed, d = out ? -.8 : t.is === "door" ? .38 : .5, p: P2 = [t.x + n[0] * k * d, t.z + n[1] * k * d];
    return out ? p : nearest(p, s);
  }
  const a = sideOf(side), sides = a === undefined ? [0, 90, -90, 180] : [a]; let best: [number, P2] = [Infinity, mid(t)];
  for (const k of sides) for (const gap of [.38, .5, .7, .95, 1.3]) for (const slip of [0, .3, -.3, .6, -.6]) {
    const [x, z] = dir(k), p = world([x * (t.w / 2 + gap) + z * slip * (Math.abs(x) < .1 ? 1 : 0), z * (t.d / 2 + gap) + x * slip * (Math.abs(z) < .1 ? 1 : 0)], t);
    if (!free(p, s)) continue;
    const c = gap * 2 + Math.abs(slip) + (a === undefined ? far(p, from) * .6 + (walks ? Math.max(0, 1.3 - far(p, from)) * 3 : 0) : 0); if (c < best[0]) best = [c, p];          // "walks to the table" is more than half a step
  }
  return best[0] < Infinity ? best[1] : nearest(mid(t), s);
}

// ---- who does what when ----------------------------------------------------------------------------
const PACE: Record<string, number> = { slow: .8, normal: 1.25, fast: 1.8, run: 3.3 }, LAST: Partial<Record<Act, number>> = { take: 1.9, open: 1.8, give: 1.6, bow: 1.6, reach: 1.3 };
const norm = (x: unknown) => String(x ?? "").toLowerCase().replace(/^@/, "").replace(/^(the|a|an)\s+/, "").replace(/[_\s-]+/g, " ").trim();
export interface Done { actors: Actor[]; cams: Cam[]; items: Item[]; seconds: number; plan: Record<string, unknown>; /** names in the plan that nothing goes by */ lost: string[]; /** when the plan says what light there is */ light?: Light }

/** What a model may have written in place of a list. */
const rows = <T,>(x: T[] | undefined | null): T[] => (Array.isArray(x) ? x.filter((y) => y && typeof y === "object") : []);
const words = (x: unknown, f: (s: string) => string): unknown => (typeof x === "string" ? f(x) : Array.isArray(x) ? x.map((y) => words(y, f)) : x && typeof x === "object" ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, words(v, f)])) : x);
/** The plan as it can be worked with: lists where lists belong, everybody once. */
function tidy(p: Plan): Plan {
  const people: NonNullable<Plan["people"]> = [];
  for (const x of rows(p.people)) { if (!x.who || typeof x.who !== "string") continue; const o = people.find((y) => norm(y.who) === norm(x.who)); if (o) o.steps = [...rows(o.steps), ...rows(x.steps)]; else people.push({ ...x, steps: rows(x.steps).filter((s) => s.do) }); }
  return { ...(Number(p.seconds) ? { seconds: Number(p.seconds) } : {}), people: people.slice(0, 6), cameras: rows(p.cameras).slice(0, 4), put: rows(p.put).filter((x) => x.kind && THINGS[x.kind]).slice(0, 8), ...(Array.isArray(p.things) ? { things: rows(p.things).filter((x) => x.what && x.do).slice(0, 10) } : {}), ...(p.light && typeof p.light === "object" && p.light.from ? { light: p.light } : {}) };
}
/** What a stage remembers of its plan: the words, who and which camera they became, and how those were left, to see what was moved by hand since. */
interface Kept { plan: Plan; who: Record<string, string>; cams: string[]; put: string[]; made: Record<string, string> }
/** The last plan as the stage is now: people by their present names, without who and what was deleted since. */
export function planNow(f: Floor): Kept | undefined {
  const k = f.plan as Partial<Kept> | undefined; if (!k?.plan || !k.who || !k.cams) return undefined;
  const p = tidy(k.plan), named = p.people!.map((x) => [x.who!, f.actors.find((a) => a.id === k.who![norm(x.who)])?.name] as const), now = (s: string) => named.find(([a, b]) => b && norm(a) === norm(s))?.[1] ?? s, cams = p.cameras!.map((c, n) => [c, k.cams![n]] as const).filter(([, id]) => f.cams.some((c) => c.id === id)), put = p.put!.map((c, n) => [c, k.put?.[n] ?? ""] as const).filter(([, id]) => f.items.some((i) => i.id === id));
  const plan = words({ ...p, people: p.people!.filter((_, n) => named[n][1]), cameras: cams.map(([c]) => c), put: put.map(([c]) => c) }, now) as Plan;
  return { plan, who: Object.fromEntries(plan.people!.map((x) => [norm(x.who), f.actors.find((a) => a.name === x.who)!.id])), cams: cams.map(([, id]) => id), put: put.map(([, id]) => id), made: k.made ?? {} };
}
const asPlace = (x: Place | string | undefined): Place => (typeof x === "string" ? { at: x } : x ?? {});
/** Works a plan into the stage. What was moved by hand stays when the plan says the same about it as before. */
export function direct(answer: Plan, f: Floor, set?: Set3, t: { cam: (n: number) => string; /** the performances out of videos, as the model was told of them */ moves?: { key: string; name: string }[] } = { cam: (n) => `Camera ${n}` }): Done {
  const lost = new Set<string>(), items = [...f.items], was = planNow(f), said = tidy(answer), plan: Plan = { ...said, people: said.people!.length ? said.people : was?.plan.people ?? [], cameras: said.cameras!.length ? said.cameras : was?.plan.cameras ?? [], put: said.put!.length ? said.put : was?.plan.put ?? [], ...(said.things ?? was?.plan.things ? { things: said.things ?? was!.plan.things } : {}), ...(said.light ?? was?.plan.light ? { light: said.light ?? was!.plan.light } : {}) }, people = plan.people!;
  const mine = people.map((p) => f.actors.find((a) => norm(a.name) === norm(p.who))), gone = new Set(Object.entries(was?.who ?? {}).filter(([n]) => people.every((p) => norm(p.who) !== n)).map(([, id]) => id)), stay = f.actors.filter((a) => !mine.includes(a) && !gone.has(a.id));          // who is not mentioned stays, and can be walked up to
  let scene = sceneOf(f, set);
  const thing = (n: unknown, s = scene) => { const k = norm(n); return k ? s.things.find((x) => x.name && norm(x.name) === k) ?? s.things.find((x) => x.name && norm(x.name).replace(/ \d+$/, "") === k) ?? s.things.find((x) => x.name && (norm(x.name).includes(k) || k.includes(norm(x.name)))) : undefined; };
  const person = (n: unknown) => { const i = people.findIndex((p) => norm(p.who) === norm(n)); if (i >= 0) return i; const k = stay.findIndex((a) => norm(a.name) === norm(n)); return k < 0 ? -1 : people.length + k; };
  const spot = (x: Place, from: P2, who: (n: number) => [P2, number] | undefined, s = scene, walks = false): P2 => {
    const i = person(x.at); if (i >= 0) { const o = who(i); if (o) { const a = sideOf(x.side), k = a === undefined ? angle(o[0], from) : o[1] + a, d = dir(k); for (const r of [.95, 1.15, .8, 1.4]) { const p: P2 = [o[0][0] + d[0] * r, o[0][1] + d[1] * r]; if (free(p, s)) return p; } return nearest([o[0][0] + d[0] * .95, o[0][1] + d[1] * .95], s); } return nearest([(s.area[0] + s.area[1]) / 2, (s.area[2] + s.area[3]) / 2], s); }
    const o = thing(x.at, s); if (o) return beside(o, x.side, from, s, walks);
    if (x.at && !/^(place|room|here|stage|ground|street|open|middle( of the (place|room))?)$/.test(norm(x.at))) lost.add(String(x.at));
    const [a, b, c, d] = s.area, w = String(x.side ?? "").toLowerCase(), px = /left/.test(w) ? .22 : /right/.test(w) ? .78 : .5, pz = /back/.test(w) ? .25 : /front/.test(w) ? .72 : .5; return nearest([a + (b - a) * px, c + (d - c) * pz], s);
  };
  const put: string[] = [], there = (was?.put ?? []).map((id) => f.items.find((i) => i.id === id)!);
  for (const x of plan.put!) {
    const near = asPlace(x.near), o = thing(near.at), size = THINGS[x.kind!][1], name = String(x.name ?? "").replace(/_/g, " ").trim();
    const k = there.findIndex((i) => i.kind === x.kind && (i.name ?? "") === name); if (k >= 0) { put.push(there[k].id); there.splice(k, 1); continue; }          // it was put there last time
    const top = o && SMALL.has(x.kind!) && o.y1 > .4 && o.y1 < 1.25 && o.is === "thing" ? o : undefined, beside_ = top && scene.things.filter((t) => t.is === "seat").sort((a, b) => far(mid(a), mid(top)) - far(mid(b), mid(top)))[0], lean: P2 = beside_ && far(mid(beside_), mid(top!)) < 1.6 ? [(beside_.x - top!.x) * .4, (beside_.z - top!.z) * .4] : [0, 0];          // small things go on the table, before a seat
    const laid = top ? [...items].filter((i) => Math.abs((i.y ?? 0) - top.y1) < .05 && into([i.x, i.z], top, 0)).map((i): P2 => [i.x, i.z]) : [], roomy = (q: P2) => laid.every((o) => far(o, q) > .24);
    const want: P2 = top ? world([clamp(local([top.x + lean[0], top.z + lean[1]], top)[0], -top.w / 2 + .2, top.w / 2 - .2), clamp(local([top.x + lean[0], top.z + lean[1]], top)[1], -top.d / 2 + .15, top.d / 2 - .15)], top) : spot(near, [0, 0], () => undefined), p: P2 = !top || roomy(want) ? want : Array.from({ length: 63 }, (_, n): P2 => world([(((n % 9) + .5) / 9 - .5) * (top.w - .2), ((Math.floor(n / 9) + .5) / 7 - .5) * (top.d - .15)], top)).filter(roomy).sort((a, b) => far(a, want) - far(b, want))[0] ?? want, turn = top ? top.turn : o ? Math.round(angle(p, mid(o)) / 15) * 15 : 0; const id = newId("i"); put.push(id); items.push({ id, kind: x.kind!, ...(name ? { name } : {}), x: round(p[0]), z: round(p[1]), ...(top ? { y: round(top.y1) } : {}), turn, size: [...size] as V3 }); scene = sceneOf({ ...f, items }, set);
  }

  // what moves by itself; said as before, it stays as it was left
  const same = JSON.stringify(said.things ?? null) === JSON.stringify(was?.plan.things ?? null) || !said.things, busy: number[] = [];
  const setOff = (stood: (k: number, at: number) => [P2, number] | undefined) => {
    busy.length = 0;
    const length = clamp(Number(plan.seconds) || f.seconds, 1, 20);
    for (const x of [...(was?.plan.things ?? []), ...said.things!]) { const n = items.findIndex((i) => i.id === thing(x.what)?.id); if (n >= 0) items[n] = resting(items[n]); }
    const begun = new Set<string>();
    for (const x of said.things!) {
      const o = thing(x.what), n = o?.id ? items.findIndex((i) => i.id === o.id) : -1, what = String(x.do).toLowerCase(); if (n < 0) { lost.add(String(x.what)); continue; }
      let i = items[n]; if (!begun.has(i.id)) { begun.add(i.id); i = resting(i); } const from = clamp(Number(x.from) || 0, 0, 19), until = Number(x.until) > from ? Number(x.until) : 0;
      /** "outside left": where the picture of the place ends, and some way on */
      const where = (p: Place, at: P2): P2 => { const w = String(p.side ?? p.at ?? "").toLowerCase(), [a, b, c, d] = scene.area, out = Math.max(...i.size) / 2 + 2.5; return /outside|out of|off/.test(w) ? (/left/.test(w) ? [a - out, at[1]] : /right/.test(w) ? [b + out, at[1]] : /back/.test(w) ? [at[0], c - out] : [at[0], d + out]) : beside_(p, at) ?? apart(p, spot(p, at, (k) => stood(k, until || from + 1), { ...scene, things: scene.things.filter((t) => t.id !== i.id) })); };
      const half = Math.max(i.size[0], i.size[2]) / 2, beside_ = (p: Place, at: P2): P2 | undefined => { const k = person(p.at), o = k >= 0 ? stood(k, until || from + 1) : undefined; if (!o) return undefined; const a = sideOf(p.side), d = dir(a === undefined ? angle(o[0], at) : o[1] + a), r = half + .6; return [o[0][0] + d[0] * r, o[0][1] + d[1] * r]; };
      const apart = (p: Place, q: P2): P2 => { const c = thing(p.at) && mid(thing(p.at)!), l = c ? far(c, q) : 0, more = Math.max(0, half - .25); return c && l > .05 ? [q[0] + ((q[0] - c[0]) / l) * more, q[1] + ((q[1] - c[1]) / l) * more] : q; };          // a car needs more room than somebody who stands there
      if (["move", "go", "drive", "roll"].includes(what) && x.to) {
        const last = i.way?.[i.way.length - 1]; if (x.start && !last) { const [a, b] = where(asPlace(x.start), [i.x, i.z]); i = { ...i, home: [i.x, i.z, i.turn], x: round(a), z: round(b) }; }
        const at: P2 = last ? [last.x, last.z] : [i.x, i.z], [a, b] = where(asPlace(x.to), at); if (!last) { i = { ...i, go: from, ...(WHEELS.test(i.kind) && far(at, [a, b]) > .3 ? { home: i.home ?? [i.x, i.z, i.turn], turn: Math.round(angle(at, [a, b])) } : {}) }; }
        const way = addWay(i, round(a), round(b), 20)!; if (until) way[way.length - 1].t = Math.max(until, (last?.t ?? from) + .3); i = { ...i, way }; busy.push(way[way.length - 1].t);
      } else if (["rise", "sink", "lift", "lower", "fall"].includes(what)) { const m = Math.abs(Number(x.metres) || 1), end = until || from + clamp(m / .6, .8, 6); i = { ...i, lift: { to: round(Math.max(0, (i.y ?? 0) + (/sink|lower|fall/.test(what) ? -m : m))), from, until: end } }; busy.push(end); }
      else if (["turn", "spin", "rotate"].includes(what)) { const end = until || Math.max(from + 1, length); i = { ...i, spin: { by: Number(x.degrees) || 360, from, until: end } }; }
      items[n] = i;
    }
  };
  if (!same) { setOff((k) => { const m = (k < people.length ? mine[k] : stay[k - people.length])?.marks[0]; return m ? [[m.x, m.z], m.face ?? 0] : undefined; }); scene = sceneOf({ ...f, items }, set); }

  // everybody is worked out three times: whom they turn to is only known when the others have their times, and the camera when all have
  let grabs: { id: string; i: number; from: number; until?: number }[] = []; const carried = (i: Item) => Math.max(...i.size) <= 1.05 && !WHEELS.test(i.kind);
  let marks: Mark[][] = people.map(() => []), lens: P2 | null = null, T = 0;
  const row_ = (i: number) => (i < people.length ? marks[i] : stay[i - people.length]?.marks) ?? [], claims = new Map<Thing, number[]>();
  /** The seat somebody gets: a wide one has room for several, from a single one that is taken they go to the next. */
  const claim = (i: number, o: Thing): Thing => { const on = claims.get(o) ?? [], room = o.w < 1.1 ? 1 : Math.floor(o.w / .6); if (on.includes(i)) return o; if (on.length >= room) { const next = scene.things.filter((x) => x.is === "seat" && x !== o && ((claims.get(x) ?? []).includes(i) || (claims.get(x) ?? []).length < (x.w < 1.1 ? 1 : Math.floor(x.w / .6)))).sort((a, b) => far(mid(a), mid(o)) - far(mid(b), mid(o)))[0]; if (next) return claim(i, next); } claims.set(o, [...on, i]); return o; };
  const stands = (i: number, at: number): [P2, number] | undefined => { const m = row_(i); if (!m?.length) return undefined; const p = poseAt({ marks: m } as Actor, at); return [[p.x, p.z], p.face]; };
  /** When somebody has got to where they stay. */
  const settled = (i: number) => { const m = row_(i); let t = 0; m.forEach((x, n) => { if (n && (Math.hypot(x.x - m[n - 1].x, x.z - m[n - 1].z) > .05)) t = x.t + (x.seat ? .6 : 0); }); return t; };
  const run = (squeeze: number) => {
    const out: Mark[][] = []; grabs = [];
    people.forEach((p, i) => {
      const start = asPlace(p.start), steps = [...p.steps!], first = steps[0], begin = thing(start.at), bench = first?.do === "sit" ? thing(first.on ?? asPlace(first.to).at) : begin?.is === "seat" && !start.side ? begin : undefined, seat0 = bench && bench.is !== "door" && bench.is !== "window" ? claim(i, bench) : undefined;
      const others = (n: number) => stands(n, 0) ?? (out[n]?.length ? [[out[n][0].x, out[n][0].z], out[n][0].face ?? 0] as [P2, number] : undefined);
      let here: P2, seat: Thing | undefined, at = 0;
      const row: Mark[] = [], add = (m: Partial<Mark>) => { const k: Mark = { t: round(at), x: round(here[0]), z: round(here[1]), stay: 0, act: "stand", ...m }; row.push(k); return k; };
      const look = (to: Step["to"] | undefined): number | undefined => {
        const n = asPlace(to).at; if (!n) return undefined; if (norm(n) === "camera") return lens ? angle(here, lens) : undefined;
        const k = person(n); if (k >= 0 && k !== i) { const o = stands(k, at + .3); return o && far(o[0], here) > .1 ? angle(here, o[0]) : undefined; }
        const o = thing(n); if (!o) return undefined; const q = local(here, o), m = world([clamp(q[0], -o.w / 2, o.w / 2), clamp(q[1], -o.d / 2, o.d / 2)], o); return far(m, here) > .05 ? angle(here, m) : angle(here, mid(o));
      };
      const sitAt = (o: Thing): [P2, number, P2] => {                        // on it, which way, and where the feet were before
        const desk = scene.things.filter((x) => x !== o && x.name && x.is === "thing" && x.y0 < .3 && x.y1 > .55 && x.y1 < 1.15).sort((a, b) => far(mid(a), mid(o)) - far(mid(b), mid(o)))[0], open = /stool/.test(o.name), turn = open && desk && far(mid(desk), mid(o)) < 1.4 ? angle(mid(o), mid(desk)) : o.face ?? o.turn;
        const deep = o.d > 1 ? o.d / 2 - .45 : o.d * .04, crowd = claims.get(o) ?? [], slot = crowd.length > 1 && crowd.includes(i) ? (crowd.indexOf(i) - (crowd.length - 1) / 2) * Math.min(.62, (o.w - .5) / (crowd.length - 1)) : 0, on = world([slot, 0], o), n = dir(turn), sit: P2 = [on[0] + n[0] * deep, on[1] + n[1] * deep], tries: P2[] = [0, 50, -50, 90, -90, 140, -140, 180].flatMap((a) => [o.d / 2 + .3, o.d / 2 + .5].map((r): P2 => { const d = dir(turn + a); return [on[0] + d[0] * r, on[1] + d[1] * r]; }));
        return [sit, turn, tries.find((q) => free(q, scene, .16)) ?? nearest(tries[0], scene)];
      };
      const apart = (p: P2, me: number, whom: number, starts = false): P2 => {                 // not where somebody else ends up
        const taken = [...people, ...stay].flatMap((_, k) => { if (k === me || k === whom) return []; const o = k < people.length ? (out[k]?.length ? out[k] : starts ? [] : marks[k]) : row_(k), z = starts ? o[0] : o[o.length - 1]; return z ? [[z.x, z.z] as P2] : []; }), ok = (q: P2) => free(q, scene) && taken.every((o) => far(o, q) > .62);
        if (!taken.length || ok(p)) return p; for (let r = .2; r < 2.5; r += .15) for (let a = 0; a < 360; a += 30) { const d = dir(a), q: P2 = [p[0] + d[0] * r, p[1] + d[1] * r]; if (ok(q)) return q; } return p;
      };
      const stop = () => { const m = row[row.length - 1]; m.stay = round(Math.max(0, at - m.t)); return m; };
      const walk = (to: P2, v: number, along?: Act) => { const n = row.length; for (const q of wayTo(here, to, scene)) { const d = far(here, q); if (d < .05) continue; const m = stop(); if (along) m.along = along; at += Math.max(.35, d / v + (row.length < 2 ? .25 : 0)); here = q; add({}); } return row.length > n; };
      const rise = () => { if (!seat) return; const [, turn, feet] = sitAt(seat), m = stop(); m.face ??= turn; at += .75; here = feet; seat = undefined; add({ face: turn }); };
      const own = mine[i]?.marks[0];
      if (seat0 && (first?.do !== "sit" || !start.at || begin === bench || (begin && far(mid(begin), mid(bench!)) < 1.3))) { const [on, turn] = sitAt(seat0); here = on; seat = seat0; add({ seat: true, act: "sit", face: turn }); if (first?.do === "sit") steps.shift(); }
      else if (!p.start && own) { here = [own.x, own.z]; add(own.face === undefined ? {} : { face: own.face }); }
      else { here = apart(spot(start, [0, 0], others), i, -1, true); const o = begin && begin.is !== "door" && begin.is !== "window" ? (steps.length && steps[0].do === "walk" ? undefined : sideOf(start.side) === 0 && begin.is === "seat" ? begin.face ?? begin.turn : look(start)) : undefined; add(o === undefined ? {} : { face: round(o) }); }
      for (const h of [p.has ?? []].flat()) { const o = thing(h), it = o?.id ? items.find((x) => x.id === o.id && carried(x)) : undefined; if (it) grabs.push({ id: it.id, i, from: 0 }); else if (h) lost.add(String(h)); }
      steps.forEach((s, n) => {
        const what = String(s.do).toLowerCase(), hold = clamp(Number(s.for) || LAST[what as Act] || (what === "stand" ? 1 : 1.5), .3, 20) / (Number(s.for) > 1 ? squeeze : 1);
        if (what === "walk" || what === "run" || what === "go") {
          const place = asPlace(s.to ?? s.on), to = thing(place.at), v = (what === "run" ? PACE.run : PACE[String(s.pace ?? "normal")] ?? PACE.normal) * (s.pace === "slow" ? Math.min(1.1, squeeze) : squeeze), next = steps[n + 1];
          if (next?.do === "sit" && to && to === thing(next.on ?? asPlace(next.to).at)) return;                       // sitting down goes there by itself
          rise(); const along = ACTS.includes(s.with as Act) && s.with !== "sit" && s.with !== "stand" ? s.with as Act : undefined, whom = person(place.at), goal = apart(spot(place, here, (k) => stands(k, Math.max(at + 1, settled(k))), scene, true), i, whom);
          walk(goal, v, along); if (!next || !next.to) { const a = look(s.to); if (a !== undefined && !(to?.is === "door" && !next)) row[row.length - 1].face = round(a); } if (along) row[row.length - 1].act = along; return;
        }
        if (what === "sit") {
          const name = s.on ?? asPlace(s.to).at, named = thing(name); if (name && !named) lost.add(String(name));
          const want = named ?? [...scene.things].filter((x) => x.is === "seat").sort((a, b) => far(mid(a), here) - far(mid(b), here))[0], o = want && claim(i, want);
          if (!o) { add({ act: "sit", seat: true }); at += hold; return; }
          if (seat !== o) { rise(); const [on, turn, feet] = sitAt(o), v = (steps[n - 1]?.do === "walk" ? PACE[String(steps[n - 1].pace ?? "normal")] ?? PACE.normal : PACE.normal) * squeeze; if (walk(feet, v) || row[row.length - 1].t >= at - .01) row[row.length - 1].face = round(turn); else { stop(); add({ face: round(turn) }); } at += .5; stop(); at += .6; here = on; seat = o; add({ seat: true, act: "sit", face: round(turn) }); at += .6; }
          at += Number(s.for) ? hold : 0; return;
        }
        if (what === "taken") {
          const move = t.moves?.find((x) => norm(x.name) === norm(s.clip)), long = move && TAKEN.get(move.key), a = look(s.to); if (!move) { if (s.clip) lost.add(String(s.clip)); return; }
          const last = row[row.length - 1], m = last.t >= at - .01 && last.act === "stand" ? last : add(seat ? { seat: true } : {}); m.act = "taken"; m.clip = move.key; if (a !== undefined && !seat) m.face = round(a); at += long ? secondsOf(long) : hold;
          if (long && !seat) { m.stay = round(at - m.t); const p = poseAt({ marks: row, height: mine[i]?.height ?? 1.7 } as Actor, at); here = [p.x, p.z]; }          // it may have led them away
          return;
        }
        const open = grabs.filter((g) => g.i === i && g.until === undefined);
        if (what === "put" || what === "drop") { const a = look(s.to), last = row[row.length - 1], m = last.t >= at - .01 && last.act === "stand" ? last : add(seat ? { seat: true } : {}); m.act = "reach"; if (a !== undefined && !seat) m.face = round(a); for (const g of open) g.until = round(at + .7); at += Math.max(1.1, Number(s.for) || 0); return; }
        const got = what === "take" ? thing(asPlace(s.to).at ?? s.on) : undefined, grab = got?.id ? items.find((x) => x.id === got.id && carried(x)) : undefined;
        const holds = !open.length && ["stand", "look"].includes(what) && ["take", "carry"].includes(row[row.length - 1].act) && !seat, act: Act = holds ? "carry" : ACTS.includes(what as Act) ? what as Act : "stand", a = look(s.to);
        const other = act === "give" ? person(asPlace(s.to).at) : -1; if (other >= 0 && other !== i) { const t0 = settled(other); if (t0 > at && t0 - at < 8) at = t0; const o = stands(other, at); if (o && !seat && far(o[0], here) > 1.3) walk(spot({ at: people[other].who }, here, (k) => stands(k, at)), PACE.normal * squeeze); }          // it is handed over when the other one is there
        if (seat && act === "stand") rise();
        const last = row[row.length - 1], fresh = last.t >= at - .01 && (last.act === "stand" || row[row.length - 2]?.along === last.act) || (last.act === "sit" && last.t >= at - .65 && last.head === undefined && n > 0 && steps[n - 1].do === "sit" && !steps[n - 1].for) || (seat && row.length === 1 && last.act === "sit" && at === 0), m = fresh ? last : add(seat ? { seat: true } : {});
        m.act = act === "look" && a !== undefined ? "stand" : act; if (seat) { m.seat = true; if (m.act === "stand") m.act = "sit"; if (a !== undefined) m.head = round(a); m.face ??= row.slice().reverse().find((x) => x.face !== undefined)?.face; } else if (a !== undefined) m.face = round(a);
        if (grab) { const b = grabs.find((g) => g.id === grab.id && g.until === undefined); if (b) b.until = round(at + .9); grabs.push({ id: grab.id, i, from: round(at + .9) }); }
        if (act === "give" && open.length) { const g = open[open.length - 1]; g.until = round(at + .8); if (other >= 0) grabs.push({ id: g.id, i: other, from: g.until }); }
        at += hold; if (act === "give" && grabs.some((g) => g.i === i && g.until !== undefined)) add({ ...(seat ? { seat: true, act: "sit" } : {}), face: m.face });          // and the hands come down again
      });
      out.push(row); T = Math.max(T, at);
    });
    marks = out;
  };
  const want = clamp(Number(plan.seconds) || f.seconds, 1, 20);
  for (let n = 0; n < 3; n++) { T = 0; run(1); } let squeeze = 1;
  if (T > want) { squeeze = Math.min(1.3, T / want); for (let n = 0; n < 2; n++) { T = 0; run(squeeze); } }
  const near_ = !same && said.things!.some((x) => [x.to, x.start].some((p) => person(asPlace(p).at) >= 0));
  if (near_) { setOff((k, at) => stands(k, at)); }          // now that it is known where they are by then, and which way they look
  const before = items.map((i) => (i.held?.some((h) => h.plan) ? { ...i, held: i.held.filter((h) => !h.plan) } : i)), sure = JSON.stringify(was?.plan.people ?? null) !== JSON.stringify(plan.people);
  const inHands = (who: (k: number) => string) => { if (!sure) return; before.forEach((i, n) => { const mine_ = grabs.filter((g) => g.id === i.id).sort((a, b) => a.from - b.from), both = i.kind === "book" || i.size[0] > .4; if (i.held?.length && !mine_.length) { items[n] = i; return; } const { held: _h, ...rest } = i; items[n] = mine_.length ? { ...rest, held: mine_.map((g): Hold => ({ by: who(g.i), hand: both ? "both" : "R", from: g.from, ...(g.until === undefined ? {} : { until: g.until }), plan: true })) } : rest; }); };
  T = Math.max(T, ...busy.map((x) => Math.min(20, x)));
  const seconds = T > want + .15 ? Math.min(20, Math.ceil(T * 2) / 2) : want;

  const hash = (x: unknown) => JSON.stringify(x), made: Record<string, string> = {}, spare: Actor[] = [], ids = people.map((p, i) => mine[i] ?? (spare.push(newActor({ actors: [...f.actors, ...spare], seconds }, p.who!.slice(0, 40), [0, 0, 0, 0])), spare[spare.length - 1]));
  /** The same words as last time, and moved by hand since: then that counts. */
  const hands = (id: string, now: unknown, words_: unknown, last: unknown) => last !== undefined && hash(words_) === hash(last) && was?.made[id] !== undefined && was.made[id] !== hash(now);
  const built = () => { const made_ = people.map((p, i) => { const a = ids[i], keep = mine[i] && hands(a.id, a.marks, p, was?.plan.people?.find((x) => norm(x.who) === norm(p.who))); made[a.id] = keep ? was!.made[a.id] : hash(marks[i]); return keep ? a : { ...a, marks: marks[i] }; }); return [...f.actors.filter((a) => !gone.has(a.id)).map((a) => made_.find((x) => x.id === a.id) ?? a), ...made_.filter((a) => !f.actors.some((x) => x.id === a.id))]; };
  const whose = (k: number) => (k < people.length ? ids[k].id : stay[k - people.length].id); inHands(whose);
  let g: Floor = { ...f, items, seconds, actors: built() };
  const fresh = plan.cameras!.map(() => newId("c")), bare = ({ name: _n, id: _i, guide: _g, cut: _c, ...x }: Cam) => x, calm = hash(was?.plan.people) === hash(plan.people);
  const filmed = () => plan.cameras!.map((c, n) => {
    const o = was ? f.cams.find((x) => x.id === was.cams[n]) : f.cams[n], put = place(c, g, scene, lost, o), id = o?.id ?? fresh[n], cut: Cam["cut"] = o?.cut && o.cut[0] < seconds - .5 ? [o.cut[0], Math.min(o.cut[1], seconds)] : undefined;
    if (o && calm && hands(id, bare(o), c, was?.plan.cameras?.[n])) { made[id] = was!.made[id]; return o; }
    const now: Cam = { ...newCam({ seconds }, o?.name ?? t.cam(f.cams.length + n + 1 - Math.min(f.cams.length, was?.cams.length ?? f.cams.length)), [put.pos, put.aim, put.lens]), ...put, id, ...(o?.guide ? { guide: o.guide } : {}), ...(cut ? { cut } : {}) }; made[id] = hash(bare(now)); return now;
  });
  let cams = filmed();
  if (cams[0] && people.some((p) => p.steps!.some((s) => norm(asPlace(s.to).at) === "camera"))) { lens = [cams[0].pos[0], cams[0].pos[2]]; run(squeeze); if (near_) setOff((k, at) => stands(k, at)); inHands(whose); g = { ...g, items, actors: built() }; cams = filmed(); }
  const rest = f.cams.filter((c) => !cams.some((x) => x.id === c.id) && !(cams.length && was?.cams.includes(c.id)));
  const kept: Kept = { plan, who: Object.fromEntries(people.map((p, i) => [norm(p.who), ids[i].id])), cams: cams.map((c) => c.id), put, made };
  const sun = said.light, SIDE: [RegExp, number][] = [[/back.*left|left.*back/, 45], [/back.*right|right.*back/, -45], [/front.*left|left.*front/, 135], [/front.*right|right.*front/, -135], [/left/, 90], [/right/, -90], [/back|behind/, 0], [/./, 180]];          // as the first camera sees it
  const light: Light | undefined = sun && !set && cams[0] && JSON.stringify(sun) !== JSON.stringify(was?.plan.light) ? { from: Math.round(angle([cams[0].pos[0], cams[0].pos[2]], [cams[0].aim[0], cams[0].aim[2]]) + SIDE.find(([k]) => k.test(String(sun.from).toLowerCase()))![1]), high: /low/.test(String(sun.height)) ? 18 : /high|above/.test(String(sun.height)) || /above/.test(String(sun.from)) ? 70 : 42, tone: sun.tone === "warm" || sun.tone === "cool" ? sun.tone : "neutral", soft: !!sun.soft } : undefined;
  return { actors: g.actors, items, seconds, ...(light ? { light } : {}), cams: [...cams, ...rest], lost: [...lost], plan: kept as unknown as Record<string, unknown> };
}

// ---- a place for the camera ------------------------------------------------------------------------
/** How much of a grown person the picture holds from bottom to top, how long a lens, and how high it aims, in shares of the person. */
const FRAME: Record<string, [number, number, number]> = { close: [.62, 50, .9], medium: [1.05, 38, .76], full: [2.15, 30, .5], wide: [3.7, 24, .46] };
const HIGH: Record<string, number> = { low: .55, eye: 1.5, high: 2.35, top: 3.6 };
const MOVE: Record<string, [Move, number]> = { in: ["in", 1], "push in": ["in", 1], out: ["out", 1], "pull out": ["out", 1], left: ["left", 1], right: ["right", 1], up: ["up", .8], down: ["down", .8], "orbit left": ["orbitL", 45], "orbit right": ["orbitR", 45], orbit: ["orbitR", 45], "pan left": ["panL", 30], "pan right": ["panR", 30], follow: ["track", 0], track: ["track", 0], still: ["still", 0] };
const frameOf = (x: unknown) => FRAME[String(x ?? "").toLowerCase()] ?? FRAME.full;
/** Does a thing stand between the two? */
function between(a: V3, b: V3, t: Thing): boolean {
  const p = local([a[0], a[2]], t), q = local([b[0], b[2]], t), lo = [-t.w / 2, t.y0, -t.d / 2], hi = [t.w / 2, t.y1, t.d / 2], o = [p[0], a[1], p[1]], d = [q[0] - p[0], b[1] - a[1], q[1] - p[1]]; let s = 0, e = .97;
  for (let i = 0; i < 3; i++) { if (Math.abs(d[i]) < 1e-9) { if (o[i] < lo[i] || o[i] > hi[i]) return false; continue; } const u = (lo[i] - o[i]) / d[i], v = (hi[i] - o[i]) / d[i]; s = Math.max(s, Math.min(u, v)); e = Math.min(e, Math.max(u, v)); if (s > e) return false; }
  return true;
}
/** Tries the wanted side and framing first, then what is near to it, and takes the one with the best view: nobody hidden or cut off, nothing in front of the lens. */
type Put = Pick<Cam, "pos" | "aim" | "lens" | "move" | "amount" | "from" | "to" | "follow" | "also">;
export function place(c: Shot, f: Floor, s: Scene, lost: Set<string>, was?: Cam): Put {
  const [bad, go] = tried(c, f, s, lost, was), first = Array.isArray(c.move) ? c.move.find((m) => /follow|track/.test(String(typeof m === "string" ? m : m?.do))) : c.move, word = String((typeof first === "string" ? first : first?.do) ?? "");
  if (!/follow|track/i.test(word)) return go;
  // where there is no room to go along, a camera that stays and turns with them sees more
  const [worse, stay] = tried({ ...c, watch: true, move: (Array.isArray(c.move) ? c.move : []).filter((m) => !/follow|track/i.test(String(typeof m === "string" ? m : m?.do))) }, f, s, lost, was);
  return worse + 9 < bad ? stay : go;
}
function tried(c: Shot, f: Floor, s: Scene, lost: Set<string>, was?: Cam): [number, Put] {
  // of two moves the one that says where the camera is comes first, in or out goes along with it
  const said = (Array.isArray(c.move) ? c.move : [c.move]).map((m): Move1 => (typeof m === "string" ? { do: m } : m ?? {})), wordOf = (m: Move1) => String(m.do ?? "still").toLowerCase().replace(/[-_]/g, " "), known = said.filter((m) => MOVE[wordOf(m)] && MOVE[wordOf(m)][0] !== "still"), dolly = (m: Move1) => /^(push )?in$|^(pull )?out$/.test(wordOf(m));
  const mv = known.find((m) => !dolly(m)) ?? known[0] ?? {}, extra = known.find((m) => m !== mv && MOVE[wordOf(m)][0] !== MOVE[wordOf(mv)][0]), word = wordOf(mv), [move, usualBy] = MOVE[word] ?? MOVE.still, T = lengthOf(f), ratio = ratioOf(f), when = String(mv.when ?? extra?.when ?? "all");
  const from = when === "end" ? T * .5 : T * .04, to = when === "start" ? T * .5 : T * .96, names = (Array.isArray(c.on) ? c.on : [c.on]).map(norm), all = names.includes("all") || names.length > 1, who = all ? f.actors.filter((a) => names.includes("all") || names.includes(norm(a.name))) : f.actors.filter((a) => norm(a.name) === names[0]);
  const obj = who.length ? undefined : s.things.find((x) => x.name && norm(x.name) === names[0]) ?? s.things.find((x) => x.name && names[0] && norm(x.name).includes(names[0])); if (!who.length && !obj && c.on && !all) lost.add(String(c.on));
  const crew = who.length ? who : obj ? [] : f.actors, one = crew.length === 1 ? crew[0] : undefined, tall = one?.height ?? 1.7, goesOff = !!one && Array.from({ length: 9 }, (_, i) => poseAt(one, (T * i) / 8)).some((q, _, l) => Math.hypot(q.x - l[0].x, q.z - l[0].z) > .4), follow = one && (move === "track" || (c.watch && goesOff && !/^pan/.test(word))) ? one.id : undefined;          // there is nothing to watch in somebody who stays
  const orbit = move === "orbitL" || move === "orbitR", key = move === "in" || (move === "still" && follow) ? to : move === "track" ? T * .5 : orbit || move === "out" ? from : undefined;          // the moment the wanted side and framing are for
  const times = Array.from({ length: 13 }, (_, i) => (T * i) / 12), spots = (t: number) => crew.map((a) => poseAt(a, t)), mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / Math.max(1, v.length);
  const moment = key !== undefined ? [key] : times;
  // what goes past on its own belongs into a picture of everything, and can stand in the way of any
  const movers = f.items.filter((i) => i.way?.length && Math.max(...i.size) > .6), grand = !obj && !!movers.length && (names.includes("all") || /wide|full/.test(String(c.shot ?? "full"))), ends = grand ? movers.map((i) => placeOf(i, T)) : [], lean = (v: number, e: number[]) => (e.length ? v * .68 + mean(e) * .32 : v);
  const hx = obj ? obj.x : lean(mean(moment.flatMap((t) => spots(t).map((p) => p.x))), ends.map((e) => e.x)), hz = obj ? obj.z : lean(mean(moment.flatMap((t) => spots(t).map((p) => p.z))), ends.map((e) => e.z)), low = obj ? 1 : one && poseAt(one, moment[moment.length - 1]).seat > .5 ? .74 : 1;
  const face = one ? poseAt(one, key ?? (movers.length ? T * .05 : T * .5)).face : 0, side = SIDES[String(c.from ?? "front").toLowerCase().replace(/[-_]/g, " ").trim()] ?? 0, goal = frameOf(move === "in" && mv.to ? mv.to : c.shot), all_: { x: number; z: number }[] = [...moment.flatMap(spots), ...ends], spread = grand || crew.length > 1 || (one && !follow && key === undefined) ? Math.max(0, ...all_.flatMap((a) => all_.map((b) => Math.hypot(a.x - b.x, a.z - b.z)))) : 0;          // a camera that stays has to hold all the way they go
  const size = obj ? Math.max(obj.y1 - obj.y0, obj.w / ratio) * (goal[0] / 1.5 + .4) : Math.max(goal[0] * (tall / 1.7), (spread + .9) / ratio), aimY = obj ? (obj.y0 + obj.y1) / 2 : tall * goal[2] * low, eye = Math.min((HIGH[String(c.height ?? "eye").toLowerCase()] ?? HIGH.eye) * (c.height && c.height !== "eye" ? 1 : low < 1 ? .85 : 1), s.high - .25);
  const start = one && follow ? poseAt(one, 0) : { x: hx, z: hz }, reach = (h: number, l: number) => h / 2 / Math.tan((fovOf(l, ratio) * rad) / 2), blocks = s.things.filter((x) => movers.every((i) => i.id !== x.id)).filter((x) => x.is === "wall" || (x.is !== "door" && x.is !== "window" && x.y1 > .5)), seats = new Set(crew.flatMap((a) => times.map((t) => poseAt(a, t)).filter((p) => p.seat > .5).flatMap((p) => blocks.filter((x) => x.is === "seat" && into([p.x, p.z], x, .1)))));
  let best: [number, Put] | undefined;
  for (const way of word === "orbit" ? ["orbitR", "orbitL"] as Move[] : [move]) for (const turn of [0, 18, -18, 36, -36, 58, -58, 75, -75, 95, -95, 120, -120, 180]) for (const l of [goal[1], goal[1] * .78, 24, 20, 17]) for (const k of [1, .8, 1.2]) {
    if (l > goal[1]) continue;
    const d = reach(size, l) * k, n = dir(face + side + turn), pos: V3 = [hx + n[0] * d, clamp(eye, aimY - d * .4, aimY + d * .95), hz + n[1] * d], aim: V3 = [follow ? start.x : hx, aimY, follow ? start.z : hz];
    const big = mv.to && move === "in" ? frameOf(c.shot)[0] : mv.to && move === "out" ? frameOf(mv.to)[0] : 0, by = orbit ? clamp(Math.abs(Number(mv.degrees) || usualBy), 5, 360) : move === "panL" || move === "panR" ? clamp(Math.abs(Number(mv.degrees) || usualBy), 5, 180) : move === "in" || move === "out" ? clamp(big ? Math.abs(reach(big, l) - reach(goal[0], l)) * k : Number(mv.metres) || usualBy, .2, 4) : clamp(Number(mv.metres) || usualBy, 0, 6);
    if (move === "in") { const e: P2 = [pos[0] - hx, pos[2] - hz], m = Math.hypot(...e) || 1; pos[0] += (e[0] / m) * by; pos[2] += (e[1] / m) * by; }          // where it has to begin to end up there
    if (move === "track" && one) { const p = poseAt(one, key!); pos[0] += start.x - p.x; pos[2] += start.z - p.z; aim[0] = start.x; aim[2] = start.z; }
    const [too, tooBy] = extra ? MOVE[wordOf(extra)] : [undefined, 0], also = !extra || !too ? undefined : { move: too, amount: round(dolly(extra) ? clamp(extra.to ? Math.abs(reach(goal[0], l) - reach(frameOf(extra.to)[0], l)) * k : Number(extra.metres) || tooBy, .2, 4) : /orbit|pan/.test(wordOf(extra)) ? clamp(Math.abs(Number(extra.degrees) || tooBy), 5, 360) : clamp(Number(extra.metres) || tooBy, 0, 6)) };
    const cam: Cam = { id: "", name: "", pos, aim, lens: l, move: way, amount: by, from, to, ...(follow ? { follow } : {}), ...(also ? { also } : {}) };
    const wantsFace = Math.abs(side) <= 60 && !orbit, shows = one && Math.abs(side) <= 90 ? Math.max(0, off(side + turn, 0) - 100) : 0;       // the face was wanted
    let bad = Math.abs(turn) / 9 + shows / 2.5 + Math.abs(Math.log(k)) * 6 + (goal[1] - l) / 7 + (was && f.plan && Math.hypot(was.pos[0] - pos[0], was.pos[2] - pos[2]) < .4 ? -1.5 : 0);
    for (const t of times) {
      const v = camAt(cam, t, f), p: P2 = [v.pos[0], v.pos[2]];
      const early = t < T * .1 ? 2.5 : 1;                                              // the picture a shot opens on counts most
      if (s.closed && !within(p, s, .12)) bad += 22 * early; if (v.pos[1] > s.high - .1) bad += 5;
      if (blocks.some((x) => v.pos[1] < x.y1 + .1 && v.pos[1] > x.y0 - .1 && into(p, x, x.is === "wall" ? .12 : .18))) bad += 22 * early;
      for (const i of movers) {
        const q = placeOf(i, t), box: Thing = { name: "", x: q.x, z: q.z, w: i.size[0], d: i.size[2], turn: q.turn, y0: q.y, y1: q.y + i.size[1], is: "thing" }; if (into(p, box, .3) && v.pos[1] < box.y1 + .2) bad += 12 * early;
        for (const a of crew) { const w = poseAt(a, t); if (between(v.pos, [w.x, a.height * .8, w.z], box)) bad += 4; }
        if (grand && t > T * .5) { const [x, , z] = seen([q.x, q.y + i.size[1] / 2, q.z], v, ratio); if (z < .3 || Math.abs(x) > .95) bad += 2.5; }
      }
      for (const a of f.actors) { const q = poseAt(a, t); if (Math.hypot(q.x - p[0], q.z - p[1]) < .5 && v.pos[1] < a.height + .15) bad += 7 * early; }
      if (one && wantsFace) { const q = poseAt(one, t); bad += grand && t > T * .5 ? 0 : Math.max(0, off(angle([q.x, q.z], p), q.face) - 95) / 30; }
      for (const a of crew) {
        const q = poseAt(a, t), top = a.height * (q.seat > .5 ? .75 : 1), head: V3 = [q.x, top * .92, q.z], chest: V3 = [q.x, top * .68, q.z], [x, y, z] = seen(head, v, ratio);
        if (z < .25 || Math.abs(x) > 1) bad += 6; else if (Math.abs(x) > .86 || Math.abs(y) > 1) bad += 2.5;
        for (const point of [head, chest]) if (blocks.some((o) => !seats.has(o) && between(v.pos, point, o))) bad += point === head ? 3 : 1.6;
        for (const o of f.actors) if (o !== a) { const w = poseAt(o, t), e = angle(p, [q.x, q.z]), g = angle(p, [w.x, w.z]); const near = Math.hypot(w.x - p[0], w.z - p[1]); if (near < Math.hypot(q.x - p[0], q.z - p[1]) && off(e, g) < Math.min(50, 4 + 16 / Math.max(.3, near))) bad += 2.4 * early; }
      }
      if (obj) { const at: V3 = [obj.x, (obj.y0 + obj.y1) / 2, obj.z]; if (blocks.some((o) => o !== obj && between(v.pos, at, o))) bad += 3; }
    }
    if (!best || bad < best[0]) best = [bad, { pos: pos.map(round) as V3, aim: aim.map(round) as V3, lens: Math.round(l), move: way, amount: round(by), from: round(from), to: round(to), follow: follow ?? "", ...(also ? { also } : {}) }];
  }
  return best!;
}
