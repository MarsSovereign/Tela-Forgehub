// A clip that is swapped or edited in parts. Where the parts lie is worked out by the core (engines/segments.py).
import { keyframeAt, type Params } from "./model";

export interface Seg { a: number; b: number; hard: boolean; ctx: number; frames: number; from: number; to: number }
export interface Cut { at: number; hard: boolean }
export const carries = [5, 22, 39, 56];
/** H3 counts in 17k+5 frames. */
export const GRID = (n: number) => n === 0 || (n >= 5 && (n - 5) % 17 === 0);
export const clock = (t: number) => { const s = Math.max(0, t); return `${Math.floor(s / 60)}:${(s % 60).toFixed(2).padStart(5, "0")}`; };

/** How many frames of the part behind a part made again ends on, when that one stays; 0: they cannot be tied. As in engines/segments.py. */
export function landing(x: { a: number; b: number; ctx: number }, behind: { a: number; b: number; ctx: number }): number {
  if (!behind.ctx) return 0;
  const own = x.b - x.a + x.ctx;
  let n = 17 * Math.ceil((own + behind.ctx - 5) / 17) + 5 - own;
  while (n > behind.b - behind.a) n -= 17;
  return n >= 5 ? n : 0;
}

export const cutList = (segs: Seg[]): Cut[] => segs.slice(1).map((x) => ({ at: Number(x.from.toFixed(3)), hard: x.hard }));
/** The cut that is there already (a few frames around count), or null. */
export const joinedAt = (cuts: Cut[], t: number): number | null => { const i = cuts.findIndex((c) => Math.abs(c.at - t) < .2); return i < 0 ? null : i; };
/** A cut stays between its neighbours. */
export function moveCut(cuts: Cut[], i: number, to: number, a: number, b: number): number {
  return Math.min((cuts[i + 1]?.at ?? b) - .25, Math.max((cuts[i - 1]?.at ?? a) + .25, to));
}
/** What the editor hands back. A divided clip is made whole: the quick look of 5 s is one pass. */
export const segPatch = (e: Params, segs: Seg[]): Params => ({ seg_mode: e.seg_mode, seg_cuts: e.seg_mode === "manual" ? e.seg_cuts : [], seg_scenes: e.seg_mode === "cuts" ? e.seg_scenes : [], seg_seconds: e.seg_seconds, seg_carry: e.seg_carry, seg_level: e.seg_level, seg_review: !!e.seg_review,
  ...(e.seg_mode !== "off" && segs.length > 1 ? { duration_mode: "full" } : {}) });
/** Another clip: nothing that was picked in the old one holds. How it is divided by itself stays. */
export const newClip = (p: Params): Params => ({ guide_in: 0, guide_out: null, seg_cuts: [], seg_scenes: [], ...(p.seg_mode === "manual" || p.seg_mode === "cuts" ? { seg_mode: "off" } : {}) });

/** What the pictures are for in one part: a painted frame belongs to the part it lies in, counted from where that begins; elsewhere it is a picture like the others. */
export const rolesIn = (roles: string[], x: Seg): string[] => roles.map((r) => { const f = keyframeAt(r); return f === null ? r : f >= x.a && f < x.b ? `keyframe:${f - x.a + x.ctx}` : "other"; });

/** The parts by the shot they belong to: a new one begins behind every scene cut. */
export const byShot = <T extends { hard: boolean }>(segs: T[]): T[][] => segs.reduce<T[][]>((a, x) => (x.hard || !a.length ? [...a, [x]] : [...a.slice(0, -1), [...a[a.length - 1], x]]), []);
