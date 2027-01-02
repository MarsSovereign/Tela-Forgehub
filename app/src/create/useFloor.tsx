import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Core, Job } from "../lib/api";
import { useT } from "../i18n";
import { addMark, addWay, camAt, freeSpot, lengthOf, newActor, newCam, newId, newItem, markOf, perform, performAll, resting, notesOf, shown, PLACES, spanOf, THINGS, TOPS, walkOf, wordsOf, wordsOfDepth, FPS, type Cam, type Floor, type Span } from "./floor";
import type { FloorApi } from "./FloorPage";
import { direct, planNow, sceneOf, standing, told, type Plan } from "./direct";
import type { Look, Pick, World } from "./floorWorld";
import { fit, secondsOf, TAKEN, takenKey, type Raw } from "./taken";
import { fileUrl, joinRef, mainOf, namedIn, refTagOf, retag, splitRef, type Asset, type Character, type Layout, type Params, type Project, type Shot } from "./model";
import { givenSides, nearest, saidSides, setOf, withSides } from "./places";
import { sure, type MenuItem } from "./ui";

// three.js is only read when somebody opens the page
const page = () => import("./FloorPage");
const View = lazy(() => page().then((m) => ({ default: m.FloorView }))), Time = lazy(() => page().then((m) => ({ default: m.FloorTime }))), Form = lazy(() => page().then((m) => ({ default: m.FloorForm })));
const Direct = lazy(() => page().then((m) => ({ default: m.DirectBar })));
const Places = lazy(() => page().then((m) => ({ default: m.Places }))), Things = lazy(() => page().then((m) => ({ default: m.Things }))), Inside = lazy(() => page().then((m) => ({ default: m.Inside })));

/** To the selected shot, to a new one, or to a new one that goes on where the selected one ends. */
/** A camera at the beginning, in the middle and at the end of what it films. */
const eyesOf = (f: Floor, c: Cam, span: Span) => [0, .5, 1].map((k) => camAt(c, span.at + k * (span.frames - 1) / FPS, f));
export type Hand = "shot" | "new" | "on";
const items = (p: Params) => ((p.ref_items ?? []) as string[]).filter((x) => String(x).trim());
const near = (a: string, b: string) => { const r = (s: string) => { const [w, h] = s.split("x").map(Number); return w / h; }; return Math.abs(r(a) / r(b) - 1) < .04; };
const at = (l: string[], x: string | undefined) => (x ? l.findIndex((y) => splitRef(y).file === x) : -1);
/** The words written last time, whatever their files have been numbered since. */
const blockOf = (words: string | undefined) => (words ? new RegExp(words.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/<(?:Video|Picture) \d+>/g, "<(?:Video|Picture) \\d+>")) : null);
const sizeFor = (p: Params, f: Floor): Params => (p.aspect === "custom" && p.size && near(String(p.size), f.size) ? {} : { aspect: "custom", size: f.size });
/** The same block when a word in it was changed by hand: from how it always begins to what it says of the camera. */
const ROUGHLY = /^(?:<Video \d+> is only the staging guide|The place is the one in <(?:Video|Picture) \d+>|The place is a real one and looks as in <Picture \d+>|In the picture: the )[\s\S]*?^The camera [^\n]*$/m;
const found = (text: string, old: Partial<From> | undefined) => { const b = blockOf(old?.words); return b?.test(text) ? b : old?.words && ROUGHLY.test(text) ? ROUGHLY : null; };
/** [what the stage wrote in front of the prompt, the user's own words]; null when there is nothing of it, or it is not in front any more. */
export function guideOf(p: Params): [string, string] | null {
  const text = String(p.prompt ?? ""), m = p._floor ? found(text, p._floor as Partial<From>)?.exec(text) : null;
  return m && !m.index ? [m[0], text.slice(m[0].length).replace(/^\n\n?/, "")] : null;
}
/** Which pictures of its place a shot from the stage gets: none next to a film of the 3D set, another side would be cut to at the start; one next to a grey or depth guide, which has no look of its own. */
export function placed(p: Params, q: Params, c: Character | undefined, fine: boolean, project?: Project | null): Params {
  const first = c ? (project ? givenSides(project, c, {}) : mainOf(c)).slice(0, 1) : [];
  return !c ? q : fine ? { ...q, ...withSides(p, c, []) } : saidSides(p, c)?.length === 1 || !first.length ? q : { ...q, ...withSides(p, c, first) };
}
/** The user's own words of a shot, also when words for one camera stand in their place. */
function ownWords(p: Params): string { const own = guideOf(p)?.[1] ?? String(p.prompt ?? ""), r = (p._floor as Partial<From> | undefined)?.retold; return r && own.trim() === r.now ? r.was : own; }
/** A shot whose own words name somebody this camera does not see gets the words written for the camera: told not to show them, H3 shows them all the same. Undefined: they stay. */
export function forCam(p: Params, f: Floor, c: Cam, span: Span, people: Character[]): { was: string; now: string } | undefined {
  const k = planNow(f), text = k?.plan.cameras?.[k.cams.indexOf(c.id)]?.text, own = ownWords(p), seen = new Set(shown(f, c, span).actors.map((a) => a.character)), away = new Set(f.actors.map((a) => a.character).filter((x) => x && !seen.has(x))), names = (s: string) => namedIn(s, people).some((x) => away.has(x.id));
  return typeof text === "string" && text.trim() && names(own) && !names(text) ? { was: own, now: text.trim() } : undefined;
}
/** A shot's prompt with other words of its own behind what the stage wrote. */
const saying = (p: Params, own: string): Params => { const g = guideOf(p); return { ...p, prompt: g ? `${g[0]}\n\n${own}` : own }; };
/** The shot a stage is set up for. */
export interface ForShot { id: string; name: string; seconds: number; size: string; people: Character[]; side?: string }
const NET = ["control_media", "controlnet", "controlnet_strength", "controlnet_start", "controlnet_end"] as const;
/** The control a shot had before a depth video took its place. */
const freed = (p: Params): Params => { const old = p._floor as Partial<From> | undefined; return old?.file && p.control_media === old.file ? { control_media: "", controlnet: "off", controlnet_strength: 1, controlnet_start: 0, controlnet_end: 1, ...old.net } : {}; };
/** A shot as it was before it had a guide from the stage: its references, its words, and the control that was only there for a depth video. */
export function withoutGuide(p: Params, shared: string[] = []): Params {
  const old = p._floor as Partial<From> | undefined, was = items(p), left = was.filter((x) => ![old?.file, old?.picture].includes(splitRef(x).file) || !old);
  const text = retag(String(p.prompt ?? ""), was, left, shared), block = found(text, old), cut = block ? text.replace(block, "").replace(/^\s+/, "") : text;
  return { ref_items: left, prompt: cut, ...freed(p), ...(p.brief_ref ? { brief_ref: "" } : {}) };
}
/** A shot takes the guide video: among its references, its length, and the words in front of the user's own. A newer one takes the place of the last.
 *  picture: the place as the camera first sees it, for a finely made one; look "real": a photograph of it instead; "clay": the guide is the bare model.
 *  Beside a photograph the guide is only for the first half of the steps: by then everything has its place, and its computer look is not copied. Without one the guide is all there
 *  is to go by (tried: things change or melt), so it stays. */
export function withGuide(p: Params, f: Floor, c: Cam, file: string, name: (id: string) => string, span: Span = spanOf(f, c), picture = "", shared: string[] = [], look: "same" | "real" | "clay" = "same"): Params {
  const old = p._floor as Partial<From> | undefined, was = items(p);
  const swap = (l: string[], from: string | undefined, to: string) => { const i = at(l, from); return i < 0 ? (to ? [...l, to] : l) : to ? l.map((x, n) => (n === i ? joinRef({ ...splitRef(x), file: to }) : x)) : l.filter((_, n) => n !== i); };
  const next = swap(swap(was, old?.picture, picture), old?.file, file), tag = (x: string) => refTagOf(next, at(next, x), shared);
  const words = wordsOf(f, c, tag(file), name, span, picture && tag(picture), look);
  const text = retag(String(p.prompt ?? ""), was, next, shared), block = found(text, old), own = block ? text.replace(block, () => words) : `${words}${text.trim() ? `\n\n${text}` : ""}`;
  return { ...freed(p), ref_items: next, brief_ref: picture && look === "real" && c.guide !== "whole" ? file : "", seconds: span.seconds, prompt: own, _before: p.prompt ?? "", ...sizeFor(p, f), _floor: { floor: f.id, cam: c.id, file, ...(picture ? { picture } : {}), words, to: span.at + (span.frames - span.tail) / FPS, mark: markOf(f, c) } satisfies From };
}

/** The same with a depth video: it steers the first half of the steps through a ControlNet, the look comes from the references and the words. net: the one that is installed. */
export function withDepth(p: Params, f: Floor, c: Cam, file: string, name: (id: string) => string, span: Span, net: string, shared: string[] = []): Params {
  const old = p._floor as Partial<From> | undefined, net_ = p.control_media && p.control_media !== old?.file ? Object.fromEntries(NET.filter((k) => p[k] !== undefined).map((k) => [k, p[k]])) : p.control_media ? old?.net : undefined;
  const plain = withoutGuide(p, shared), words = wordsOfDepth(f, c, name, span), text = String(plain.prompt ?? "").trim();
  return { ...sizeFor(p, f), ref_items: items(plain), prompt: `${words}${text ? `\n\n${text}` : ""}`, _before: p.prompt ?? "", seconds: span.seconds, control_media: file, controlnet: net || "auto", controlnet_strength: 1, controlnet_start: 0, controlnet_end: .5,
    _floor: { floor: f.id, cam: c.id, file, ...(net_ ? { net: net_ } : {}), words, to: span.at + (span.frames - span.tail) / FPS, mark: markOf(f, c) } satisfies From };
}

/** What a shot remembers of the stage its guide video comes from. `to`: where on the stage that video ends. */
export interface From { floor: string; cam: string; file: string; /** filmed together with other cameras of one performance */ group?: string; /** the user's words, where others written for this camera stand in their place */ retold?: { was: string; now: string }; /** the place as the camera first sees it, with nobody there */ picture?: string; /** the user's own control, given back when the depth video goes */ net?: Params; words: string; to?: number; mark?: string }

/** The performances among the project's media: grey bodies made on the extraction page, which carry where their joints are. */
export const movesOf = (project: Project | null, color: (c: string) => string = (c) => c): { key: string; asset: Asset; person: number; name: string }[] => (project?.assets ?? []).flatMap((a) => {
  const who = a.kind === "video" && Array.isArray(a.params?.figures) ? a.params.figures as number[] : [];
  return who.map((n) => ({ key: takenKey(a.id, n), asset: a, person: n, name: who.length > 1 || n ? `${a.name} \u00b7 ${color(["red", "blue", "green", "yellow"][n] ?? String(n + 1))}` : a.name }));
});

/** The guide a shot has, how many frames it takes over from its neighbours, and the guide of the one before. noNet: something is on that tela does not take together with a ControlNet. */
export interface FromShot { own?: From; head: number; tail: number; before?: From; noNet: boolean }
const NOFROM: FromShot = { head: 0, tail: 0, noNet: false }, WEEK = 7 * 864e5, KEY = "fh.walks";
interface Due { pid: string; f: Floor; c: Cam; span: Span; how: Hand; shot: string; route: string; at: number; group?: string; after?: string; /** filmed as a bare model */ clay?: boolean; /** of a shot that is made for it */ name?: string; /** the words and the material such a shot begins with */ base?: Params }
const dues = (): Record<string, Due> => { try { return JSON.parse(localStorage.getItem(KEY) ?? "{}"); } catch { return {}; } };
const remember = (x: Record<string, Due>) => localStorage.setItem(KEY, JSON.stringify({ ...dues(), ...x }));
const forget = (k: string) => { const { [k]: _x, ...rest } = dues(); localStorage.setItem(KEY, JSON.stringify(rest)); };
/** The 3D stage page. A stage is part of the project, so everything here can be undone like anything else. */
export function useFloor(x: {
  core: Core; pid: string; project: Project | null; on: boolean; shot: Shot | null; op: (name: string, args?: Record<string, unknown>) => Promise<unknown>; reload: () => Promise<unknown>; enter: () => void;
  /** as: what becomes of the shot's parameters; shared: the references it has before its own. stay: nobody is taken away from what they are doing; after: where a new one goes */ give: (as: (p: Params, shared: string[]) => Params, how: Hand, shot: string, stay: boolean, after?: string, name?: string) => Promise<string | undefined>; jobs: Job[]; jobText: (j: Job) => string; nets: string[]; /** to the extraction page, for a performance */ extract: (who: string) => void; /** the window of a place, or of a new one */ edit: (c: Partial<Character>) => void; back: () => void; /** what a shot says in the user's own words */ words: (s: Shot | null) => string; from: (s: Shot | null) => FromShot; /** the place a shot is in, and what a stage for it starts with */ placeOf: (s: Shot, wish: string) => Character | undefined; forShot: (s: Shot, c: Character | undefined) => ForShot; route: string; openMenu: (m: { x: number; y: number; items: MenuItem[] }) => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT(), { core, pid, project, op, say, fail } = x, floors = project?.floors ?? [], key = `fh.floor.${pid}`;
  const [id, setId] = useState(""), [draft, setDraft] = useState<Floor | null>(null), [sel, setSel] = useState<Pick>(null), [camId, setCam] = useState(""), [time, setTime] = useState(0), [playing, setPlaying] = useState(false), [look, setLook] = useState<Look>("free");
  const [tab, setTab] = useState<"place" | "thing" | "list">("thing"), [filming, setFilming] = useState<{ n: number; all: number } | null>(null);
  const live = useRef(x); live.current = x;
  const [born, setBorn] = useState(0);                       // the 3D view is made anew whenever the page is opened: each one has to be given the place
  const asks = useRef<string[]>([]), reel = useRef(Promise.resolve()), world = useRef<World | null>(null), timer = useRef(0), todo = useRef<{ id: string; patch: Partial<Floor> } | null>(null), going = useRef<{ on: boolean } | null>(null);
  useEffect(() => { setId(localStorage.getItem(key) ?? ""); setSel(null); setDraft(null); setTime(0); setPlaying(false); setLook("free"); }, [key]);
  const kept = floors.find((f) => f.id === id) ?? floors[floors.length - 1], floor = draft && draft.id === kept?.id ? draft : kept, now = useRef(floor); now.current = floor;
  const cam = floor?.cams.find((c) => c.id === camId) ?? floor?.cams[0], T = floor ? lengthOf(floor) : 0;

  const moves = useMemo(() => movesOf(project, (c) => t(`fl.take.${c}` as never)), [project?.assets, t]), [read, setRead] = useState(0), asked_ = useRef(new Map<string, Promise<void>>()), wanted = useRef<{ floor: string; actor: string; n: number } | null>(null);          // eslint-disable-line react-hooks/exhaustive-deps
  /** Reads the performances a stage uses, once. Where one cannot be had, its person stands, and the checks say so. */
  const ready_ = useCallback(async (keys: (string | undefined)[]) => {
    const p = live.current.project, all = movesOf(p); let fresh = false;
    await Promise.all([...new Set(keys)].map(async (k) => {
      const m = all.find((y) => y.key === k); if (!k || !p) return;
      if (!m) { if (TAKEN.get(k) !== null) { TAKEN.set(k, null); fresh = true; } return; }          // thrown away; it is read again when it comes back
      if (TAKEN.get(k)) return;
      const on = asked_.current.get(k) ?? live.current.core.req<Raw>("GET", `/api/projects/${encodeURIComponent(p!.id)}/figure?file=${encodeURIComponent(m.asset.file)}`).then((r) => { TAKEN.set(k, fit(r, m.person)); }, () => { TAKEN.set(k, null); }).finally(() => asked_.current.delete(k));
      asked_.current.set(k, on); await on; fresh = true;
    }));
    if (fresh) setRead((n) => n + 1);
  }, []);
  const clipsIn = (f: Floor | undefined) => (f?.actors ?? []).flatMap((a) => a.marks.map((m) => (m.act === "taken" ? m.clip : undefined))).filter(Boolean) as string[], uses = clipsIn(floor).join();
  useEffect(() => { if (x.on && uses) void ready_(uses.split(",")); }, [uses, moves, x.on, ready_]);

  const P = `/api/projects/${encodeURIComponent(pid)}`, sets = project?.sets ?? [], set3 = floor?.set ? sets.find((s) => s.id === floor.set) : undefined, home = floor?.place ? project?.characters.find((c) => c.id === floor.place) : undefined;
  for (const s of sets) if (!TOPS.has(s.id) || s.id === set3?.id) TOPS.set(s.id, Object.values(s.things ?? {}).map(([x0, x1, , top, z0, z1]) => [x0, x1, top, z0, z1]));
  const room = set3?.spec.room, glb = set3?.glb && project ? fileUrl(core, project, set3.glb) : "";
  useEffect(() => {                                       // the place itself; the 3D view may come a moment later than this
    let live = true;
    const show = () => { if (!live || !x.on) return; if (!world.current) return void setTimeout(show, 150); world.current.cut = !!set3?.spec.file && (set3.box?.[1] ?? 0) > 2.5; void world.current.place(glb, room ? { w: room.w, d: room.d } : null).catch(fail); };
    show(); return () => { live = false; };
  }, [glb, x.on, floor?.id, born]);          // eslint-disable-line react-hooks/exhaustive-deps
  /** What was asked of Blender and is not with its shot yet. It outlives the window: the film is found again among the project's media by its `give`. */
  const handed = useRef(Promise.resolve<unknown>(undefined)), made = useRef(new Map<string, string>()), why = useRef<unknown>(null);
  const deliver = (d: Due, as: (p: Params, shared: string[]) => Params, stay: boolean) => {
    const go = async () => {
      if (live.current.pid !== d.pid) return false;
      const q = live.current.project, ids = q?.routes.find((y) => y.id === q.current_route)?.ids ?? [], there = (s?: string) => (s && q?.shots[s] && ids.includes(s) ? s : undefined);          // the cameras of one performance stand one after the other
      const after = there(made.current.get(d.group ?? "")) ?? [...ids].reverse().find((s) => d.group && (q!.shots[s]?.params._floor as From | undefined)?.group === d.group) ?? there(d.after);
      let told: { was: string; now: string } | undefined;
      const id = await live.current.give((p, shared) => {
        const b = d.base ? { ...p, ...d.base } : p; told = forCam(b, d.f, d.c, d.span, live.current.project?.characters ?? []);
        const y: Params = { ...d.base, ...as(saying(b, told?.now ?? ownWords(b)), shared), _before: told?.was ?? p.prompt ?? "" };
        return y._floor ? { ...y, _floor: { ...y._floor, ...(d.group ? { group: d.group } : {}), ...(told ? { retold: told } : {}) } } : y;
      }, d.how, d.shot, stay, d.how === "new" ? after : undefined, d.name);
      if (d.group && id) made.current.set(d.group, id);
      if (told) say(t("fl.retold"));
      await live.current.reload(); await new Promise((ok) => setTimeout(ok, 60));          // the next one goes by what is there now
      return !!id;
    };
    const run = handed.current.then(go, go); handed.current = run; return run;
  };
  useEffect(() => {                                       // Blender is through with a walk: the shot it was filmed for gets it, whatever is on the screen now; in another project it waits
    if (!project || project.id !== pid) return;
    const all = dues();
    for (const [give, d] of Object.entries(all)) {
      if (d.pid !== pid || (d.route !== x.route && project.routes.some((r) => r.id === d.route))) continue;
      const mine = project.assets.filter((a) => (a.params?.floor as { give?: string } | undefined)?.give === give), video = mine.find((a) => a.kind === "video"), empty = mine.find((a) => a.kind === "image");
      const s3 = (project.sets ?? []).find((y) => y.id === d.f.set), photo = s3 && nearest(s3, eyesOf(d.f, d.c, d.span)), look = d.clay ? "clay" : photo ? "real" : "same";
      if (video && empty) { forget(give); void deliver(d, (p, shared) => placed(p, withGuide(p, d.f, d.c, video.file, calls, d.span, photo || empty.file, shared, look), who(d.f.place), true), true); }
      else if (Date.now() - d.at > WEEK) forget(give);          // one that failed can be tried again in the queue
    }
  }, [x.jobs, project, x.route]);          // eslint-disable-line react-hooks/exhaustive-deps
  const who = (id?: string) => live.current.project?.characters.find((y) => y.id === id), calls = (id: string) => who(id)?.name ?? "";

  const flush = useCallback(async () => {
    clearTimeout(timer.current); const w = todo.current; todo.current = null;
    if (w) await op("update_floor", { id: w.id, ...w.patch });
    if (!todo.current) setDraft(null);
  }, [op]);
  useEffect(() => () => { void flush(); }, [flush]);
  const change = (patch: Partial<Floor>, at = now.current) => {
    if (!at) return;
    now.current = { ...at, ...patch }; setDraft(now.current);
    todo.current = { id: at.id, patch: { ...(todo.current?.id === at.id ? todo.current.patch : {}), ...patch } };
    clearTimeout(timer.current); timer.current = window.setTimeout(() => void flush(), 700);
  };
  const open = (f: string, c = "") => { void flush(); setId(f); localStorage.setItem(key, f); setSel(null); setTime(0); setLook("free"); setCam(c); if (c) setSel({ kind: "cam", id: c }); };
  const create = async (place: string) => {
    const p = PLACES[place], f = { actors: [], seconds: 5 }, made = await op("add_floor", { name: t(`fl.place.${place}` as never), seconds: 5, size: "864x480", items: p.items.map((i) => ({ id: newId("i"), ...i })), actors: [newActor(f, t("fl.actor", { n: 1 }), p.walk)], cams: [newCam(f, t("fl.cam", { n: 1 }), p.cam)] });
    if (typeof made === "string") { open(made); setTab("thing"); }
  };
  /** A stage in a place of the project, for a shot: with its people, its length and its shape, seen from the side it was given. One that was set up for it before is opened again. */
  const stageOf = (c: Character | undefined, s?: ForShot, l: Layout | undefined = c?.layout) => {
    const set = c && live.current.project ? setOf(live.current.project, c) : undefined, v = set ? set.views.find((y) => y.name === s?.side) ?? set.views[0] : undefined, [a, b] = v ? freeSpot(v.pos, v.aim, Object.values(set!.things ?? {})) : l?.walk ? [l.walk[2], l.walk[3]] : [0, 0];
    const f: { actors: Floor["actors"]; seconds: number } = { actors: [], seconds: s?.seconds || 5 }, view = v ? [v.pos, v.aim, v.lens] as const : l?.cam ?? PLACES.empty.cam, name = c?.name ?? t("fl.place.empty");
    if (!s?.people.length) f.actors = [newActor(f, t("fl.actor", { n: 1 }), v || !l?.walk || s ? [a, b, a, b] : l.walk)];
    else s.people.forEach((y, n) => { const d = (n % 2 ? -1 : 1) * Math.ceil(n / 2) * .7; f.actors = [...f.actors, { ...newActor(f, y.name, [a + d, b, a + d, b]), character: y.id }]; });
    return { name: s ? `${name} · ${s.name}` : name, grade: (set ? "fine" : "grey") as Floor["grade"], set: set?.id ?? "", place: c?.id ?? "", shot: s?.id ?? "", seconds: f.seconds, size: s?.size ?? "864x480", items: set ? [] : (l?.items ?? []).map((i) => ({ ...i })), actors: f.actors, cams: [newCam(f, t("fl.cam", { n: 1 }), [[...view[0]], [...view[1]], view[2]])] };
  };
  const playIn = async (c: Character, s?: ForShot) => {
    const old = s && floors.filter((f) => f.place === c.id && f.shot === s.id && (f.set ?? "") === (setOf(project!, c)?.id ?? "")).pop();
    if (old) { open(old.id); x.enter(); return; }
    const made = await op("add_floor", stageOf(c, s));
    if (typeof made === "string") { open(made); setTab("thing"); x.enter(); }
  };
  const ask = async (path: string, body: Record<string, unknown>) => { try { const r = await core.req<{ set: string; job: Job } | Job>("POST", `${P}/sets${path}`, body); await x.reload(); return r; } catch (e) { why.current = e; fail(e); return null; } };
  const [wish, setWish] = useState(""), [thinking, setThinking] = useState(false), asked = useRef(0);
  /** In words: who does what, and what the camera does. The model answers with names and sides, see direct.ts for where that is. */
  const think = async (f: Floor, text: string, prompt: string) => { const s = live.current.project?.sets?.find((y) => y.id === f.set), scene = sceneOf(f, s); return core.req<Plan>("POST", "/api/stage/plan", { wish: text, scene: `${told(scene)}${f.set ? "\nThe light of this place is fixed: leave \"light\" out. Its furniture cannot move by itself." : ""}\n\n${standing(f, scene, movesOf(live.current.project))}`, people: f.actors.map((a) => a.name), kinds: Object.keys(THINGS), moves: movesOf(live.current.project).map((m) => m.name), seconds: f.seconds, prompt, now: planNow(f)?.plan ?? null }); };
  const settle = async (g: Floor, plan: Plan) => {
    const all = movesOf(live.current.project), named = (plan.people ?? []).flatMap((p) => (Array.isArray(p.steps) ? p.steps : []).map((s) => s?.clip)).filter(Boolean);
    await ready_([...clipsIn(g), ...all.filter((m) => named.includes(m.name)).map((m) => m.key)]);
    const r = direct(plan, g, live.current.project?.sets?.find((y) => y.id === g.set), { cam: (n) => t("fl.cam", { n }), moves: all }), people = live.current.project?.characters ?? [];
    const actors = r.actors.map((a) => (a.character ? a : { ...a, character: people.find((c) => !c.kind && c.name === a.name)?.id ?? "" })), patch = { items: r.items, actors, cams: r.cams, seconds: r.seconds, plan: r.plan, ...(r.light ? { light: r.light } : {}) };
    return (await op("update_floor", { id: g.id, ...patch })) === undefined ? null : { floor: { ...g, ...patch } as Floor, lost: r.lost };
  };
  const stageIt = async () => {
    const f = now.current, text = wish.trim(), prompt = f?.shot === x.shot?.id ? x.words(x.shot) : ""; if (!f || thinking) return;
    if (!text && !prompt) return say(t("dr.say"));
    await flush();
    const run = ++asked.current; setThinking(true);
    try {
      const plan = await think(f, text, prompt), g = now.current; if (run !== asked.current || g?.id !== f.id) return;                       // stopped, or another stage was opened
      await flush();                              // what was moved meanwhile is in g, and must not be written over the result
      const r = await settle(g, plan); if (!r) return;
      setWish((w) => (w.trim() === text ? "" : w)); setSel(null); setTime(0); setCam(r.floor.cams[0]?.id ?? ""); setPlaying(true);
      say([r.lost.length ? t("dr.lost", { x: r.lost.join(", ") }) : t("dr.done"), r.floor.seconds !== g.seconds ? t("dr.longer", { s: r.floor.seconds }) : ""].filter(Boolean).join(" "));
    } catch (e) { if (run === asked.current) fail(e); } finally { if (run === asked.current) setThinking(false); }
  };
  /** The same for the assistant and other programs: a shot is staged without the page, and its cameras are filmed for it. What they get back is in English, for a model. */
  const serve = async (a: { shot: string; wish: string; film: boolean; layout: string }): Promise<{ text: string; jobs: string[] }> => {
    asks.current = [];
    await flush();
    const q = live.current.project, s = q?.shots[a.shot], home = pid, same = () => { if (live.current.pid !== home) throw new Error("another project was opened in the window"); }; if (!q || !s) throw new Error("no such shot");
    if (a.film && !q.routes.find((r) => r.id === q.current_route)?.ids.includes(s.id)) throw new Error("that shot is not on the route the window shows; open its route first");
    const c = live.current.placeOf(s, a.wish), have = (q.floors ?? []).filter((f) => f.shot === s.id && (!c || f.place === c.id) && (f.set ?? "") === ((c && setOf(q, c)?.id) ?? "")).pop();
    let f = have;
    if (!f) {
      const lay = a.layout && PLACES[a.layout] ? { items: PLACES[a.layout].items.map((i) => ({ id: newId("i"), ...i })), cam: PLACES[a.layout].cam, walk: PLACES[a.layout].walk } : undefined;
      if (c && !setOf(q, c) && !c.layout && !lay) throw new Error(`@${c.name} is only a picture so far: say which layout comes nearest: ${Object.keys(PLACES).join(", ")}`);
      const fields = stageOf(c, live.current.forShot(s, c), c?.layout ?? lay), id = await op("add_floor", fields); if (typeof id !== "string") throw new Error("the stage could not be made");
      f = { ...fields, id } as Floor;
    }
    let missing = "";
    if (a.wish.trim() || !have) {
      try {
        const id = f.id, plan = await think(f, a.wish.trim(), live.current.words(s)); same(); await flush();                    // and as it is by now: it may have been moved meanwhile
        const r = await settle((now.current?.id === id ? now.current : live.current.project?.floors?.find((y) => y.id === id)) ?? f, plan); if (!r) throw new Error("the stage could not be changed");
        f = r.floor; if (r.lost.length) missing = `Not found there: ${r.lost.join(", ")}.`;
      } catch (e) { if (!have && live.current.pid === home) await op("delete_floor", { id: f.id }); throw e; }
    }
    await ready_(clipsIn(f));
    const stage = f, out = stage.cams.map((k) => `${k.name}: ${wordsOf(stage, k, "the guide", calls).split("\n").slice(1).join(" ")}${notesOf(stage, k).map((n) => ` [${n.what}${n.who ? ` ${n.who}` : ""}]`).join("")}`);
    const n = a.film ? await sendAll(stage, s, true) : 0;
    if (a.film && !n) throw new Error(`it was not filmed: ${why.current instanceof Error ? why.current.message : why.current ?? "unknown reason"}`);
    const text = [`Stage "${stage.name}", ${stage.seconds} s.`, missing, ...out, a.film ? (stage.set ? "Blender films it in the background, two or three minutes a camera; then the shot has its guide." : "The shot has its guide.") + (n > 1 ? " The other cameras have shots of their own after it." : "") + (n < stage.cams.length ? ` Only ${n} of ${stage.cams.length} cameras were filmed: ${why.current instanceof Error ? why.current.message : why.current ?? ""}` : "") : "Not given to the shot yet."].filter(Boolean).join("\n");
    return { text, jobs: asks.current };
  };
  useEffect(() => {                                       // the performance runs in real time, round and round
    if (!playing || !T || !x.on) return;
    let last = performance.now(), f = 0;
    const step = (n: number) => { const d = (n - last) / 1000; last = n; setTime((s) => (s + d > T ? 0 : s + d)); f = requestAnimationFrame(step); };
    f = requestAnimationFrame(step); return () => cancelAnimationFrame(f);
  }, [playing, T, x.on]);

  const walker = useRef("");                            // who was selected last: the first click of a double click on the ground takes the selection away
  const select = (p: Pick) => { setSel(p); if (p && (p.kind === "actor" || p.kind === "mark" || now.current?.items.find((i) => i.id === p.id)?.way)) walker.current = p.id; if (p && (p.kind === "cam" || p.kind === "aim")) setCam(p.id); };
  const remove = () => {
    const f = now.current, s = sel; if (!f || !s) return;
    if (s.kind === "item") change({ items: f.items.filter((i) => i.id !== s.id) });
    else if (s.kind === "way") { change({ items: f.items.map((i) => { const way = i.way?.filter((_, n) => n !== s.n); return i.id !== s.id ? i : way?.length ? { ...i, way } : { ...i, way: undefined, go: undefined }; }) }); setSel({ kind: "item", id: s.id }); return void flush(); }
    else if (s.kind === "mark") { const a = f.actors.find((y) => y.id === s.id)!; if (a.marks.length < 2) return; change({ actors: f.actors.map((y) => (y === a ? { ...a, marks: a.marks.filter((_, n) => n !== s.n).map((m, n) => (n ? m : { ...m, t: 0 })) } : y)) }); setSel({ kind: "actor", id: a.id }); return void flush(); }
    else if (s.kind === "actor") change({ actors: f.actors.filter((a) => a.id !== s.id) });
    else if (f.cams.length < 2) return say(t("fl.lastCam"));
    else change({ cams: f.cams.filter((c) => c.id !== s.id) });
    setSel(null); void flush();
  };
  const copy = () => {
    const f = now.current, s = sel; if (!f || !s) return;
    if (s.kind === "item" || s.kind === "way") { const i = structuredClone(f.items.find((y) => y.id === s.id)!), by = Math.max(.3, i.size[0]); i.id = newId("i"); i.x += by; for (const w of i.way ?? []) w.x += by; change({ items: [...f.items, i] }); setSel({ kind: "item", id: i.id }); }
    else if (s.kind === "actor" || s.kind === "mark") { const a = f.actors.find((y) => y.id === s.id)!, n = newActor(f, t("fl.actor", { n: f.actors.length + 1 }), [0, 0, 0, 0]), b = { ...structuredClone(a), id: n.id, name: n.name, color: n.color, character: "", marks: a.marks.map((m) => ({ ...m, z: m.z + .7 })) }; change({ actors: [...f.actors, b] }); setSel({ kind: "actor", id: b.id }); }
    else { const c = { ...structuredClone(f.cams.find((y) => y.id === s.id)!), id: newId("c"), name: t("fl.cam", { n: f.cams.length + 1 }) }; c.pos[0] += .6; change({ cams: [...f.cams, c] }); select({ kind: "cam", id: c.id }); }
    void flush();
  };
  const addThing = (kind: string) => { const f = now.current; if (!f) return; const [a, b] = world.current?.middle() ?? [0, 0], i = newItem(kind, a, b); change({ items: [...f.items, i] }); setSel({ kind: "item", id: i.id }); void flush(); };
  const addActor = () => { const f = now.current; if (!f) return; const [a, b] = world.current?.middle() ?? [0, 0], n = newActor(f, t("fl.actor", { n: f.actors.length + 1 }), [a, b, a, b]); change({ actors: [...f.actors, n] }); setSel({ kind: "actor", id: n.id }); void flush(); };
  const addCam = () => { const f = now.current; if (!f) return; const v = world.current?.view(), c = newCam(f, t("fl.cam", { n: f.cams.length + 1 }), v ? [v[0], v[1], 32] : [[0, 1.6, 5], [0, 1, 0], 32]); change({ cams: [...f.cams, c] }); select({ kind: "cam", id: c.id }); void flush(); };
  const addMarkAt = (a: number, b: number) => {
    const g = now.current, thing = g?.items.find((i) => i.id === (sel?.id ?? walker.current) && i.way);          // a thing that is on its way goes on to there
    if (g && thing) { const way = addWay(thing, a, b, lengthOf(g))!; change({ items: g.items.map((i) => (i === thing ? { ...i, way } : i)) }); setSel({ kind: "way", id: thing.id, n: way.length - 1 }); return void flush(); }
    const f = now.current, who = f?.actors.find((y) => y.id === sel?.id) ?? f?.actors.find((y) => y.id === walker.current) ?? (f?.actors.length === 1 ? f.actors[0] : undefined); if (!f) return; if (!who) return say(t("fl.pickActor"));
    const marks = addMark(who, a, b, lengthOf(f)); change({ actors: f.actors.map((y) => (y === who ? { ...who, marks } : y)) }); setSel({ kind: "mark", id: who.id, n: marks.length - 1 }); void flush();
  };
  const menu = (p: Pick, mx: number, my: number) => {
    setSel(p); if (p?.kind === "cam" || p?.kind === "aim") setCam(p.id);
    x.openMenu({ x: mx, y: my, items: p ? [{ label: t("fl.copy"), key: "Ctrl+D", on: () => keys.current.copy() }, { label: t("fl.remove"), key: "Del", danger: true, on: () => keys.current.remove() }] : [{ label: `＋ ${t("fl.addActor")}`, on: addActor }, { label: `＋ ${t("fl.addCam")}`, on: addCam }] });
  };
  const live_ = useRef(cam); live_.current = cam;
  /** A performance out of a video, for a mark. */
  const take = async (actor: string, n: number, clip: string) => {
    await ready_([clip]);
    const f = now.current, c = TAKEN.get(clip); if (!f) return; if (!c) return say(t("fl.take.bad"));
    const patch = perform(f, actor, n, clip, live_.current); change(patch); setSel({ kind: "mark", id: actor, n }); setTime(f.actors.find((a) => a.id === actor)?.marks[n]?.t ?? 0); setPlaying(true); void flush();
    say(patch.seconds ? t("dr.longer", { s: patch.seconds }) : t("fl.take.on", { s: secondsOf(c).toFixed(1) }));
  };
  /** Goes to the extraction page; what comes of it is for this mark. */
  const extract = (actor: string, n: number) => { void flush(); if (now.current) wanted.current = { floor: now.current.id, actor, n }; x.extract(now.current?.actors.find((a) => a.id === actor)?.name ?? ""); };
  /** From the extraction page: on to the stage, for whom it was wanted, or else for whoever is selected. */
  const takeIn = async (clip: string | string[]) => {
    const w = wanted.current, f = (w && floors.find((y) => y.id === w.floor)) ?? now.current; wanted.current = null; x.enter();
    if (!f) return say(t("fl.take.none"));
    if (f.id !== now.current?.id) { open(f.id); await new Promise((ok) => setTimeout(ok, 80)); }
    if (Array.isArray(clip)) {
      await ready_(clip); const g = now.current, k = live_.current; if (!g || !k) return; if (!clip.some((y) => TAKEN.get(y))) return say(t("fl.take.bad"));
      const patch = performAll(g, clip, k, (n) => t("fl.actor", { n })); change(patch); setSel(null); setTime(0); setPlaying(true); void flush(); return say(patch.seconds ? t("dr.longer", { s: patch.seconds }) : t("fl.take.all", { n: clip.length }));
    }
    const a = (w?.floor === f.id ? f.actors.find((y) => y.id === w.actor) : undefined) ?? f.actors.find((y) => y.id === sel?.id) ?? f.actors[0]; if (!a) return say(t("fl.pickActor"));
    await take(a.id, w?.floor === f.id && a.id === w.actor && a.marks[w.n] ? w.n : sel?.kind === "mark" && sel.id === a.id && a.marks[sel.n ?? 0] ? sel.n ?? 0 : 0, clip);
  };
  const keys = useRef({ copy, remove }); keys.current = { copy, remove };

  /** Films what the camera sees and gives it to a shot. */
  const own = x.from(x.shot).own, goesOn = !!x.shot && !!floor && own?.floor === floor.id && own.to !== undefined && floor.cams.some((c) => c.id === own.cam);
  /** One camera's stretch for one shot. stay: nobody is taken away from what they are doing. False when it did not come to that. */
  const send = async (f: Floor, c: Cam, how: Hand, shot: Shot | null, more: { group?: string; after?: string; name?: string; base?: Params; stay?: boolean; from?: FromShot } = {}): Promise<boolean> => {
    await ready_(clipsIn(f));
    const at = more.from ?? NOFROM, prev = how === "on" ? at.own : how === "shot" && at.head ? at.before : undefined, held = prev?.floor === f.id && prev?.to !== undefined;
    const from = held && prev!.cam === c.id ? prev!.to : undefined, span = spanOf(f, c, from, how === "on" ? 22 : how === "shot" ? at.head : 0, how === "shot" ? at.tail : 0);          // another camera of the same stage cannot go on without a cut: it starts where it is set to
    const wants = c.guide === "depth" && !f.set, joined = !!span.lead || !!span.tail, depth = wants && !joined && !at.noNet, film_ = { ...c, guide: depth ? "depth" as const : "grey" as const }, set_ = (live.current.project?.sets ?? []).find((y) => y.id === f.set), clay = !!f.set && (c.guide === "clay" || (joined && c.guide !== "whole" && !!set_ && !!nearest(set_, eyesOf(f, c, span)))), d: Due = { ...(clay ? { clay } : {}), pid, f, c, span, how, shot: shot?.id ?? "", route: x.route, at: Date.now(), ...(more.group ? { group: more.group } : {}), ...(more.after ? { after: more.after } : {}), ...(more.name ? { name: more.name } : {}), ...(more.base ? { base: more.base } : {}) };
    if (wants && !depth) say(t(joined ? "fl.depth.joined" : "fl.depth.off"));      // tela cannot lock frames and steer by depth at once
    if (from !== undefined && lengthOf(f) - from < .8) { why.current = t("fl.tooShort", { s: from.toFixed(1) }); say(String(why.current)); return false; }
    if (f.set) {
      const give = newId("w"); remember({ [give]: d });              // before it is asked for: it may be there sooner than the answer
      const j = await ask(`/${f.set}/walk`, { walk: { ...walkOf(f, c, span), ...(clay ? { clay } : {}) }, size: f.size, name: `${f.name} ${c.name}`, floor: f.id, cam: c.id, give }) as Job | null;
      if (j) { asks.current.push(j.id); return true; }
      forget(give); return false;
    }
    const before = reel.current; let free = () => {}; reel.current = new Promise<void>((ok) => { free = ok; }); await before;          // one after the other
    const mine = { on: true }; going.current = mine; setPlaying(false); setFilming({ n: 0, all: 1 });
    try {
      const { film } = await import("./floorWorld"), run = Math.random().toString(36).slice(2, 12).padEnd(8, "0");
      const frames = await film(f, film_, async (jpg, n, all) => { await core.upload(`/api/floor/${run}/${n}`, jpg); if (!(n % 6)) setFilming({ n, all }); }, () => mine.on && live.current.pid === pid, span);
      if (!frames) { why.current = "filming was stopped"; return false; }
      const a = await core.req<Asset>("POST", `/api/projects/${encodeURIComponent(pid)}/floor-video`, { run, frames, name: `${f.name} ${c.name}`, floor: f.id, cam: c.id });
      if (live.current.pid !== pid) return false;                 // another project was opened meanwhile; the video is among this one's media
      await live.current.reload();
      return await deliver(d, (p, shared) => placed(p, depth ? withDepth(p, f, c, a.file, calls, span, live.current.nets.find((n) => /union/i.test(n)) ?? live.current.nets[0] ?? "", shared) : withGuide(p, f, c, a.file, calls, span, "", shared), who(f.place), false, live.current.project), !!more.stay || !live.current.on);
    } catch (e) { why.current = e; fail(e); return false; } finally { free(); setFilming(null); }
  };
  const hand = async (how: Hand) => {
    const f = now.current, c = how === "on" ? f?.cams.find((y) => y.id === x.from(x.shot).own?.cam) : cam, shot = x.shot; if (!f || !c || filming) return;
    await flush();
    if (await send(f, c, how, shot, { from: x.from(shot) }) && f.set) { say(t("fl.set.filming")); if (shot && f.shot === shot.id) live.current.back(); }
  };
  /** Every camera: the first for the shot, the others as shots of their own after it. */
  const sendAll = async (f: Floor, shot: Shot | null, stay: boolean) => {
    const last = x.from(shot).own, again = last?.floor === f.id ? last.group : undefined, group = again ?? newId("v"), q = live.current.project, route = q?.routes.find((r) => r.id === q.current_route)?.ids ?? []; let n = 0; why.current = null;
    const own = shot?.params ?? {}, bare = shot ? withoutGuide(own) : {}, base: Params | undefined = shot ? { prompt: ownWords(own), ref_items: bare.ref_items ?? [], refmods: own.refmods ?? [], material: own.material ?? {}, place_views: own.place_views ?? {} } : undefined;
    for (const [i, c] of f.cams.entries()) {
      // handed over before: the shots of then get the new films
      const had = i && again ? route.map((s) => q!.shots[s]).find((s) => { const o = s?.params._floor as From | undefined; return o?.group === again && o.cam === c.id && o.floor === f.id; }) : undefined, to = i ? had ?? null : shot;
      if (!(await send(f, c, to ? "shot" : "new", to, { group, stay: stay || i > 0, ...(to ? { from: x.from(to) } : { after: shot?.id, base, ...(shot ? { name: `${shot.name} · ${c.name}` } : {}) }) }))) break;
      n++;
    }
    return n;
  };
  const handAll = async () => { const f = now.current, shot = x.shot; if (!f || filming) return; await flush(); const n = await sendAll(f, shot, false); if (!n) return; if (f.set) { say(t("fl.set.filming")); if (shot && f.shot === shot.id) live.current.back(); } else say(f.cams.some((c) => c.id && (live.current.project?.shots ?? {}) && Object.values(live.current.project!.shots).some((s) => { const o = s.params._floor as From | undefined; return o?.cam === c.id && o.floor === f.id && o.retold; })) ? `${t("fl.givenAll", { n })} ${t("fl.retold")}` : t("fl.givenAll", { n })); };

  const api: FloorApi | null = floor ? { made: () => setBorn((n) => n + 1), floor, sel, select, cam, t: Math.min(time, T), seek: (s) => { setPlaying(false); setTime(s); }, playing, play: () => setPlaying(!playing), look: cam ? look : look === "cam" ? "free" : look, setLook, change, done: () => void flush(), people: project?.characters ?? [], world, menu, addThing, addActor, addCam, addMarkAt, copy, remove, moves, read, take: (a, n, k) => void take(a, n, k), extract } : null;
  const list: MenuItem[] = [...floors.map((f): MenuItem => ({ label: f.name, on: () => open(f.id) })), "-", { label: t("fl.new"), on: () => setTab("place") }, ...(floor ? [{ label: t("fl.delete"), help: t("fl.delete.h"), danger: true, on: async () => { if (await sure(t("ui.deleteAsk", { n: floor.name }))) { todo.current = null; await op("delete_floor", { id: floor.id }); setSel(null); } } } as MenuItem] : [])];
  const ready = (project?.characters ?? []).filter((c) => c.kind === "place" && (setOf(project!, c)?.glb || (c.grade === "grey" && c.layout)));
  const mine = <><div className="fsec">{t("pl.mine")}</div><div className="floor-cards">{ready.map((c) => { const pic = project ? setOf(project, c)?.views[0]?.file ?? mainOf(c)[0] : ""; return <button key={c.id} onClick={() => void playIn(c)}>{pic ? <img src={fileUrl(core, project!, pic)} alt="" /> : <span className="dim">{t("fl.grade.grey")}</span>}<span>@{c.name}</span></button>; })}<button className="add" onClick={() => x.edit({ kind: "place" })}><span>＋ {t("pl.new")}</span></button></div><div className="fsec">{t("pl.plain")}</div></>;
  const shapes = (l: Floor["items"] | undefined) => JSON.stringify((l ?? []).map((i) => { const { id: _id, ...x } = resting(i); return x; }));
  /** What was moved here becomes how the place is; stages that are there already stay as they are. */
  const keep = async () => {
    const f = now.current; if (!f) return;
    await flush();
    const c = f.cams[0], layout = { ...home?.layout, items: f.items.map(resting), ...(c ? { cam: [c.pos, c.aim, c.lens] } : {}) };
    if (home) { if (await op("update_character", { id: home.id, layout }) !== undefined) say(t("pl.kept", { n: home.name })); return; }
    let name = f.name.replace(/[\s@＠<>|]+/g, ""); for (let n = 2; project?.characters.some((y) => y.name === name); n++) name = `${f.name.replace(/[\s@＠<>|]+/g, "")}${n}`;
    const made = await op("add_character", { name, kind: "place", grade: "grey", layout });
    if (typeof made === "string") { await op("update_floor", { id: f.id, place: made }); say(t("pl.keptNew", { n: name })); }
  };
  const house = floor && <div className="btnrow">{home && <button className="tiny" onClick={() => x.edit(home)}>{t("pl.edit")}</button>}{!floor.set && (!home || shapes(floor.items) !== shapes(home.layout?.items)) && <button className="tiny" title={t("pl.keep.h")} onClick={() => void keep()}>{t(home ? "pl.keep" : "pl.keepNew")}</button>}</div>;
  return {
    flush, open, playIn, list, takeIn: (clip: string | string[]) => void takeIn(clip), forShot: !!floor?.shot && floor.shot === x.shot?.id, name: floor?.name ?? t("space.floor"), has: !!floor, filming, hand: (how: Hand) => void hand(how), handAll: () => void handAll(), cams: floor?.cams.length ?? 0, serve, goesOn, stop: () => { if (going.current) going.current.on = false; },
    key: (e: KeyboardEvent, k: string): boolean => {
      if (!api) return false;
      if (k === " ") api.play(); else if (k === "delete" || k === "backspace") remove(); else if (e.ctrlKey && k === "d") copy(); else if (k === "escape" && (sel || look === "cam")) { if (look === "cam") setLook("free"); else setSel(null); }
      else if ((k === "q" || k === "e") && sel?.kind === "item") change({ items: now.current!.items.map((i) => (i.id === sel.id ? { ...i, turn: ((i.turn + (k === "q" ? 15 : -15) + 540) % 360) - 180 } : i)) });
      else return false;
      return true;
    },
    left: <Suspense fallback={null}>{!api ? <div className="hint">{t("fl.begin.h")}</div> : tab === "place" ? <><div className="hint">{t("fl.pickPlace")}</div>{mine}<Places onPick={(p) => void create(p)} /><button className="ghost tiny" onClick={() => setTab("thing")}>{t("ui.no")}</button></>
      : <><div className="btnrow"><button onClick={addActor}>＋ {t("fl.addActor")}</button><button title={t("fl.addCam.h")} onClick={addCam}>＋ {t("fl.addCam")}</button></div>
        <div className="floor-tabs">{([["thing", t("fl.things")], ["list", t("fl.inside")]] as const).map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>{tab === "thing" ? <Things onPick={addThing} /> : <Inside api={api} />}</>}</Suspense>,
    view: api && <Suspense fallback={<div className="empty">{t("fl.loading")}</div>}><View key={pid} api={api} /><Direct wish={wish} set={setWish} go={() => void stageIt()} busy={thinking} stop={() => { asked.current++; setThinking(false); }} again={!!(floor?.plan as { plan?: unknown } | undefined)?.plan} prompt={!!floor?.shot && floor.shot === x.shot?.id && !!x.words(x.shot)} /></Suspense>,
    time: api && <Suspense fallback={null}><Time api={api} /></Suspense>,
    form: api && <><Suspense fallback={null}><Form api={api} /></Suspense>{!sel && house}</>,
    start: <Suspense fallback={null}><div className="floor-start"><h2>{t("fl.begin")}</h2><div className="hint">{t("fl.begin.h")}</div>{mine}<Places onPick={(p) => void create(p)} /></div></Suspense>,
  };
}
