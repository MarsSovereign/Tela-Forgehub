// Movement taken from a video, put on the mannequin: joints in space (core/forgehub_core/scripts/figure.py) become the turns of its limbs.
// Only directions are taken over, never lengths: the mannequin keeps its own build. Where it goes is worked out from the foot that carries it,
// so that feet stay where they stand; what the camera of the video did, and how far away it was, do not come into it.
import { RIG, type Joint, type V3 } from "./floor";

export type Quat = [number, number, number, number];
export interface Raw { fps: number; points: string[]; people: { n: number; color: string; frames: number; /** metres from the camera: right, down, away */ start?: V3; at: number[] }[] }
/** One person's performance. path: metres from where it begins, for a mannequin of 1.7 m that looks along +z at first; turn: degrees to the left since then; seen: which way they looked at first as the camera saw them, 0 towards it. */
export interface Clip { fps: number; frames: number; seen: number; start?: V3; turn: number[]; path: [number, number][]; up: number[]; rot: Record<Exclude<Joint, "root">, Quat[]>; hip: [V3, V3][] }
/** Every performance that was read, by the name a mark calls it: <asset>#<person>. null: it is not there any more. */
export const TAKEN = new Map<string, Clip | null>();
export const takenKey = (asset: string, person: number) => `${asset}#${person}`;
export const secondsOf = (c: Clip) => (c.frames - 1) / c.fps;

// ---- a little geometry -----------------------------------------------------------------------------
const rad = Math.PI / 180;
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], add = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], by = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], len = (a: V3) => Math.hypot(...a), mid = (a: V3, b: V3): V3 => by(add(a, b), .5);
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a: V3): V3 => { const l = len(a); return l > 1e-9 ? by(a, 1 / l) : [0, 0, 0]; };
/** What of a is square to n. */
const across = (a: V3, n: V3): V3 => sub(a, by(n, dot(a, n)));
export const times = (a: Quat, b: Quat): Quat => [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1], a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0], a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3], a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]];
const back = (q: Quat): Quat => [-q[0], -q[1], -q[2], q[3]];
export const turned = (q: Quat, v: V3): V3 => { const u: V3 = [q[0], q[1], q[2]], t = by(cross(u, v), 2); return add(add(v, by(t, q[3])), cross(u, t)); };
const normal = (q: Quat): Quat => { const l = Math.hypot(...q) || 1; return q.map((v) => v / l) as Quat; };
/** The turn that brings x, y and z to these three, which are square to each other. */
function framed(x: V3, y: V3, z: V3): Quat {
  const [a, b, c] = [x[0], y[1], z[2]], t = a + b + c;
  if (t > 0) { const s = Math.sqrt(t + 1) * 2; return normal([(y[2] - z[1]) / s, (z[0] - x[2]) / s, (x[1] - y[0]) / s, s / 4]); }
  if (a > b && a > c) { const s = Math.sqrt(1 + a - b - c) * 2; return normal([s / 4, (y[0] + x[1]) / s, (z[0] + x[2]) / s, (y[2] - z[1]) / s]); }
  if (b > c) { const s = Math.sqrt(1 + b - a - c) * 2; return normal([(y[0] + x[1]) / s, s / 4, (z[1] + y[2]) / s, (z[0] - x[2]) / s]); }
  const s = Math.sqrt(1 + c - a - b) * 2; return normal([(z[0] + x[2]) / s, (z[1] + y[2]) / s, s / 4, (x[1] - y[0]) / s]);
}
/** The shortest way from one direction to another. */
function arc(a: V3, b: V3): Quat {
  const d = dot(a, b);
  if (d < -.99999) { const n = unit(across(Math.abs(a[0]) < .9 ? [1, 0, 0] : [0, 0, 1], a)); return [...n, 0]; }
  const c = cross(a, b); return normal([...c, 1 + d]);
}
export function mixed(a: Quat, b: Quat, k: number): Quat {
  let d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]; const s = d < 0 ? -1 : 1; d = Math.min(1, Math.abs(d));
  if (d > .9995) return normal(a.map((v, i) => v + (b[i] * s - v) * k) as Quat);
  const o = Math.acos(d), n = Math.sin(o), p = Math.sin((1 - k) * o) / n, q = (Math.sin(k * o) / n) * s;
  return normal(a.map((v, i) => v * p + b[i] * q) as Quat);
}
/** Turns round x, y and z as three.js writes them, and back. */
export function quatOf(x: number, y: number, z: number): Quat { const h = (v: number) => [Math.sin(v / 2), Math.cos(v / 2)], [a, d] = h(x), [b, e] = h(y), [c, f] = h(z); return [a * e * f + d * b * c, d * b * f - a * e * c, d * e * c + a * b * f, d * e * f - a * b * c]; }
export function eulerOf([x, y, z, w]: Quat): V3 {
  const m13 = Math.max(-1, Math.min(1, 2 * (x * z + w * y))), b = Math.asin(m13);
  return Math.abs(m13) < .9999999 ? [Math.atan2(-2 * (y * z - w * x), 1 - 2 * (x * x + y * y)), b, Math.atan2(-2 * (x * y - w * z), 1 - 2 * (y * y + z * z))] : [Math.atan2(2 * (y * z + w * x), 1 - 2 * (x * x + z * z)), b, 0];
}
/** A row made calm: every value the weighted middle of those around it. */
function calm(x: number[], reach: number): number[] {
  const w = Array.from({ length: 2 * reach + 1 }, (_, i) => .5 + .5 * Math.cos(((i - reach) / (reach + 1)) * Math.PI));
  return x.map((_, t) => { let s = 0, n = 0; w.forEach((k, i) => { const j = t + i - reach; if (j >= 0 && j < x.length) { s += x[j] * k; n += k; } }); return s / n; });
}

// ---- from points to a performance ------------------------------------------------------------------
type Side = "L" | "R";
/** How much higher than the lowest still counts as standing, and how much faster than before is hard to believe: metres, metres a second. */
const LOW = .05, FAST = .3;
const SIDES: Side[] = ["L", "R"], DOWN: V3 = [0, -1, 0];
/** A head that looks straight ahead has its nose this far below its ears. */
const NOSE = .3;
/** How far under each point the body ends, in metres. */
const THICK: Record<string, number> = { big: .015, small: .015, heel: .02, ankle: .08, knee: .06, hip: .12, wrist: .05, nose: .1 };
/** The same on the mannequin: what can touch the ground. [joint, where, how thick] */
const TOUCH: [Joint, V3, number][] = [...SIDES.flatMap((s): [Joint, V3, number][] => [[`knee${s}`, [0, -.42, .15], .045], [`knee${s}`, [0, -.42, -.03], .045], [`knee${s}`, [0, 0, 0], .06], [`hip${s}`, [0, 0, 0], .11], [`el${s}`, [0, -.29, 0], .05]]), ["head", [0, .1, .05], .1]];

/** Which way is up in the picture, as far as somebody who stands tells: the camera of the video may have looked down or stood askew. */
function upright(P: (k: string, t: number) => V3, frames: number): Quat {
  let sum: V3 = [0, 0, 0], n = 0;
  for (let t = 0; t < frames; t++) {
    const hips = mid(P("hipL", t), P("hipR", t)), body = unit(sub(P("neck", t), hips)), legs = SIDES.map((s) => [unit(sub(P(`hip${s}`, t), P(`knee${s}`, t))), unit(sub(P(`knee${s}`, t), P(`ankle${s}`, t)))] as const);
    if (!legs.every(([a, b]) => dot(a, b) > .94 && dot(a, body) > .9)) continue;
    sum = add(sum, unit(sub(P("neck", t), mid(P("ankleL", t), P("ankleR", t))))); n++;
  }
  const up = unit(sum);
  return n < Math.max(6, frames * .08) || up[1] < .7 ? [0, 0, 0, 1] : arc(up, [0, 1, 0]);
}

export function fit(raw: Raw, person: number): Clip | null {
  const who = raw.people.find((p) => p.n === person); if (!who || who.frames < 2) return null;
  const n = who.frames, many = raw.points.length, rows = raw.points.map((_, k) => [0, 1, 2].map((c) => calm(Array.from({ length: n }, (_, t) => (who.at[(t * many + k) * 3 + c] / 1000) * (c ? -1 : 1)), 1)));
  const index = Object.fromEntries(raw.points.map((k, i) => [k, i])), seen = (k: string, t: number): V3 => [rows[index[k]][0][t], rows[index[k]][1][t], rows[index[k]][2][t]];
  const level = upright(seen, n), P = (k: string, t: number) => turned(level, seen(k, t));
  const clip: Clip = { fps: raw.fps, frames: n, seen: 0, ...(who.start ? { start: who.start } : {}), turn: [], path: [], up: [], rot: { body: [], head: [], hipL: [], hipR: [], kneeL: [], kneeR: [], shL: [], shR: [], elL: [], elR: [] }, hip: [] };

  // A jump is a short rise of everything they have. What rises for longer is the camera, or the ground.
  const low = Array.from({ length: n }, (_, t) => Math.min(...raw.points.flatMap((k) => { const r = THICK[k.replace(/[LR]$/, "")]; return r === undefined ? [] : [P(k, t)[1] - r]; }))), reach = Math.round(raw.fps * .4);
  const past = (i: number) => (i < 0 ? 2 * low[0] - low[Math.min(n - 1, -i)] : i < n ? low[i] : 2 * low[n - 1] - low[Math.max(0, 2 * n - 2 - i)]), longer = Array.from({ length: n + 2 * reach }, (_, i) => past(i - reach));          // it goes on as it was, before and after
  const around = (x: number[], pick: (...v: number[]) => number) => x.map((_, t) => pick(...x.slice(Math.max(0, t - reach), t + reach + 1))), ground = around(around(longer, Math.min), Math.max).slice(reach), air = calm(low.map((v, t) => Math.min(.9, Math.max(0, v - ground[t] - .05))), 1);

  // which way they face: of the hips and the shoulders, and when they lie or bend over, as before
  const faces: number[] = []; let last: V3 = [0, 0, 1];
  for (let t = 0; t < n; t++) { const x = add(unit(sub(P("hipL", t), P("hipR", t))), unit(sub(P("shL", t), P("shR", t)))), z = cross(x, [0, 1, 0]), flat: V3 = [z[0], 0, z[2]]; if (len(flat) > .5) last = unit(flat); const a = Math.atan2(last[0], last[2]) / rad; faces.push(faces.length ? faces[t - 1] + ((((a - faces[t - 1]) % 360) + 540) % 360 - 180) : a); }
  const heading = calm(faces, 3), first = heading.slice(0, Math.min(6, n)).reduce((a, b) => a + b, 0) / Math.min(6, n);
  clip.seen = first;

  // what may stand on the ground: heel and toe of either foot; how high they are in the video, and where they are on the mannequin from its hips
  const feet: V3[][] = [], high = SIDES.flatMap((s) => [(t: number) => P(`heel${s}`, t)[1], (t: number) => (P(`big${s}`, t)[1] + P(`small${s}`, t)[1]) / 2].map((f) => calm(Array.from({ length: n }, (_, t) => f(t)), 1))), toes: Record<Side, V3> = { L: [0, 0, 1], R: [0, 0, 1] };
  for (let t = 0; t < n; t++) {
    const root = quatOf(0, heading[t] * rad, 0), inRoot = (v: V3) => turned(back(root), v), d = (a: string, b: string) => inRoot(sub(P(b, t), P(a, t)));
    const basis = (x: V3, up: V3) => { const y = unit(up), a = unit(across(x, y)); return framed(a, y, cross(a, y)); };
    const spine = inRoot(sub(P("neck", t), mid(P("hipL", t), P("hipR", t)))), body = basis(d("shR", "shL"), spine), hips = basis(d("hipR", "hipL"), add(unit(spine), [0, 1, 0]));
    const ears = d("earR", "earL"), nose = inRoot(sub(P("nose", t), mid(P("earL", t), P("earR", t)))), side = unit(ears), ahead = unit(across(nose, side)), above = cross(ahead, side), nod: Quat = quatOf(-NOSE, 0, 0), head = times(framed(side, above, ahead), nod);
    clip.rot.body.push(body); clip.rot.head.push(times(back(body), head));
    const at: V3[] = [], hip = SIDES.map((_, i) => turned(hips, [i ? -.09 : .09, 0, 0])) as [V3, V3]; let lowest = Infinity;
    const world: Partial<Record<Joint, [Quat, V3]>> = { head: [head, turned(body, RIG.joints.head[1])] };
    SIDES.forEach((s, i) => {
      const thigh = unit(d(`hip${s}`, `knee${s}`)), shin = unit(d(`knee${s}`, `ankle${s}`)), up = by(shin, -1), foot = across(sub(mid(inRoot(P(`big${s}`, t)), inRoot(P(`small${s}`, t))), inRoot(P(`heel${s}`, t))), up);
      if (len(foot) > .04) toes[s] = unit(foot); const z = unit(across(toes[s], up)), hipQ = arc(DOWN, thigh), kneeQ = framed(cross(up, z), up, z);
      const upper = unit(d(`sh${s}`, `el${s}`)), lower = unit(d(`el${s}`, `wrist${s}`)), shQ = times(body, arc(DOWN, turned(back(body), upper))), elQ = times(shQ, arc(DOWN, turned(back(shQ), lower)));
      clip.rot[`hip${s}`].push(hipQ); clip.rot[`knee${s}`].push(times(back(hipQ), kneeQ)); clip.rot[`sh${s}`].push(times(back(body), shQ)); clip.rot[`el${s}`].push(times(back(shQ), elQ));
      const knee = add(hip[i], turned(hipQ, RIG.joints[`knee${s}`][1])), sh = turned(body, RIG.joints[`sh${s}`][1]), el = add(sh, turned(shQ, RIG.joints[`el${s}`][1]));
      world[`hip${s}`] = [hipQ, hip[i]]; world[`knee${s}`] = [kneeQ, knee]; world[`el${s}`] = [elQ, el];
      for (const z of [-.05, .17]) at.push(turned(root, add(knee, turned(kneeQ, [0, -.42, z]))));
    });
    for (const [j, p, r] of TOUCH) { const [q, o] = world[j]!; lowest = Math.min(lowest, add(o, turned(q, p))[1] - r); }
    clip.hip.push(hip); clip.up.push(air[t] - lowest); feet.push(at); clip.turn.push(heading[t] - first);
  }
  // Where they go: what is lowest stands still, and the body moves over it. Of two that are as low, the one that lets them go on as they went.
  let x = 0, z = 0; const steps: [number, number][] = [[0, 0]]; let v: [number, number] = [0, 0];
  for (let t = 1; t < n; t++) {
    const was = feet[t - 1], now = feet[t], flying = air[t] > .03 && air[t - 1] > .03;
    if (!flying) {
      const go = now.map((p, k) => [was[k][0] - p[0], was[k][2] - p[2]]), h = high.map((l) => (l[t] + l[t - 1]) / 2), low = Math.min(...h), cost = go.map((g, k) => (h[k] - low) / LOW + Math.hypot(g[0] - v[0], g[1] - v[1]) * raw.fps / FAST), w = cost.map((c) => Math.exp(Math.min(...cost) - c)), all = w.reduce((a, b) => a + b, 0);
      v = [0, 1].map((c) => go.reduce((a, g, k) => a + g[c] * w[k], 0) / all) as [number, number];
    }
    x += v[0]; z += v[1]; steps.push([x, z]);
  }
  // When the camera stood still, the picture tells the way as well. Both agree then, and what the steps miss is made up for little by little.
  const hips = Array.from({ length: n }, (_, t) => mid(P("hipL", t), P("hipR", t))), leg = SIDES.reduce((a, s) => a + len(sub(P(`hip${s}`, 0), P(`knee${s}`, 0))) + len(sub(P(`knee${s}`, 0), P(`ankle${s}`, 0))), 0) / 2, size = .84 / Math.max(.3, leg);
  const miss = hips.map((h, t): [number, number] => [(h[0] - hips[0][0]) * size - steps[t][0], (h[2] - hips[0][2]) * size - steps[t][1]]), range = Math.max(...hips.map((h) => Math.hypot(h[0] - hips[0][0], h[2] - hips[0][2]))) * size;
  if (range > .5 && Math.max(...miss.map((m) => Math.hypot(...m))) < range * .35 + .1) for (const k of [0, 1] as const) calm(miss.map((m) => m[k]), Math.round(raw.fps * .5)).forEach((m, t, l) => { steps[t][k] += m - l[0]; });
  const px = calm(steps.map((s) => s[0]), 1), pz = calm(steps.map((s) => s[1]), 1), c = Math.cos(-first * rad), s = Math.sin(-first * rad);
  clip.path = px.map((a, t) => { const X = a - px[0], Z = pz[t] - pz[0]; return [X * c + Z * s, Z * c - X * s]; });
  clip.up = calm(clip.up, 1);
  return clip;
}

/** A performance at a moment, in seconds since it began; it stays as it ends. */
export function momentOf(c: Clip, since: number) {
  const f = Math.max(0, Math.min(c.frames - 1, since * c.fps)), i = Math.floor(f), j = Math.min(c.frames - 1, i + 1), k = f - i, line = (a: number, b: number) => a + (b - a) * k;
  const near = (l: Quat[]): Quat => (Math.abs(l[i][0] * l[j][0] + l[i][1] * l[j][1] + l[i][2] * l[j][2] + l[i][3] * l[j][3]) < .9 ? l[k < .5 ? i : j] : mixed(l[i], l[j], k));          // a straight arm can spin round itself: nobody sees it, unless it is done slowly
  return {
    turn: line(c.turn[i], c.turn[j]), x: line(c.path[i][0], c.path[j][0]), z: line(c.path[i][1], c.path[j][1]), up: line(c.up[i], c.up[j]),
    hip: c.hip[i].map((h, n) => h.map((v, m) => line(v, c.hip[j][n][m])) as V3) as [V3, V3], rot: Object.fromEntries(Object.entries(c.rot).map(([n, l]) => [n, near(l)])) as Record<Exclude<Joint, "root">, Quat>,
  };
}
/** Where the people of one video stand to one another: metres to the right of their middle and away from the camera. How far somebody is off is only an estimate, so nobody ends up inside another or out of sight. */
export function groupOf(clips: Clip[]): [number, number][] {
  const at = clips.map((c, i): [number, number] => (c.start ? [c.start[0], c.start[2]] : [i * .9, 0])), m = [0, 1].map((k) => at.reduce((a, p) => a + p[k], 0) / at.length), out = at.map((p): [number, number] => [p[0] - m[0], p[1] - m[1]]);
  const wide = Math.max(...out.map((p) => Math.hypot(...p))); if (wide > 3) for (const p of out) { p[0] *= 3 / wide; p[1] *= 3 / wide; }
  for (let n = 0; n < 20; n++) for (let i = 0; i < out.length; i++) for (let j = 0; j < i; j++) { const d = [out[i][0] - out[j][0], out[i][1] - out[j][1]], l = Math.hypot(...d); if (l < .45) { const s = (.46 - l) / 2, u = l > .01 ? [d[0] / l, d[1] / l] : [1, 0]; out[i][0] += u[0] * s; out[i][1] += u[1] * s; out[j][0] -= u[0] * s; out[j][1] -= u[1] * s; } }
  return out;
}
/** How far from where it begins it gets at most, in metres, for somebody of this height. */
export const roam = (c: Clip, height = 1.7) => (Math.max(...c.path.map(([x, z]) => Math.hypot(x, z))) * height) / 1.7;
