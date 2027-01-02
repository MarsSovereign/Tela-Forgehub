// The 3D stage without the picture: what is in it, where everybody is at a moment, where a camera looks, what is worth a word, and the words for H3.
// Metres; x to the right, y up, z towards the viewer. An angle of 0 looks along +z, 90 along +x. Seconds from the start.
import SHAPES from "../../../core/forgehub_core/assets/things.json";
import { eulerOf, groupOf, mixed, momentOf, quatOf, roam, secondsOf, TAKEN, turned, type Clip, type Quat } from "./taken";
import { framesFor, roundUp } from "./windows";

export type V3 = [number, number, number];
export interface Item {
  id: string; kind: string; name?: string; x: number; z: number; y?: number; turn: number; size: V3;
  /** where it goes, one after the other, and when it gets there; `go`: when it sets out */ way?: { t: number; x: number; z: number }[]; go?: number;
  /** up or down to this height above the ground */ lift?: { to: number; from: number; until: number }; /** round itself, so many degrees to its left */ spin?: { by: number; from: number; until: number };
  /** who has it in the hand, one after the other; without `until` to the end. plan: a plan in words put it there */ held?: Hold[];
  /** where it stood before a plan in words set it somewhere else to begin with: x, z, turn */ home?: [number, number, number];
}
export interface Hold { by: string; hand: "R" | "L" | "both"; from: number; until?: number; plan?: boolean }
/** Where the light comes from: `from` an angle like a turn (0: from the viewer's side, 90: from +x), `high` degrees above the ground. Its colour is only told in words. */
export interface Light { from: number; high: number; tone: "warm" | "neutral" | "cool"; soft: boolean }
export type Act = "stand" | "reach" | "sit" | "wave" | "talk" | "crouch" | "point" | "phone" | "drink" | "carry" | "look" | "bow" | "cheer" | "cover" | "take" | "give" | "open" | "read" | "type" | "eat" | "taken";
export interface Mark { t: number; x: number; z: number; stay: number; act: Act; /** for "taken": the performance out of a video, see taken.ts */ clip?: string; /** what it is, in the user's words, for the prompt */ said?: string; face?: number; /** sitting, whatever the hands do */ seat?: boolean; /** where the head looks, as an angle like face */ head?: number; /** what the hands do on the way to the next mark */ along?: Act }
export interface Actor { id: string; name: string; character?: string; color: string; height: number; marks: Mark[] }
export type Move = "still" | "in" | "out" | "left" | "right" | "up" | "down" | "orbitL" | "orbitR" | "panL" | "panR" | "track";
export interface Cam { id: string; name: string; pos: V3; aim: V3; lens: number; move: Move; amount: number; from: number; to: number; /** a second move at the same time */ also?: { move: Move; amount: number }; follow?: string; /** the stretch of the performance it films; without one all of it */ cut?: [number, number]; /** what the model is given: the grey picture as a reference, or how far everything is, for a ControlNet */ guide?: "grey" | "depth" | /** of a finely made place: its look all the way, or as a bare model; without a choice: its look, beside a photograph only for the first half of the steps */ "whole" | "clay" }
/** What one guide video shows: from `at` on, so many frames. The first `lead` of them the shot takes over from the one before. */
export interface Span { at: number; frames: number; lead: number; tail: number; seconds: number }
export interface Floor { id: string; name: string; grade: "grey" | "fine"; seconds: number; size: string; items: Item[]; actors: Actor[]; cams: Cam[]; /** the finely made place it plays in */ set?: string; /** the place of the project it is, a character */ place?: string; /** the shot it was set up for */ shot?: string; /** empty: the prompt says what light there is */ light?: Partial<Light>; /** what was asked of the AI, see direct.ts */ plan?: Record<string, unknown> }
export const SIZES: [string, string][] = [["16:9", "864x480"], ["9:16", "480x864"], ["4:3", "768x576"], ["3:4", "576x768"], ["1:1", "640x640"], ["21:9", "1120x480"]];
/** The stage's picture shape for a shot of this shape. */
export const sizeLike = (w: number, h: number) => SIZES.reduce((a, b) => { const off = (s: string) => { const [x, y] = s.split("x").map(Number); return Math.abs(Math.log(x / y / (w / h))); }; return off(b[1]) < off(a[1]) ? b : a; })[1];

export const FPS = 24;
export const SENSOR = 36;                                                     // mm, as on a full frame camera: what a focal length means to people
export const ACTS: Act[] = ["stand", "talk", "look", "reach", "point", "wave", "phone", "drink", "carry", "sit", "crouch", "bow", "cheer", "cover", "take", "give", "open", "read", "type", "eat"];
export const MOVES: [Move, number, string][] = [["still", 0, ""], ["in", 1.5, "m"], ["out", 1.5, "m"], ["orbitL", 45, "°"], ["orbitR", 45, "°"], ["left", 1.5, "m"], ["right", 1.5, "m"], ["panL", 30, "°"], ["panR", 30, "°"], ["up", 1, "m"], ["down", 1, "m"], ["track", 0, ""]];
export const PALETTE: [string, string][] = [["#4a78e0", "blue"], ["#d8453c", "red"], ["#3fa66a", "green"], ["#d9a032", "yellow"], ["#9a62d0", "purple"], ["#33aebb", "cyan"]];
export const newId = (p: string) => p + Math.random().toString(36).slice(2, 9);
export const framesOfFloor = (f: Floor) => framesFor(f.seconds);
export const lengthOf = (f: Floor) => framesOfFloor(f) / FPS;

/** The stretch a camera films. `from`: where the shot before ended, whose last `lead` frames are held: the guide has to show them too, or it is late by as much. `tail`: frames of the next shot it lands on. */
export function spanOf(f: Floor, c: Cam, from?: number, lead = 0, tail = 0): Span {
  // past its stretch a camera goes on for as long again
  const a = from ?? c.cut?.[0] ?? 0, T = lengthOf(f), end = c.cut ? (from === undefined || from < c.cut[1] - .5 ? c.cut[1] : Math.min(T, from + c.cut[1] - c.cut[0])) : T, b = Math.max(end, a + .5), whole = from === undefined && !c.cut && !lead && !tail, fresh = whole ? framesOfFloor(f) : framesFor(b - a);
  return { at: a - lead / FPS, frames: lead || tail ? roundUp(lead + fresh + tail) : fresh, lead, tail, seconds: whole ? f.seconds : Math.round((fresh / FPS) * 100) / 100 };
}
/** Says whether a stage still is what a guide video was filmed of. Names of cameras and the like do not count. */
export function markOf(f: Floor, c: Cam): string {
  const { name: _, ...cam } = c, s = JSON.stringify([f.size, f.seconds, f.items, f.actors, cam, ...(f.light?.from === undefined ? [] : [f.light])]); let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0;
  return h.toString(36);
}

/** A part of a thing, in shares of its width, height and depth: middle, extent, how light a grey. */
type Part = ["box" | "cyl" | "ball" | "dish" | "wheel" | "hood", V3, V3, number];
/** kind: [group, size in metres, what the prompt calls it, parts]. Shapes must be right and plain: H3 copies what it sees, a stool without legs becomes a crate.
 *  Kept in the core, for Blender builds the same things from the same list. */
export const THINGS = Object.fromEntries(Object.entries(SHAPES as unknown as Record<string, { group: string; size: V3; name: string; parts: Part[] }>).map(([k, x]) => [k, [x.group, x.size, x.name, x.parts] as [string, V3, string, Part[]]]));
export const GROUPS = ["build", "home", "out", "hand"] as const;

const put = (kind: string, x: number, z: number, turn = 0, size?: Partial<Record<"w" | "h" | "d", number>>, y = 0): Omit<Item, "id"> => { const s = THINGS[kind][1]; return { kind, x, z, turn, ...(y ? { y } : {}), size: [size?.w ?? s[0], size?.h ?? s[1], size?.d ?? s[2]] }; };
/** Places to start from: [things, where somebody walks from and to, the first camera]. */
export const PLACES: Record<string, { items: Omit<Item, "id">[]; walk: [number, number, number, number]; cam: [V3, V3, number] }> = {
  empty: { items: [], walk: [-1.5, 0, 1.5, 0], cam: [[0, 1.6, 5], [0, 1, 0], 32] },
  stall: { items: [put("house", 0, -4.3, 0, { w: 9 }), put("awning", .4, -.9), put("counter", 0, -.6), put("bowls", .3, -.55, 0, {}, .93), put("stove", -1.5, -.6), put("table", 2, -.9, 0, { w: .9, d: .7 }), ...[[1.7, -.3], [2.3, -.3], [1.7, -1.5], [2.3, -1.5]].map(([x, z]) => put("stool", x, z))], walk: [3.4, .5, -1.4, .35], cam: [[2.4, 1.7, 5.2], [.4, 1.1, -.2], 28] },
  room: { items: [put("windowwall", -1.5, -2, 0), put("wall", 1.5, -2, 0, { w: 3 }), put("wall", -3, 0, 90, { w: 4 }), put("doorwall", 3, 0, -90, { w: 4 }), put("rug", 0, 0), put("sofa", -1.2, -1.3), put("roundtable", -1.1, .1, 0, { w: .8, h: .42, d: .8 }), put("shelf", 1.6, -1.75), put("lamp", -2.6, -1.5), put("plant", 2.5, -1.5)], walk: [2.3, .6, 1.5, -1], cam: [[.9, 1.55, 3.4], [-.2, 1, -1], 24] },
  alley: { items: [put("house", -4.1, -2, 90, { w: 8 }), put("house", -4.1, 6, 90, { w: 8 }), put("house", 4.1, -2, -90, { w: 8 }), put("house", 4.1, 6, -90, { w: 8 }), put("streetlamp", -1.7, -3), put("scooter", 1.5, 1, 180), put("box", -1.7, 2.5), put("barrel", -1.6, 1.8)], walk: [.2, -5, .2, 2], cam: [[.3, 1.5, 6.5], [0, 1.2, -1], 32] },
  street: { items: [put("house", -6.2, -6), put("house", 0, -6, 0, { h: 6.5 }), put("house", 6.2, -6), put("tree", -3.2, -3), put("tree", 4.2, -3), put("streetlamp", .8, -3), put("car", 2.6, -.9, 90)], walk: [-4.5, -2.6, .5, -2.6], cam: [[-1, 1.6, 4.5], [-1.2, 1.3, -2.4], 30] },
  bedroom: { items: [put("windowwall", -1.2, -2, 0), put("wall", 1.5, -2, 0, { w: 2.4 }), put("wall", -2.7, 0, 90, { w: 4 }), put("doorwall", 2.7, .4, -90, { w: 3.2 }), put("bed", -.6, -.85), put("nightstand", .55, -1.7), put("nightstand", -1.75, -1.7), put("wardrobe", 1.9, -1.6), put("rug", .3, .7, 0, { w: 2, d: 1.2 })], walk: [2.1, 1.3, .8, .4], cam: [[.9, 1.55, 3.3], [-.1, .9, -.9], 24] },
  office: { items: [put("windowwall", -2, -2.8, 0, { w: 4 }), put("windowwall", 2, -2.8, 0, { w: 4 }), put("wall", -4, 0, 90, { w: 5.6 }), ...[[-2, -1.2], [.2, -1.2], [2.4, -1.2]].flatMap(([x, z]) => [put("desk", x, z), put("computer", x, z + .05, 180, {}, .75), put("office_chair", x, z - .75)]), put("cabinet", -3.7, 1, 90), put("plant", -3.5, 2.2)], walk: [3.2, .9, -1.6, .7], cam: [[1.6, 1.6, 4], [-.3, 1, -.8], 26] },
  corridor: { items: [put("doorwall", -1.2, -3, 90), put("doorwall", -1.2, 0, 90), put("doorwall", -1.2, 3, 90), put("doorwall", 1.2, -3, -90), put("wall", 1.2, 0, -90, { w: 3 }), put("doorwall", 1.2, 3, -90), put("windowwall", 0, -4.6, 0, { w: 2.6 }), put("bench", .85, 0, -90, { w: 1.3 })], walk: [-.1, -3.8, -.2, 1], cam: [[.15, 1.5, 4.6], [0, 1.2, -1], 30] },
  classroom: { items: [put("wall", 0, -3.2, 0, { w: 7.4 }), put("blackboard", 0, -3.08, 0, {}, .95), put("lectern", -1.9, -2.3), put("windowwall", 3.7, -1.5, -90, { w: 3.4 }), put("windowwall", 3.7, 1.9, -90, { w: 3.4 }), ...[-1.8, 0, 1.8].flatMap((x) => [-.6, .8].flatMap((z) => [put("desk", x, z, 180, { w: 1.1, d: .5 }), put("chair", x, z + .55, 180)]))], walk: [2.8, -1.8, -.6, -1.9], cam: [[-1.6, 1.7, 3.8], [.5, 1.1, -1.8], 26] },
  cafe: { items: [put("windowwall", -2, -2.6, 0, { w: 4 }), put("windowwall", 2, -2.6, 0, { w: 4 }), put("wall", -4, 0, 90, { w: 5.2 }), put("counter", 3, -.4, 90, { w: 2.6, h: 1.05 }), ...[[-2.4, -1.5], [-.2, -1.5], [-2.4, .6]].flatMap(([x, z]) => [put("roundtable", x, z, 0, { w: .8, d: .8 }), put("chair", x - .65, z, 90), put("chair", x + .65, z, -90)]), put("plant", -3.5, -2.1)], walk: [1.8, 1.8, .5, -.8], cam: [[1, 1.5, 3.6], [-1.2, 1, -1.2], 26] },
};

// ---- where everybody is ----------------------------------------------------------------------------
const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const ease = (a: number, b: number, t: number) => { if (b <= a) return t < a ? 0 : 1; const u = clamp((t - a) / (b - a)); return u * u * (3 - 2 * u); };
const rad = Math.PI / 180;
const heading = (a: { x: number; z: number }, b: { x: number; z: number }) => Math.atan2(b.x - a.x, b.z - a.z) / rad;
/** The short way round. */
const turnTo = (a: number, b: number, u: number) => a + ((((b - a) % 360) + 540) % 360 - 180) * u;
/** 0..1 along a walk from a to b, soft at both ends unless it goes straight on there; and how much of a walk it is. */
function way(t: number, a: number, b: number, goesIn = false, goesOn = false): [number, number] {
  if (b - a < .01) return [t < b ? 0 : 1, 0];                                // two marks at one time: there at once
  const T = b - a, soft = Math.min(.45, T / 2.2), A = goesIn ? 0 : soft, B = goesOn ? 0 : soft, u = clamp(t - a, 0, T), v = 1 / (T - (A + B) / 2);
  const d = u < A ? (v * u * u) / (2 * A) : u <= T - B ? v * (u - A / 2) : 1 - (v * (T - u) ** 2) / (2 * B);
  return [d, Math.min(goesIn ? 1 : ease(a, a + soft, t), goesOn ? 1 : 1 - ease(b - soft, b + .05, t))];
}
export interface Leg { from: number; to: number; a: Mark; b: Mark; /** where it begins: a performance may have led them away from the mark */ x: number; z: number; /** and where it ends */ tx: number; tz: number; far: number; speed: number; dir: number }
const sorted = (a: Actor) => [...a.marks].sort((x, y) => x.t - y.t);
/** The performance of a mark, when it has one and its file was read. */
const clipOf = (m: Mark | undefined): Clip | undefined => (m?.act === "taken" && m.clip ? TAKEN.get(m.clip) ?? undefined : undefined);
const sits = (x?: Mark) => !!x && (!!x.seat || x.act === "sit");
/** Where a performance that began `since` seconds ago has got them to, and how far they have turned. Somebody who is seated stays on the seat. */
function led(m: Mark, face: number, since: number, height = 1.7): { x: number; z: number; turn: number } {
  const c = since > 0 && !sits(m) ? clipOf(m) : undefined; if (!c) return { x: 0, z: 0, turn: 0 };
  const p = momentOf(c, since), k = height / 1.7, s = Math.sin(face * rad), o = Math.cos(face * rad);
  return { x: (p.x * o + p.z * s) * k, z: (p.z * o - p.x * s) * k, turn: p.turn };
}
interface Stop { /** where it is: a mark on the spot of the one before is wherever that one led them */ at: { x: number; z: number }; face: number; go: number; x: number; z: number; leaves: number }
/** Each mark as they come to it: which way they face there, when they go on, and from where. */
function stops(a: Actor, m: Mark[]): Stop[] {
  const out: Stop[] = [], next = m.find((b, i) => i && Math.hypot(b.x - m[i - 1].x, b.z - m[i - 1].z) >= .05);
  m.forEach((x, i) => {
    const was = out[i - 1], here = was && Math.hypot(x.x - m[i - 1].x, x.z - m[i - 1].z) < .05 ? { x: was.x + x.x - m[i - 1].x, z: was.z + x.z - m[i - 1].z } : { x: x.x, z: x.z }, walked = was && Math.hypot(here.x - was.x, here.z - was.z) >= .05, face = x.face ?? (walked ? heading(was, here) : was ? was.leaves : next ? heading(m[m.indexOf(next) - 1], next) : 0), b = m[i + 1];
    let go = b ? Math.max(x.t, Math.min(x.t + x.stay, b.t - .2)) : Infinity, end = led(x, face, go - x.t, a.height);
    if (b && (Math.hypot(b.x - x.x, b.z - x.z) < .05 || Math.hypot(b.x - here.x - end.x, b.z - here.z - end.z) < .05)) end = led(x, face, (go = b.t) - x.t, a.height);
    out.push({ at: here, face, go, x: here.x + end.x, z: here.z + end.z, leaves: face + end.turn });
  });
  return out;
}
/** The walks between the marks. Two marks on one spot are no walk. */
export function legsOf(a: Actor): Leg[] {
  const m = sorted(a), at = stops(a, m);
  return m.slice(1).flatMap((b, i) => {
    const p = m[i], { x, z, go } = at[i], to = at[i + 1].at, far = Math.hypot(to.x - x, to.z - z), from = Math.min(go, Math.max(p.t, b.t - .2));
    return far < .05 ? [] : [{ from, to: b.t, a: p, b, x, z, tx: to.x, tz: to.z, far, speed: far / Math.max(.05, b.t - from), dir: heading({ x, z }, to) }];
  });
}
export interface Pose { x: number; z: number; face: number; dist: number; walk: number; run: number; act: Act; much: number; /** how far down on a seat */ seat: number; /** the head turned to their left, in degrees */ look: number; /** seconds since they began what they do */ since: number; clip?: Clip }
export function poseAt(a: Actor, t: number): Pose {
  const m = sorted(a), walks = legsOf(a), places = stops(a, m), at: Pose = { x: m[0]?.x ?? 0, z: m[0]?.z ?? 0, face: places[0]?.face ?? 0, dist: 0, walk: 0, run: 0, act: "stand", much: 0, seat: 0, look: 0, since: 0 };
  let face = at.face;
  const through = (i: number) => i > 0 && i < walks.length && walks[i - 1].b === walks[i].a && walks[i].from - walks[i - 1].to < .05 && walks[i].a.act === "stand" && !sits(walks[i].a) && walks[i].a.face === undefined;
  const along = (n: number) => { const x = m[n]; if (!clipOf(x) || t <= x.t) return; const l = led(x, places[n].face, Math.min(t, places[n].go) - x.t, a.height); at.x += l.x; at.z += l.z; face += l.turn; };          // their performance leads them
  let n = 0, left = false;
  for (const y of m.slice(1)) {
    along(n++);
    const i = walks.findIndex((x) => x.b === y), w = walks[i];
    if (!w) { if (y.face !== undefined) face = turnTo(face, y.face, ease(y.t, y.t + .5, t)); continue; }       // turns where they stand
    const early = Math.min(.3, w.from - (i ? walks[i - 1].to - .1 : 0));                  // one begins to turn before one goes
    if (t <= w.from - early) { left = true; break; }
    if (t > w.from) { const [d, k] = way(t, w.from, w.to, through(i), through(i + 1)); at.x = w.x + (w.tx - w.x) * d; at.z = w.z + (w.tz - w.z) * d; at.dist += w.far * d; at.walk = k; at.run = ease(2.2, 3.4, w.speed); }
    if (w.far < .9 && sits(w.a) !== sits(w.b) && w.a.face !== undefined && w.b.face !== undefined) { at.walk *= .5; face = turnTo(face, w.b.face, ease(w.from, w.to, t)); continue; }       // on to a seat and off it: a step with the back to it
    face = turnTo(face, w.dir, ease(w.from - early, w.from + Math.min(.35, (w.to - w.from) * .8), t));
    if (w.b.face !== undefined) face = turnTo(face, w.b.face, ease(w.to - .15, w.to + .5, t));
  }
  if (!left && m.length) along(n);
  at.face = face;
  m.forEach((x, i) => {                                                     // what they do where they stand, until they go on
    if (t < x.t) return;
    const leg = walks.find((w) => w.a === x), go = leg?.from ?? (m[i + 1] ? m[i + 1].t : Infinity), came = walks.some((w) => w.b === x), last = came ? undefined : m[i - 1], next = leg ? undefined : m[i + 1];
    const same = (y?: Mark) => y?.act === x.act && y.clip === x.clip, k = (i && !same(last) ? ease(x.t, x.t + .6, t) : 1) * (same(next) ? 1 : 1 - ease(go - .4, go, t));
    if (x.act !== "stand" && k > 0 && t < go + .01) { at.act = x.act; at.much = k; at.since = t - x.t; at.clip = clipOf(x); }
    if (sits(x) && t < go + .01) at.seat = Math.max(at.seat, (i && !sits(last) ? ease(x.t - (came ? .25 : 0), x.t + .6, t) : 1) * (sits(next) ? 1 : 1 - ease(go - .5, go, t)));
    const to = x.head === undefined ? 0 : clamp(turnTo(0, x.head - at.face, 1), -78, 78); at.look = (at.look + (to - at.look) * (i ? ease(x.t, x.t + .45, t) : 1)) * (leg ? 1 - ease(go - .35, go, t) : 1);
  });
  for (const w of walks) if (w.a.along && t > w.from && t < w.to + .1) { at.act = w.a.along; at.since = t - w.from; const on = (y: Mark, v?: Leg) => y.act === w.a.along || v?.a.along === w.a.along; at.much = Math.min(on(w.a, walks.find((v) => v.b === w.a)) ? 1 : ease(w.from, w.from + .35, t), on(w.b, walks.find((v) => v.a === w.b)) ? 1 : 1 - ease(w.to - .25, w.to + .1, t)); }
  return at;
}
/** Does it do anything by itself? */
export const goes = (i: Item) => !!i.way?.length || !!i.lift || !!i.spin || !!i.held?.length;
/** The tops of what stands in a finely made place: [x0, x1, top, z0, z1]. What is put down there lies on them. */
export const TOPS = new Map<string, number[][]>();
const HANG = new Set(["bag", "suitcase"]), STICK = new Set(["umbrella", "sword"]), FLAT = new Set(["book", "letter"]), INTO = .35;
export interface Where { x: number; y: number; z: number; turn: number; /** tipped forward, in degrees */ pitch?: number }
const holdsOf = (i: Item, f: Floor) => [...(i.held ?? [])].filter((h) => f.actors.some((a) => a.id === h.by)).sort((a, b) => a.from - b.from);
/** Where a hand is. */
export function handAt(a: Actor, t: number, hand: "L" | "R", f?: Floor): V3 {
  const r = rigAt(a, t, f) as Record<string, number[]>; let p: V3 = [0, -.29, 0];
  for (const j of [`el${hand}`, `sh${hand}`, "body"]) { const v = r[j]; p = turned(quatOf(v[3], v[4], v[5]), p).map((x, n) => x + v[n]) as V3; }
  const g = r.root; return turned(quatOf(g[3], g[4], g[5]), p.map((x) => x * g[6]) as V3).map((x, n) => x + g[n]) as V3;
}
function inHand(i: Item, h: Hold, t: number, f: Floor): Where {
  const a = f.actors.find((x) => x.id === h.by)!, turn = rigAt(a, t, f).root[4] / rad, s = Math.sin(turn * rad), c = Math.cos(turn * rad), [, H, D] = i.size, one = h.hand === "both" ? undefined : handAt(a, t, h.hand, f);
  if (one) return HANG.has(i.kind) ? { x: one[0], y: one[1] - H * .97, z: one[2], turn: turn + 90 } : STICK.has(i.kind) ? { x: one[0], y: one[1] - H * .08, z: one[2], turn, ...(i.kind === "sword" ? { pitch: 50 } : {}) } : { x: one[0] + s * .03, y: one[1] - (FLAT.has(i.kind) ? 0 : H / 2), z: one[2] + c * .03, turn, ...(FLAT.has(i.kind) ? { pitch: -45 } : {}) };
  const l = handAt(a, t, "L", f), r = handAt(a, t, "R", f), out = FLAT.has(i.kind) ? .02 : D / 2 - .03; return { x: (l[0] + r[0]) / 2 + s * out, y: (l[1] + r[1]) / 2 - (FLAT.has(i.kind) ? 0 : H > .3 ? H * .35 : H / 2), z: (l[2] + r[2]) / 2 + c * out, turn, ...(FLAT.has(i.kind) ? { pitch: -45 } : {}) };
}
/** Where it lies when it is let go: on what is under it or right beside, else on the ground. */
function laid(i: Item, p: Where, t: number, f: Floor): Where {
  let best: Where = { x: p.x, y: 0, z: p.z, turn: p.turn }; const near = .3, m = .07;
  const on = (top: number, x0: number, x1: number, z0: number, z1: number, back: (x: number, z: number) => [number, number], x: number, z: number) => { if (top > best.y && top < p.y + i.size[1] + .25 && x > x0 - near && x < x1 + near && z > z0 - near && z < z1 + near) { const [a, b] = back(clamp(x, x0 + m, Math.max(x0 + m, x1 - m)), clamp(z, z0 + m, Math.max(z0 + m, z1 - m))); best = { x: a, y: top, z: b, turn: p.turn }; } };
  for (const o of f.items) { if (o === i || o.held?.length || THINGS[o.kind]?.[0] !== "home" || o.size[1] > 1.3) continue; const q = placeOf(o, t), l = spin([p.x, 0, p.z], [q.x, 0, q.z], -q.turn); on(q.y + o.size[1], q.x - o.size[0] / 2, q.x + o.size[0] / 2, q.z - o.size[2] / 2, q.z + o.size[2] / 2, (x, z) => { const w = spin([x, 0, z], [q.x, 0, q.z], q.turn); return [w[0], w[2]]; }, l[0], l[2]); }
  for (const [x0, x1, top, z0, z1] of TOPS.get(f.set ?? "") ?? []) if (top < 1.3) on(top, x0, x1, z0, z1, (x, z) => [x, z], p.x, p.z);
  return best;
}
const between = (a: Where, b: Where, k: number): Where => (k <= 0 ? a : k >= 1 ? b : { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, z: a.z + (b.z - a.z) * k, turn: turnTo(a.turn, b.turn, k), pitch: (a.pitch ?? 0) + ((b.pitch ?? 0) - (a.pitch ?? 0)) * k });
/** Where a thing is at a moment, in somebody's hand as well. */
export function itemAt(i: Item, t: number, f?: Floor): Where {
  const hold = f ? holdsOf(i, f) : []; if (!hold.length || t <= hold[0].from) return placeOf(i, t);
  const k = hold.reduce((n, h, m) => (h.from < t ? m : n), 0), h = hold[k], end = Math.min(h.until ?? Infinity, hold[k + 1]?.from ?? Infinity), let_ = (n: number): Where => { const e = hold[n].until ?? hold[n + 1].from; return laid(i, inHand(i, hold[n], e, f!), e, f!); };
  if (t >= end) return between(inHand(i, h, end, f!), let_(k), ease(end, end + INTO, t));
  const was = k && (hold[k - 1].until ?? Infinity) > h.from - .05 ? inHand(i, hold[k - 1], t, f!) : k ? let_(k - 1) : placeOf(i, h.from);          // out of one hand into the next
  return between(was, inHand(i, h, t, f!), ease(h.from, h.from + INTO, t));
}
/** What the arms do for what they hold, when nothing else is asked of them: 0 to 1. */
function holding(a: Actor, t: number, f?: Floor): { L: number; R: number; both: number; up: number } {
  const out = { L: 0, R: 0, both: 0, up: 0 };
  for (const i of f?.items ?? []) for (const h of i.held ?? []) if (h.by === a.id && t > h.from - .3) { const k = ease(h.from - .3, h.from + .1, t) * (h.until === undefined ? 1 : 1 - ease(h.until, h.until + .4, t)); if (h.hand === "both") out.both = Math.max(out.both, k); else if (!HANG.has(i.kind)) { out[h.hand] = Math.max(out[h.hand], k); if (i.kind === "umbrella") out.up = Math.max(out.up, k); } }
  return out;
}
/** Where a thing is by itself. On its way it turns with the bends, and keeps to the side it was set up with. */
export function placeOf(i: Item, t: number): Where {
  const at = { x: i.x, y: i.y ?? 0, z: i.z, turn: i.turn };
  if (i.way?.length) {
    const p = [{ t: i.go ?? 0, x: i.x, z: i.z }, ...[...i.way].sort((a, b) => a.t - b.t)], far = (k: number) => Math.hypot(p[k + 1].x - p[k].x, p[k + 1].z - p[k].z), legs = p.slice(1).map((_, k) => k).filter((k) => far(k) > .02); let face: number | undefined, first = 0;
    legs.forEach((k, n) => {
      const a = p[k], b = p[k + 1], from = a.t, dir = heading(a, b), on = (m: number) => m >= 0 && m < legs.length && Math.abs(legs[m] - k) === 1; if (face === undefined) face = first = dir; else if (t > from - .25) face = turnTo(face, dir, ease(from - .25, from + .45, t));
      if (t > from) { const [d] = way(t, from, Math.max(b.t, from + .05), on(n - 1), on(n + 1)); at.x = a.x + (b.x - a.x) * d; at.z = a.z + (b.z - a.z) * d; }
    });
    at.turn += (face ?? 0) - first;
  }
  if (i.lift) at.y += (i.lift.to - at.y) * ease(i.lift.from, i.lift.until, t);
  if (i.spin) at.turn += i.spin.by * clamp((t - i.spin.from) / Math.max(.05, i.spin.until - i.spin.from));
  return at;
}
/** Everybody of one video at once, as they stood to one another and to the camera. Who is there already plays first, the others are new. */
export function performAll(f: Floor, clips: string[], cam: Cam, called: (n: number) => string): Partial<Floor> {
  const have = clips.flatMap((k) => { const c = TAKEN.get(k); return c ? [[k, c] as const] : []; }); if (!have.length) return {};
  const spots = groupOf(have.map(([, c]) => c)), look = heading({ x: cam.pos[0], z: cam.pos[2] }, { x: cam.aim[0], z: cam.aim[2] }) * rad, away = [Math.sin(look), Math.cos(look)], first = f.actors[0]?.marks[0], mid = first ? [first.x, first.z] : [cam.aim[0], cam.aim[2]], actors = [...f.actors];
  have.forEach(([clip, c], i) => {
    const [r, d] = spots[i], x = Math.round((mid[0] - away[1] * r + away[0] * d) * 100) / 100, z = Math.round((mid[1] + away[0] * r + away[1] * d) * 100) / 100, a = actors[i] ?? newActor({ ...f, actors }, called(actors.length + 1), [x, z, x, z]);
    actors[i] = { ...a, marks: [{ t: 0, x, z, stay: 0, act: "taken", clip, face: Math.round(turnTo(0, heading({ x, z }, { x: cam.pos[0], z: cam.pos[2] }) + c.seen, 1)) }] };
  });
  const long = Math.max(...have.map(([, c]) => secondsOf(c))); return { actors, ...(long > lengthOf(f) + .05 ? { seconds: Math.min(20, Math.ceil(long * 2) / 2) } : {}) };
}
/** A thing as it stands in its place, without what it does in this performance. */
export const resting = ({ way: _w, go: _g, lift: _l, spin: _s, held: _h, home, ...i }: Item): Item => (home ? { ...i, x: home[0], z: home[1], turn: home[2] } : i);
export const WHEELS = /^(car|van|scooter|bicycle)$/;
/** One more place for a thing to go to, as fast as it went before. */
export function addWay(i: Item, x: number, z: number, T: number): Item["way"] {
  const was = i.way ?? [], last = was[was.length - 1] ?? { t: i.go ?? 0, x: i.x, z: i.z }, a = was.length > 1 ? was[was.length - 2] : { t: i.go ?? 0, x: i.x, z: i.z }, pace = was.length && last.t > a.t ? Math.max(.3, Math.hypot(last.x - a.x, last.z - a.z) / (last.t - a.t)) : /car|van/.test(i.kind) ? 4 : 1.2;
  return [...was, { t: Math.round(Math.min(Math.max(last.t + .5, T), last.t + Math.max(.5, Math.hypot(x - last.x, z - last.z) / pace)) * 20) / 20, x, z }];
}
/** The joints in radians: + swings forward (towards where they look). hip and sh also say how high the body is, in shares of its height. */
export interface Joints { lift: number; lean: number; head: number; /** the head turned to their left */ yaw: number; hip: [number, number]; knee: [number, number]; sh: [number, number]; el: [number, number]; out: [number, number]; /** the bent forearms turned in front of the body */ inn: [number, number] }
export function jointsOf(p: Pose, t: number): Joints {
  const stride = 1.36 + .9 * p.run, ph = (p.dist / stride) * 2 * Math.PI, w = p.walk, k = p.much, j: Joints = { lift: 0, lean: 0, head: 0, yaw: 0, hip: [0, 0], knee: [0, 0], sh: [0, 0], el: [0, 0], out: [0, 0], inn: [0, 0] };
  const swing = .46 + .25 * p.run, hands = p.act === "stand" ? 1 : 1 - .8 * k;
  j.lift = -.012 * w + .012 * w * Math.cos(2 * ph); j.lean = (.05 + .12 * p.run) * w;
  [0, Math.PI].forEach((o, s) => {
    const a = Math.sin(ph + o);
    j.hip[s] = swing * w * a; j.knee[s] = w * (.12 + (.75 + .5 * p.run) * Math.max(0, Math.cos(ph + o)));
    j.sh[s] = -.42 * w * a * (1 + .5 * p.run) * hands; j.el[s] = .25 + .9 * p.run * w * hands;
  });
  j.yaw += p.look * rad;
  if (p.seat > 0) { const q = p.seat; j.lift -= .235 * q; j.hip = j.hip.map((v) => v * (1 - q) + 1.5 * q) as [number, number]; j.knee = j.knee.map((v) => v * (1 - q) + 1.5 * q) as [number, number]; }
  if (p.act === "reach") { j.sh[1] += .95 * k; j.el[1] += .45 * k; j.lean += .1 * k; j.head += .25 * k; }
  if (p.act === "wave") { j.sh[1] += 2.5 * k; j.el[1] += (.35 + .35 * Math.sin(t * 9)) * k; j.out[1] += .25 * k; }
  if (p.act === "talk") { j.sh[1] += (.45 + .16 * Math.sin(t * 3.1)) * k; j.el[1] += (.95 + .25 * Math.sin(t * 4.3 + 1)) * k; j.sh[0] += (.3 + .12 * Math.sin(t * 2.3 + 2)) * k; j.el[0] += .7 * k; j.head += .05 * Math.sin(t * 2.7) * k; }
  if (p.act === "sit") { j.sh[0] += .5 * k; j.sh[1] += .5 * k; j.el[0] += .6 * k; j.el[1] += .6 * k; }
  const both = (sh: number, el: number, out = 0, inn = 0) => [0, 1].forEach((i) => { j.sh[i] += sh * k; j.el[i] += el * k; j.out[i] += out * k; j.inn[i] += inn * k; });
  if (p.act === "point") { j.sh[1] += 1.5 * k; j.el[1] -= .22 * k; }
  if (p.act === "phone") { j.sh[1] += .95 * k; j.el[1] += 1.95 * k; j.out[1] += .12 * k; j.inn[1] += .5 * k; j.yaw += .12 * Math.sin(t * .9) * k; }
  if (p.act === "drink") { const up = .5 - .5 * Math.cos(t * 1.9); j.sh[1] += (.55 + .5 * up) * k; j.el[1] += (1.2 + .55 * up) * k; j.inn[1] += .75 * k; j.head -= .22 * up * k; }
  if (p.act === "carry") both(.62, .85, 0, .45);
  if (p.act === "look") j.yaw += .85 * Math.sin(t * 1.25) * k;
  if (p.act === "bow") { j.lean += .75 * k; j.head += .25 * k; }
  if (p.act === "cheer") { both(2.75 + .12 * Math.sin(t * 8), .1, .3); j.head -= .15 * k; }
  if (p.act === "take") { const down = ease(0, .8, p.since) * (1 - ease(1, 1.8, p.since)), up = ease(1, 1.8, p.since); j.sh[1] += (.8 * down + .55 * up) * k; j.el[1] += (.1 * down + 1.15 * up) * k; j.inn[1] += .4 * up * k; j.lean += .32 * down * k; j.head += (.35 * down + .25 * up) * k; }
  if (p.act === "give") { both(.98, .42, 0, .22); j.lean += .08 * k; }
  if (p.act === "open") { const pull = ease(.7, 1.6, p.since); j.sh[1] += (1 - .35 * pull) * k; j.el[1] += (.2 + 1.05 * pull) * k; j.out[1] += .3 * pull * k; j.lean += .1 * (1 - pull) * k; }
  if (p.act === "eat") { const up = ease(.1, .75, .5 - .5 * Math.cos(t * 2.3)); j.sh[1] += (.5 + .42 * up) * k; j.el[1] += (.9 + 1.05 * up) * k; j.inn[1] += .6 * k; j.sh[0] += .5 * k; j.el[0] += .95 * k; j.inn[0] += .35 * k; j.head += (.3 - .12 * up) * k; j.lean += .08 * k; }
  if (p.act === "read") { both(.5, 1.5, 0, .55); j.head += .42 * k; }
  if (p.act === "type") { const tap = .05 * Math.sin(t * 11); j.sh[0] += (.62 + tap) * k; j.sh[1] += (.62 - tap) * k; j.el[0] += .95 * k; j.el[1] += .95 * k; j.inn[0] += .25 * k; j.inn[1] += .25 * k; j.head += .22 * k; }
  if (p.act === "cover") { both(1.28, 1.95, 0, .72); j.head += .4 * k; j.lean += .12 * k; }
  if (p.act === "crouch") { j.lift -= .27 * k; j.lean += .45 * k; j.hip = [1.9 * k, 1.5 * k]; j.knee = [2.2 * k, 2.3 * k]; j.sh[0] += .7 * k; j.sh[1] += .9 * k; }
  return j;
}

/** The arms with something in them. What they are asked to do comes first. */
function carrying(j: Joints, p: Pose, h: ReturnType<typeof holding>): Joints {
  const free = ["stand", "sit", "look", "crouch", "bow"].includes(p.act) ? 1 : 1 - p.much; if (!(h.L || h.R || h.both)) return j;
  const arm = (i: 0 | 1, k: number, sh: number, el: number, inn: number) => { if (k <= 0) return; const m = (a: number, b: number) => a + (b - a) * k; j.sh[i] = m(j.sh[i], sh); j.el[i] = m(j.el[i], el); j.inn[i] = m(j.inn[i], inn); j.out[i] = m(j.out[i], 0); };
  arm(0, h.L * free, h.up ? .5 : .28, h.up ? 1.75 : 1.3, .15); arm(1, h.R * free, h.up ? .5 : .28, h.up ? 1.75 : 1.3, .15); for (const i of [0, 1] as const) arm(i, h.both * free, .62, .85, .45);
  return j;
}

// ---- the figure ------------------------------------------------------------------------------------
export type Joint = "root" | "body" | "head" | "hipL" | "hipR" | "kneeL" | "kneeR" | "shL" | "shR" | "elL" | "elR";
/** A person of spheres, as tested with H3: nose and feet show where they look. 1.7 m tall, looking along +z; their left is +x. Window and Blender build it from this. */
export const RIG: { joints: Record<Joint, [Joint | "", V3]>; balls: [Joint, V3, V3, boolean][] } = (() => {
  const limb = (j: Joint, long: number, r: number, dark: boolean): [Joint, V3, V3, boolean] => [j, [0, -long / 2, 0], [r, long / 2 + r * .6, r], dark], sides = [["L", 1], ["R", -1]] as const;
  return {
    joints: Object.fromEntries([["root", ["", [0, 0, 0]]], ["body", ["root", [0, .88, 0]]], ["head", ["body", [0, .62, 0]]],
      ...sides.flatMap(([s, k]) => [[`hip${s}`, ["root", [.09 * k, .88, 0]]], [`knee${s}`, [`hip${s}`, [0, -.42, 0]]], [`sh${s}`, ["body", [.23 * k, .5, 0]]], [`el${s}`, [`sh${s}`, [0, -.28, 0]]]])]),
    balls: [["body", [0, .03, 0], [.17, .13, .12], true], ["body", [0, .32, 0], [.2, .27, .13], false], ["body", [0, .58, 0], [.055, .077, .055], false], ["head", [0, .09, .01], [.085, .125, .105], false], ["head", [0, .08, .12], [.025, .025, .025], true],
      ...sides.flatMap(([s]): [Joint, V3, V3, boolean][] => [limb(`hip${s}`, .42, .075, true), limb(`knee${s}`, .4, .055, true), [`knee${s}`, [0, -.42, .06], [.05, .045, .13], true], limb(`sh${s}`, .28, .05, false), limb(`el${s}`, .25, .042, false), [`el${s}`, [0, -.29, 0], [.05, .05, .05], false]])],
  };
})();
/** Every joint at a moment: place, turns round x, y and z, and for the root how large. */
export function rigAt(a: Actor, t: number, f?: Floor): Record<Joint, number[]> {
  const p = poseAt(a, t), j = carrying(jointsOf(p, t), p, holding(a, t, f)), lift = j.lift * 1.7, at = (k: Joint): V3 => RIG.joints[k][1], out = { root: [p.x, 0, p.z, 0, p.face * rad, 0, a.height / 1.7], body: [0, .88 + lift, 0, j.lean, 0, 0], head: [...at("head"), j.head, j.yaw, 0] } as Record<Joint, number[]>;
  (["L", "R"] as const).forEach((s, i) => { const h = at(`hip${s}`); out[`hip${s}`] = [h[0], .88 + lift, 0, -j.hip[i], 0, 0]; out[`knee${s}`] = [...at(`knee${s}`), j.knee[i], 0, 0]; out[`sh${s}`] = [...at(`sh${s}`), -j.sh[i], (i ? 1 : -1) * j.inn[i], (i ? -1 : 1) * j.out[i]]; out[`el${s}`] = [...at(`el${s}`), -j.el[i], 0, 0]; });
  if (p.act === "taken" && p.clip && p.much > 0) {                                       // what the video shows, as far as they are in it already
    const m = momentOf(p.clip, p.since), k = p.much, seat = p.seat > 0, set = (j: Exclude<Joint, "root">, pos?: V3) => { const v = out[j], e = eulerOf(mixed(quatOf(v[3], v[4], v[5]), m.rot[j] as Quat, k)); out[j] = [...(pos ? [0, 1, 2].map((i) => v[i] + (pos[i] - v[i]) * k) : v.slice(0, 3)), ...e]; };
    set("body", seat ? undefined : [0, m.up, 0]); for (const j of ["head", "shL", "shR", "elL", "elR"] as const) set(j);
    if (!seat) { (["hipL", "hipR"] as const).forEach((j, i) => set(j, [m.hip[i][0], m.up + m.hip[i][1], m.hip[i][2]])); set("kneeL"); set("kneeR"); }          // who sits keeps the legs of a seated person
  }
  return out;
}
const linear = (hex: string): V3 => [1, 3, 5].map((i) => { const v = parseInt(hex.slice(i, i + 2), 16) / 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }) as V3;
/** What Blender needs to film one camera's stretch: everything that moves, frame by frame. */
export function walkOf(f: Floor, c: Cam, span: Span) {
  const r = (v: number) => Math.round(v * 1e4) / 1e4;
  return {
    people: f.actors.map((a) => ({ light: linear(a.color).map(r), dark: linear(a.color).map((v) => r(v * .42)), joints: RIG.joints, balls: RIG.balls })), props: f.items.map(({ kind, x, y, z, turn, size }) => ({ kind, x, y, z, turn, size })),
    frames: Array.from({ length: span.frames }, (_, n) => { const t = span.at + n / FPS, v = camAt(c, t, f); return { pos: v.pos.map(r), aim: v.aim.map(r), lens: v.lens, people: f.actors.map((a) => Object.fromEntries(Object.entries(rigAt(a, t, f)).map(([k, x]) => [k, x.map(r)]))), ...(f.items.some(goes) ? { props: f.items.map((i) => { const p = itemAt(i, t, f); return [p.x, p.y, p.z, p.turn, ...(p.pitch ? [p.pitch] : [])].map(r); }) } : {}) }; }),
  };
}

// ---- what a camera sees ----------------------------------------------------------------------------
const spin = (v: V3, c: V3, deg: number): V3 => { const s = Math.sin(deg * rad), k = Math.cos(deg * rad), x = v[0] - c[0], z = v[2] - c[2]; return [c[0] + x * k + z * s, v[1], c[2] - x * s + z * k]; };
export function camAt(c: Cam, t: number, f: Floor): { pos: V3; aim: V3; lens: number } {
  let pos = [...c.pos] as V3, aim = [...c.aim] as V3;
  const u = ease(c.from, c.to, t), who = f.actors.find((a) => a.id === c.follow), moves: [Move, number][] = [[c.move, c.amount], ...(c.also ? [[c.also.move, c.also.amount] as [Move, number]] : [])], along = moves.some(([m]) => m === "track");
  const a = who && poseAt(who, 0), b = who && poseAt(who, t), gone: V3 = a && b ? [b.x - a.x, 0, b.z - a.z] : [0, 0, 0], dolly = moves.some(([m]) => m === "in" || m === "out");
  if (who && !along && dolly) aim = aim.map((x, i) => x + gone[i]) as V3;                                       // towards where they are by now
  for (const [move, amount] of moves) {
    const n = amount * u, d: V3 = [aim[0] - pos[0], aim[1] - pos[1], aim[2] - pos[2]], far = Math.hypot(...d) || 1, flat = Math.hypot(d[0], d[2]) || 1, side: V3 = [-d[2] / flat, 0, d[0] / flat];
    const shift = (v: V3, k: number, both = true) => { pos = pos.map((x, i) => x + v[i] * k) as V3; if (both) aim = aim.map((x, i) => x + v[i] * k) as V3; };
    if (move === "in") shift(d, Math.max(0, Math.min(n, far - .3)) / far, false);
    if (move === "out") shift(d, -n / far, false);
    if (move === "left") shift(side, -n);
    if (move === "right") shift(side, n);
    if (move === "up") shift([0, 1, 0], n, false);
    if (move === "down") shift([0, 1, 0], -Math.min(n, Math.max(0, pos[1] - .15)), false);
    if (move === "orbitL") pos = spin(pos, aim, -n);
    if (move === "orbitR") pos = spin(pos, aim, n);
    if (move === "panL") aim = spin(aim, pos, n);
    if (move === "panR") aim = spin(aim, pos, -n);
  }
  if (who && (along || !dolly)) { aim = aim.map((x, i) => x + gone[i]) as V3; if (along) pos = pos.map((x, i) => x + gone[i]) as V3; }
  return { pos, aim, lens: c.lens };
}
export const ratioOf = (f: Floor) => { const [w, h] = f.size.split("x").map(Number); return w && h ? w / h : 16 / 9; };
/** The angle from bottom to top: what three.js takes. The focal length counts across the longer side. */
export const fovOf = (lens: number, ratio: number) => 2 * Math.atan(SENSOR / (2 * lens) / (ratio >= 1 ? ratio : 1)) / rad;
/** Where a point is in the picture: -1..1 to the right and up, and how far in front. */
export function seen(p: V3, c: { pos: V3; aim: V3; lens: number }, ratio: number): [number, number, number] {
  const d = [c.aim[0] - c.pos[0], c.aim[1] - c.pos[1], c.aim[2] - c.pos[2]], l = Math.hypot(...d) || 1, z = d.map((x) => x / l), fl = Math.hypot(z[0], z[2]) || 1e-6, r = [-z[2] / fl, 0, z[0] / fl];
  const up = [r[1] * z[2] - r[2] * z[1], r[2] * z[0] - r[0] * z[2], r[0] * z[1] - r[1] * z[0]], q = p.map((x, i) => x - c.pos[i]), dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const depth = dot(q, z), k = Math.tan((fovOf(c.lens, ratio) * rad) / 2) * Math.max(depth, 1e-6);
  return [dot(q, r) / (k * ratio), dot(q, up) / k, depth];
}

/** The nearest and the farthest that counts in a clip: a depth picture is spread between them, as the estimators do that its ControlNet learned from. */
export function depthRange(f: Floor, c: Cam, span: Span): [number, number] {
  let near = Infinity, far = 0; const ratio = ratioOf(f);
  for (let n = 0; n < span.frames; n += 6) {
    const t = span.at + n / FPS, v = camAt(c, t, f), look = (p: V3) => { const [x, y, z] = seen(p, v, ratio); if (z > .25 && Math.abs(x) < 1.1 && Math.abs(y) < 1.1) { near = Math.min(near, z); far = Math.max(far, z); } };
    for (const a of f.actors) { const p = poseAt(a, t); for (const k of [.1, .5, .95]) look([p.x, a.height * k, p.z]); }
    for (const i0 of f.items) { const i = { ...i0, ...itemAt(i0, t, f) }; for (const sx of [-.5, 0, .5]) for (const sz of [-.5, 0, .5]) for (const sy of [0, .5, 1]) look([...spin([i.x + sx * i.size[0], (i.y ?? 0) + sy * i.size[1], i.z + sz * i.size[2]], [i.x, 0, i.z], i.turn)] as V3); }
  }
  if (!far) return [1, 20];
  near = Math.max(.35, near * .85); return [near, Math.min(60, Math.max(far * 1.15, near * 3))];
}

// ---- what is worth a word --------------------------------------------------------------------------
export interface Note { what: "fast" | "slow" | "out" | "wall" | "small" | "long" | "near" | "gone" | "short" | "away"; who?: string; at?: number; n?: number }
const WALLS = new Set(["wall", "doorwall", "windowwall", "house"]);
const inside = (p: V3, i: Item, more = 0) => { const q = spin(p, [i.x, 0, i.z], -i.turn); return Math.abs(q[0] - i.x) < i.size[0] / 2 + more && Math.abs(q[2] - i.z) < i.size[2] / 2 + more && p[1] < (i.y ?? 0) + i.size[1] && p[1] > (i.y ?? 0); };
export function notesOf(f: Floor, c: Cam | undefined): Note[] {
  const out: Note[] = [], ratio = ratioOf(f), cut = c ? spanOf(f, c) : null;
  if ((cut?.seconds ?? f.seconds) > 8) out.push({ what: "long" });
  for (const a of f.actors) for (const w of legsOf(a)) {
    if (w.speed > 4) out.push({ what: "fast", who: a.name, at: w.from, n: w.speed });
    else if (w.speed < .45) out.push({ what: "slow", who: a.name, at: w.from, n: w.speed });
  }
  for (const a of f.actors) { const at = stops(a, sorted(a)); sorted(a).forEach((m, i) => {
    if (m.act !== "taken") return; const c = clipOf(m), left = Math.min(at[i].go, lengthOf(f)) - m.t;
    if (!c) { if (!m.clip || TAKEN.get(m.clip) === null) out.push({ what: "gone", who: a.name, at: m.t }); return; }
    if (left < secondsOf(c) - .3) out.push({ what: "short", who: a.name, at: m.t, n: secondsOf(c) - left });
    if (!sits(m) && roam(c, a.height) > 1) out.push({ what: "away", who: a.name, at: m.t, n: roam(c, a.height) });
  }); }
  if (!c) return out;
  const T = cut!.frames / FPS, times = Array.from({ length: Math.ceil(T * 4) + 1 }, (_, i) => cut!.at + Math.min(T, i / 4)), hit = times.find((t) => { const v = camAt(c, t, f); return f.items.some((i) => WALLS.has(i.kind) && inside(v.pos, { ...i, ...itemAt(i, t, f) }, .05)); });
  if (hit !== undefined) out.push({ what: "wall", who: c.name, at: hit });
  for (const a of f.actors) {
    const gone = times.filter((t) => { const p = poseAt(a, t), [x, , z] = seen([p.x, a.height * .6, p.z], camAt(c, t, f), ratio); return z < .2 || Math.abs(x) > 1.05; });
    if (c.follow && c.follow !== a.id) continue;                             // a shot of somebody else
    if (gone.length > times.length * .2) { out.push({ what: "out", who: a.name, at: gone[0] }); continue; }
    const close = times.find((t) => { const p = poseAt(a, t), v = camAt(c, t, f).pos; return Math.hypot(p.x - v[0], p.z - v[2]) < .45 && v[1] < a.height + .2; });
    if (close !== undefined) { out.push({ what: "near", who: a.name, at: close }); continue; }
    const tall = Math.max(...times.map((t) => { const p = poseAt(a, t), v = camAt(c, t, f), top = seen([p.x, a.height, p.z], v, ratio), low = seen([p.x, 0, p.z], v, ratio); return top[2] > .2 ? top[1] - low[1] : 0; })) / 2;
    if (tall && tall < .22) out.push({ what: "small", who: a.name });
  }
  return out;
}

// ---- the words for H3 ------------------------------------------------------------------------------
const num = (n: number) => String(Math.round(n * 10) / 10);
/** Every kind of thing once, as the prompt calls it. */
const kindsOf = (f: Floor) => [...new Set(f.items.map((i) => (i.name || THINGS[i.kind]?.[2] || i.kind).trim().replace(/^(the|a|an)\s+/i, "")))];
const list = (x: string[]) => (x.length < 2 ? x.join("") : `${x.slice(0, -1).join(", ")} and ${x[x.length - 1]}`);
export const colorName = (c: string) => PALETTE.find(([h]) => h === c)?.[1] ?? "coloured";
const DOING: Record<Act, string> = { stand: "stands still", reach: "reaches the right hand forward and holds it there", sit: "sits", wave: "raises the right arm and waves", talk: "talks, with small movements of the hands", crouch: "crouches down", taken: "moves just as the mannequin does, every step and gesture at the same moment", point: "points ahead with the right arm stretched out", phone: "holds a phone to the right ear and talks", drink: "raises a cup to the mouth and drinks", carry: "holds something in front with both hands", look: "looks around slowly to both sides", bow: "bows deeply", cheer: "throws both arms up and cheers", take: "takes something up from in front and holds it", give: "holds something out with both hands", open: "reaches for it with the right hand and pulls it open", eat: "eats, bringing the right hand to the mouth again and again", read: "holds a book in both hands and reads", type: "has both hands on the desk and works", cover: "covers the face with both hands" };
const MOVING: Record<Move, string> = { still: "The camera does not move.", in: "The camera moves slowly closer.", out: "The camera moves slowly back.", left: "The camera glides to the left.", right: "The camera glides to the right.", up: "The camera rises.", down: "The camera sinks lower.", orbitL: "The camera travels in a smooth arc to the left.", orbitR: "The camera travels in a smooth arc to the right.", panL: "The camera stays in its place and pans to the left.", panR: "The camera stays in its place and pans to the right.", track: "The camera travels along, always at the same distance." };
/** Who can be seen at some time in what a camera films. Of the others the words say nothing, or they would be put into the picture. */
export function shown(f: Floor, c: Cam, span: Span): Floor {
  const ratio = ratioOf(f), n = Math.max(8, Math.ceil(span.frames / 8)), times = Array.from({ length: n + 1 }, (_, i) => span.at + (i * span.frames) / FPS / n);
  const inside = (a: Actor, t: number) => { const p = poseAt(a, t), v = camAt(c, t, f), high = a.height * (1 - .25 * Math.max(p.seat, p.act === "crouch" ? p.much * 1.2 : 0)); return [.15, .4, .7, .92].some((k) => { const [x, y, z] = seen([p.x, high * k, p.z], v, ratio); return z > .1 && Math.abs(x) < .93 && Math.abs(y) < .97; }); };          // a hand that reaches in is nobody yet
  return { ...f, actors: f.actors.filter((a) => a.id === c.follow || times.filter((t) => inside(a, t)).length > times.length * .12) };
}
/** The same for a depth picture: it holds the places, so the words only say who and what is there. Without colours people are told apart by where they start. */
export function wordsOfDepth(all_: Floor, c: Cam, name: (id: string) => string, span: Span = spanOf(all_, c)): string {
  const f = shown(all_, c, span);
  const v = camAt(c, span.at, f), ratio = ratioOf(f), side = (a: Actor) => { const p = poseAt(a, span.at), [x, , z] = seen([p.x, a.height * .6, p.z], v, ratio); return z < .2 || Math.abs(x) > 1.05 ? "outside the picture" : x < -.33 ? "on the left" : x > .33 ? "on the right" : "in the middle"; };
  const all = wordsOf(f, c, "<Video 1>", name, span).split("\n"), acts = all.slice(f.items.length ? 4 - (f.actors.length ? 0 : 1) : f.actors.length ? 3 : 2), called = (a: Actor) => { const n = a.character ? name(a.character) : ""; return n ? `@${n} ` : `Person ${f.actors.indexOf(a) + 1}`; };
  return [...(f.items.length ? [`In the picture: ${list(kindsOf(f).map((k) => `the ${k}`))}.`] : []), ...(f.actors.length ? [`${f.actors.map((a) => `${called(a)} starts ${side(a)}`.replace(/ {2,}/g, " ")).join("; ")}.`] : []), ...(all_.actors.length > f.actors.length ? [f.actors.length ? `Only ${list(f.actors.map((x) => called(x).trim()))} ${f.actors.length > 1 ? "are" : "is"} in this picture. Everybody else the text names stays outside the frame and is never seen.` : "Nobody is in this picture."] : []), ...acts].join("\n");
}
/** What somebody does at a mark. A performance out of a video goes by what the user calls it. */
const doing = (x: Mark) => (x.act === "taken" && x.said?.trim() ? `${x.said.trim().replace(/[.\u3002]+$/, "")}, just as the mannequin does, every step and gesture at the same moment` : DOING[x.act]);
/** What a thing does by itself, as the picture shows it. */
function thingMoves(i: Item, f: Floor, c: Cam, span: Span, video: string, who: (id: string) => string): string {
  const T = span.frames / FPS, rel = (s: number) => Math.min(T, Math.max(0, s - span.at)), called = `The ${(i.name || THINGS[i.kind]?.[2] || i.kind).trim().replace(/^(the|a|an)\s+/i, "")}`, when = (a: number, b: number) => `from ${num(rel(a))} to ${num(rel(b))} seconds`, out: string[] = [];
  const spot = (t: number) => { const p = itemAt(i, t, f); return seen([p.x, p.y + i.size[1] / 2, p.z], camAt(c, t, f), ratioOf(f)); };
  if (i.way?.length) {
    const a = i.go ?? 0, b = Math.max(...i.way.map((w) => w.t)), s = Math.max(a, span.at), e = Math.min(b, span.at + T);
    if (e - s > .15) { const p = spot(s), q = spot(e), side = q[0] - p[0], far = q[2] / Math.max(.1, p[2]), ways = [...(Math.abs(side) > .15 ? [`to the ${side > 0 ? "right" : "left"}`] : []), ...(far < .8 ? ["towards the camera"] : far > 1.25 ? ["away from the camera"] : [])]; out.push(`moves ${ways.join(" and ")}${ways.length ? " " : ""}${when(a, b)}${b < span.at + T - .3 ? " and stops there" : ""}`); }
  }
  if (i.lift && rel(i.lift.until) - rel(i.lift.from) > .1) out.push(`${i.lift.to > (i.y ?? 0) ? "rises" : "sinks"} ${when(i.lift.from, i.lift.until)}`);
  if (i.spin && rel(i.spin.until) - rel(i.spin.from) > .1 && i.spin.by) out.push(`turns round itself ${i.spin.by > 0 ? "counterclockwise" : "clockwise"} as seen from above, ${Math.abs(i.spin.by)} degrees, ${when(i.spin.from, i.spin.until)}`);
  const hold = holdsOf(i, f).filter((h) => (h.until ?? Infinity) > span.at + .1 && h.from < span.at + T - .1), says = hold.map((h, n) => {
    const hand = h.hand === "both" ? "both hands" : `the ${h.hand === "R" ? "right" : "left"} hand`, on = n && (hold[n - 1].until ?? Infinity) > h.from - .05, next = hold[n + 1], to = next && (h.until ?? Infinity) > next.from - .05;
    return `${on ? `${who(h.by)} has it in ${hand} from ${num(rel(h.from))} seconds on` : h.from <= span.at + .05 ? `${who(h.by)} holds it in ${hand}` : `${who(h.by)} takes it up at ${num(rel(h.from))} seconds and holds it in ${hand}`}${to ? `, and hands it over at ${num(rel(next.from))} seconds` : h.until !== undefined && h.until < span.at + T - .1 ? `, and puts it down at ${num(rel(h.until))} seconds` : " until the end"}`; });
  return [out.length ? `${called} ${list(out)}, just as in ${video}.` : "", says.length ? `${called}: ${says.join("; ")}.` : ""].filter(Boolean).join(" ");
}
/** Where the light comes from, as this camera sees it. */
export function lightWords(f: Floor, c: Cam, span: Span, video: string): string {
  const l = f.light; if (l?.from === undefined) return "";
  const v = camAt(c, span.at, f), look = Math.atan2(v.aim[0] - v.pos[0], v.aim[2] - v.pos[2]) / rad, a = turnTo(0, l.from - look, 1), n = Math.abs(a), side = a > 0 ? "left" : "right";          // 0: from behind what is seen; + to the left of the picture
  const from = n < 25 ? "from behind, against the camera" : n < 65 ? `from behind and the ${side}` : n < 115 ? `from the ${side}` : n < 155 ? `from the ${side}, over the camera's shoulder` : "from the camera's side", high = l.high ?? 45;
  const tone = l.tone === "warm" ? "warm golden " : l.tone === "cool" ? "cool pale " : "";
  return `${l.soft ? "Soft" : "Hard"} ${tone}light comes ${from}, ${high < 25 ? "very low, with long shadows" : high > 65 ? "from high above" : "from a middle height"}${l.soft ? "" : `; the lit and the dark sides and the shadows fall as in ${video}`}.`;
}
/** What goes in front of the user's own words: what the guide video is, who is who, what the blocks are, what happens when. `name`: how a character is called in a prompt. */
export function wordsOf(all: Floor, c: Cam, video: string, name: (id: string) => string, span: Span = spanOf(all, c), picture = "", look: "same" | "real" | "clay" = "same"): string {
  const f = shown(all, c, span);
  const from = span.at, T = span.frames / FPS, rel = (s: number) => Math.min(T, Math.max(0, s - from));                // the clip's own seconds
  const who = (a: Actor) => { const n = a.character ? name(a.character) : ""; return n ? `@${n} ` : `person ${f.actors.indexOf(a) + 1}`; }, cap = (s: string) => s[0].toUpperCase() + s.slice(1);
  const kinds = kindsOf(f);
  const out = picture ? [`${look === "real" ? `The place is a real one and looks as in ${picture}: its colours, materials, wear and light. What is not in the picture is of the same kind.` : `The place is the one in ${picture}.`} ${video} ${look === "clay" ? "is only the staging guide, a bare unpainted 3D model of the same place" : look === "real" ? "is the staging guide, a computer model of the same place" : "was filmed there and is the staging guide"}. Its camera path and framing, the room, every object and where it stands${look === "same" ? ", and the light" : ""} are followed exactly.${look === "clay" ? ` The grey, the smooth surfaces and the flat light of ${video} are not used anywhere.` : look === "real" ? ` The computer look of ${video} is not used anywhere.` : ""}`] : [`${video} is only the staging guide, a plain 3D model. Its camera path, framing and layout${f.actors.length ? `, and the position, path, turns and timing of ${f.actors.length > 1 ? "the mannequins" : "the mannequin"},` : ""} are followed exactly.`];
  const all_ = f.actors.map((a) => (a.character && name(a.character) ? `@${name(a.character)} ` : `person ${f.actors.indexOf(a) + 1}`)), human = `with hair, clothes and a natural human face: eyes, eyebrows, nose and mouth are clearly seen wherever the head is turned to the camera.`;
  // every sentence says one thing: those about the guide are left out for the steps that do not see it (compile_video.without_guide)
  if (f.actors.length && picture) out.push(`${f.actors.map((a, i) => `The ${colorName(a.color)} mannequin is ${all_[i]}.`).join(" ")} ${cap(list(all_.map((x) => x.trim())))} ${all_.length > 1 ? "are real human beings" : "is a real human being"} ${human} The smooth blank head of the mannequin is never seen.`.replace(/ {2,}/g, " "));
  else if (f.actors.length) out.push(`${f.actors.map((a) => `The ${colorName(a.color)} mannequin is ${a.character && name(a.character) ? `@${name(a.character)} ` : `person ${f.actors.indexOf(a) + 1}`}`.trimEnd()).join("; ")}: ${f.actors.length > 1 ? "real human beings" : "a real human being"} with hair, clothes and a natural human face: eyes, eyebrows, nose and mouth are clearly seen wherever the head is turned to the camera. ${f.actors.length > 1 ? "The colours only tell them apart; the" : "The"} smooth blank head of the mannequin is never seen.`);
  if (all.actors.length > f.actors.length) out.push(f.actors.length ? `Only ${list(f.actors.map((a) => who(a).trim()))} ${f.actors.length > 1 ? "are" : "is"} in this picture, as framed in ${video}. Everybody else the text names stays outside the frame and is never seen.` : `Nobody is in this picture. Everybody the text names stays outside the frame and is never seen.`);
  if (picture && f.actors.length) out.push(`The coloured ${f.actors.length > 1 ? "mannequins only show where the people are" : "mannequin only shows where the person is"}, how they walk, turn and move, and when. No mannequin is seen anywhere.`);
  if (kinds.length) out.push(`The ${picture ? "plain " : ""}grey blocks are real things: ${list(kinds.map((k) => `the ${k}`))}.`);
  if (!picture) out.push(`The grey, the colours${f.light?.from === undefined ? ", the smooth surfaces and the flat light" : " and the smooth surfaces"} of ${video} are not used anywhere.`);
  for (const a of f.actors) {
    const w = legsOf(a), m = sorted(a), said: string[] = []; let since: number | undefined;
    m.forEach((x, i) => {
      const go = w.find((y) => y.a === x), came = w.find((y) => y.b === x), until = rel(go?.from ?? m[i + 1]?.t ?? Infinity), here = rel(x.t), begun = since ?? (came ? rel(came.from) : 0);
      if (came && go && go.from - came.to < .05 && x.act === "stand" && go.a.along === came.a.along) { since = begun; return; }          // round a corner: one walk
      since = undefined;
      if (i && !came && m[i - 1].act === x.act && m[i - 1].clip === x.clip && !!m[i - 1].seat === !!x.seat && !x.said) {          // goes on with the same, perhaps another way round
        const by = turnTo(0, poseAt(a, x.t + .6).face - poseAt(a, x.t - .05).face, 1); if (Math.abs(by) > 45 && here < T - .3 && x.t >= from) said.push(`at ${num(here)} seconds turns ${Math.abs(by) > 130 ? "round" : by > 0 ? "to their left" : "to their right"}`); return;
      }
      if (came && rel(came.to) - begun > .15) said.push(`from ${num(begun)} to ${num(rel(came.to))} seconds ${came.speed > 2.6 ? "runs" : "walks"}${came.a.along ? ` and ${DOING[came.a.along]}` : ""}`);
      if (until - here > .6 || ((x.act !== "stand" || x.seat) && until - here > .15)) said.push(`${said.length || here > .05 ? `at ${num(here)} seconds ` : ""}${x.seat && x.act !== "sit" ? (x.act === "stand" ? "sits" : `sits and ${doing(x)}`) : doing(x)}${until >= T - .1 ? " until the end" : ""}`);
    });
    if (said.length) out.push(`${cap(who(a))} ${list(said)}.`.replace(/ {2,}/g, " "));
  }
  for (const i of f.items.filter(goes)) { const said = thingMoves(i, all, c, span, video, (id) => { const a = f.actors.find((x) => x.id === id); return a ? who(a).trim() : "somebody outside the picture"; }); if (said) out.push(said); }
  const sun = lightWords(f, c, span, video); if (sun && !picture) out.push(sun);
  if (f.place && !picture && name(f.place)) out.push(`It happens at @${name(f.place)} .`);
  const idle = rel(c.to) - rel(c.from) < .1, moves = [c.move, ...(c.also ? [c.also.move] : [])].filter((m) => m !== "still" && (m === "track" || !idle)).map((m) => MOVING[m]);
  out.push((moves.length > 1 ? `${moves[0].slice(0, -1)}, and at the same time it ${moves[1].replace(/^The camera /, "")}` : moves[0] ?? MOVING.still) + (c.follow && c.move !== "track" && c.also?.move !== "track" && f.actors.some((a) => a.id === c.follow) ? ` It keeps ${who(f.actors.find((a) => a.id === c.follow)!).trim()} in view.` : ""));
  return out.join("\n");
}

/** A spot on the floor the camera looks at where nothing stands. boxes: what is there, [x0, x1, y0, y1, z0, z1]. */
export function freeSpot(pos: V3, aim: V3, boxes: number[][]): [number, number] {
  const on = (x: number, z: number) => boxes.some((b) => b[3] > .15 && b[2] < 1.6 && x > b[0] - .25 && x < b[1] + .25 && z > b[4] - .25 && z < b[5] + .25);
  for (const side of [0, .4, -.4, .8, -.8]) for (const k of [.55, .7, .45, .85, .35]) {
    const dx = aim[0] - pos[0], dz = aim[2] - pos[2], l = Math.hypot(dx, dz) || 1, x = pos[0] + dx * k - (dz / l) * side, z = pos[2] + dz * k + (dx / l) * side;
    if (Math.hypot(x - pos[0], z - pos[2]) > .9 && !on(x, z)) return [Math.round(x * 20) / 20, Math.round(z * 20) / 20];
  }
  return [0, 0];
}

// ---- new ones --------------------------------------------------------------------------------------
/** A mark takes a performance out of a video. What comes after it waits until it is over, and the stage gets as long as that takes.
 *  cam: unless a way to face was set, they are turned to it as they were to the camera of the video. */
export function perform(f: Floor, actor: string, n: number, clip: string, cam?: Cam): Partial<Floor> {
  const c = TAKEN.get(clip), long = c ? Math.ceil(secondsOf(c) * 20) / 20 : 0;
  const actors = f.actors.map((a) => {
    if (a.id !== actor || !a.marks[n]) return a;
    const m = a.marks[n], after = sorted(a).find((x) => x !== m && x.t >= m.t), stay = after ? Math.max(m.stay, long) : m.stay, walk = after && Math.hypot(after.x - m.x, after.z - m.z) >= .05 ? Math.max(.5, after.t - Math.max(m.t, Math.min(m.t + m.stay, after.t - .2))) : 0, late = after ? Math.max(0, m.t + stay + walk - after.t) : 0;
    return { ...a, marks: a.marks.map((x, i) => (i === n ? { ...x, act: "taken" as const, clip, stay, ...(c && cam && !sits(x) && (x.face === undefined || x.act === "taken") ? { face: Math.round(turnTo(0, heading(x, { x: cam.pos[0], z: cam.pos[2] }) + c.seen, 1)) } : {}) } : x.t >= m.t ? { ...x, t: Math.round((x.t + late) * 100) / 100 } : x)) };
  }), own = actors.find((a) => a.id === actor)?.marks ?? [], m = own[n], end = m && c ? Math.max(m.t + long, ...own.map((x) => x.t)) : 0;
  return { actors, ...(end > lengthOf(f) + .05 ? { seconds: Math.min(20, Math.ceil(end * 2) / 2) } : {}) };
}
export const newItem = (kind: string, x = 0, z = 0): Item => ({ id: newId("i"), ...put(kind, x, z) });
export function newActor(f: Pick<Floor, "actors" | "seconds">, name: string, walk: [number, number, number, number]): Actor {
  const c = PALETTE.find(([h]) => !f.actors.some((a) => a.color === h)) ?? PALETTE[f.actors.length % PALETTE.length], far = Math.hypot(walk[2] - walk[0], walk[3] - walk[1]), t = Math.min(f.seconds - .5, Math.round((far / 1.2) * 10) / 10 + .3);
  return { id: newId("p"), name, color: c[0], height: 1.7, marks: far < .1 ? [{ t: 0, x: walk[0], z: walk[1], stay: 0, act: "stand", face: 0 }] : [{ t: 0, x: walk[0], z: walk[1], stay: 0, act: "stand" }, { t, x: walk[2], z: walk[3], stay: 0, act: "stand" }] };
}
export const newCam = (f: Pick<Floor, "seconds">, name: string, view: [V3, V3, number]): Cam => ({ id: newId("c"), name, pos: view[0], aim: view[1], lens: view[2], move: "still", amount: 0, from: 0, to: Math.max(1, f.seconds - .6) });
/** A next place for somebody who goes on: after the last one, at a walking pace. */
export function addMark(a: Actor, x: number, z: number, T: number): Mark[] {
  const m = sorted(a), last = m[m.length - 1], far = Math.hypot(x - last.x, z - last.z), t = Math.round((last.t + last.stay + Math.max(.6, far / 1.2)) * 10) / 10;
  const k = t > T - .1 ? (T - .2) / t : 1, r = (v: number) => (k < 1 ? Math.round(v * k * 20) / 20 : v);      // it has to fit: everybody's times move closer together, so nobody has to run for the last bit
  return [...m.map((y) => ({ ...y, t: r(y.t), stay: r(y.stay) })), { t: r(t), x, z, stay: 0, act: "stand" }];
}
