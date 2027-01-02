// Routes, seams and the tree's layout: plain functions over the project, no React.
import { fileKind, splitRef, type Params, type Project, type Route, type Shot, type Take } from "./model";
import { BRIEF } from "../i18n/llm";
import type { Shared } from "./model";

export const FPS = 24;
export const TRACKS = ["dialogue", "music", "sfx"] as const;

/** The project as one route sees it: its own versions, settings and in/out points put in place of the shared ones. */
export function forRoute(raw: Project, rid = raw.current_route): Project {
  const cards = routeOf(raw, rid)?.overrides ?? {};
  const ids = new Set(routeOf(raw, rid)?.ids ?? []);
  let shots = raw.shots;
  for (const [sid, c] of Object.entries(cards)) {
    const s = raw.shots[sid];
    if (!s || !ids.has(sid) || !(c.active || c.params || c.trims || c.empty)) continue;
    const trims = c.trims ?? {};
    if (shots === raw.shots) shots = { ...raw.shots };
    shots[sid] = {
      ...s, ...(c.empty && s.takes.length ? { empty: true } : {}), active: s.takes.some((k) => k.id === c.active) ? c.active! : s.active, params: { ...s.params, ...c.params },
      takes: Object.keys(trims).length ? s.takes.map((k) => (k.id in trims ? { ...k, trim: trims[k.id] } : k)) : s.takes,
    };
  }
  return { ...raw, shots };
}

export const routeOf = (p: Project, rid = p.current_route): Route | undefined => p.routes.find((r) => r.id === rid);
export const usersOf = (p: Project, sid: string) => p.routes.filter((r) => r.ids.includes(sid));
/** The card before (-1) or after (1) this one, as the core counts: a shot with versions but none on show is passed over. */
export function besideOf(project: Project, route: Route, i: number, way: -1 | 0 | 1): number | null {
  for (let k = i + way; k >= 0 && k < route.ids.length; k += way || route.ids.length) {
    const c = route.overrides?.[route.ids[k]]?.empty;
    if (!c || (c !== "off" && !project.shots[route.ids[k]]?.takes.length)) return k;
  }
  return null;
}
export const currentTake = (s?: Shot | null): Take | null => s?.empty ? null : s?.takes.find((k) => k.id === s.active) ?? s?.takes[s.takes.length - 1] ?? null;
/** The film of the 3D stage a shot goes by, while it still does. */
export const sketchOf = (s?: Shot | null): string => { const p = s?.params ?? {}, f = String((p._floor as { file?: string } | undefined)?.file ?? ""); return f && (p.control_media === f || ((p.ref_items ?? []) as string[]).some((x) => x === f || x.startsWith(`${f}:`))) ? f : ""; };
/** What stands in for a shot without a version: that film, or its still. */
export const standIn = (s?: Shot | null): string => sketchOf(s) || s?.board || "";
export const standsAs = (s: Shot) => (sketchOf(s) ? "pre.walk" : s.board ? "board.title" : "take.none") as "pre.walk" | "board.title" | "take.none";
export const framesOf = (k: Take) => k.frames || Math.round((k.duration ?? 0) * FPS) || 1;

export function spanOf(k: Take): [number, number] {
  const n = framesOf(k);
  if (!k.trim) return [0, n];
  const a = Math.max(0, Math.min(n - 1, Math.round(k.trim.in * FPS)));
  return [a, Math.max(a + 1, Math.min(n, Math.round(k.trim.out * FPS)))];
}

export interface Card { shot: Shot; take: Take | null; index: number; start: number; frames: number; fade: number; joined: boolean; speed: number }

/** Where every shot sits on the timeline, in frames: the same rules the export uses. A shot without a version gets the
 *  length it asks for, so there is something to click on. */
export function lay(project: Project, route?: Route): Card[] {
  const js = project.joins?.[route?.id ?? ""] ?? [];
  const out: Card[] = [];
  let at = 0;
  (route?.ids ?? []).forEach((sid, i) => {
    const shot = project.shots[sid];
    if (!shot || project.states?.[route!.id]?.[sid] === "skip") return;                // this line does without it
    const take = currentTake(shot);
    const edit = route!.overrides?.[sid]?.edit ?? {};
    const speed = Math.max(0.1, Math.min(10, Number(edit.speed) || 1));
    const [a, b] = take ? spanOf(take) : [0, Math.round((Number(shot.params.seconds) || 5) * FPS)];
    const frames = Math.max(1, Math.round((b - a) / speed));
    const last = out[out.length - 1];
    const joined = !!last && (js[i]?.head_of === last.index || js[last.index]?.tail_of === i);
    const fade = last && take && last.take && !joined && edit.transition?.type
      ? Math.max(0, Math.min(Math.round((Number(edit.transition.dur) || 0.5) * FPS), last.frames - last.fade - 1, frames - 1)) : 0;
    at -= fade;
    out.push({ shot, take, index: i, start: at, frames, fade, joined, speed });
    at += frames;
  });
  return out;
}
export const totalFrames = (cards: Card[]) => (cards.length ? cards[cards.length - 1].start + cards[cards.length - 1].frames : 0);

/** The shot under a frame of the timeline and the second of its version shown there. */
export function under(cards: Card[], frame: number): { card: Card; time: number } | null {
  const card = [...cards].reverse().find((c) => frame >= c.start && frame < c.start + c.frames);
  if (!card) return null;
  const a = card.take ? spanOf(card.take)[0] : 0;
  return { card, time: (a + (frame - card.start) * card.speed) / FPS };
}

/** What the shots of a scene share: the project's, group by group, unless the scene has its own (films, older projects). The same as shared.of in the core. */
export function sharedOf(project: Project, scene: string | undefined): Required<Omit<Shared, "route" | "join" | "keep_refs">> {
  const d = project.defaults ?? {}, s = (project.scenes.find((x) => x.id === scene)?.settings ?? {}) as Shared & { refs_own?: boolean };
  const some = (x?: object) => (x && Object.keys(x).length ? x : undefined), base = s.refs_own ? {} : d;
  return { params: some(s.params) ?? d.params ?? {}, ref_items: s.ref_items?.length ? s.ref_items : base.ref_items ?? [], audio_file: s.audio_file || base.audio_file || "", style: s.style || d.style || "", wish: s.wish || d.wish || "", avoid: s.avoid || d.avoid || "" };
}
/** Of what a project sets, what goes on to its shots: not what one of them says and shows. */
export const sharable = (k: string, content: Set<string>) => !content.has(k) && (!k.startsWith("_") || k === "_draft");
/** Scenes that still have settings of their own from before the project had them; a film's are its own. */
export const ownScenes = (project: Project) => project.scenes.filter((x) => !(project.films ?? []).some((f) => f.scene === x.id) && ["params", "ref_items", "audio_file", "style", "wish", "avoid"].some((k) => Object.keys(x.settings?.[k] ?? {}).length > 0));
/** What the project wants of every shot, for the writing model. The same as shared.brief in the core. */
export function briefOf(project: Project | null | undefined, scene?: string): string {
  if (!project) return "";
  const s = sharedOf(project, scene), rows = ([["Visual style", s.style], ["Also wanted", s.wish], ["To be avoided", s.avoid]] as const).filter(([, x]) => x.trim()).map(([k, x]) => `${k}: ${x.trim()}`);
  return rows.length ? [BRIEF, ...rows].join("\n") : "";
}

/** Settings the project shares with its shots; the shot's own `_own` keys stay its own (same rules as the core). */
export function withScene(project: Project, shot: Shot, own: Params, content: Set<string>): Params {
  const shared = sharedOf(project, shot.scene);
  if (!own._shared) return own;
  const mine = new Set<string>(own._own ?? []);
  const extra = Object.fromEntries(Object.entries(shared.params ?? {}).filter(([k]) => sharable(k, content) && !mine.has(k)));
  return { ...own, ...extra };
}
export const sceneRefs = (project: Project, shot: Shot, own: Params): string[] =>
  own._shared && !own._alone ? sharedOf(project, shot.scene).ref_items.filter((x) => x.trim()) : [];      // _alone: from when a shot could leave them out

/** Which seconds of the scene's videos and sounds a shot uses: it goes on where the shot before it stopped, unless `shared_trims` says otherwise.
 *  The same as routes.shared_parts in the core. */
export function sharedParts(project: Project, route: Route | undefined, sid: string, paramsOf: (s: Shot) => Params): Record<string, [number, number | null]> {
  const set = sharedOf(project, project.shots[sid]?.scene);
  const files = [...new Set([...set.ref_items.map((x) => splitRef(x).file).filter((f: string) => ["video", "audio"].includes(fileKind(f))), set.audio_file].filter(Boolean))] as string[];
  const long = Object.fromEntries(project.assets.map((a) => [a.file, Number(a.duration) || 0])), at: Record<string, number> = {}, out: Record<string, [number, number | null]> = {};
  for (const x of route?.ids.includes(sid) ? route.ids : [sid]) {
    const s = project.shots[x], p = s && paramsOf(s);
    if (s && s.scene === project.shots[sid].scene && p._shared && p.video_submode !== "swap" && !s.clip) for (const f of files) {
      const whole = long[f] || 0, mine = p.shared_trims?.[f];
      if (mine === "all") { out[f] = [0, null]; continue; }
      const a = mine ? Number(mine[0]) || 0 : whole && (at[f] ?? 0) >= whole - .05 ? 0 : at[f] ?? 0, b = mine ? mine[1] : a + (Number(p.seconds) || 5);
      out[f] = [Number(a.toFixed(3)), b === null || (whole && b >= whole - .01) ? null : Number(Number(b).toFixed(3))];
      at[f] = out[f][1] ?? whole;
    }
    if (x === sid) break;
  }
  return out;
}

/** Frames [a, b) widened to the 17-frame steps the model works in, as the core does it. */
export function redoSpan(a: number, b: number, total: number): [number, number] {
  a = Math.max(0, Math.min(a, total - 1)); b = Math.max(1, Math.min(b, total));
  const lo = a < 5 ? 0 : 5 + Math.floor((a - 5) / 17) * 17;
  const hi = b <= 5 ? 5 : 5 + Math.ceil((b - 5) / 17) * 17;
  return [lo, Math.min(total, Math.max(hi, lo + 1))];
}

export const isVideoTake = (k?: Take | null) => !!k && fileKind(k.file) === "video";
/** How many versions were made from this one, and from those. */
export function childrenOf(project: Project, tid: string): number {
  const seen = new Set([tid]);
  for (let todo = [tid]; todo.length;) {
    const now = new Set(todo);
    todo = [];
    for (const s of Object.values(project.shots)) for (const k of s.takes) if (!seen.has(k.id) && k.srcs?.some((x) => now.has(x.take))) { seen.add(k.id); todo.push(k.id); }
  }
  return seen.size - 1;
}
