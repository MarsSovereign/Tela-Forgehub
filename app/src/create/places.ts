// What a place of the project looks like from its sides, and which of them a shot is given. The same rules as core/forgehub_core/places.py.
import { mainOf, namedIn, type Character, type Params, type Project, type Set3 } from "./model";

export const MOST = 3;
export interface Side { key: string; file: string }
type View = Set3["views"][number];
const way = (v: View) => Math.atan2(v.aim[2] - v.pos[2], v.aim[0] - v.pos[0]) * 180 / Math.PI;
const far = (a: View, b: View) => { const d = way(a) - way(b) + 180; return Math.abs(((d % 360) + 360) % 360 - 180); };

/** The sides that show the most of it together: from the corners, each as far from the others as can be. */
export function usual(views: View[]): string[] {
  const corners = views.filter((v) => v.name.startsWith("corner")), wide = corners.length ? corners : views, out = wide.slice(0, 1);
  while (out.length < Math.min(MOST, wide.length)) {
    const how = (v: View) => Math.round(Math.min(...out.map((x) => far(v, x))));
    out.push(wide.filter((v) => !out.includes(v)).reduce((a, b) => (how(b) > how(a) ? b : a)));
  }
  return out.map((v) => v.name);
}
/** What a side is shown with: as a photograph when it was made into one, unless the rendered picture is wanted. */
export const pictureOf = (s: Set3, v: View) => (v.real && !(s.plain ?? []).includes(v.name) ? v.real : v.file);
interface Looks { pos: readonly number[]; aim: readonly number[]; lens: number }
/** Half of what is seen from side to side, in degrees, of a wide picture on 36 mm. */
const half = (lens: number) => Math.atan(18 / lens) * 180 / Math.PI, round = (v: { pos: readonly number[]; aim: readonly number[] }) => Math.atan2(v.aim[0] - v.pos[0], v.aim[2] - v.pos[2]) * 180 / Math.PI;
const between = (a: number, b: number) => Math.abs((((a - b + 180) % 360) + 360) % 360 - 180);
/** How much of what a camera sees is in a picture too, 0 to 1: a few spots in front of it, near and far. */
function shared(cam: Looks, v: Looks): number {
  const r = round(cam), h = half(cam.lens); let n = 0, all = 0;
  for (const far of [2.5, 4, 5.5]) for (const side of [-.7, 0, .7]) {
    const a = (r + side * h) * Math.PI / 180, x = cam.pos[0] + Math.sin(a) * far, z = cam.pos[2] + Math.cos(a) * far, to = Math.hypot(x - v.pos[0], z - v.pos[2]); all++;
    if (to > .5 && to < 8 && between(Math.atan2(x - v.pos[0], z - v.pos[2]) * 180 / Math.PI, round(v)) < half(v.lens)) n++;
  }
  return n / all;
}
/** The photograph of a set that shows most of what a camera will see; cams: where it stands at the beginning, later and at the end. The beginning counts double. "": there is none. */
export function nearest(s: Set3, cams: Looks[]): string {
  const score = (v: View) => cams.reduce((n, c, i) => n + (i ? 1 : 2) * (shared(c, v) - between(round(c), round(v)) / 900), 0);
  const real = s.views.filter((v) => v.real && pictureOf(s, v) === v.real).map((v) => [score(v), v] as const).sort((x, y) => y[0] - x[0])[0];
  return real?.[1].real ?? "";
}
/** The 3D set of a place that is used as one and has pictures. */
export const setOf = (q: Project, c: Character) => (c.kind === "place" && c.grade === "fine" && c.set ? (q.sets ?? []).find((s) => s.id === c.set && s.views.length) : undefined);
export const sidesOf = (q: Project, c: Character): Side[] => setOf(q, c)?.views.map((v) => ({ key: v.name, file: pictureOf(setOf(q, c)!, v) })) ?? c.refs.map((f) => ({ key: f, file: f }));
/** The picture that stands for a character in lists. */
export const coverOf = (q: Project, c: Character) => (setOf(q, c) && pictureOf(setOf(q, c)!, setOf(q, c)!.views[0])) ?? c.refs[0] ?? "";
/** What the shot said about a place: null = nothing, [] = no picture of it. */
export const saidSides = (p: Params, c: Character): string[] | null => (p.place_views as Record<string, string[]> | undefined)?.[c.id] ?? null;
/** The sides that go into a render. */
export function givenSides(q: Project, c: Character, p: Params): string[] {
  const s = setOf(q, c), want = saidSides(p, c), have = new Set(sidesOf(q, c).map((x) => x.key)), keys = (want ?? []).filter((k) => have.has(k));
  if (want && (keys.length || !want.length)) return keys;
  return s ? usual(s.views).slice(0, want?.length || MOST) : mainOf(c);
}
export const withSides = (p: Params, c: Character, keys: string[] | null): Params => { const { [c.id]: _old, ...rest } = (p.place_views ?? {}) as Record<string, string[]>; return { place_views: keys ? { ...rest, [c.id]: keys } : rest }; };
/** How many pictures a character brings into this shot. */
export const bringsOf = (q: Project, c: Character, p: Params) => (c.kind === "place" ? givenSides(q, c, p).length : mainOf(c).length);
/** In how many shots of the project it is named. */
export const usedIn = (q: Project, c: Character) => Object.values(q.shots).filter((s) => !s.clip && namedIn(s.params.prompt, q.characters).includes(c)).length;
export const OFTEN = 3;                                      // from here on a simple place is worth making finely
