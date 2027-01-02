// The project as the core stores it, and what the UI derives from it.
import type { Floor } from "./floor";
import type { Core } from "../lib/api";
import { NOTE_FRAMES, NOTE_SILENT, NOTE_SOUND_LOCKED } from "../i18n/llm";

/** Parameters by the core's own names (GET /api/defaults has them all). Keys starting with "_" are the UI's. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Params = Record<string, any>;

export interface Take {
  id: string; no: number; file: string; kind: string; stage: "draft" | "final" | "upscaled" | "clip"; parent: string; from: string;
  params: Params; seed: number; size: string; seconds: number; command?: string[]; label?: string; source?: string;
  trim: { in: number; out: number } | null; created: number; duration?: number; frames?: number;
  srcs?: { shot: string; take: string; dir: "prev" | "next"; at: number; ctx: number }[]; like?: string;
  after?: { shot: string; take: string };                                   // the version before it while it was made, also where the two only cut
  loose?: string[];                                                           // put next to these by hand
  snap?: { params: Params }; work?: { params: Params };                       // the settings it was made with, and as they were changed since
  sig?: string; part?: number;                                                // part: it is the start of another one, up to this second
  segs?: { a: number; b: number; hard: boolean; ctx: number; file: string; seed: number }[];      // the parts a swapped or edited clip was made of
  segs_of?: number;                                                           // only the first of so many parts are made yet
  half?: { file: string; step: number; of: number };                      // stopped after `step`: what it can be gone on from
  kept?: "first" | "raw";                                                     // a later step failed: the first pass, or the render without its last steps
  redo?: { from: number; a: number; b: number; strength: number; whole: boolean };
}
export interface Shot { id: string; scene: string; name: string; params: Params; carry: boolean; takes: Take[]; active: string; clip?: { file: string; start: number; end: number | null }; board?: string; empty?: boolean }       // board: the still that stands for it until it has a version. empty: it has versions, but none goes with the ones on show
export interface Heard { language: string; lines: { text: string; who?: string; start: number; end: number }[] }
export interface Asset {
  id: string; name: string; file: string; kind: string; bin: string; source: string; created?: number;
  params?: Params; seed?: number; size?: string; seconds?: number; command?: string[]; parent?: string; label?: string; duration?: number; heard?: Heard; cover?: string; board?: string; frame_of?: string;           // of a generated one
}
export interface FilmCard { start: number; frames: number; section: string; lines: { text: string; start: number; end: number }[]; place: string; kind: string; joined: boolean }
export interface Place { id: string; name: string; text: string; picture: string; empty?: string }
export interface Film {
  id: string; name: string; kind: "lipsync" | "mood" | "story"; settings: Params; cast: string[]; refs: string[]; song: string; narration: string; scene: string; route: string; auto: boolean; spoken?: string[];
  timing: { duration: number; language: string; method: string; bpm: number; lines: { text: string; start: number; end: number; heard: number }[] } | null;
  direction: { style: string; places: Place[] } | null; cards: Record<string, FilmCard>; [key: string]: unknown;
}
export interface Character { id: string; name: string; /** none: someone who acts */ kind?: "" | "place" | "prop"; desc: string; refs: string[]; voice: string; refmods: { file: string; strength: number; of?: string[] }[]; shelf?: string;
  /** The pictures that go into a render, and whether they, its RefMods or both do. */
  main?: string[]; bring?: "refs" | "refmod" | "both";
  /** What its pictures and voice are made from, the voice in VoiceStudio, and which picture shows which view. */
  idea?: string; head?: { text: string; of: string }; style?: string; voice_say?: string; line?: string; voice_id?: string; looks?: Record<string, string>;
  /** Of a place: how closely it is made, its 3D set, and the plain shapes a stage in it starts with. */
  grade?: "" | "grey" | "fine"; set?: string; layout?: Layout }
export interface Layout { from?: string; items: Floor["items"]; cam?: [[number, number, number], [number, number, number], number]; walk?: [number, number, number, number] }
export interface JoinSet { head: number; tail: number; redraw: number; redraw_tail: number }
export interface Join extends JoinSet { head_of: number | null; tail_of: number | null }
export interface CardEdit {
  speed?: number; volume?: number; fade_in?: number; fade_out?: number; flip?: boolean; brightness?: number; contrast?: number; saturation?: number;
  crop?: { x: number; y: number; w: number; h: number }; transition?: { type: string; dur: number };
}
export interface RouteCard { empty?: boolean | "off"; join?: Partial<JoinSet>; params?: Params; active?: string; trims?: Record<string, { in: number; out: number } | null>; edit?: CardEdit }
export interface SoundClip { id?: string; file: string; name: string; track: string; start: number; in: number; out: number; len: number; volume: number; fade_in: number; fade_out: number; mute?: boolean; curve?: [number, number][] }
export interface RouteSettings { exact?: boolean; anchor?: boolean | "video"; seam_color?: boolean; seam_rife?: boolean; seam_local?: boolean; seam_overlap?: "" | "smart" | "mix"; cont_lora?: { file: string; strength: number } | null }
export interface Publish { titles: string[]; text: string; tags: string[]; cover: string; picture?: string }
export interface Route { id: string; name: string; scene: string; ids: string[]; loop: boolean; overrides: Record<string, RouteCard>; settings?: RouteSettings; publish?: Publish; sounds?: SoundClip[]; notes?: import("./Finish").Note[]; ignored?: string[] }
export type CardState = "none" | "skip" | "ok" | "changed" | "chain" | "cast";
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface Scene { id: string; name: string; settings: Record<string, any> }
/** What all shots of a project share; style, wish and avoid only speak to whoever writes the prompts. route, join: how new shots go on. */
export interface Shared { params?: Params; ref_items?: string[]; audio_file?: string; style?: string; wish?: string; avoid?: string; route?: RouteSettings; join?: number; keep_refs?: boolean }
export interface Project {
  id: string; name: string; folder: string; scenes: Scene[]; routes: Route[]; current_route: string;
  library?: string;                                                         // the user's own folder of material; its files are called media/...
  defaults?: Shared;
  shots: Record<string, Shot>; films?: Film[]; floors?: Floor[]; sets?: Set3[]; before?: string; assets: Asset[]; characters: Character[]; bins: string[]; stars: string[]; can_undo: boolean; can_redo: boolean;
  states?: Record<string, Record<string, CardState>>; old_stills?: Record<string, string[]>; joins?: Record<string, Join[]>;
  trashed_shots?: Shot[]; trashed_takes?: (Take & { shot: string })[]; trashed_assets?: Asset[];
}
/** A finely made place. `views`: where its pictures were taken from; `spec`: the list it is built from. */
export interface Set3 { id: string; name: string; picture: string; said: string[]; /** of the user's own model: how wide, high and deep */ box?: number[]; spec: { file?: boolean; scale?: number; turn?: number; room?: { w: number; d: number; h: number } | null; things?: { id: string }[] } & Record<string, unknown>; built: string; views: { name: string; file: string; pos: [number, number, number]; aim: [number, number, number]; lens: number; tall?: boolean; /** the same side as a photograph of a real place */ real?: string }[]; /** where the user stood with the camera */ cams?: { name: string; pos: [number, number, number]; aim: [number, number, number]; lens: number; tall?: boolean }[]; /** sides that are to be shown as they were rendered */ plain?: string[]; /** what the place looks like in words, for the photographs */ look?: string; plan: string; glb: string; /** where things stand: [x0, x1, y0, y1, z0, z1] */ things?: Record<string, number[]>; notes: { what: string; a: string; b?: string }[]; /** what its sides are called, for those with a name of their own */ names?: Record<string, string> }
export interface ProjectSummary { id: string; name: string; updated: number; shots: number; takes: number }
export interface Reminder { code: string; file?: string; sound?: number; clip?: number; max?: number; count?: number; start?: number }
export interface RecipeRow { name: string; source: "forgehub" | "webui" | "builtin"; fields: Params; kind?: string; absent?: string[] }       // absent: models it names that this computer does not have

/** Steps a version was made with: "6", or "4+2" for two passes. "" when the command does not say. */
export function stepsOf(command: string[] | undefined): string {
  const c = command ?? [], after = (k: string) => { const i = c.indexOf(k); return i < 0 ? "" : c[i + 1] ?? ""; };
  const two = /:(\d+)\+(\d+)/.exec(after("--latent-upscaler")), more = /:steps=(\d+)/.exec(after("--latent-upscaler"));
  if (two) return `${two[1]}+${two[2]}`;
  const knots = after("--knots"), n = knots ? knots.split(",").length - 1 : Number(after("--steps")) || 0, stop = Number(after("--stop-after-step")) || 0;
  if (!n) return "";
  return stop && stop < n ? (c.includes("--stop-preview") ? `${stop}/${n}` : `${stop}+${n - stop}`) : more ? `${n}+${more[1]}` : String(n);
}

export const DRAG = "application/x-forgehub-item";
export interface DragItem { file: string; kind: string; name: string; shot?: string; take?: string }

export const has = (v: unknown) => (Array.isArray(v) ? v.some((x) => String(x).trim()) : !!String(v ?? "").trim());

/** H3 mode from what the shot was given; `_mode` overrides it. */
export function modeOf(p: Params): string {
  if (p.video_submode === "swap" || p.video_submode === "reframe") return p.video_submode;
  const gen = p._mode === "gen";                                        // generated, whatever was left on the pages for editing and dubbing
  if (p._mode && p._mode !== "auto" && !gen) return p._mode;
  if (has(p.dub_video) && !gen) return "dub";
  if (has(p.extend_clip)) return "extend";
  if (has(p.canvas_path) && !gen) return "inpaint";
  if (has(p.first_frame) || has(p.last_frame)) return "fl2va";
  if (has(p.ref_items) || has(p.refmods) || p._cast || p.face_motion?.mesh) return "multiref";
  return "standard";
}

/** The four things a shot can be, as the tabs over its form name them. How a generated one is made follows from its material. */
export const KINDS = ["gen", "swap", "edit", "dub"] as const;
export type Kind = (typeof KINDS)[number];
export function kindOf(p: Params): Kind {
  const mode = modeOf(p);
  return mode === "swap" ? (p.swap_engine === "viggle_edit" && !p._swap_place ? "edit" : "swap") : mode === "inpaint" || mode === "reframe" ? "edit" : mode === "dub" ? mode : "gen";
}
/** The ways of editing a clip: by Viggle, repainted in a mask, in another shape, with painted things taken out or replaced. */
export const EDITS = ["viggle", "inpaint", "outpaint", "paint"] as const;
export type Edit = (typeof EDITS)[number];
export const editOf = (p: Params): Edit => (p.video_submode === "swap" ? "viggle" : p.video_submode === "reframe" ? (p.rf_tool === "paint" ? "paint" : "outpaint") : "inpaint");
/** Viggle's two models are made for their own page, all else runs on one of the ordinary ones. */
const needs = (p: Params): string => (p.video_submode === "swap" && String(p.swap_engine || "ref2va") !== "ref2va" ? String(p.swap_engine) : "ref2va");
/** Changing to a method with a model of its own puts back the model and steps last used there; the present ones wait for the way back. */
export function modelPatch(p: Params, next: Params): Params {
  const from = needs(p), to = needs({ ...p, ...next });
  if (from === to) return {};
  const kept: Record<string, Params> = { ...p._models, [from]: { checkpoint: p.checkpoint ?? "", knots: p.knots ?? "", sampler: p.sampler ?? "auto" } };
  return { ...(kept[to] ?? { checkpoint: "", knots: "" }), _models: kept };
}
/** The swap page's two methods. Viggle has a model that replaces people only and one that changes the place as well: a background picture
 *  decides which, on the same page (`_swap_place`), and brings the six sections its makers ask for; they go again with it. */
export function swapEngine(p: Params, method: string): Params {
  const place = method === "viggle_swap" && swapExtras(p).bg >= 0;
  const style = place === !!p._swap_place ? {} : place ? { _style: p.prompt_style ?? "concise", prompt_style: "h3_6section" } : { prompt_style: p._style ?? "concise" };
  return { swap_engine: place ? "viggle_edit" : method, _swap_place: place, ...style };
}
/** What to change so that a shot becomes that kind. The material of the others stays where it is. `edit`: which way of editing. */
export function toKind(p: Params, kind: Kind, edit?: Edit): Params {
  const x = kindPatch(p, kind, edit);
  return { ...x, ...modelPatch(p, x) };
}
function kindPatch(p: Params, kind: Kind, edit?: Edit): Params {
  const mode = modeOf(p), engine = String(p.swap_engine || "ref2va");
  const follows = (mode === "extend" || mode === "inpaint") && p.aspect === "auto";                     // only a clip that goes on or is repainted can give the shape
  const back = { ...(follows ? { aspect: p._aspect || "16:9" } : {}), ...((mode === "inpaint" || mode === "reframe") && p.audio_mode === "auto" && kind !== "swap" ? { audio_mode: "generate" } : {}) };
  const shape = follows ? {} : { _aspect: mode === "swap" || p.aspect === "auto" ? "16:9" : p.aspect, aspect: "auto" };
  const keep = mode === "swap" && (engine !== "viggle_edit" || p._swap_place) ? { _engine: p._swap_place ? "viggle_swap" : engine } : {};
  if (kind === "swap") return { ...back, video_submode: "swap", ...swapEngine(p, engine === "viggle_edit" ? (p._swap_place ? "viggle_swap" : p._engine || "ref2va") : engine) };
  if (kind === "edit" && (edit ?? (has(p.canvas_path) && !has(p.guide_video) ? "inpaint" : "viggle")) === "viggle") return { ...back, ...keep, ...swapEngine(p, "ref2va"), video_submode: "swap", swap_engine: "viggle_edit" };
  const sound = ["custom_file", "forced", "none"].includes(p.audio_mode) && mode !== "swap" ? {} : { audio_mode: "auto" };
  if (kind === "edit" && (edit === "outpaint" || edit === "paint")) return { ...back, ...keep, ...(mode === "inpaint" || mode === "reframe" ? {} : sound), video_submode: "reframe", rf_tool: edit, rf_first: p.rf_tool === edit ? p.rf_first ?? "" : "", ...(mode === "inpaint" || mode === "reframe" ? { audio_mode: p.audio_mode } : {}) };
  // a repainted clip keeps its size and its sound
  if (kind === "edit") return { video_submode: "standard", _mode: "inpaint", ...(mode === "inpaint" ? {} : { ...shape, ...sound }) };
  if (kind !== "gen") return { ...back, video_submode: "standard", _mode: "dub" };
  if (mode === "extend") return { video_submode: "standard", _mode: "gen" };
  return { ...back, video_submode: "standard", _mode: "gen", ...(has(p.extend_clip) ? { aspect: "auto", ...shape } : {}) };      // a clip it goes on from gives the shape
}

/** Parameters ready for the core: the mode filled in, values another mode would misread left out. */
export function outgoing(p: Params): Params {
  const mode = modeOf(p);
  return { ...p, video_submode: mode, ...(mode === "swap" || mode === "dub" ? {} : { dub_video: "" }) };
}

/** What a new shot of this kind waits for, in the order it is filled in: the fields that take it, and whether something is there. `shared`: references the scene gives. */
export function waitsFor(p: Params, shared: string[] = []): { keys: string[]; done: boolean }[] {
  const mode = modeOf(p), one = (...keys: string[]) => ({ keys, done: keys.some((k) => has(p[k])) });
  const edits = p.swap_engine === "viggle_edit" && !p._swap_place, model = { keys: ["checkpoint"], done: has(p.checkpoint) && p.checkpoint !== "auto" };
  if (mode === "swap") return [...(p.motion === "grey" && !p.guide_video ? [one("motion_video")] : [one("guide_video"), ...(["grey", "depth", "swap"].includes(String(p.motion ?? "")) && String(p.swap_engine || "ref2va") === "ref2va" ? [one("motion_video")] : [])]), ...(edits ? [one("custom_prompt")] : [{ keys: ["role_image"], done: has(p.role_image) || has(p.refmods) }]), model];
  const stuff = mode === "fl2va" ? [one("first_frame", "last_frame")] : mode === "multiref" ? [{ keys: ["ref_items"], done: shared.length > 0 || has(p.ref_items) || has(p.refmods) || !!p._cast || !!p.face_motion?.mesh }]
    : mode === "inpaint" ? [one("canvas_path")] : mode === "dub" ? [one("dub_video")] : mode === "extend" ? [one("extend_clip")]
      : mode === "reframe" ? [one("rf_src"), ...(p.rf_tool === "paint" ? [{ keys: ["rf_regions"], done: (p.rf_regions ?? []).length > 0 }] : [])] : [];
  const said = mode === "reframe" && !(p.rf_tool === "paint" && p.rf_act === "replace");      // more of the same place, or something gone: nothing has to be described
  return [...stuff, ...(said ? [] : [one("prompt")]), model];
}

export const activeTake = (s?: Shot | null) => s?.empty ? null : s?.takes.find((t) => t.id === s.active) ?? s?.takes[s.takes.length - 1] ?? null;
export const isSwap = (p: Params) => p.video_submode === "swap";

export function takeSeconds(t: Take | null, fps = 24): number {
  if (!t) return 0;
  if (t.trim) return Math.max(0.04, t.trim.out - t.trim.in);
  if (t.duration) return t.duration;
  const s = Number(t.params?.seconds ?? 5);
  return (17 * Math.max(1, Math.round((Math.max(0.5, s) * 24 - 5) / 17)) + 5) / fps;
}

type Listed = { name: string; family?: string; role?: string };
/** The LoRAs a page offers: those of its model, without the ones that have a field of their own. */
export const loraNames = (list: Listed[], ideogram = false) => list.filter((m) => m.family === "unknown" || m.family === (ideogram ? "ideogram" : "h3")).map((m) => m.name);
/** The DWD adapters; one that lies in two model folders is shown once. */
export const dwdNames = (list: Listed[]) => [...new Map(list.filter((m) => m.family === "dwd").reverse().map((m) => [baseName(m.name).toLowerCase(), m.name])).values()].reverse();
/** The main models a page can use. */
export const checkpointNames = (list: Listed[], page: "video" | "swap" | "image" | "viggle_swap" | "viggle_edit") => {
  const own = page === "viggle_swap" ? "swap" : "edit", other = own === "swap" ? "edit" : "swap";
  const says = (m: Listed, word: string) => baseName(m.name).toLowerCase().includes(word);
  // Viggle has a model for each page; one whose name does not say which is offered on both
  if (page.startsWith("viggle")) return list.filter((m) => m.role === "remake" && (says(m, own) || !says(m, other))).map((m) => m.name);
  return list.filter((m) => m.role !== "remake" && (page === "image" || (m.family !== "ideogram" && m.role !== "image"))).map((m) => m.name);
};

/** Where in the noise a LoRA works (sigma, 1 at the start, 0 at the end) and how strongly there. */
export interface LoraSpan { lo: number; hi: number; strength: number }
export interface LoraRow { file: string; strength: number; mode: string; enabled: boolean; when?: LoraSpan[]; blocks?: string }
const only = (when?: LoraSpan[], blocks?: string) => ({ ...(when?.length ? { when } : {}), ...(blocks ? { blocks } : {}) });

/** One list for the user; the core keeps the WebUI's first / second / extra fields. */
export function loraRows(p: Params): LoraRow[] {
  const rows: LoraRow[] = [];
  if (p.lora && p.lora !== "none" && p.lora !== "auto") rows.push({ file: p.lora, strength: p.lora_strength ?? 1, mode: p.lora_mode ?? "auto", enabled: p.lora_enabled !== false, ...only(p.lora_when, p.lora_blocks) });
  if (p.lora2) rows.push({ file: p.lora2, strength: p.lora2_strength ?? 1, mode: p.lora_mode ?? "auto", enabled: p.lora2_enabled !== false });
  for (const x of p.extra_loras ?? []) rows.push({ file: x.file ?? "", strength: x.strength ?? 1, mode: x.mode ?? "auto", enabled: x.enabled !== false, ...only(x.when, x.blocks) });
  return rows;
}

export function loraPatch(rows: LoraRow[]): Params {
  const [a, ...rest] = rows;
  return {
    lora: a?.file || "none", lora_strength: a?.strength ?? 1, lora_mode: a?.mode ?? "auto", lora_enabled: a?.enabled ?? true, lora_when: a?.when ?? [], lora_blocks: a?.blocks ?? "",
    lora2: "", lora2_strength: 1, lora2_enabled: true, extra_loras: rest,
  };
}

/** `path[:size][:prompt]` of a reference item, split and joined (the drive letter's colon stays). */
export function splitRef(item: string): { file: string; size: string; tail: string } {
  let file = item;
  let tail = "";
  let size = "";
  for (;;) {
    const m = file.match(/:(prompt|w[0-9,-]+)$/i);
    if (m) { tail = m[0] + tail; file = file.slice(0, -m[0].length); continue; }
    const z = file.match(/:(match|max|512|768|1024|\d+x\d+|[\d.]+mp)$/i);
    if (z && !size) { size = z[1].toLowerCase(); file = file.slice(0, -z[0].length); continue; }
    return { file, size, tail };
  }
}
export const joinRef = (r: { file: string; size: string; tail: string }) => r.file + (r.size ? `:${r.size}` : "") + r.tail;

export const fileKind = (f: string) =>
  /\.(png|jpe?g|webp)$/i.test(f) ? "image" : /\.(mp4|mov|mkv|webm)$/i.test(f) ? "video" : /\.(wav|mp3|flac|m4a|ogg)$/i.test(f) ? "audio" : "other";

/** <Picture n> / <Video n> / <Audio n>, numbered per kind in the order tela gets them. */
export function refTagOf(items: string[], i: number, before: string[] = []): string {
  if (before.length) return refTagOf([...before, ...items], before.length + i);
  const kind = fileKind(splitRef(items[i]).file);
  const n = items.slice(0, i + 1).filter((x) => fileKind(splitRef(x).file) === kind).length;
  return `<${kind === "video" ? "Video" : kind === "audio" ? "Audio" : "Picture"} ${n}>`;
}

export const absPath = (p: Project, file: string) => (/^([a-z]:|[\\/])/i.test(file) ? file : p.library && file.startsWith("media/") ? `${p.library}/${file.slice(6)}` : `${p.folder}/${file}`);
export const fileUrl = (core: Core, p: Project, file: string) => core.mediaUrl(absPath(p, splitRef(file).file));
export const baseName = (f: string) => f.split(/[\\/]/).pop() ?? f;

const INPUTS = new Set(("prompt prompt_neg seed seconds batch_count ref_image ref_items face_motion first_frame last_frame canvas_path mask_path dub_video dub_voices dub_out stop_after audio_file control_media extend_clip extend_frames extend_at extend_no_audio extend_soft extend_join window_mode shots video_submode material explain out_name width height source_clip upscale "
  + "guide_video role_image extra_ref_images extra_ref_roles swap_people rf_tool rf_src rf_start rf_aspect rf_x rf_y rf_scale rf_regions rf_act rf_first ref_mask guide_in guide_out seg_mode seg_cuts seg_scenes place_views ref_trims shared_trims target_desc role_desc swap_scene_note custom_prompt start_sec pins").split(" "));
/** The part of a version's parameters that is not its inputs: model, sampling, size. */
export const settingsOf = (p: Params): Params => Object.fromEntries(Object.entries(p).filter(([k]) => !k.startsWith("_") && !INPUTS.has(k)));

/** The references of a shot, for another one to use as well: the same files with their sizes and parts, not what only fits this shot (its frames, driving sound, source clip). */
export function materialOf(p: Params | undefined): Params {
  const items = ((p?.ref_items ?? []) as string[]).filter(has), files = new Set(items.map((x) => splitRef(x).file));
  const trims = Object.fromEntries(Object.entries(p?.ref_trims ?? {}).filter(([f]) => files.has(f))), said = Object.fromEntries(Object.entries(p?.material ?? {}).filter(([f]) => files.has(f)));
  return { ...(has(p?.ref_image) ? { ref_image: p!.ref_image } : {}), ...(items.length ? { ref_items: items, ...(Object.keys(trims).length ? { ref_trims: trims } : {}), ...(Object.keys(said).length ? { material: structuredClone(said) } : {}) } : {}), ...(p?.refmods?.length ? { refmods: structuredClone(p.refmods) } : {}) };
}
/** What "AI write" asks for, from the shot's own inputs (rules from the WebUI's segments). null = nothing to go on. */
export function writeRequest(p: Params, context = "", windows: [number, number][] = []): { what: "write" | "polish"; body: Params } | null {
  const mode = modeOf(p);
  const items: string[] = (p.ref_items ?? []).filter(has);
  const isPic = (x: string) => fileKind(splitRef(x).file) === "image";
  const pics = items.filter(isPic);
  const others = items.map((x, i) => (isPic(x) ? "" : refTagOf(items, i))).filter(Boolean);
  const draft = String(p.prompt ?? "").trim();
  const notes = [draft, context];
  if (p.audio_mode === "custom_file") notes.push(NOTE_SOUND_LOCKED);
  else if (p.audio_mode === "none") notes.push(NOTE_SILENT);
  const text = notes.filter(Boolean).join("\n");
  const seconds = Number(p.seconds) || 5;
  const write = (m: string, images: string[], frame_role = "") => ({ what: "write" as const, body: { mode: m, images, frame_role, other_refs: frame_role ? [] : others, user_text: text, seconds, windows } });
  if (mode === "fl2va" && pics.length) {                                  // tela numbers the references first, then the first and the last frame
    const ends = [p.first_frame, p.last_frame].filter(has);
    const r = write("video_multiref", [...pics, ...ends]);
    return { ...r, body: { ...r.body, user_text: `${text}\n${NOTE_FRAMES(has(p.first_frame) ? pics.length + 1 : 0, has(p.last_frame) ? pics.length + ends.length : 0)}` } };
  }
  if (mode === "fl2va") {
    if (has(p.first_frame) && has(p.last_frame)) return write("video_fl2va", [p.first_frame, p.last_frame]);
    return has(p.last_frame) ? write("video_fl2va", [p.last_frame], "last") : write("video_fl2va", [p.first_frame], "first");
  }
  if (pics.length && (mode === "multiref" || mode === "inpaint" || mode === "extend")) return write("video_multiref", pics);
  if (mode === "standard" && has(p.ref_image)) return write("video_multiref", [p.ref_image]);
  if (!draft) return null;
  return { what: "polish", body: { mode: others.length ? "video_multiref" : "video_base", raw_text: text, seconds, windows } };
}

/** The project's characters a prompt names with "@" (the core has the last word on who is meant). */
const FULL: Record<string, string[]> = { "": ["four"], place: ["wide", "reverse"], prop: ["angles"] };
/** The pictures a character brings into a render: the same as `main_of` in the core. */
export function mainOf(c: Pick<Character, "refs" | "main" | "looks" | "kind">): string[] {
  const own = c.refs.filter((f) => c.main?.includes(f)), best = FULL[c.kind ?? ""].map((v) => c.looks?.[v]).filter((f): f is string => !!f && c.refs.includes(f));
  return own.length ? own : best.length ? best : c.refs.slice(0, 1);
}
/** Whom a prompt names. The longest name wins, so @Ann is not in @Anna; the same rule as in core/forgehub_core/characters.py. */
export function namedIn(prompt: unknown, people: Character[] = []): Character[] {
  const text = String(prompt ?? ""), by = new Map(people.filter((c) => c.name).map((c) => [c.name, c])), on = new Set<Character>();
  if (!by.size || !text.includes("@")) return [];
  const names = [...by.keys()].sort((a, b) => b.length - a.length).map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  for (const m of text.matchAll(new RegExp(`@(${names.join("|")})`, "g"))) if (!(/[A-Za-z0-9_]$/.test(m[1]) && /^[A-Za-z0-9_]/.test(text.slice(m.index + m[0].length)))) on.add(by.get(m[1])!);
  return people.filter((c) => on.has(c));
}

// ---- face motion ------------------------------------------------------------------------------------
/** How a performance is taken from its video; what is not said is as in FACE_HOW. */
export interface FaceHow {
  src: string; start: number; scale: number; look: "per_person" | "gnm_studio" | "photo" | "wire"; who: Who; picks: FacePick[]; fine: boolean;
  shape: "original" | "clean" | "photo"; seed: number; pose: "video" | "photo"; move: number; guide: "black" | "video" | "erase"; fill: "gray" | "black" | "blur" | "background"; hair: number; long: number; body: "" | "mhr" | "gnm";
}
export interface FaceMotion extends Partial<FaceHow> { mesh: string; seconds: number; lora: string; strength: number }
export const FACE_HOW: FaceHow = { src: "", start: 0, scale: 1, look: "per_person", who: "1", picks: [], fine: false, shape: "original", seed: 42, pose: "video", move: 1, guide: "black", fill: "gray", hair: 0.45, long: 0, body: "" };
/** What of the choices takes effect together (the same as `choices` in api_face_motion.py). */
export const faceWorks = (h: FaceHow): FaceHow => {
  if (h.look === "wire") return { ...h, body: "", shape: "original", pose: "video", scale: 1 };
  if (h.pose === "photo") return { ...h, body: "" };
  return h.body === "gnm" ? { ...h, look: h.look === "photo" ? "per_person" : h.look, shape: h.shape === "photo" ? "original" : h.shape } : h;
};
/** Who of the video is taken: the clearest face, the left or right one of two, both (the first one plays picture 1), or those picked by hand. */
export type Who = "1" | "L" | "R" | "LR" | "RL" | "P";
/** Someone pointed at: plays picture 1 (0) or 2 (1); shape: outlines of 0..1 points at second `at` of the video. */
export interface FacePick { who: 0 | 1; at: number; shape: [number, number][][] }
/** The same said by left and right, where the picked ones first were. */
export const sidesOf = (f?: Partial<FaceHow>): Who => {
  if (f?.pose === "photo") return "1";
  if (f?.who !== "P") return f?.who ?? "1";
  const x = ([0, 1] as const).map((k) => { const s = f.picks?.find((p) => p.who === k)?.shape.flat(); return s?.length ? s.reduce((a, p) => a + p[0], 0) / s.length : null; });
  return x[0] === null || x[1] === null ? "1" : x[0] <= x[1] ? "LR" : "RL";
};
/** The LoRAs that follow a 3D head; the 384p one, which follows best, first. */
export const faceLoras = (names: string[]) => names.filter((n) => /face[ _-]?motion/i.test(baseName(n))).sort((a, b) => Number(/384/.test(b)) - Number(/384/.test(a)));
/** How the head was painted in what a LoRA was trained on. */
export const faceLook = (lora: string): FaceHow["look"] => (/512/.test(baseName(lora)) ? "gnm_studio" : "per_person");
export const noteFace = (who?: Who) => (who === "LR" || who === "RL" ? `Two people act: <Subject 1> starts on the ${who === "LR" ? "left" : "right"}, <Subject 2> on the ${who === "LR" ? "right" : "left"}. ` : "") + "Expressions, lip movement and head movement come from a separate performance: do not describe them, and never mention a mesh, a 3D head or a guide. Describe who is seen, the clothes, place, light and camera, and keep every spoken line exactly as given.";
/** What the writer that looks at pictures and video cannot see: who stands where, and whose place, clothes and framing the shot has. */
export const setFace = (f: Partial<FaceHow>): string => {
  const who = sidesOf(f), real = f.guide === "video" || f.guide === "erase";
  return [
    (who === "LR" || who === "RL") && `<Subject 1> starts on the ${who === "LR" ? "left" : "right"}, <Subject 2> on the ${who === "LR" ? "right" : "left"}.`,
    f.pose === "photo" ? "Framing, place, background, light and clothes are those of <Picture 1>; the guide only gives expressions and head movement."
      : real && "The footage of the guide itself is kept: place, background, light, framing, body and clothes are those of the guide; the references only give face and hair. Describe the clothes as the guide shows them, also in subject_definitions.",
  ].filter(Boolean).join(" ");
};
const SECTION = /^[#*\s]*(subject_definitions|summary|retention_analysis|detailed_description|overall_soundscape|non_diegetic_music)[*\s]*:[*]*/i;
/** A prompt in the sections the Face Motion LoRAs were trained with. Text of one's own becomes the description, word for word. */
export function faceFormat(text: string, refs: string[] = [], people: string[] = [], who?: Who): string {
  const pair = who === "LR" || who === "RL", done = /^face_motion:\s*/.exec(text.trim());
  if (done && (!pair || text.includes("<Subject 2>")))                    // its own form already; only where they stand may have changed
    return pair ? text.replace(/(<Subject ([12])> is (?:(?!<Subject)[^\n])*?, initially on the )(?:left|right)/g, (_, a, k) => a + ((who === "LR") === (k === "1") ? "left" : "right")) : text;
  const own = text.trim().slice(done?.[0].length ?? 0);
  const found = new Map<string, string[]>();
  let at = "";
  for (const line of own.split(/\r?\n/)) {
    const m = SECTION.exec(line);
    if (m) { at = m[1].toLowerCase(); found.set(at, [line.slice(m[0].length).trim()]); } else found.set(at, [...(found.get(at) ?? []), line]);
  }
  const part = (k: string) => (found.get(k) ?? []).join("\n").trim();
  const known = [...refs.filter((x) => x.trim() && fileKind(splitRef(x).file) === "image").map((_, i) => `the person as seen in <Picture ${i + 1}>`), ...people.map((n) => `@${n} `)];
  const side = (k: number) => (pair ? `, initially on the ${(who === "LR") === (k === 1) ? "left" : "right"}` : "");
  const subject = (k: number) => `<Subject ${k}> is ${known[k - 1] ?? (k === 1 ? "the person in the shot" : "the other person")}${side(k)}.`;
  let cast = part("subject_definitions") || subject(1);
  if (pair && !cast.includes("<Subject 2>")) cast += ` ${subject(2)}`;
  const said = [part(""), part("detailed_description")].filter(Boolean).join("\n") || (pair ? "Live-action, medium shot at eye level, static camera. [Shot 1] <Subject 1> and <Subject 2> are together in soft, natural light." : "")
    || "Live-action, close-up at eye level, static camera. [Shot 1] <Subject 1> faces the camera in soft, natural light.";
  return ["face_motion:", `subject_definitions:\n${cast}`, `detailed_description: ${said}`, `overall_soundscape: ${part("overall_soundscape") || "Quiet natural sound of the place."}`, `non_diegetic_music: ${part("non_diegetic_music") || "N/A"}`].join("\n");
}

/** Keeps <Picture n> tags on the same material when references are added, removed or changed. */
export function retag(prompt: string, before: string[], after: string[], shared: string[] = []): string {
  const now = new Map(after.map((x, i) => [splitRef(x).file, refTagOf(after, i, shared)]));
  const moves = before.map((x, i) => [refTagOf(before, i, shared), now.get(splitRef(x).file)] as const).filter(([a, b]) => b && a !== b);
  let out = prompt;
  moves.forEach(([a], i) => { out = out.split(a).join(`\u0000${i}\u0000`); });
  moves.forEach(([, b], i) => { out = out.split(`\u0000${i}\u0000`).join(b!); });
  return out;
}

/** A whole song: not a voice, a stem or a speech made here. */
/** The words of a song made here; "" for one without any ([Instrumental]). */
export const wordsOf = (a: Asset) => { const w = String(a.params?.lyrics ?? ""); return w.split("\n").some((l) => l.trim() && !/^\s*\[.*\]\s*$/.test(l)) ? w : ""; };
/** "Fox 2" → "Fox 3", "第 9 集" → "第 10 集", "Fox" → "Fox · episode 2". */
export const nextName = (name: string, episode: (n: number) => string) =>
  /\d+(?=\D{0,3}$)/.test(name) ? name.replace(/\d+(?=\D{0,3}$)/, (n) => String(Number(n) + 1).padStart(n.length, "0")) : `${name} · ${episode(2)}`;
/** A route by a name of its own: every scene has a main route, so with several scenes the scene says which one it is. */
export const routeLabel = (p: Pick<Project, "scenes" | "routes">, r: Route) => {
  const scene = p.scenes.length > 1 ? p.scenes.find((s) => s.id === r.scene)?.name : "";
  return !scene ? r.name : p.routes.filter((x) => x.scene === r.scene).length > 1 ? `${scene} · ${r.name}` : scene;
};
/** What is said in a recording, as far as it is known. */
export const saidIn = (a: Asset) => a.heard?.lines.map((l) => l.text).join("\n") || (a.params?.dialogue ? "" : String(a.params?.text ?? ""));
export const isSong = (a: Asset) => a.kind === "audio" && (!a.label || a.label === "music");

/** The aspect a picture form offers that comes closest to a film's size. */
export function nearAspect(size: string): string {
  const [w, h] = size.split("x").map(Number);
  const off = (a: string) => { const [x, y] = a.split(":").map(Number); return Math.abs(Math.log((w / h) / (x / y))); };
  return ["9:16", "3:4", "1:1", "4:3", "16:9", "21:9"].reduce((a, b) => (off(b) < off(a) ? b : a));
}

// ---- the swap page's background picture --------------------------------------------------------------
/** The swap's further pictures with what each is for, and which of them is the background (-1: none). */
export function swapExtras(p: Params): { rows: [string, string][]; bg: number } {
  const rows = (p.extra_ref_images ?? []).map((f: string, i: number) => [f, String(p.extra_ref_roles?.[i] || "outfit")] as [string, string]).filter((x: [string, string]) => x[0]);
  return { rows, bg: rows.findIndex((x: [string, string]) => x[1] === "bg") };
}
export const extrasPatch = (rows: [string, string][]): Params => ({ extra_ref_images: rows.map((x) => x[0]), extra_ref_roles: rows.map((x) => x[1]) });
/** Which frame of the clip a painted keyframe stands for: its use is "keyframe" or "keyframe:45". */
export const keyframeAt = (role: string): number | null => { const m = /^keyframe(?::(\d+))?$/.exec(role); return m ? Number(m[1] ?? 0) : null; };
/** A painted frame of the clip among the pictures, in place of an older one of the same moment; without a file that one goes. */
export function putKeyframe(p: Params, at: number, file: string): Params {
  const { rows } = swapExtras(p), i = rows.findIndex((x) => keyframeAt(x[1]) === at), one: [string, string] = [file, `keyframe:${at}`];
  return extrasPatch(!file ? rows.filter((_, j) => j !== i) : i < 0 ? [...rows, one] : rows.map((x, j) => (j === i ? one : x)));
}
/** How a Viggle swap learns of the new character: by a painted first frame, or by their pictures alone. The frame is kept while it is not used. */
export const swapBy = (p: Params): "frame" | "look" => (p._swap_by === "look" ? "look" : "frame");
export function swapByPatch(p: Params, by: "frame" | "look"): Params {
  const { rows } = swapExtras(p), now = rows.find((x) => keyframeAt(x[1]) === 0)?.[0] ?? "";
  if (by === swapBy(p)) return {};
  return by === "look" ? { _swap_by: by, _swap_first: now, ...putKeyframe(p, 0, "") } : { _swap_by: by, _swap_first: "", ...(p._swap_first && !now ? putKeyframe(p, 0, p._swap_first) : {}) };
}
/** The likely ones among the people found in a frame: the n biggest, from left to right; null when there are fewer. */
export function mainPeople(shapes: [number, number][][][], n: number): [number, number][][][] | null {
  const area = (s: [number, number][][]) => s.reduce((sum, c) => sum + Math.abs(c.reduce((a, [x, y], i) => { const [u, v] = c[(i + 1) % c.length]; return a + x * v - u * y; }, 0)) / 2, 0);
  const left = (s: [number, number][][]) => { const xs = s.flat().map((q) => q[0]); return (Math.min(...xs) + Math.max(...xs)) / 2; };
  return shapes.length < n ? null : [...shapes].sort((a, b) => area(b) - area(a)).slice(0, n).sort((a, b) => left(a) - left(b));
}
export interface SwapPerson { who: string; desc: string; image: string }
/** The people after the first one, each with the number of their picture; without one of their own it is that of the person before. Counted as the core does it. */
export function swapPeople(p: Params): (SwapPerson & { picture: number })[] {
  let n = 1 + (p.extra_ref_images ?? []).filter(Boolean).length, at = 1;
  return ((p.swap_people ?? []) as SwapPerson[]).map((x) => { if (x.image) at = ++n; return { ...x, picture: at }; });
}
/** What was seen in the pictures and in the clip, as people to replace. Who the user has already named keeps the name. */
export function peoplePatch(p: Params, seen: { new: { picture: number; desc: string }[]; old: string[]; place?: string; char_type?: string; is_turnaround?: boolean }): Params {
  const files = [p.role_image ?? "", ...((p.swap_people ?? []) as SwapPerson[]).map((x) => x.image)].filter(Boolean);
  const named = [p.target_desc, ...((p.swap_people ?? []) as SwapPerson[]).map((x) => x.who)];
  const rows = seen.new.map((x, i) => ({ who: String(named[i] || seen.old[i] || ""), desc: x.desc, image: i && seen.new[i - 1].picture !== x.picture ? files[x.picture - 1] ?? "" : "" }));
  if (!rows.length) return {};
  return { target_desc: rows[0].who, role_desc: rows[0].desc, swap_people: rows.slice(1),
    ...(p.motion === "grey" && seen.place && !p.swap_scene_note && swapExtras(p).bg < 0 ? { swap_scene_note: seen.place } : {}),      // a grey video shows no place: it has to be told
    char_type: seen.char_type ?? p.char_type, is_turnaround: !!seen.is_turnaround };
}
/** Put in, exchange or take out ("") the background picture. With one, the clip's own background goes; the other pictures keep their numbers. */
export function backgroundPatch(p: Params, file: string): Params {
  const { rows, bg } = swapExtras(p);
  if (!file && bg < 0) return {};
  const next: [string, string][] = file ? (bg < 0 ? [...rows, [file, "bg"]] : rows.map((x, i) => (i === bg ? [file, "bg"] : x))) : rows.filter((_, i) => i !== bg);
  const had = bg >= 0, has = next.some((x) => x[1] === "bg");
  return { ...extrasPatch(next), ...(had !== has ? { keep_bg: !has } : {}) };
}
