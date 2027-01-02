import { lazy, Suspense, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import { LiveFloat } from "./LiveFloat";
import { ApiError, type Core, type Job, type ModelIndex, type QueueState, type Space, type StageAsk } from "../lib/api";
import { pickFiles, pickSavePath, reveal } from "../lib/files";
import { MaskPainter } from "../components/MaskPainter";
import { useT, type Key } from "../i18n";
import { videoFrame } from "./prompts";
import { jobStep, LeftPanel, madeWith, stageName } from "./Left";
import { Monitor, type MonitorHandle, type View } from "./Monitor";
import { QueuePanel } from "./Queue";
import { UpscaleDialog } from "./Upscale";
import { WorkflowImport } from "./Workflow";
import { ShotForm, type FormApi } from "./ShotForm";
import { CutPanel, JoinBox, SeamPanel } from "./Panels";
import { ProjectCards, ProjectSetup, type SetupPage } from "./ProjectSetup";
import { beats, planFor, SEP, tidy, windowsOn } from "./windows";
import { byShot, newClip, rolesIn, type Seg } from "./segments";
import { RedoParts } from "./ClipEditor";
import { isAbsent, Lacking, LibraryCtx } from "./absent";
import { addCard, freeName, named, noteMaterial, ofMode, saidOf, say as sayOf, unnamed } from "./material";
import { Begin, Steps, type Way } from "./Start";
import { briefOf, sharable, sharedOf, currentTake, FPS, framesOf, forRoute, sceneRefs, sharedParts, spanOf, under, usersOf, withScene, besideOf, standIn, standsAs } from "./story";
import { CharacterDialog, RefmodDialog } from "./Characters";
import { layoutOf } from "./PlaceMake";
import { saidSides, setOf } from "./places";
import { sizeLike } from "./floor";
import { readable } from "../lib/errors";
import { FaceMotionDialog } from "./FaceMotion";
import { clipOf, motionOf } from "./Motion";
import { SwapStillDialog } from "./SwapStill";
import { reframeRequest, RoughCut, type Rough } from "./Reframe";
import { usePictures } from "./usePictures";
import { useElements } from "./useElements";
import { useSheet } from "./useSheet";
import { useUpscale, wasInterpolated } from "./useUpscale";
import { StoryTree } from "./Tree";
import { useTreeJobs } from "./versions";
import { SOUND_TABS } from "./SoundForm";
import { useFilms } from "./useFilms";
import { AssistantPanel } from "./Assistant";
import { ManualPanel } from "./Manual";
import { pageFor } from "./manualPages";
import { guideOf, movesOf, useFloor, type ForShot, type From } from "./useFloor";
import { markOf } from "./floor";
import { Gallery, type Result } from "./Gallery";
import { useSounds } from "./useSounds";
import { useStory } from "./useStory";
import { Timeline } from "./Timeline";
import { HistoryDialog, SomeShots, type NewPerson } from "./Dialogs";
import type { LibTools } from "./AssetsTab";
import type { LibInfo } from "./folders";
import { mainOf, materialOf, nearAspect, retag, peoplePatch, swapPeople, isSong, absPath, baseName, fileKind, fileUrl, isSwap, kindOf, modeOf, waitsFor, toKind, settingsOf, splitRef, routeLabel, nextName, writeRequest, namedIn, faceFormat, noteFace, sidesOf, type Asset, type Character, type Params, type Project, type ProjectSummary, type RecipeRow, type Reminder, type Route, type Shot, type Take } from "./model";
import { Ask, DropButton, HwFloat, Menu, Modal, PanelHead, Tabs, Thumb, type MenuItem, type MenuState, sure } from "./ui";
import "./create.css";

type Defaults = { video: Params; swap: Params; upscale: Params; image: Params; image_sizes: Record<string, Record<string, string>> };
const LayPlaces = lazy(() => import("./FloorPage").then((m) => ({ default: m.Places })));
const PROJECT_KEY = "fh.project";
const VIEW0 = { left: true, right: true, bottom: true, hw: true, live: true };
type Tab = "shot" | "takes" | "cut" | "seam" | "project";

function stored<T>(key: string, init: T): T {
  try { return { ...init, ...JSON.parse(localStorage.getItem(key) ?? "{}") }; } catch { return init; }
}

export function Studio({ core, staging: wanted, connected, jobs, queue, projectEvent, talk, models, topRight, spaces, space, setSpace, onModels, openModels, openPaths, say, fail }: {
  core: Core; /** what another program wants staged */ staging: StageAsk | null; connected: boolean; jobs: Job[]; queue: QueueState; projectEvent: { id: string; n: number }; talk: number; models: ModelIndex | null;
  topRight: React.ReactNode; spaces: React.ReactNode; space: Space; setSpace: (s: Space) => void; onModels: (m: ModelIndex) => void; openModels: () => void; openPaths: () => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const [pid, setPid] = useState(() => localStorage.getItem(PROJECT_KEY) || "scratch");
  const [list, setList] = useState<ProjectSummary[]>([]);
  const [raw, setProject] = useState<Project | null>(null);
  const project = useMemo(() => (raw ? forRoute(raw) : null), [raw]);          // as the current route sees it
  const [defaults, setDefaults] = useState<Defaults | null>(null);
  const [recipes, setRecipes] = useState<RecipeRow[]>([]);
  const [shotId, setShotId] = useState<string | null>(null);
  const [peek, setPeek] = useState<string | null>(null);          // a version looked at without making it current
  const [asset, setAsset] = useState<Asset | null>(null);
  const [b, setB] = useState<View | null>(null);
  const [mode, setMode] = useState<"single" | "compare" | "multi">("single");
  const [tab, setTab] = useState<Tab>("shot");
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [ask, setAsk] = useState<{ title: string; initial: string; onDone: (v: string) => void } | null>(null);
  const [setup, setSetup] = useState<{ at: SetupPage; isNew: boolean; made?: string } | null>(null);          // the project's pages; made: the new project they are for
  const [remind, setRemind] = useState<{ list: Reminder[]; go: () => void } | null>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const [text, setText] = useState<{ title: string; body: string; rough?: Rough & { first?: string } } | null>(null);
  const [upscale, setUpscale] = useState<{ shot?: Shot; take?: Take; asset?: Asset; p: Params } | null>(null);
  const [some, setSome] = useState(false);
  const [redoing, setRedoing] = useState<{ shot: Shot; take: Take } | null>(null);
  const [painting, setPainting] = useState<number | null>(null);      // the window that paints a frame of a swap: which one
  const [facing, setFacing] = useState<string | null>(null);          // the face motion window: null = closed, else the video dropped on its box
  const [person, setPerson] = useState<Partial<Character> | null>(null), [laying, setLaying] = useState<Character | null>(null);
  const [refmod, setRefmod] = useState<Params | null>(null);
  const [mask, setMask] = useState<{ src: string; mask?: string; save: (file: string) => void } | null>(null);
  const [cutting, setCutting] = useState(false);
  const [writing, setWriting] = useState<string[]>([]);              // shots the writing model is busy with
  const [library, setLibrary] = useState<{ id: string; title: string; text: string }[] | null>(null);
  const [workflow, setWorkflow] = useState(false);
  const [queueOpen, setQueueOpen] = useState(false);
  const [looked, setLooked] = useState(0);              // failures up to here have been seen in the queue
  useEffect(() => { if (queueOpen) setLooked(Date.now() / 1000); }, [queueOpen, jobs]);
  const failed = jobs.filter((j) => j.status === "failed" && j.finished > looked).length;
  const [gallery, setGallery] = useState(false);
  const [helper, setHelper] = useState(() => localStorage.getItem("fh.assistant") === "1");
  useEffect(() => localStorage.setItem("fh.assistant", helper ? "1" : "0"), [helper]);
  const [book, setBook] = useState<{ to: string; n: number } | null>(null);                 // the manual, open at a page
  const goal = useRef<Result | null>(null);          // a result to show once its project is open
  const [panels, setPanels] = useState(() => stored("fh.view", VIEW0));
  const [liveOff, setLiveOff] = useState<string | null>(null);   // the job whose preview was closed; null until the queue is known
  const [focus, setFocus] = useState(false);
  const [help, setHelp] = useState(() => localStorage.getItem("fh.help") === "1");
  const [seam, setSeam] = useState<string | null>(null);              // the shot after the seam that is open
  const [lower, setLower] = useState<"time" | "tree">(() => (localStorage.getItem("fh.lower") === "tree" ? "tree" : "time"));
  const [tree, setTree] = useState({ big: false, full: false });
  const mon = useRef<MonitorHandle>(null);
  const head = useRef<{ at: number; set: (frame: number) => void }>({ at: 0, set: () => {} });      // the playhead; the timeline listens
  const clearFilm = useRef(() => {});
  const ridRef = useRef("");
  ridRef.current = raw?.current_route ?? "";
  useEffect(() => localStorage.setItem("fh.lower", lower), [lower]);
  useEffect(() => localStorage.setItem("fh.view", JSON.stringify(panels)), [panels]);
  useEffect(() => localStorage.setItem("fh.help", help ? "1" : "0"), [help]);

  // ---- project data ---------------------------------------------------------------------------
  const failRef = useRef(fail);
  failRef.current = fail;
  const reload = useCallback(() => core.req<Project>("GET", `/api/projects/${encodeURIComponent(pid)}`).then(setProject), [core, pid]);
  const reloadList = useCallback(() => core.req<ProjectSummary[]>("GET", "/api/projects").then(setList), [core]);
  useEffect(() => {
    if (!connected) return;
    core.req<Defaults>("GET", "/api/defaults").then(setDefaults).catch((e) => failRef.current(e));
    core.req<RecipeRow[]>("GET", "/api/recipes").then(setRecipes).catch((e) => failRef.current(e));
    reloadList().catch((e) => failRef.current(e));
  }, [core, connected, reloadList]);
  useEffect(() => {
    if (connected) reload().catch((e) => { if (e instanceof ApiError && e.status === 404 && pid !== "scratch") { localStorage.removeItem(PROJECT_KEY); setPid("scratch"); } else failRef.current(e); });
  }, [connected, reload, pid]);
  useEffect(() => { if (projectEvent.id === pid) void reload().catch(() => {}); }, [projectEvent, pid, reload]);

  const latest = useRef<Project | null>(null);         // as the last edit left it, before it is drawn
  const op = useCallback(async (name: string, args: Record<string, unknown> = {}): Promise<unknown> => {
    try {
      const r = await core.req<{ result: unknown; project: Project }>("POST", `/api/projects/${encodeURIComponent(pid)}/ops`, { op: name, args });
      setProject(r.project);
      latest.current = r.project;
      return r.result;
    } catch (e) { failRef.current(e); return undefined; }
  }, [core, pid]);

  // Typing is collected for a moment and saved as one edit, so undo steps back by edits and not by letters.
  const pending = useRef<{ id: string; patch: Params; route: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const [local, setLocal] = useState<{ id: string; patch: Params } | null>(null);
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const x = pending.current;
    pending.current = null;
    if (x) await op("update_shot", { id: x.id, params: x.patch, route: x.route });
    setLocal((l) => (pending.current ? l : null));
  }, [op]);
  const edit = useCallback((id: string, patch: Params) => {
    if (pending.current && pending.current.id !== id) void flush();
    pending.current = { id, route: ridRef.current, patch: { ...(pending.current?.patch ?? {}), ...patch } };
    setLocal({ ...pending.current });
    setMissing((m) => m.filter((k) => !(k in patch)));
    clearTimeout(timer.current);
    timer.current = setTimeout(() => void flush(), 600);
  }, [flush]);
  useEffect(() => () => { void flush(); }, [flush]);

  const shot = (shotId && project?.shots[shotId]) || null;
  const modelLib = useContext(LibraryCtx);
  const fresh = shot && !shot.takes.length ? shot.id : "";
  useEffect(() => { if (fresh) setTab((x) => (x === "takes" || x === "cut" ? "shot" : x)); }, [fresh]);     // a shot without versions opens where it is written
  const shotRef = useRef(shotId);
  shotRef.current = shotId;
  const paramsOf = useCallback((s: Shot): Params => {
    const own = { ...s.params, ...(local?.id === s.id ? local.patch : {}) };
    return { ...(isSwap(own) ? defaults?.swap : defaults?.video), _draft: "1", _mode: "auto", ...(project ? withScene(project, s, own, CONTENT) : own) };
  }, [defaults, local, project]);
  /** Where a shot of the route takes frames from. */
  const joinsOf = useCallback((id: string) => {
    const r = project?.routes.find((x) => x.id === project.current_route), i = r?.ids.indexOf(id) ?? -1, j = project?.joins?.[r?.id ?? ""]?.[i];
    return { head: !!j?.head, tail: !!j?.tail, held: [j?.head ?? 0, j?.tail ?? 0] as [number, number] };
  }, [project]);
  /** All that a render uses, so also the scene's references: this decides the mode. */
  const fullOf = useCallback((s: Shot): Params => {
    const p = paramsOf(s), j = joinsOf(s.id), shared = project ? sceneRefs(project, s, p) : [];
    const cast = namedIn(p.prompt, project?.characters).some((c) => c.refs.length || c.voice || c.refmods.length);
    return { ...p, _cast: cast, ...(shared.length ? { ref_items: [...shared, ...(p.ref_items ?? [])] } : {}), ...(j.head || j.tail ? { first_frame: "" } : {}), ...(j.tail ? { last_frame: "" } : {}) };
  }, [paramsOf, joinsOf, project]);

  const openProject = (id: string) => {
    void flush().then(() => { setShotId(null); setPeek(null); setAsset(null); setB(null); setProject(null); localStorage.setItem(PROJECT_KEY, id); setPid(id); });
  };
  const selectShot = (id: string | null) => { void flush(); setShotId(id); setPeek(null); setAsset(null); setMissing([]); setSeam(null); clearFilm.current(); if (id) setTab((x) => (x === "project" || x === "seam" ? "shot" : x)); };
  /** From the list: the timeline goes along to a route that has the shot. */
  const toShot = async (id: string) => {
    const at = project?.routes.filter((r) => r.ids.includes(id)) ?? [];
    if (at.length && !at.some((r) => r.id === project?.current_route)) await story.pickRoute(at[0].id);
    selectShot(id);
  };
  const look = (id: string | null) => { clearFilm.current(); setAsset(null); setPeek(id); };

  // Shows a result picked among all projects.
  const reach = () => {
    const g = goal.current;
    if (!g || !raw || raw.id !== g.project) return;
    goal.current = null;
    if (g.shot) { setSpace("create"); selectShot(g.shot); if (g.take) look(g.take); } else {
      setSpace(g.kind === "image" ? "image" : g.kind === "audio" ? "sound" : "create");
      setAsset(raw.assets.find((a) => a.id === g.asset) ?? null);
      pics.setEdit(false);
    }
  };
  useEffect(reach, [raw]);

  // ---- files ------------------------------------------------------------------------------------
  const importPaths = async (paths: string[], folder = "") => {
    if (!paths.length) return [];
    const made = await core.req<Asset[]>("POST", `/api/projects/${encodeURIComponent(pid)}/import`, { paths, folder });
    await reload();
    return made;
  };
  const upload = async (files: { name: string; blob: Blob }[], source = "import", folder = "") => {
    const made: Asset[] = [];
    try {
      for (const f of files) made.push(await core.upload<Asset>(`/api/projects/${encodeURIComponent(pid)}/upload?source=${source}&folder=${encodeURIComponent(folder)}&name=${encodeURIComponent(f.name)}`, f.blob));
    } catch (e) { fail(e); }
    await reload();
    return made;
  };
  const pick = async (kind: "image" | "video" | "audio" | "media") => {
    try { return (await importPaths(await pickFiles(kind)))[0]?.file ?? ""; } catch (e) { fail(e); return ""; }
  };
  const pickAll = async (kind: "image" | "video" | "audio" | "media") => {
    try { return (await importPaths(await pickFiles(kind, true))).map((a) => a.file); } catch (e) { fail(e); return []; }
  };
  const uploadFiles = (files: File[], folder = "") => upload(files.map((f) => ({ name: f.name, blob: f })), "import", folder);

  // Files on the clipboard: over a slot they go into it, as if they were dropped there; elsewhere they join the project.
  const paste = useRef<(e: ClipboardEvent) => void>(() => {});
  paste.current = (e) => {
    const files = [...(e.clipboardData?.files ?? [])];
    if (!files.length) return;                                                     // words: the text box takes them
    const slot = document.elementFromPoint(mouse.current[0], mouse.current[1])?.closest(".slot");
    if (!slot && /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName ?? "")) return;
    e.preventDefault();
    if (!slot) return void uploadFiles(files).then((made) => made.length && say(t("paste.toAssets", { n: made.length })));
    const data = new DataTransfer();
    files.forEach((f) => data.items.add(f));
    slot.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: data }));
  };
  const mouse = useRef<[number, number]>([0, 0]);
  useEffect(() => {
    const on = (e: ClipboardEvent) => paste.current(e), move = (e: PointerEvent) => { mouse.current = [e.clientX, e.clientY]; };
    addEventListener("paste", on); addEventListener("pointermove", move, { passive: true });
    return () => { removeEventListener("paste", on); removeEventListener("pointermove", move); };
  }, []);

  // ---- rendering ----------------------------------------------------------------------------------
  const render = async (s: Shot, final: boolean, extra: { overrides?: Params; parent?: string; stage?: string; confirmed?: boolean; plain?: boolean; of?: string; go?: { take: string; denoise?: number }; redo_parts?: { take: string; parts: number[] }; parts?: { take: string; rest: boolean } } = {}): Promise<void> => {
    const route = ridRef.current;                              // what was on screen at the click, whatever is picked while it saves
    await flush();
    const p = { ...fullOf(s), ...(extra.overrides ?? {}) };
    const body = {
      route, plain: extra.plain ?? false, ...(extra.of ? { of: extra.of } : {}), ...(extra.go ? { go: extra.go } : {}), ...(extra.redo_parts ? { redo_parts: extra.redo_parts } : {}), ...(extra.parts ? { parts: extra.parts } : {}),
      stage: extra.stage ?? (final ? "final" : "draft"), parent: extra.parent ?? "", confirmed: extra.confirmed ?? false,
      scale: final || extra.overrides ? 1 : Number(p._draft) || 1, overrides: { ...(extra.overrides ?? {}), video_submode: extra.overrides?.video_submode ?? modeOf(p) },
    };
    try {
      const j = await core.req<Job>("POST", `/api/projects/${encodeURIComponent(pid)}/shots/${s.id}/render`, body);
      say(t("ui.queued", { n: j.title }));
    } catch (e) { onRenderError(e, () => void render(s, final, { ...extra, confirmed: true }), s.id); }
  };
  /** A render the core sent back: something needed is empty, a reminder the user may pass over, or a plain error. */
  const needed = (k: string, id?: string) => {
    const s = raw?.shots[id ?? ""], own = `sw.${k}` as Key;
    return s && isSwap(fullOf(s)) && t(own) !== own ? t(own) : t(`f.${k === "ref_items" ? "refs" : k}` as Key);
  };
  const onRenderError = (e: unknown, again: () => void, sid?: string) => {
    const d = e instanceof ApiError ? (e.detail as { missing?: string[]; reminders?: Reminder[]; shot?: string } | null) : null;
    const id = sid ?? d?.shot;
    if (d?.missing?.length) {
      if (id) { selectShot(id); setTab("shot"); setMissing(d.missing); }
      say(t("need.title", { x: d.missing.map((k) => needed(k, id)).join(" / ") }));
    } else if (d?.reminders?.length) setRemind({ list: d.reminders, go: again });
    else {
      const [code, name] = (e instanceof Error ? e.message : String(e)).split(":");
      if (["join_mode", "no_take", "short_take", "take_gone", "parts_changed", "no_seam", "no_next", "no_face", "no_lines", "no_voice"].includes(code)) say(t(`cannot.${code}` as Key, { n: name ?? "" })); else fail(e);
    }
  };
  const finish = (s: Shot, k: Take) => {
    const [w, h] = k.size.split("x").map(Number);
    return render(s, true, { parent: k.id, plain: true, overrides: {
      ...k.params, video_submode: "inpaint", canvas_path: k.file, mask_path: "", facefix: false, denoise: 0.5, aspect: "custom", size: `${w * 2}x${h * 2}`,
      ...PLAIN, audio_mode: "forced", audio_lock_start: null, audio_lock_end: null,
    } });
  };
  /** On from a version that was stopped on the way: the steps that are left, or its picture worked over. */
  const goOn = (s: Shot, k: Take, denoise = 0) => render(s, true, { stage: k.stage === "draft" ? "draft" : "final", go: { take: k.id, denoise } });
  /** On from a version that has only its first parts: the next one, or all that are left; or its last one once more. */
  const nextPart = (s: Shot, k: Take, rest: boolean) => render(s, k.stage === "final", { parent: k.id, parts: { take: k.id, rest } });
  const lastPart = (s: Shot, k: Take) => render(s, k.stage === "final", { parent: k.id, redo_parts: { take: k.id, parts: [k.segs!.length - 1] } });
  const goOver = (s: Shot, k: Take) => setAsk({ title: t("half.overAsk"), initial: "0.35", onDone: (v) => { const d = Number(v); if (d > 0 && d < 1) void goOn(s, k, d); else say(t("half.overBad")); } });
  const again = (s: Shot, k: Take) => render(s, k.stage !== "draft", { stage: k.stage === "draft" ? "draft" : "final", parent: k.parent, of: k.id, overrides: { ...k.params, seed: -1 } });
  const showCommand = async (s: Shot) => {
    await flush();
    try {
      const r = await core.req<{ commands: string[][] }>("POST", `/api/projects/${encodeURIComponent(pid)}/shots/${s.id}/command`, { route: ridRef.current, overrides: { video_submode: modeOf(fullOf(s)) } });
      setText({ title: t("cmd.title"), body: r.commands.map(quote).join("\n\n") });
    } catch (e) {
      const m = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
      if (m) { setMissing(m); say(t("need.title", { x: m.map((k: string) => needed(k, s.id)).join(" / ") })); } else fail(e);
    }
  };

  // The answer goes to the shot it was asked for, also when another one is open by then.
  // Several bodies: one question for each part of a clip, the answers stand one after the other.
  const askWriter = async (s: Shot, what: string, body: Params | (() => Promise<Params[]>), take_: (r: Params, all: Params[]) => Params, note?: (r: Params) => string) => {
    setWriting((w) => [...w, s.id]);
    try {
      const asks = typeof body === "function" ? await body() : [body], got: Params[] = [];
      for (let i = 0; i < asks.length; i += 4) got.push(...await Promise.all(asks.slice(i, i + 4).map((b: Params) => core.req<Params>("POST", `/api/projects/${encodeURIComponent(pid)}/${what === "cuts" ? "cuts" : `write/${what}`}`, b))));
      const r = got.length > 1 ? { ...got[0], prompt: got.map((x) => String(x.prompt ?? "").trim()).join(SEP) } : got[0], patch = take_(r, got);
      if (shotRef.current === s.id) edit(s.id, patch);
      else await op("update_shot", { id: s.id, params: patch, route: ridRef.current });
      say(`${s.name} · ${note?.(r) || t(r.h3_validation?.ok === false ? "ai.form" : "ai.done")}`);
    } catch (e) { fail(e); } finally { setWriting((w) => { const i = w.indexOf(s.id); return w.filter((_, j) => j !== i); }); }
  };
  /** What the writing model must know about a shot that hangs on others. Time counts from the kept frames, so new action
   *  and new speech only start after them, and there is only room for as much speech as there are new seconds. */
  const forWriter = (s: Shot, p: Params): [Params, string] => {
    const r = project?.routes.find((x) => x.id === project.current_route), i = r?.ids.indexOf(s.id) ?? -1, j = project?.joins?.[r?.id ?? ""]?.[i];
    const said = (id?: string) => String((id && project?.shots[id]?.params.prompt) || "").slice(0, 1200);
    const pre = (j?.head ?? 0) / FPS, post = (j?.tail ?? 0) / FPS, fresh = Number(p.seconds) || 5;
    const after = r && j?.tail_of != null ? r.ids[j.tail_of] : undefined, prior = r && j?.head_of != null ? r.ids[j.head_of] : undefined;
    const named = namedIn(p.prompt, project?.characters);
    const notes = [
      named.length > 0 && `Keep these names exactly as they are written, they are replaced later: ${named.map((c) => `@${c.name}${c.desc ? ` (${c.desc})` : ""}`).join(", ")}`,
      following(p) && noteFace(sidesOf(p.face_motion)),
      briefOf(project, s.scene),
      kindOf(p) === "gen" && noteMaterial(fullOf(s), [], project?.characters),
      pre && `This shot goes straight on from the shot before it: its first ${pre.toFixed(2)} s are the kept end of that shot. Open with the pose, framing, light and place that shot ends with, hold them for a beat, then go on. Place all new action and all new speech after ${pre.toFixed(2)} s; do not repeat lines already spoken. Keep the wording for people, clothes, place, voice and music the same. The shot before it: ${said(prior)}`,
      post && `Its last ${post.toFixed(2)} s are the kept start of the shot after it: finish the action before ${(pre + fresh).toFixed(2)} s, and arrive at the pose and framing that shot opens with. The shot after it: ${said(after)}`,
      (pre || post) && `Only ${fresh.toFixed(1)} s of it are new, so write no more speech than fits into them. If the speech ends early, say that the mouth stays closed until the end.`,
    ].filter(Boolean).join("\n");
    return [{ ...fullOf(s), prompt: unnamed(p.prompt ?? "", fullOf(s)), seconds: Number((fresh + pre + post).toFixed(2)) }, notes];
  };
  /** The clip as the model gets it: cut, placed, with grey where something is to be made. */
  const roughCut = async (p: Params): Promise<Rough | null> => {
    setCutting(true);
    try { return await core.req<Rough>("POST", `/api/projects/${encodeURIComponent(pid)}/reframe/prepare`, { params: p }); } catch (e) { onRenderError(e, () => {}, shotRef.current ?? undefined); return null; } finally { setCutting(false); }
  };
  const writePrompt = async (s: Shot, p: Params) => {
    if (modeOf(p) === "reframe") return void roughCut(p).then((x) => x && askWriter(s, "write", reframeRequest(p, x), (r) => ({ prompt: tidy(r.prompt), _before: p.prompt ?? "" })));
    const plan = windowsOn(p, modeOf(fullOf(s))) && !following(p) ? planFor(p, joinsOf(s.id).held).spans : [];
    const segs = modeOf(p) === "inpaint" && p.seg_mode && p.seg_mode !== "off" ? (await core.req<{ segs?: Seg[] }>("POST", "/api/look", { ...Object.fromEntries(Object.entries(p).filter(([k]) => !k.startsWith("_"))), video_submode: "inpaint", project: pid }).catch(() => null))?.segs ?? [] : [];
    const r = writeRequest(...forWriter(s, p), segs.length > 1 ? segs.map((x) => [(x.b - x.a + x.ctx) / FPS, x.ctx / FPS]) : plan.length > 1 ? plan.map((w) => [(w.end - w.from) / FPS, (w.start - w.from) / FPS]) : []);
    if (!r) return say(t("ai.needDraft"));
    void askWriter(s, r.what, r.body, (x) => ({ prompt: following(p) ? faceFormat(x.prompt, p.ref_items, namedIn(p.prompt, project?.characters).map((c) => c.name), sidesOf(p.face_motion)) : tidy(kindOf(p) === "gen" ? named(x.prompt, fullOf(s)) : x.prompt), _before: p.prompt ?? "" }));
  };
  /** What the model will read: characters, names and explanations in place. */
  const showWords = async (s: Shot) => { await flush(); await core.req<{ prompt: string }>("POST", `/api/projects/${encodeURIComponent(pid)}/shots/${s.id}/words`, { route: ridRef.current }).then((r) => setText({ title: t("mat.explain.title"), body: r.prompt })).catch(fail); };
  /** Who is in the pictures and in the clip; with several people that is all the prompt needs, so `write` puts it together right away. */
  const seePeople = (s: Shot, p: Params, write = false) => {
    if (!clipOf(p) || !p.role_image) return say(t("ai.needSwap"));
    const images = [p.role_image, ...(p.swap_people ?? []).map((x: Params) => x.image)].filter(Boolean);
    void askWriter(s, "people", { images, guide_video: clipOf(p) }, (x) => peoplePatch(p, x as Parameters<typeof peoplePatch>[1]), (x) => {
      if (write) void core.req<{ prompt: string }>("POST", "/api/swap/template", { ...p, ...peoplePatch(p, x as Parameters<typeof peoplePatch>[1]) }).then((r) => edit(s.id, { custom_prompt: r.prompt })).catch(fail);
      return t("sw.people.seen", { n: x.new.length, m: x.old.length });
    });
  };
  const lookAtClip = (p: Params) => core.req<{ clip: [number, number]; segs: Seg[] }>("POST", `/api/projects/${encodeURIComponent(pid)}/swap/look`, Object.fromEntries(Object.entries(p).filter(([k]) => !k.startsWith("_"))));
  const watchSwap = (s: Shot, p: Params) => {
    const clip = clipOf(p);
    if (!clip || !p.role_image) return say(t("ai.needSwap"));
    if (p.swap_people?.length) return seePeople(s, p, true);
    const ask = {
      role_image: p.role_image, guide_video: clip, motion: motionOf(p), motion_clip: p.motion_clip || (motionOf(p) === "depth" && p._mo_alone ? "soon" : ""), grey_only: !p.guide_video, extra_images: p.extra_ref_images, extra_ref_roles: p.extra_ref_roles, prompt_style: p.prompt_style, swap_engine: p._swap_place && p.prompt_style !== "h3_6section" ? "viggle_swap" : p.swap_engine,
      keep_bg: p.keep_bg, keep_audio: p.audio_mode === "auto" || p.audio_mode === "forced", blur_mode: p.blur_mode, swap_scene_note: p.swap_scene_note,
      notes: p.target_desc, role_desc: p.role_desc,
    };
    // each part is watched by itself, from the frames it takes over on: its times count from there
    void askWriter(s, "watch", async () => (await lookAtClip(p)).segs.map((x) => { const start = Math.max(0, x.from - x.ctx / FPS); return { ...ask, extra_ref_roles: rolesIn(p.extra_ref_roles ?? [], x), start, seconds: Number((x.to - start).toFixed(3)) }; }), (x) => ({ custom_prompt: x.prompt, char_type: x.meta.char_type, is_turnaround: x.meta.is_turnaround, target_desc: x.meta.target_desc || p.target_desc }));
  };
  const describe = (s: Shot, p: Params, what: "role" | "target") => {
    const role = what === "role";
    if (!(role ? p.role_image : p.guide_video)) return say(t(role ? "ai.needRole" : "ai.needGuide"));
    void askWriter(s, "describe", role ? { role_image: p.role_image, ...(motionOf(p) === "swap" ? { only: "face" } : {}) } : { guide_video: p.guide_video },
      (x) => (role ? { role_desc: x.role_desc, char_type: x.char_type, is_turnaround: x.is_turnaround } : { target_desc: x.target_desc, _shot_note: x.shot_note }), (x) => (role ? x.crop_warning : x.shot_note));
  };
  /** The clothes for a swap by blurring: those of the picture, or those of the clip, once for every shot of it, so its parts all say the same. */
  const readWear = (s: Shot, p: Params) => {
    if ((p.swap_scope || "outfit") === "outfit") {
      if (!p.role_image) return say(t("ai.needRole"));
      return void askWriter(s, "describe", { role_image: p.role_image, only: "wear" }, (x) => ({ swap_wear: x.wear }));
    }
    if (!p.guide_video) return say(t("ai.needGuide"));
    let shots: Seg[][] = [];
    void askWriter(s, "describe", async () => {
      shots = byShot((await lookAtClip(p)).segs);
      return shots.map((x) => ({ guide_video: p.guide_video, only: "wear", start: x[0].from, seconds: Number((x[x.length - 1].to - x[0].from).toFixed(3)) }));
    }, (_, all) => ({ swap_wear: shots.flatMap((x, i) => x.map((_y, j) => (j ? "" : String(all[i]?.wear ?? "")))).join(SEP).replace(/(\n\|\|\n)+$/, "") }));
  };
  const polishSwap = (s: Shot, p: Params) => {
    const editing = p.swap_engine === "viggle_edit" && (!p._swap_place || p.prompt_style === "h3_6section"), text = String(p.custom_prompt || (editing ? "" : p.role_desc) || "").trim();
    if (!text) return say(t(editing ? "sw.polish.need.edit" : "sw.polish.need"));
    const extras = (p.extra_ref_images ?? []).filter(Boolean).length;
    const texts = beats(text).filter((x) => x.trim());
    void askWriter(s, "polish", async () => texts.map((raw_text) => ({
      mode: editing ? "viggle_edit" : "swap", raw_text, target_desc: p.target_desc, char_type: p.char_type, prompt_style: p.prompt_style, is_turnaround: p.is_turnaround, keep_bg: p.keep_bg, blur_mode: p.blur_mode,
      extra_ref_count: extras, extra_ref_roles: Array.from({ length: extras }, (_, i) => String(p.extra_ref_roles?.[i] || "other")),
      swap_scene_note: [p.swap_scene_note, p.swap_people?.length && `Several people are replaced, keep every pair: ${[{ who: p.target_desc, desc: p.role_desc, picture: 1 }, ...swapPeople(p)].map((x) => `"${x.who || "main person"}" in <Video 1> becomes ${x.desc || "the character"} from <Picture ${x.picture}>`).join("; ")}.`].filter(Boolean).join(" "),
    })), (x) => ({ custom_prompt: x.prompt }));
  };
  const findCuts = (s: Shot, p: Params) => {
    if (!p.guide_video) return say(t("ai.needGuide"));
    const text = (r: Params) => (r.cuts.length ? t("sw.cuts.n", { n: r.cuts.length, at: r.cuts.map((c: number) => `${c}s`).join(", "), m: r.segments.length }) : t("sw.cuts.none", { s: Number(r.duration).toFixed(1) }));
    void askWriter(s, "cuts", { file: p.guide_video }, (r) => ({ _shot_note: text(r) }), text);
  };
  /** New material for the swap form; it is looked at right away when the settings say so and there is a model to ask. */
  const putSwap = (s: Shot, p: Params, what: "role_image" | "guide_video", file: string) => {
    const patch = { [what]: file, ...(what === "guide_video" ? { _shot_note: "", ...(file !== p.guide_video ? { ...newClip(p), ...(p.guide_video && p.motion_video ? { motion_video: "", motion_clip: "", motion_colors: [], _motion_files: {} } : {}) } : {}) } : {}) };
    edit(s.id, patch);
    if (!file || (p.swap_engine === "viggle_edit" && !p._swap_place)) return;
    void core.req<{ llm_auto_analyze: boolean; llm_services: { base: string }[] }>("GET", "/api/settings").then((x) => { if (x.llm_auto_analyze && x.llm_services.some((y) => y.base)) describe(s, { ...p, ...patch }, what === "role_image" ? "role" : "target"); }).catch(() => {});
  };

  const selected = shot;
  /** `as`: turns the new shot into one of its kinds. like: whose settings it takes, if not the selected one's. quiet: what is selected stays. */
  const newShot = async (scene?: string, as?: (p: Params) => Params, place: Record<string, unknown> = {}, more: { like?: Shot; quiet?: boolean } = {}) => {
    const shot = more.like ?? selected;
    await flush();
    const n = Object.keys(project?.shots ?? {}).length + 1;
    // a new shot starts from the settings in use: same model, size and sampling; empty content
    const now = shot ? paramsOf(shot) : {}, gen = isSwap(now) ? { ...now, ...toKind(now, "gen") } : now, from = now._floor?.file && now.control_media === now._floor.file ? Object.fromEntries(Object.entries(gen).filter(([k]) => !k.startsWith("controlnet"))) : gen;      // a depth video steers its own shot only
    const keep = shot ? Object.fromEntries(Object.entries(from).filter(([k, v]) => !CONTENT.has(k) && JSON.stringify(v) !== JSON.stringify(defaults?.video[k]) && !(from._shared && k in sharedOf(project!, shot.scene).params && !(from._own ?? []).includes(k)))) : { _shared: true };
    const at = scene ?? route?.scene, on = !as && project?.defaults?.join && route && route.scene === at && route.ids.length ? { join: { head: project.defaults.join } } : {};
    const last = !as && project?.defaults?.keep_refs && route?.scene === at ? project.shots[route?.ids[route.ids.length - 1] ?? ""] : undefined, refs = last ? materialOf(paramsOf(last)) : {};
    const id = await op("add_shot", { name: t("shot.default", { n }), params: as ? { ...keep, ...as({ ...defaults?.video, _mode: "auto", ...keep }) } : { ...keep, ...refs, _mode: "gen" }, ...(scene ? { scene } : {}), ...on, ...place });
    if (typeof id === "string" && !more.quiet) selectShot(id);
    return typeof id === "string" ? id : undefined;
  };

  // ---- what the monitor shows ------------------------------------------------------------------------
  const take = shot ? shot.takes.find((k) => k.id === peek) ?? currentTake(shot) : null;
  const viewOf = useCallback((s: Shot, k: Take): View => ({ shot: s.id,
    url: fileUrl(core, project!, k.file), file: k.file, caption: `${s.name} · #${k.no}`, trim: k.trim, canTrim: true, info: [k.size, stageName(t, k), madeWith(t, k), k.seed].filter((x) => x !== "").join(" · "),
  }), [core, project, t]);
  const drop = async (files: File[]) => (await uploadFiles(files))[0]?.file ?? "";
  const picForm = useRef<Params>({});                                  // the picture form's settings
  /** Characters found in a script join the project; `make`: their pictures and voices are queued as well. */
  const bringIn = async (people: NewPerson[], make: boolean, look: string) => {
    let n = 0, need = "";
    for (const p of people) {
      const id = await op("add_character", p.kind ? { kind: p.kind, name: p.name, desc: p.desc, head: p.head, style: p.style || look } : { name: p.name, desc: p.desc, head: p.head, style: p.style || look, voice_say: p.voice, line: p.line });
      if (!id || !make) continue;
      const go = (body: Params) => core.req<Job[]>("POST", `/api/projects/${encodeURIComponent(pid)}/characters/${id}/make`, body).then((js) => { n += js.length; });
      if (picForm.current.checkpoint) await go({ views: p.kind === "place" ? ["wide"] : p.kind ? ["angles"] : ["four"], image: picForm.current }).catch(fail); else need = t("char.need.image");
      if (p.voice && p.line) await go({ voice: true }).catch(fail);
    }
    if (need) say(t("need.title", { x: need })); else if (n) say(t("char.making", { n, c: people.map((p) => p.name).join("、") }));
  };
  const openLibrary = () => void core.req<{ id: string; title: string; text: string; kind: string }[]>("GET", "/api/prompts").then((x) => setLibrary(x.filter((y) => y.kind !== "look"))).catch(fail);
  const pics = usePictures({ core, pid, jobs, project, models, recipes, setRecipes, defaults: defaults?.image, sizes: defaults?.image_sizes ?? {}, shown: asset, show: (a) => { if (space !== "image") return; clearFilm.current(); setAsset(a); setMode("single"); }, enter: () => setSpace("image"),
    upload, pick, drop, library: openLibrary, setAsk, setText, setCover: (song, file) => setCover(song, file), setFilmCover: (r, file) => setFilmCover(r, file), say, fail });
  picForm.current = pics.p;
  const story = useStory({ drawCover: (prompt, size, film, on) => { pics.set({ prompt, ...(size ? { aspect: nearAspect(size) } : {}), image_submode: "standard", ref_images: on ? [on] : [], ...(on ? { snapback: "off" } : {}), _song: "", _film: film, _before: pics.p.prompt ?? "" }); pics.setEdit(false); setSpace("image"); }, picture: { p: pics.p, set: pics.set, recipes: recipes.filter((r) => r.kind === "image") }, core, pid, recipes: recipes.filter((r) => r.kind !== "image"), models, raw, project, jobs, shot, take, mon, op, flush, full: fullOf, selectShot, render, onRenderError, say, fail, setAsk, pick, drop, reload, bringIn });
  clearFilm.current = () => story.setFilm(null);
  const menuOf = useRef<(a: Asset) => MenuItem[]>(() => []);
  const sounds = useSounds({ core, pid, project, jobs, shown: asset, show: (a) => { if (space === "sound") setAsset(a); }, enter: () => setSpace("sound"), pick, drop, op, openMenu: setMenu, menuOf: (a) => menuOf.current(a), drawCover: pics.forSong, makeFilm: (a) => films.fromSound(a), say, fail });
  const songs = (project?.assets ?? []).filter(isSong).sort((a, b) => (b.created ?? 0) - (a.created ?? 0));
  const setFilmCover = (r: Route, file: string) => void op("update_route", { id: r.id, publish: { picture: file } }).then((x) => x !== null && say(t("cover.done", { n: routeLabel(project!, r) })));
  const setCover = (song: Asset, file: string) => void op("update_asset", { id: song.id, cover: file }).then((r) => r !== null && say(t("cover.done", { n: song.name })));
  const recipeTools = (p: Params, set: (patch: Params) => void) => ({
    setRecipes, say,
    saveRecipe: () => setAsk({ title: t("recipe.saveName"), initial: p._recipe ?? "", onDone: (name) => void core.req<RecipeRow[]>("POST", "/api/recipes/fields", { name, params: p }).then((r) => { setRecipes(r); set({ _recipe: name }); }).catch(fail) }),
    renameRecipe: (name: string) => setAsk({ title: t("recipe.rename"), initial: name, onDone: (to) => void core.req<RecipeRow[]>("PUT", `/api/recipes/${encodeURIComponent(name)}`, { name: to }).then((r) => { setRecipes(r); if (r.some((y) => y.name === to)) set({ _recipe: to }); }).catch(fail) }),
    deleteRecipe: async (name: string) => await sure(t("ui.deleteAsk", { n: name })) && void core.req<RecipeRow[]>("DELETE", `/api/recipes/${encodeURIComponent(name)}`).then((r) => { setRecipes(r); set({ _recipe: "" }); }).catch(fail),
  });
  const filmMenu = useRef<(s: Shot, k: Take | null) => MenuItem[]>(() => []);
  const films = useFilms({ enter: () => setSpace("film"), core, pid, raw, jobs, models, recipes, defaults: defaults?.video, image: pics.p, pick, drop, op, recipeTools, voices: sounds.voices, loadVoices: sounds.loadVoices, openMenu: setMenu, say, fail, shotMenu: (s, k) => filmMenu.current(s, k),
    openShot: (f, id) => { setSpace("create"); void story.pickRoute(f.route).then(() => { if (id) selectShot(id); else void story.play(); }); },
    render: (s, route) => void core.req<Job>("POST", `/api/projects/${encodeURIComponent(pid)}/shots/${s.id}/render`, { stage: "draft", route, confirmed: true }).then((j) => say(t("ui.queued", { n: j.title }))).catch((e) => onRenderError(e, () => {}, s.id)) });
  const ups = useUpscale({ core, pid, project, models, defaults: defaults?.upscale, shown: asset, show: (a) => { if (space === "up") { clearFilm.current(); setB(null); setAsset(a); setMode((m) => (m === "multi" ? "single" : m)); } }, enter: () => setSpace("up"),
    importFiles: () => pickFiles("media", true).then(importPaths), uploadFiles, pick, drop, setText, say, fail });
  const stageTake = useRef((_clip: string | string[]) => {});
  const els = useElements({ core, pid, project, jobs, models, shown: asset, show: (a) => { if (space === "take") { clearFilm.current(); setB(null); setAsset(a); setMode("single"); } }, enter: () => setSpace("take"), clear: () => { if (space === "take") { setB(null); setAsset(null); } }, pick, drop, sound: sounds.send,
    give: (as) => { setAsset(null); setSpace("create"); if (shot) { edit(shot.id, as(paramsOf(shot))); setTab("shot"); say(t("el.given", { n: shot.name })); } else void newShot(undefined, (q) => ({ ...q, ...as(q) })); },
    stage: (clip) => { setAsset(null); stageTake.current(clip); }, moves: useMemo(() => movesOf(project, (c) => t(`fl.take.${c}` as never)), [project?.assets, t]),
    menuOf: (a) => menuOf.current(a), openMenu: (e, items, title) => { const r = e.currentTarget.getBoundingClientRect(); setMenu({ x: r.left, y: r.top - 8, items, title }); }, say, fail });
  const sheets = useSheet({ core, pid, project, models, defaults: defaults?.image, pictures: pics.p, on: space === "sheet", shown: asset, show: (a) => { if (space === "sheet") { clearFilm.current(); setB(null); setAsset(a); setMode("single"); } }, enter: () => setSpace("sheet"),
    pick, drop, asCharacter: (file) => setPerson({ refs: [file] }), menuOf: (a) => menuOf.current(a), openMenu: (e, items, title) => { const r = e.currentTarget.getBoundingClientRect(); setMenu({ x: r.left, y: r.top - 8, items, title }); }, setText, say, fail });
  const fromOf = (s: Shot | null | undefined) => { const p = s ? paramsOf(s) : {}, x = p._floor as From | undefined; return x && ((p.ref_items ?? []) as string[]).some((y) => splitRef(y).file === x.file) || (x && p.control_media === x.file) ? x : undefined; };
  const forShot = (s: Shot, c: Character | undefined): ForShot => {
    const q = fullOf(s), m = /^(\d+)x(\d+)$/.exec(q.aspect === "custom" ? String(q.size ?? "") : ""), r = /^(\d+):(\d+)$/.exec(String(q.aspect ?? "")), [w, h] = (m ?? r ?? ["", "16", "9"]).slice(1).map(Number);
    return { id: s.id, name: s.name, seconds: Math.max(1, Math.min(20, Number(q.seconds) || 5)), size: sizeLike(w, h), people: namedIn(q.prompt, project?.characters).filter((y) => !y.kind), side: c && saidSides(q, c)?.[0] };
  };
  const floors = useFloor({ core, pid, project, on: space === "floor", shot, op, reload, enter: () => setSpace("floor"), openMenu: setMenu, say, fail,
    from: (s) => (s ? { own: fromOf(s), head: joinsOf(s.id).held[0], tail: joinsOf(s.id).held[1], before: fromOf(story.shotBefore(s.id)), noNet: ((p) => !/^(|off|none)$/.test(String(p.latent_upscaler ?? "off")) || !!p.extend_clip || windowsOn(p, modeOf(p)))(fullOf(s)) } : { head: 0, tail: 0, noNet: false }),
    placeOf: (s, wish) => namedIn(`${wish}\n${fullOf(s).prompt ?? ""}`, project?.characters).find((c) => c.kind === "place"), forShot: (s, c) => forShot(s, c), route: project?.current_route ?? "",
    jobs, jobText: (j) => jobStep(t, j), nets: ((models as unknown as Record<string, { name: string }[]> | null)?.controlnet ?? []).map((m) => m.name), edit: (c) => setPerson(c), extract: (who) => els.forStage(who), words: (s) => { const p = s ? paramsOf(s) : {}; return (guideOf(p)?.[1] ?? String(p.prompt ?? "")).trim(); }, back: () => { setAsset(null); setSpace("create"); setTab("shot"); },
    give: async (as, how, id, stay, after, name) => {
      const to = id ? project?.shots[id] : undefined, scene = to?.scene ?? route?.scene, before = (s: Shot | undefined, p: Params) => (project && (s || scene) ? sceneRefs(project, s ?? ({ scene } as Shot), p) : []);
      // what the project shares would otherwise win over the shape and the control that go with the guide
      const mine = (p: Params, patch: Params): Params => { const all = p._shared && project && scene ? sharedOf(project, scene).params : {}, keys = Object.keys(patch).filter((k) => k in all && sharable(k, CONTENT)); return keys.length ? { ...patch, _own: [...new Set([...(p._own ?? []), ...keys])] } : patch; };
      if (how !== "new" && !to) { say(t("fl.shotGone")); return undefined; }                 // it was deleted meanwhile; the video is among the media
      if (!stay) { setAsset(null); setSpace("create"); }
      if (to && how === "shot") { edit(to.id, mine(paramsOf(to), as(paramsOf(to), before(to, paramsOf(to))))); if (!stay) { if (to.id !== shotId) selectShot(to.id); setTab("shot"); } await flush(); say(t("fl.given", { n: to.name })); return to.id; }
      const beside = after ? project?.shots[after] : undefined, like = to ?? beside;
      const made = await newShot(like?.scene, (q) => ({ ...q, ...mine(q, as(q, before(undefined, q))) }), to && how === "on" ? { after: to.id, join: { head: 22 } } : beside ? { after: beside.id, ...(name ? { name } : {}) } : {}, { like, quiet: stay });
      if (!stay) setTab("shot"); say(t("fl.givenNew")); return made;
    } });
  stageTake.current = floors.takeIn;
  const staged = useRef("");
  useEffect(() => {
    if (!wanted || wanted.project !== pid || project?.id !== pid || staged.current === wanted.id) return;
    staged.current = wanted.id;
    const tell = (x: Record<string, unknown>) => core.req<{ ok: boolean }>("POST", "/api/stage/answer", { id: wanted.id, ...x }).catch(() => undefined);
    void tell({}).then((r) => (r?.ok ? floors.serve({ ...wanted }).then((x) => tell(x), (e) => tell({ error: e instanceof Error ? e.message : String(e) })) : undefined));          // not when nobody waits for it any more
  }, [wanted, pid, project?.id]);          // eslint-disable-line react-hooks/exhaustive-deps
  const still = space === "image", loud = space === "sound", whole = space === "film", up = space === "up", taking = space === "take", carding = space === "sheet", staging = space === "floor", other = still || loud || whole || up || taking || carding || staging;       // not the shots and their timeline
  const view: View | null = !project ? null : story.filmView && !other ? story.filmView : asset ? { url: fileUrl(core, project, asset.file), file: asset.file, caption: asset.name, info: asset.size } : shot && take && !other ? viewOf(shot, take)
    : taking && els.file ? { url: fileUrl(core, project, els.file), file: els.file, caption: project.assets.find((a) => a.file === els.file)?.name ?? baseName(els.file) }
    : shot && standIn(shot) && !other ? { url: fileUrl(core, project, standIn(shot)), file: standIn(shot), caption: `${shot.name} · ${t(standsAs(shot))}` } : null;
  const at = shot && take ? shot.takes.findIndex((k) => k.id === take.id) : -1;
  const before = shot && !asset && at >= 0 ? shot.takes[at - 1] ?? shot.takes[at + 1] : undefined;      // nothing picked to compare with: the version before
  const from = taking ? els.before(asset) : null, source = from && { ...from, url: fileUrl(core, project!, from.file) };
  const against = b ?? (up ? ups.before(asset) : null) ?? source ?? (before && shot ? viewOf(shot, before) : null);
  const near = useMemo(() => {
    if (!project || !shot) return [];
    const r = project.routes.find((y) => y.id === project.current_route), i = r?.ids.indexOf(shot.id) ?? -1;
    const by = (way: -1 | 1) => { const k = r && i >= 0 ? besideOf(project, r, i, way) : null; return k === null ? undefined : r!.ids[k]; };
    return [by(-1), shot.id, by(1)].flatMap((id, j) => { const s = id ? project.shots[id] : null; const k = j === 1 ? take : currentTake(s); return s && k ? [viewOf(s, k)] : []; });
  }, [project, shot, take, viewOf]);
  const treeJobs = useTreeJobs(jobs, project, project?.routes.find((r) => r.id === project.current_route));
  const running = jobs.find((j) => j.status === "running");
  const previewed = jobs.find((j) => j.status === "running" && j.preview) ?? jobs.reduce<Job | null>((a, j) => (j.preview_steps?.length && j.started > (a?.started ?? 0) ? j : a), null);
  useEffect(() => { if (liveOff === null && jobs.length) setLiveOff(previewed && previewed.status !== "running" ? previewed.id : ""); });   // a start does not open yesterday's preview
  useEffect(() => { if (story.film && previewed && previewed.status !== "running") setLiveOff(previewed.id); }, [story.film]);            // eslint-disable-line react-hooks/exhaustive-deps -- a finished preview does not cover the film
  const live = panels.live !== false && liveOff !== null && previewed && previewed.id !== liveOff && previewed.preview_steps.length ? previewed : null;
  const grab = async () => {
    const blob = await mon.current?.grab();
    if (!blob) return null;
    const name = `${(shot?.name ?? asset?.name ?? "frame").replace(/[\\/:*?"<>|]/g, "_")}_${Math.round((mon.current?.time() ?? 0) * 24)}.png`;
    const [a] = await upload([{ name, blob }], "frame");
    if (a) say(t("mon.grabbed", { n: a.name }));
    return a ?? null;
  };

  // ---- the playhead: one line through the timeline, whichever clip the monitor shows ---------------------
  const onTime = (s: number) => {
    let at = -1;
    if (story.film) at = story.film.from + s * FPS;
    else if (!asset && shot && take) { const c = story.cards.find((x) => x.shot.id === shot.id); if (c) at = c.start + (s * FPS - spanOf(take)[0]) / c.speed; }
    if (at >= 0) { head.current.at = at; head.current.set(at); }
  };
  const seek = (frame: number) => {
    head.current.at = frame; head.current.set(frame);
    const f = story.film;
    if (f && frame >= f.from) return mon.current?.seek((frame - f.from) / FPS);
    const hit = under(story.cards, frame);
    if (!hit) return;
    const k = hit.card.take;
    if (hit.card.shot.id !== shotId || peek || asset) selectShot(hit.card.shot.id);
    if (k && project) mon.current?.seek(hit.time, fileUrl(core, project, k.file));
  };
  const step = (n: number) => {                      // to the next or previous cut
    const cuts = [0, ...story.cards.map((c) => c.start)];
    const now = head.current.at;
    seek(n > 0 ? cuts.find((c) => c > now + 1) ?? now : [...cuts].reverse().find((c) => c < now - 1) ?? 0);
  };
  const openSeam = (id: string) => { selectShot(id); setSeam(id); setTab("seam"); };
  /** A version goes on show with its own text and settings; what it was made from comes along, and so does what was made from it. */
  const pickVersion = async (sid: string, kid: string) => {
    await flush();
    const seen = (p: Project | null) => { const v = p && forRoute(p, ridRef.current), r = v?.routes.find((y) => y.id === ridRef.current); return new Map((r?.ids ?? []).map((id) => [id, currentTake(v!.shots[id])])); };
    const was = seen(raw);
    if (await op("pick_take", { shot: sid, take: kid, route: ridRef.current }) === undefined) return false;
    const now = seen(latest.current), named = (ids: string[]) => ids.map((id) => latest.current!.shots[id].name).join("、");
    selectShot(sid);
    const along = [...now].filter(([id, k]) => id !== sid && k && k.id !== was.get(id)?.id).map(([id]) => id), gone = [...now].filter(([id, k]) => id !== sid && !k && was.get(id)).map(([id]) => id);
    if (along.length || gone.length) say([along.length ? t("tree.along", { x: named(along) }) : "", gone.length ? t("tree.stays", { x: named(gone) }) : ""].filter(Boolean).join(" "));
    return true;
  };
  const choose = (s: Shot, k: Take) => void pickVersion(s.id, k.id);
  /** The same shot once more, held at both ends as this version is; its text is there to be changed first. */
  const again2 = async (s: Shot, k: Take) => {
    if (currentTake(project?.shots[s.id])?.id !== k.id && !await pickVersion(s.id, k.id)) return;
    await flush();
    await story.regen(s, k);
    setTab("shot");
    setTimeout(() => {
      if (!document.querySelector(".insp textarea")) [...document.querySelectorAll<HTMLElement>(".insp summary")][1]?.click();          // the part with the text is folded
      setTimeout(() => document.querySelector<HTMLTextAreaElement>(".insp textarea")?.focus(), 60);
    }, 60);
  };
  const renameShot = (s: Shot) => setAsk({ title: t("act.renameShot"), initial: s.name, onDone: (name) => void op("update_shot", { id: s.id, name }) });

  // ---- menus ------------------------------------------------------------------------------------------
  /** Material given from a menu also brings up the mode that takes it. */
  const modeFor = (patch: Params): Params => {
    return "dub_video" in patch ? toKind(paramsOf(shot!), "dub") : "canvas_path" in patch ? toKind(paramsOf(shot!), "edit", "inpaint") : {};
  };
  /** A file from a menu goes into its box, with a name to be called by. */
  const giveFile = (file: string, use: string) => {
    if (!shot) return;
    if (use === "lock" && kindOf(paramsOf(shot)) === "edit" && !isSwap(paramsOf(shot))) { edit(shot.id, { audio_mode: "custom_file", audio_file: file, audio_start: 0 }); return setTab("shot"); }      // an edited clip takes a sound as it is
    const p = paramsOf(shot), kind = toKind(p, "gen"), q = { ...p, ...kind }, x = addCard(q, file, use, { shared: sceneRefs(project!, shot, p) }), all = { ...q, ...x };
    const word = t(`mat.word.${fileKind(file)}` as Key);
    edit(shot.id, { ...kind, ...x, ...(saidOf(all, file).name ? {} : sayOf(all, file, { name: freeName(all, word, project!.characters) })) });
    setTab("shot");
  };
  const use = (patch: Params) => { if (shot) { edit(shot.id, { ...modeFor(patch), ...patch }); setTab("shot"); } };
  const useAs = (file: string): MenuItem[] => {
    const kind = fileKind(file);
    const need = shot ? undefined : t("ins.pickShot");
    if (kind === "audio") return [{ label: t("act.toDrive"), disabled: need, on: () => giveFile(file, "lock") }, { label: t("act.toRef"), disabled: need, on: () => giveFile(file, "ref") }];
    const ref: MenuItem = { label: t("act.toRef"), disabled: need, on: () => giveFile(file, "ref") };
    const canvas: MenuItem = { label: t("act.toCanvas"), disabled: need, on: () => use({ canvas_path: file }) };
    return kind === "image"
      ? [{ label: t("act.toFirst"), disabled: need, on: () => giveFile(file, "first") }, { label: t("act.toLast"), disabled: need, on: () => giveFile(file, "last") }, ref, canvas, { label: t("act.toRole"), disabled: need, on: () => use({ video_submode: "swap", role_image: file }) }]
      : [{ label: t("act.toExtend"), disabled: need, on: () => giveFile(file, "extend") }, { label: t("act.toDub"), disabled: need, on: () => use({ dub_video: file }) }, ref, canvas, { label: t("act.toGuide"), disabled: need, on: () => use({ video_submode: "swap", guide_video: file }) }];
  };
  const saveAs = async (file: string) => {
    try {
      const dst = await pickSavePath(baseName(file));
      const a = project!.assets.find((x) => x.file === file), cover = a?.kind === "audio" && a.cover ? { cover: absPath(project!, a.cover), title: a.name } : {};
      if (!dst) return;
      const r = await core.req<{ cover: boolean }>("POST", "/api/export", { src: absPath(project!, file), dst, ...cover });
      say(t("act.saved", { p: dst }) + ("cover" in cover && !r.cover ? ` · ${t("cover.noRoom")}` : ""));
    } catch (e) { fail(e); }
  };
  const fileItems = (file: string): MenuItem[] => [
    { label: t("act.export2"), on: () => void saveAs(file) },
    { label: t("act.reveal2"), on: () => void reveal(absPath(project!, file).replace(/\//g, "\\")).catch(fail) },
  ];
  const exportCompare = async (layout: string) => {
    if (!view || !against) return;
    try {
      const still = fileKind(view.file) === "image";
      const dst = await pickSavePath(`${view.caption}_vs_${against.caption}.${still ? "png" : "mp4"}`.replace(/[\\/:*?"<>|#]/g, "_"));
      if (dst) { await core.req("POST", "/api/compare", { a: absPath(project!, view.file), b: absPath(project!, against.file), layout, dst }); say(t("act.saved", { p: dst })); }
    } catch (e) { fail(e); }
  };
  const compareWith = (v: View) => { setB(v); setMode("compare"); };
  const takeMenu = (s: Shot, k: Take): MenuItem[] => [
    { label: t("act.activate"), disabled: currentTake(s)?.id === k.id ? t("act.isActive") : undefined, help: t("act.activateHelp"), on: () => choose(s, k) },
    { label: t("act.again"), help: t("act.againHelp"), on: () => void again(s, k) },
    ...(!s.clip && k.kind === "video" && story.route?.ids.includes(s.id) ? [{ label: t("tree.regen"), help: t("tree.regen.h"), on: () => void again2(s, k) }] as MenuItem[] : []),
    ...(k.kind === "image" ? [...pics.items(k.file), "-"] as MenuItem[] : []),
    ...(k.segs_of ? [{ label: t("parts.next"), help: t("parts.next.h"), on: () => void nextPart(s, k, false) }, { label: t("parts.rest"), help: t("parts.rest.h"), on: () => void nextPart(s, k, true) }] as MenuItem[] : []),
    ...((k.segs?.length ?? 0) > 0 ? [{ label: t("sw.redo.menu"), help: t("sw.redo.menu.h"), on: () => { selectShot(s.id); setPeek(k.id); setRedoing({ shot: s, take: k }); } }] as MenuItem[] : []),
    ...(k.half ? [{ label: t("half.go"), help: t("half.go.h"), on: () => void goOn(s, k) }, { label: t("half.over"), help: t("half.over.h"), on: () => goOver(s, k) }] : []),
    ...(k.kind === "video" ? [{ label: t("act.finish2"), help: t("act.finishHelp"), on: () => void finish(s, k) }, { label: t("act.upscale2"), on: () => setUpscale({ shot: s, take: k, p: { ...defaults?.upscale } }) }, { label: t("up.toPage"), on: () => ups.send([k.file]) }, { label: t("el.menu"), help: t("el.menu.h"), on: () => els.send(k.file) },
      { label: t("act.face"), help: t("act.face.h"), on: () => { const { width: _w, height: _h, source_clip: _s, upscale: _u, ...rest } = k.params; selectShot(s.id); setTab("shot"); edit(s.id, { ...rest, ...toKind({ ...rest, video_submode: "standard", _mode: "standard" }, "edit", "inpaint"), audio_mode: "auto", canvas_path: k.file, mask_path: "", facefix: true, ...PLAIN }); setMissing(["mask_path"]); } }, ...story.redoItems(s, k), "-", ...story.frameMenu(s, k)] as MenuItem[] : []),
    "-",
    { label: t("act.compareB"), on: () => compareWith(viewOf(s, k)) },
    ...(k.source ? [{ label: t("act.compareSource"), on: () => { selectShot(s.id); setPeek(k.id); compareWith({ url: fileUrl(core, project!, k.source!), file: k.source!, caption: s.name }); } }] : []),
    { label: project?.stars.includes(k.id) ? t("act.unstar") : t("act.star"), on: () => void op("star", { take: k.id, on: !project?.stars.includes(k.id) }) },
    { label: t("act.toAssets"), on: () => void importPaths([absPath(project!, k.file)]).catch(fail) },
    ...useAs(k.file),
    "-",
    { label: t("act.refill"), help: t("act.refillHelp"), on: () => { const { width: _w, height: _h, source_clip: _s, upscale: _u, ...rest } = k.params; selectShot(s.id); setTab("shot"); edit(s.id, ofMode({ ...rest, _mode: "auto" })); } },
    { label: t("act.refillSet"), help: t("act.refillSetH"), on: () => { selectShot(s.id); setTab("shot"); edit(s.id, settingsOf(k.params)); } },
    { label: t("act.command"), disabled: k.command?.length ? undefined : "—", on: () => setText({ title: t("cmd.title"), body: quote(k.command ?? []) }) },
    ...fileItems(k.file),
    "-",
    { label: t("act.deleteTake"), help: t("act.toTrash"), danger: true, on: () => { look(null); void op("delete_take", { shot: s.id, id: k.id }); } },
    ...(story.childCount(k) ? [{ label: t("act.deleteChain", { n: story.childCount(k) }), help: t("act.deleteChain.h"), danger: true, on: () => { look(null); void op("delete_take", { shot: s.id, id: k.id, cascade: true }); } }] : []),
  ];
  const { route } = story;
  const shotMenu = (s: Shot): MenuItem[] => {
    const k = currentTake(s);
    const on = route?.ids.includes(s.id);
    return [
      { label: t("act.draft"), key: "Ctrl+↵", on: () => void render(s, false) }, { label: t("act.final"), key: "Ctrl+Shift+↵", on: () => void render(s, true) },
      { label: t("act.finish2"), help: t("act.finishHelp"), disabled: k?.stage === "draft" && k.kind === "video" ? undefined : t(k ? "menu.disabled.notDraft" : "menu.disabled.noTake"), on: () => k && void finish(s, k) },
      { label: t("act.upscale2"), disabled: k?.kind === "video" ? undefined : t("menu.disabled.noTake"), on: () => k && setUpscale({ shot: s, take: k, p: { ...defaults?.upscale } }) },
      "-", ...(k?.stage === "clip" || s.clip ? [{ label: `${t("clip.recut")}…`, on: () => story.setDialog({ kind: "recut", shot: s }) }] as MenuItem[] : []),
      ...story.boardItems(s), "-", ...story.makeMenu(s), ...(on && route ? ["-", { label: t("film.toHere"), disabled: k ? undefined : t("menu.disabled.noTake"), on: () => story.playTo(s) }, { label: `${t("export.toHere")}…`, on: () => story.setDialog({ kind: "export", first: route.ids[0], last: s.id }) },
        { label: `${t("export.fromHere")}…`, on: () => story.setDialog({ kind: "export", first: s.id, last: route.ids[route.ids.length - 1] }) },
        route.overrides[s.id]?.empty === "off" ? { label: t("tree.takeIn"), on: () => void op("leave_out", { route: route.id, shot: s.id, on: false }) } : { label: t("tree.leaveOut"), help: t("tree.leaveOut.h"), on: () => void op("leave_out", { route: route.id, shot: s.id }) }] as MenuItem[] : []),
      "-",
      { label: t("act.renameShot"), on: () => renameShot(s) },
      { label: t("act.defaults"), help: t("act.defaults.h"), on: async () => {
        const p = paramsOf(s), base: Params = (isSwap(p) ? defaults?.swap : defaults?.video) ?? {};
        if (await sure(t("act.defaults.ask", { n: s.name }))) { selectShot(s.id); edit(s.id, { ...Object.fromEntries(Object.keys(settingsOf(p)).filter((x) => x in base && !["checkpoint", "video_submode", "swap_engine"].includes(x)).map((x) => [x, base[x]])), _recipe: "", _draft: "1" }); }
      } },
      { label: t("act.dupShot"), on: () => void flush().then(() => op("duplicate_shot", { id: s.id })).then((id) => typeof id === "string" && selectShot(id)) },
      on ? { label: t("act.offTimeline"), on: () => story.offTimeline(s) }
        : { label: t("act.onTimeline"), on: () => void op("update_route", { id: route!.id, ids: [...route!.ids, s.id] }) },
      { label: t("act.command"), on: () => void showCommand(s) },
      "-",
      { label: t("act.deleteShot"), help: t("act.toTrash"), danger: true, on: () => { if (s.id === shotId) { pending.current = null; setLocal(null); setShotId(null); } void op("delete_shot", { id: s.id }); } },
    ];
  };
  /** A song and its picture: from the song to the picture page, and from a picture back to a song. */
  const coverItems = (a: Asset): MenuItem[] => {
    if (isSong(a)) return [...films.fromSound(a), { label: `${t("cover.draw")}…`, help: t("cover.draw.h"), on: () => pics.forSong(a) }];
    if (a.kind === "audio") return films.fromSound(a);
    if (a.kind !== "image" || !songs.length) return [];
    const own = songs.find((s) => s.id === a.parent), at = { x: innerWidth / 2 - 130, y: innerHeight / 3 };
    return [...(own ? [{ label: t("cover.setFor", { n: own.name }), on: () => setCover(own, a.file) }] : []),
      ...(own && songs.length === 1 ? [] : [{ label: `${t("cover.set")}…`, on: () => setMenu({ ...at, title: t("cover.pickSong"), items: songs.map((s) => ({ label: s.name, help: `${new Date((s.created ?? 0) * 1000).toLocaleString()} · ${Math.round(s.duration ?? 0)}s`, on: () => setCover(s, a.file) })) }) }])];
  };
  const assetMenu = (a: Asset): MenuItem[] => [
    ...sheets.items(a), ...els.uses(a), ...(a.kind === "image" ? [{ label: t("sheet.menu"), help: t("sheet.menu.h"), on: () => sheets.send(a.file) }] : []), { label: t("el.menu"), help: t("el.menu.h"), on: () => els.send(a.file) }, "-",
    ...(a.kind === "image" && (a.board && raw?.shots[a.board] || shot) ? [{ label: t("board.set", { n: (raw?.shots[a.board ?? ""] ?? shot)!.name }), on: () => void op("set_board", { shot: raw?.shots[a.board ?? ""] ? a.board : shot!.id, file: a.file, route: route?.id }) }] : []),
    ...coverItems(a), ...(a.kind === "image" && route?.ids.length ? [{ label: t("pub.setCover"), help: t("pub.setCover.h", { n: routeLabel(project!, route) }), on: () => setFilmCover(route, a.file) }] : []),
    ...(loud ? [...sounds.items(a), "-" as const] : []), ...(a.params?.sheet ? [] : pics.sourceItems(a)), ...(still ? pics.items(a.file) : useAs(a.file)), "-", ...(still ? (shot ? useAs(a.file) : []) : pics.items(a.file)), "-", ...(loud ? [] : sounds.items(a)), ...(a.kind === "audio" ? [{ label: t("snd.toTrack"), on: () => story.dropFile(a.file, "audio", { track: a.label === "speech" ? "dialogue" : "music", frame: Math.round(head.current.at), index: -1 }) }] : []), "-",
    ...(a.kind === "audio" ? [] : [{ label: t("act.upscale2"), on: () => setUpscale({ asset: a, p: { ...defaults?.upscale } }) }, { label: t("up.toPage"), on: () => ups.send([a.file]) }, ...(a.kind === "video" && !wasInterpolated(a) ? [{ label: t("up.goOn"), on: () => ups.goOn(a) }] : []), { label: t("act.compareB"), on: () => compareWith({ url: fileUrl(core, project!, a.file), file: a.file, caption: a.name }) }]),
    ...(a.kind === "image" ? [{ label: t("char.fromPicture"), on: () => setPerson({ refs: [a.file] }) }] : []), { label: `${t("refmod.make")}…`, on: () => setRefmod({ refs: [a.file], concept: a.kind === "video" ? "motion" : a.kind === "audio" ? "audio" : "character" }) }, "-",
    { label: t("act.renameShot"), on: () => setAsk({ title: t("act.renameShot"), initial: a.name, onDone: (name) => void op("update_asset", { id: a.id, name }) }) },
    ...fileItems(a.file), "-",
    { label: t("act.deleteAsset"), help: t("act.toTrash"), danger: true, on: () => { setAsset(null); void op("delete_asset", { id: a.id }); } },
  ];
  menuOf.current = assetMenu;
  filmMenu.current = (s, k) => [...shotMenu(s), ...(k ? ["-" as const, ...takeMenu(s, k)] : [])];
  const makeRefmod = (c: Character) => setRefmod({ character: c.id, refs: mainOf(c), name: c.name, desc: c.desc, concept: c.kind === "place" ? "scene" : c.kind ? "object" : "character" });
  const characterMenu = (c: Character): MenuItem[] => [
    { label: t("char.edit"), on: () => setPerson(c) },
    { label: `${t("refmod.make")}…`, disabled: c.refs.length ? undefined : t("char.noRefs"), on: () => makeRefmod(c) },
    { label: t(c.shelf ? "char.shelveAgain" : "char.shelve"), help: t("char.shelve.h"), on: () => void core.req("POST", `/api/projects/${encodeURIComponent(pid)}/characters/${c.id}/shelve`, {}).then(() => { say(t("char.shelved", { n: c.name })); return reload(); }).catch(fail) },
    ...(c.shelf ? [{ label: t("char.update"), help: t("char.update.h"), on: () => void core.req("POST", `/api/projects/${encodeURIComponent(pid)}/characters/take`, { id: c.shelf }).then(reload).catch(fail) }] : []),
    "-", { label: t("char.delete"), danger: true, on: () => void op("delete_character", { id: c.id }) },
  ];
  const monitorMenu: MenuItem[] = [
    ...(still && !asset ? [{ label: t("img.pickPicture"), disabled: "—" }] : []),
    { label: t("mon.grab"), key: "F", disabled: view ? undefined : t("mon.empty"), on: () => void grab() },
    { label: `${t("mon.grab")} → ${t("f.first_frame")}`, disabled: shot && view ? undefined : t("ins.pickShot"), on: () => void grab().then((a) => a && use({ first_frame: a.file })) },
    { label: `${t("mon.grab")} → ${t("f.last_frame")}`, disabled: shot && view ? undefined : t("ins.pickShot"), on: () => void grab().then((a) => a && use({ last_frame: a.file })) },
    { label: `${t("mon.grab")} → ${t("f.mid_frame")}`, disabled: shot && view ? undefined : t("ins.pickShot"), on: () => { const at = Number((mon.current?.time() ?? 0).toFixed(2)); void grab().then((a) => a && shot && use({ mid_frames: [...(fullOf(shot).mid_frames ?? []), { file: a.file, at }] })); } },
    { label: t("note.add"), key: "N", disabled: take && !still ? undefined : t("menu.disabled.noTake"), on: () => story.note() },
    "-", ...(shot && take && !asset && !story.film && !still ? takeMenu(shot, take) : asset ? assetMenu(asset) : []),
  ];
  const emptyTrash = async () => {
    const path = `/api/projects/${encodeURIComponent(pid)}/trash`, room = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.ceil(n / 1e6)} MB`);
    try {
      const { bytes } = await core.req<{ bytes: number }>("GET", path);
      if (!(await sure(t("left.emptyTrash.ask", { n: room(bytes) })))) return;
      await flush();
      const r = await core.req<{ bytes: number }>("DELETE", path);
      say(t("left.emptyTrash.done", { n: room(r.bytes) }));
      await reload();
    } catch (e) { fail(e); }
  };
  const zip = async (which: string) => {
    try {
      const dst = await pickSavePath(`${project?.name ?? "project"}.zip`);
      if (dst) { say(t("proj.zipping")); await core.req("POST", `/api/projects/${encodeURIComponent(pid)}/export-zip`, { dst, mode: which }); say(t("proj.zipDone", { p: dst })); }
    } catch (e) { fail(e); }
  };
  const newProject = async (name: string, place: string, library: string) => {
    try {
      const r = await core.req<Project>("POST", "/api/projects", { name, place, library });
      setSetup({ at: "params", isNew: true, made: r.id });
      openProject(r.id);
      await reloadList();
    } catch (e) { fail(e); }
  };
  /** The list of material follows what lies in the user's folder: when the project is opened, and when asked. */
  const scanLibrary = async (told: boolean) => {
    try {
      const r = await core.req<{ added: number; gone: number; total: number } & LibInfo>("POST", `/api/projects/${encodeURIComponent(pid)}/library/scan`);
      await reload();
      setLibInfo({ folders: r.folders, made: r.made });
      if (told) say(t("ps.lib.scanned", { n: r.total, a: r.added, b: r.gone }));
    } catch (e) { fail(e); }
  };
  const [libInfo, setLibInfo] = useState<LibInfo>({ folders: [], made: {} });
  /** Folders and moves go to the disk; what uses the files follows. */
  const onDisk = async (what: "folder" | "move", body: Params) => {
    try { await flush(); await core.req("POST", `/api/projects/${encodeURIComponent(pid)}/library/${what}`, body); } catch (e) { fail(e); }
    await scanLibrary(false);
  };
  const libTools: LibTools = {
    info: libInfo, make: (path) => void onDisk("folder", { path }), moveFolder: (path, to) => void onDisk("folder", { path, to }), removeFolder: (path) => void onDisk("folder", { path, remove: true }), move: (ids, folder) => void onDisk("move", { ids, folder }),
    reveal: (folder) => void reveal(absPath(project!, `media/${folder}`).replace(/[\\/]+/g, "\\").replace(/\\$/, "")).catch(fail), scan: () => void scanLibrary(true), ask: (title, initial, onDone) => setAsk({ title, initial, onDone }),
    trash: (ids) => void (async () => { setAsset(null); for (const id of ids) await op("delete_asset", { id }); })(),
  };
  const lib = raw ? `${raw.id}|${raw.library ?? ""}` : "";
  useEffect(() => { if (lib) void scanLibrary(false); }, [lib]);          // eslint-disable-line react-hooks/exhaustive-deps
  const [past, setPast] = useState(false);
  const projectMenu: MenuItem[] = [
    { label: t("proj.new"), help: t("proj.newHelp"), on: () => setSetup({ at: "files", isNew: true }) },
    { label: `${t("ps.title")}…`, help: t("ps.title.h"), on: () => setSetup({ at: "files", isNew: false }) },
    { label: t("proj.openZip"), on: () => void pickFiles("zip").then(async ([path]) => { if (path) { say(t("proj.unzipping")); const r = await core.req<Project>("POST", "/api/projects/import-zip", { path }); openProject(r.id); await reloadList(); } }).catch(fail) },
    "-", ...list.filter((x) => x.id !== pid).slice(0, 10).map((x) => ({ label: x.name, help: t("ins.shotsN", { a: x.shots, b: x.takes }), on: () => openProject(x.id) })), "-",
    { label: t("proj.rename"), on: () => setAsk({ title: t("proj.name"), initial: project?.name ?? "", onDone: (name) => void op("rename", { name }).then(reloadList) }) },
    { label: `${t("proj.next")}…`, help: t("proj.next.h"), on: () => setAsk({ title: t("proj.next"), initial: nextName(project!.name, (n) => t("proj.episode", { n })), onDone: (name) => void flush().then(() => core.req<Project>("POST", `/api/projects/${encodeURIComponent(pid)}/next`, { name })).then((r) => { openProject(r.id); return reloadList(); }).catch(fail) }) },
    { label: t("proj.copy"), help: t("proj.copyHelp"), on: () => void core.req<Project>("POST", `/api/projects/${encodeURIComponent(pid)}/duplicate`, {}).then((r) => { openProject(r.id); return reloadList(); }).catch(fail) },
    { label: t("proj.zip"), help: t("proj.zipHelp"), on: () => void zip("all") }, { label: t("proj.zipUsed"), on: () => void zip("used") },
    { label: `${t("proj.history")}…`, help: t("proj.history.h"), on: () => setPast(true) },
    { label: t("proj.folder"), on: () => void reveal(`${project?.folder}\\project.json`).catch(fail) },
    { label: t("proj.delete"), help: t("proj.deleteHelp"), danger: true, disabled: pid === "scratch" ? t("proj.keepScratch") : undefined, on: async () => { if (await sure(t("proj.deleteAsk", { n: project?.name ?? "" }))) void core.req("DELETE", `/api/projects/${encodeURIComponent(pid)}`).then(() => { openProject("scratch"); return reloadList(); }).catch(fail); } },
  ];
  const all = Object.values(project?.shots ?? {});
  const each = async (f: (s: Shot) => Promise<void>, which: Shot[]) => { for (const s of which) await f(s); };
  const active = jobs.filter((j) => j.status === "queued" || j.status === "running");
  const cancel = (id: string) => core.req("DELETE", `/api/jobs/${id}`).catch(fail);
  const routeRender: MenuItem[] = [
    { label: t("route.missing"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => route && void story.renderRoute(route, "missing", false) },
    { label: t("route.stale"), help: t("route.stale.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => route && void story.renderRoute(route, "stale", false) },
    { label: `${t("some.title")}…`, help: t("some.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => setSome(true) },
  ];
  const lines = (route?.ids ?? []).some((id) => /<d>/.test(String(raw?.shots[id]?.params.prompt ?? "")));
  routeRender.push({ label: t("voice.first"), help: t("voice.first.h"), disabled: lines ? undefined : t("cannot.no_lines"), on: () => route && void story.voicesFirst(route, true) },
    { label: t("voice.only"), help: t("voice.only.h"), disabled: lines ? undefined : t("cannot.no_lines"), on: () => route && void story.voicesFirst(route, false) });
  const stills = (route?.ids ?? []).filter((id) => raw?.shots[id]?.board).length;
  const boardMenu: MenuItem[] = [
    { label: `${t("board.title")}…`, help: route && raw?.old_stills?.[route.id]?.length ? t("board.old.h", { n: raw.old_stills[route.id].length }) : t("board.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => story.setDialog({ kind: "board" }) },
    ...(stills ? [{ label: t("board.useAll", { n: stills }), help: t("board.use.h"), on: () => route && void op("use_boards", { route: route.id }).then((n) => typeof n === "number" && say(t("board.used", { n }))) }] : [])];
  const scoreItem: MenuItem = { label: `${t("score.title")}…`, help: t("score.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => story.setDialog({ kind: "score" }) };
  const renderMenu: MenuItem[] = [
    ...boardMenu, "-",
    { label: t("act.allDrafts"), help: t("act.allDraftsHelp"), disabled: !all.length ? t("tl.empty") : all.some((s) => !s.takes.length) || (raw?.routes ?? []).some((r) => r.ids.some((x) => raw?.states?.[r.id]?.[x] === "none")) ? undefined : t("act.allDrafts.none"), on: () => void (async () => {
      const seen = new Set<string>();
      for (const r of raw?.routes ?? []) { const ids = r.ids.filter((x) => !seen.has(x) && raw?.states?.[r.id]?.[x] === "none"); ids.forEach((x) => seen.add(x)); if (ids.length) await story.renderRoute(r, "missing", false, ids); }
      await each((s) => render(s, false), all.filter((s) => !s.takes.length && !usersOf(raw!, s.id).length));
    })() },
    ...routeRender,
    { label: t("act.finishAll"), help: t("act.finishAllHelp"), disabled: all.some((s) => currentTake(s)?.stage === "draft" && currentTake(s)?.kind === "video") ? undefined : t("act.finishAll.none"), on: () => void each((s) => finish(s, currentTake(s)!), all.filter((s) => currentTake(s)?.stage === "draft" && currentTake(s)?.kind === "video")) },
    { label: t("act.allFinals"), help: t("act.allFinals.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => route && void story.renderRoute(route, "all", true) },
    "-", scoreItem, { label: `${t("pub.title")}…`, help: t("pub.h"), disabled: route?.ids.length ? undefined : t("tl.empty"), on: () => story.setDialog({ kind: "publish" }) }, { label: `${t("export.title")}…`, disabled: story.cards.some((c) => c.take || standIn(c.shot)) ? undefined : t("menu.disabled.noTake"), on: () => story.setDialog({ kind: "export" }) },
    "-", { label: t("act.cancelAll"), danger: true, disabled: active.length ? undefined : t("queue.empty"), on: () => void core.req("POST", "/api/queue", { clear: "waiting" }).then(() => active.filter((j) => j.status === "running").forEach((j) => void cancel(j.id))).catch(fail) },
  ];
  const toggle = (k: keyof typeof VIEW0) => setPanels((v) => ({ ...v, [k]: !v[k] }));
  const viewMenu: MenuItem[] = [
    { label: `${panels.left ? "✓ " : ""}${t("view.left")}`, key: "Ctrl+B", on: () => toggle("left") }, { label: `${panels.right ? "✓ " : ""}${t("view.right")}`, key: "Ctrl+Alt+B", on: () => toggle("right") },
    { label: `${panels.bottom ? "✓ " : ""}${t("view.bottom")}`, key: "Ctrl+J", on: () => toggle("bottom") }, { label: `${focus ? "✓ " : ""}${t("view.focus")}`, key: "Shift+F", on: () => setFocus(!focus) },
    { label: `${panels.hw ? "✓ " : ""}${t("view.hw")}`, key: "Ctrl+Shift+H", on: () => toggle("hw") },
    { label: `${panels.live !== false ? "✓ " : ""}${t("view.live")}`, on: () => { if (liveOff) { setLiveOff(""); setPanels((v) => ({ ...v, live: true })); } else setPanels((v) => ({ ...v, live: v.live === false })); } }, "-", { label: t("view.reset"), on: () => { setPanels(VIEW0); setFocus(false); } },
  ];
  const history = async (dir: "undo" | "redo") => {
    await flush();
    await floors.flush();
    try { setProject((await core.req<{ project: Project }>("POST", `/api/projects/${encodeURIComponent(pid)}/${dir}`)).project); } catch (e) { fail(e); }
  };

  const floorAt = fromOf(shot), floorOf = floorAt ? (project?.floors ?? []).filter((f) => f.id === floorAt.floor).map((f) => { const c = f.cams.find((y) => y.id === floorAt.cam); return { f, c, old: !!c && !!floorAt.mark && markOf(f, c) !== floorAt.mark }; })[0] : undefined;
  const openBook = () => setBook((b) => (b ? null : { to: pageFor({ space, tab, lower, kind: shot ? kindOf(paramsOf(shot)) : "gen", empty: !Object.keys(raw?.shots ?? {}).length }), n: Date.now() }));

  // ---- keyboard ------------------------------------------------------------------------------------------
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) && (el as HTMLInputElement).type !== "range" && (el as HTMLInputElement).type !== "checkbox";
      const k = e.key.toLowerCase();
      const hit = (f: () => void) => { e.preventDefault(); f(); };
      if (k === "f1") return hit(openBook);
      if (e.ctrlKey && k === "a" && (!typing || el.tagName === "SELECT")) e.preventDefault();            // not the whole window in blue
      if (ask || remind || text || upscale || mask || library || workflow || person || refmod || story.dialogs || sounds.dialogs) return;
      if (e.ctrlKey && k === "enter") return hit(() => { if (staging) floors.hand(shot ? "shot" : "new"); else if (still) void pics.render(); else if (up) void ups.render(); else if (taking) void els.render(); else if (carding) sheets.render(); else if (loud) sounds.render(); else if (whole) films.all(); else if (shot) void render(shot, e.shiftKey); });
      if (e.ctrlKey && e.shiftKey && k === "h") return hit(() => toggle("hw"));
      if (e.ctrlKey && k === "b") return hit(() => toggle(e.altKey ? "right" : "left"));
      if (e.ctrlKey && k === "j") return hit(() => toggle("bottom"));
      if (e.ctrlKey && k === "n") return hit(() => void newShot());
      if (typing || document.querySelector(".modal-back")) return;          // a dialog a form opened itself: its keys are its own
      if (e.ctrlKey && k === "z") return hit(() => void history(e.shiftKey ? "redo" : "undo"));
      if (e.ctrlKey && k === "y") return hit(() => void history("redo"));
      if (staging && !menu && floors.key(e, k)) return e.preventDefault();
      if (e.ctrlKey || e.altKey) return;
      if (e.shiftKey && k === "f") return hit(() => setFocus((f) => !f));
      if (loud && k === " ") return hit(sounds.toggle);
      if (other) {                                              // the rest belongs to shots and the timeline
        if (k === "escape" && !menu) return hit(() => { if (queueOpen) setQueueOpen(false); else if (focus) setFocus(false); else setAsset(null); });
        if ((still || up || taking) && k === "c") setMode((m) => (m === "compare" ? "single" : "compare"));
        if ((up || taking) && k === " ") return hit(() => mon.current?.toggle());
        if ((up || taking) && (k === "arrowleft" || k === "arrowright")) return hit(() => mon.current?.step((k === "arrowleft" ? -1 : 1) * (e.shiftKey ? 24 : 1)));
        if ((up || taking) && k === "f") return hit(() => void grab());
        return;
      }
      if (k === "escape") { if (menu) return; if (tree.full) return setTree({ ...tree, full: false }); if (queueOpen) return setQueueOpen(false); if (focus) return setFocus(false); return selectShot(null); }
      if (k === " ") return hit(() => mon.current?.toggle());
      if (k === "arrowleft" || k === "arrowright") return hit(() => mon.current?.step((k === "arrowleft" ? -1 : 1) * (e.shiftKey ? 24 : 1)));
      if (k === "arrowup" || k === "arrowdown") return hit(() => step(k === "arrowup" ? -1 : 1));
      if (k === "f") return hit(() => void grab());
      if (k === "i" || k === "o") return hit(() => mon.current?.mark(k === "i" ? "in" : "out"));
      if (k === "s") return hit(story.splitHere);
      if (k === "n") return hit(story.note);
      if (k === "c") return setMode((m) => (m === "compare" ? "single" : "compare"));
      if ((k === "[" || k === "]") && shot && take) {
        const i = shot.takes.indexOf(take) + (k === "]" ? 1 : -1);
        if (shot.takes[i]) choose(shot, shot.takes[i]);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!project || !defaults) return <div className="studio"><header className="top"><span className="brand">Tela <b>Forgehub</b></span>{spaces}<span className="grow" />{!connected && <span className="offline">{t("top.offline")}</span>}{topRight}</header></div>;

  const sp = shot ? paramsOf(shot) : null;
  const own: string[] = sp?._own ?? [];
  const scene = project.scenes.find((x) => x.id === (shot?.scene ?? route?.scene)) ?? project.scenes[0], shares = sharedOf(project, scene?.id);
  const sharedParams = Object.fromEntries(Object.entries(shares.params).filter(([k]) => sharable(k, CONTENT)));
  const index = shot && route ? route.ids.indexOf(shot.id) : -1;
  const join = index >= 0 ? story.joins[index] : undefined;
  // model, size and sampling of this shot, as the project's
  const ofShot = () => Object.fromEntries(Object.entries(fullOf(shot!)).filter(([k]) => sharable(k, CONTENT) && k !== "seconds"));
  const setEdit = (patch: Params) => void op("update_card", { route: route?.id, shot: shot?.id, edit: patch });
  /** From a shot to the stage, in the place it names. A place that is only a picture so far gets a plain layout first. */
  const stageIn = async (c: Character) => {
    if (!shot || !sp || !project) return;
    if (floorOf?.f.place === c.id && (floorOf.f.set ?? "") === (setOf(project, c)?.id ?? "")) { floors.open(floorOf.f.id, floorOf.c?.id); return setSpace("floor"); }
    if (!(c.grade === "fine" && (project.sets ?? []).some((s) => s.id === c.set && s.glb)) && !c.layout) return setLaying(c);
    await flush();
    await floors.playIn(c, forShot(shot, c));
  };
  const form: FormApi | null = shot && sp ? {
    places: { stage: (c) => void stageIn(c), edit: (c) => setPerson(c), staged: floorOf?.f.place ? { place: floorOf.f.place, fine: !!floorOf.f.set } : undefined },
    core, project, models, recipes: recipes.filter((r) => r.kind !== "image"), p: sp, missing, pick, pickAll, shared: sceneRefs(project, shot, sp), mode: isSwap(sp) ? "swap" : modeOf(fullOf(shot)), joined: joinsOf(shot.id),
    sharedParts: sharedParts(project, route ?? undefined, shot.id, paramsOf), sharedSound: sp._shared ? shares.audio_file : "",
    // a setting that comes from the scene becomes the shot's own once it is changed here
    set: (patch) => { const mine = Object.keys(patch).filter((k) => sp._shared && k in sharedParams && !own.includes(k)); edit(shot.id, mine.length ? { ...patch, _own: [...own, ...mine] } : patch); },
    own: (k) => (sp._shared && k in sharedParams ? own.includes(k) : null), follow: (k) => edit(shot.id, { _own: own.filter((x) => x !== k) }),
    before: (() => {
      const from = index > 0 && route && !Object.keys(materialOf(sp)).length ? materialOf(paramsOf(project.shots[route.ids[index - 1]])) : {}, n = (from.ref_items?.length ?? 0) + (from.refmods?.length ?? 0) + (from.ref_image ? 1 : 0);
      return n ? { n, use: () => edit(shot.id, { ...from, ...(from.material ? { material: { ...from.material, ...sp.material } } : {}) }) } : undefined;
    })(),
    keepSound: index > 0 && route ? () => { const x = story.soundAfter(project.shots[route.ids[index - 1]]); if (x.audio_file) edit(shot.id, x); else say(t("f.audio_noPrev")); } : undefined,
    extra: <>
      {index >= 0 && route && join && <JoinBox index={index} last={index === route.ids.length - 1} loop={route.loop} join={join} set={(x) => story.setJoin(shot.id, x)} />}
      {raw && usersOf(raw, shot.id).length > 1 && <div className="hint">{t("route.sharedShot", { n: usersOf(raw, shot.id).length })}</div>}
      {(Object.keys(shares.params).length > 0 || shares.ref_items.length > 0 || shares.audio_file) && <label className="chk shared" title={t("scene.isShared")}><input type="checkbox" checked={!!sp._shared} onChange={(e) => { const own: string[] = (sp.ref_items ?? []).filter(Boolean), theirs = sceneRefs(project, shot, { ...sp, _shared: true }), on = e.target.checked; edit(shot.id, { _shared: on, _alone: false, ...(own.length && theirs.length ? { prompt: retag(sp.prompt ?? "", on ? own : [...theirs, ...own], on ? [...theirs, ...own] : own) } : {}) }); }} /> {t("scene.use")}<button type="button" className="ghost tiny" onClick={() => setSetup({ at: "params", isNew: false })}>{t("ps.go")}</button></label>}
    </>,
    drop,
    writing: writing.includes(shot.id), write: () => writePrompt(shot, sp),
    library: openLibrary, words: () => void showWords(shot),
    frame: () => modeOf(sp) === "reframe" ? roughCut(sp).then((x) => x?.prompt ?? "") : Array(windowsOn(sp, modeOf(fullOf(shot))) ? planFor(sp, joinsOf(shot.id).held).spans.length : 1).fill(videoFrame(modeOf(sp), sp, ((sp.ref_items ?? []) as string[]).filter(Boolean).map((r: string) => fileKind(splitRef(r).file)), 17 * Math.max(1, Math.ceil(((Number(sp.seconds) || 5) * FPS - 5) / 17)) + 5)).join(SEP),
    keepPrompt: () => void core.req("POST", "/api/prompts", { text: isSwap(sp) ? sp.custom_prompt : sp.prompt }).then(() => say(t("lib.saved"))).catch(fail),
    face: (src = "") => setFacing(src),
    motion: {
      jobs, job: (kind) => jobs.find((j) => (j.status === "queued" || j.status === "running") && j.meta?.motion_of?.shot === shot.id && j.meta.motion_of.kind === kind)?.id ?? "",
      go: (body) => void flush().then(() => core.req<{ result: Params | null; job: Job | null }>("POST", `/api/projects/${encodeURIComponent(pid)}/face/motion`, { ...body, shot: shot.id, route: ridRef.current })).then((x) => say(x.job ? t("ui.queued", { n: x.job.title }) : t("mo.ready"))).catch(fail),
    },
    shown: take && ["video", "image"].includes(take.kind) ? take.file : "",
    paintMask: () => void (async () => setMask({ src: fileKind(sp.canvas_path) === "image" ? fileUrl(core, project, sp.canvas_path) : await frameOf(fileUrl(core, project, sp.canvas_path)), save: (file) => edit(shot.id, { mask_path: file }) }))().catch(fail),
    reframe: {
      busy: cutting,
      look: () => void roughCut(sp).then((x) => x && setText({ title: t("rf.look"), body: "", rough: { ...x, first: sp.rf_first } })),
      first: () => void core.req<Job>("POST", `/api/projects/${encodeURIComponent(pid)}/reframe/first`, { shot: shot.id, route: ridRef.current, params: sp, image: pics.p }).then((j) => say(t("ui.queued", { n: j.title }))).catch((e) => onRenderError(e, () => {}, shot.id)),
      paint: (i) => void (async () => {
        const list: Params[] = sp.rf_regions ?? [], r = i === null ? null : list[i];
        const src = await frameOf(fileUrl(core, project, sp.rf_src), (Number(sp.rf_start) || 0) + (Number(r?.from) || 0));
        setMask({ src, mask: r ? fileUrl(core, project, r.mask) : undefined, save: (mask) => edit(shot.id, { rf_first: "", rf_regions: r ? list.map((x, j) => (j === i ? { ...x, mask } : x)) : [...list, { mask, from: null, to: null }] }) });
      })().catch(fail),
    },
    swap: {
      watch: () => watchSwap(shot, sp), polish: () => polishSwap(shot, sp), cuts: () => findCuts(shot, sp), describe: (what) => describe(shot, sp, what), wear: () => readWear(shot, sp), people: () => seePeople(shot, sp),
      paint: setPainting, still: jobs.find((j) => (j.status === "queued" || j.status === "running") && j.meta?.keyframe_of?.shot === shot.id && j.meta.keyframe_of.at === 0)?.id ?? "", put: (what, file) => putSwap(shot, sp, what, file),
      template: () => void core.req<{ prompt: string }>("POST", "/api/swap/template", sp).then((r) => edit(shot.id, { custom_prompt: r.prompt })).catch(fail),
      newRefmod: () => setRefmod({ refs: sp.role_image ? [splitRef(sp.role_image).file] : [], concept: "character" }), openModels,
    },
    importWorkflow: () => setWorkflow(true),
    ...recipeTools(sp, (patch) => edit(shot.id, patch)),
  } : null;
  /** The newest render of this shot stopped between its two passes: said where the settings are. */
  const lastJob = shot ? jobs.filter((j) => j.meta?.shot === shot.id).sort((a, b) => b.created - a.created)[0] : undefined;
  const firstKept = lastJob?.status === "failed" && /^kept_(latent|parts):/.test(lastJob.error) ? readable(lastJob.error, t) : "";
  const seamAt = seam && route ? route.ids.indexOf(seam) : -1, seamPrev = seamAt > 0 && route ? besideOf(project, route, seamAt, -1) ?? seamAt - 1 : seamAt - 1;
  const curTab: Tab = !shot ? "project" : tab === "seam" && seamAt < 1 ? "shot" : tab === "cut" && index < 0 ? "shot" : tab;
  const pickTake = (s: Shot, k: Take) => { if (s.id !== shotId) selectShot(s.id); look(k.id); };
  /** A scene has one row of shots; an older project may have several. */
  const sceneLabel = (r: Route) => (project.routes.filter((y) => y.scene === r.scene).length > 1 ? routeLabel(project, r) : project.scenes.find((y) => y.id === r.scene)?.name ?? r.name);
  const noRoute = !route || !route.ids.length;
  const storyTree = route && <StoryTree core={core} project={project} route={route} routes={project.routes.filter((r) => r.scene === route.scene)} sel={shotId} big={tree.big} full={tree.full} jobs={treeJobs}
    setRoute={(id) => void story.pickRoute(id)} onSelect={selectShot} onPick={({ shot: id, take: k }) => void pickVersion(id, k)} onStar={(k, on) => void op("star", { take: k, on })} onRename={renameShot}
    onOpen={({ shot: id, take: k }) => { setTree({ full: false, big: false }); const s = project.shots[id], x = s?.takes.find((y) => y.id === k); if (s && x) pickTake(s, x); }}
    onAdd={() => { const last = project.shots[route.ids[route.ids.length - 1] ?? ""]; void (last ? story.continueAfter(last) : newShot()); }}
    onRegen={(s, k) => void again2(s, k)} onCut={(s, k, at) => void story.goFrom(s, k, at)} onLink={(a, z, how) => void story.link(a, z, how)} onLoop={() => void op("update_route", { id: route.id, loop: !route.loop })}
    onRender={(s, final) => void render(s, final)} setJoin={story.setJoin} onLook={(s, k, at) => { if (!tree.full && !tree.big && s.id === shotId) mon.current?.seek(at, fileUrl(core, project, k.file)); }}
    openMenu={setMenu} takeMenu={takeMenu} shotMenu={shotMenu} gapMenu={story.gapMenu} say={say} setBig={(big) => setTree({ big, full: false })} setFull={(full) => setTree({ ...tree, full })} />;
  const show = { left: panels.left && !focus, right: panels.right && !focus, bottom: panels.bottom && !focus && !other };

  return (
    <div className="studio">
      <header className="top">
        <span className="brand">Tela <b>Forgehub</b></span>
        <DropButton label={project.name} items={projectMenu} openMenu={setMenu} className="proj" />
        {spaces}<span className="grow" />
        {!connected && <span className="offline">{t("top.offline")}</span>}
        <button className="ghost icon" title={`${t("top.undo")} (Ctrl+Z)`} disabled={!project.can_undo && !local} onClick={() => void history("undo")}>↶</button>
        <button className="ghost icon" title={`${t("top.redo")} (Ctrl+Shift+Z)`} disabled={!project.can_redo} onClick={() => void history("redo")}>↷</button>
        <button className="ghost" onClick={() => setGallery(true)}>{t("gal.button")}</button>
        <button className={`ghost ${helper ? "on" : ""}`} onClick={() => setHelper(!helper)}>{t("asst.title")}</button>
        <button className={`ghost ${book ? "on" : ""}`} title={t("man.h")} onClick={openBook}>{t("man.button")}</button>
        <button className="ghost" onMouseDown={(e) => e.stopPropagation()} onClick={() => setQueueOpen(!queueOpen)}>{queue.paused ? "❙❙ " : ""}{t("top.queue")}{active.length ? ` ${active.length} · ${Math.round((running?.progress ?? 0) * 100)}%` : queue.left?.length ? " •" : ""}{failed ? <span className="err"> {t("queue.nFailed", { n: failed })}</span> : null} ▾</button>
        <DropButton label={t("top.render")} items={renderMenu} openMenu={setMenu} />
        <span className="vsep" /><DropButton label={t("top.view")} items={viewMenu} openMenu={setMenu} />{topRight}
      </header>
      <div className="body">
        {!show.left && !focus && <button className="handle l" onClick={() => toggle("left")}>⟩</button>}
        <Group orientation="horizontal" className="hgroup">
          {show.left && <><Panel id="pl" defaultSize="20" minSize="14">
            {staging ? <div className="pane"><PanelHead title={floors.has ? <DropButton label={floors.name} items={floors.list} openMenu={setMenu} className="ghost" /> : <span className="pad">{t("space.floor")}</span>} onCollapse={() => toggle("left")} side="left" /><div className="pbody floor-left">{floors.left}</div></div> : <LeftPanel core={core} project={project} jobs={jobs} modeOf={(s) => { const p = fullOf(s); return isSwap(p) && kindOf(p) === "edit" ? "edit" : modeOf(p); }} shotId={shotId} viewing={peek} onShot={toShot}
              onTake={pickTake} onActivate={choose} onAsset={(a) => { clearFilm.current(); setAsset(a); setMode((m) => (m === "multi" ? "single" : m)); pics.setEdit(false); sheets.setPlan(false); }}
              addMenu={[{ label: `${t("script.title")}…`, on: () => story.setDialog({ kind: "script", after: "" }) }, { label: `${t("clip.title")}…`, on: () => void pick("video").then((f) => f && story.setDialog({ kind: "clip", file: f, index: route?.ids.length ?? 0 })) }]}
              sceneMenu={(sc) => [{ label: t("act.renameShot"), on: () => setAsk({ title: t("left.sceneName"), initial: sc.name, onDone: (name) => void op("update_scene", { id: sc.id, name }) }) },
                "-", { label: t("left.delScene"), help: t("left.delScene.h"), danger: true, disabled: project.scenes.length < 2 ? t("err.lastScene") : undefined, on: async () => { const n = Object.values(project.shots).filter((s) => s.scene === sc.id).length; if (!n || await sure(t("left.delScene.ask", { s: sc.name, n }))) { if (shot?.scene === sc.id) selectShot(null); await op("delete_scene", { id: sc.id }); } } }]}
              onNewShot={(sc) => void newShot(sc)} onNewScene={() => setAsk({ title: t("left.sceneName"), initial: "", onDone: (name) => void op("add_scene", { name }) })}
              onImport={(folder) => void pickFiles("media", true).then((x) => importPaths(x, folder)).catch(fail)} onFiles={(f, folder) => void uploadFiles(f, folder)} lib={libTools} openMenu={setMenu} shotMenu={shotMenu} takeMenu={takeMenu} assetMenu={assetMenu}
              space={space} listenIn={sounds.listenIn} film={films.left} goOn={ups.goOn} taken={els.made} sheets={sheets.results} shown={asset?.id ?? ""} onCharacter={(c) => setPerson(c ?? {})} characterMenu={characterMenu} say={say} fail={fail}
              onRestore={(kind, id) => void op("restore", { kind, id })} onEmptyTrash={() => void emptyTrash()} onCollapse={() => toggle("left")} />}
          </Panel><Separator className="sep v" /></>}
          <Panel id="pm" minSize="30">
            <Group orientation="vertical">
              {!(tree.big && show.bottom && lower === "tree") && <><Panel id="pmon" defaultSize="62" minSize="20">
                {staging ? <div className="center">{floors.forShot && shot && <div className="floor-for"><span className="clip1">{t("pl.for", { n: shot.name })}</span><button className="tiny" onClick={() => { void floors.flush(); setSpace("create"); setTab("shot"); }}>‹ {t("pl.back")}</button></div>}{floors.view || floors.start}</div> : <div className="center">{still && pics.hasEditor && <div className="subbar desk-tabs"><Tabs value={pics.edit ? "edit" : "view"} onChange={(v) => pics.setEdit(v === "edit")} items={[["edit", t("img.editor")], ["view", t("img.result")]]} /></div>}
                {carding && <div className="subbar desk-tabs"><Tabs value={sheets.plan ? "plan" : "view"} onChange={(v) => sheets.setPlan(v === "plan")} items={[["plan", t("sheet.plan")], ["view", t("sheet.result")]]} /></div>}
                {carding && sheets.plan ? sheets.stage : whole ? films.stage : loud || (taking && asset?.kind === "audio") ? sounds.stage : still && pics.edit ? pics.stage : <Monitor ref={mon} view={view} b={against} near={near} mode={mode} setMode={setMode} openMenu={setMenu} menu={monitorMenu} focus={focus} onFocus={() => setFocus(!focus)} onExport={(x) => void exportCompare(x)}
                  onTrim={(x) => (story.filmView && !other ? story.setFilm((f) => f && { ...f, loop: x ?? undefined }) : shot && take && story.setTrim(shot, take, x))} onGrab={() => void grab()} onTime={onTime} pictures={still} two={up || taking || carding} blank={!!fresh && !up && !taking && !carding} start={up ? <div className="empty">{t("up.empty")}</div> : carding ? <div className="empty">{t("sheet.look")}</div> : taking ? <div className="empty">{t("el.start")}</div> : !Object.keys(project.shots).length ? <Begin
                    whole={[["script", () => story.setDialog({ kind: "script", after: "" })], ["film", () => setSpace("film")], ["clip", () => void story.importClip(0)]]}
                    single={[["shot", () => void newShot()], ...([["swap", (q) => toKind(q, "swap")], ["edit", (q) => toKind(q, "edit", "viggle")], ["dub", (q) => toKind(q, "dub")]] as [string, (q: Params) => Params][]).map(([k, as]): Way => [k, () => void newShot(undefined, as)]),
                      ["still", () => setSpace("image")], ["up", () => setSpace("up")]]} />
                    : shot && fresh && !active.some((j) => j.meta?.shot === shot.id) ? <Steps go={[["draft", () => void render(shot, false)], ["final", () => void render(shot, true)]]} steps={waitsFor(fullOf(shot), sceneRefs(project, shot, sp!)).map(({ keys, done }) => {
                      const chosen = fullOf(shot).checkpoint, lost = isAbsent(chosen, models?.checkpoint), none = keys[0] === "checkpoint" && (lost || (!!models && !models.checkpoint?.length));
                      return { done: done && !none, label: none ? t("steps.noModel") : !done && keys[0] === "checkpoint" && !shot.params._recipe ? t("steps.starter") : keys.map((k) => needed(k, shot.id)).join(" / "), on: none ? () => modelLib.open(lost ? chosen : undefined) : () => { setTab("shot"); if (!done) { setMissing([keys[0]]); requestAnimationFrame(() => requestAnimationFrame(() => document.querySelector(".insp .miss, .pane .miss")?.scrollIntoView({ behavior: "smooth", block: "center" }))); } } };
                    })} /> : undefined} />}{up && ups.bar}{taking && els.bar}{carding && sheets.bar}</div>}
              </Panel>{show.bottom && <Separator className="sep h" />}</>}
              {staging && floors.time && !focus && <><Separator className="sep h" /><Panel id="pfl" defaultSize="26" minSize="12">{floors.time}</Panel></>}
              {show.bottom && <Panel id="ptl" defaultSize="38" minSize="14">
                <div className="pane bottom">
                  <PanelHead title={<Tabs value={lower} onChange={setLower} items={[["time", t("tl.title")], ["tree", t("tree.title")]]} />} side="bottom" onCollapse={() => toggle("bottom")}>
                    {lower === "time" && route && <>
                      {project.routes.length > 1 && <DropButton label={sceneLabel(route)} className="ghost tiny" openMenu={setMenu} items={project.routes.filter((r) => r.id !== route.id).map((r) => ({ label: sceneLabel(r), help: t("tree.shots", { n: r.ids.length }), on: () => void story.pickRoute(r.id) }))} />}
                      <button className="ghost tiny" disabled={noRoute || story.making} onClick={() => void story.play()}>▶ {t(story.making ? "film.making" : "film.play")}</button>
                      <button className="ghost tiny" title="S" disabled={!take} onClick={story.splitHere}>{t("act.split")}</button>
                      <DropButton label={t("tl.make")} className="ghost tiny" openMenu={setMenu} items={[...(shot ? story.makeMenu(shot) : [{ label: t("left.newShot"), on: () => void newShot() }, { label: `${t("script.title")}…`, on: () => story.setDialog({ kind: "script", after: "" }) }]), "-", ...boardMenu, "-", ...routeRender]} />
                      <DropButton label={story.findings.length ? <><i className="dot warn" /> {t("chk.n", { n: story.findings.length })}</> : t("chk.title")} className="ghost tiny" openMenu={setMenu} items={story.checkMenu(seek)} />
                      <button className="ghost tiny" disabled={!story.cards.some((c) => c.take || standIn(c.shot))} onClick={() => story.setDialog({ kind: "export" })}>⇩ {t("export.title")}</button></>}
                  </PanelHead>
                  {lower === "time" ? <Timeline film={!!story.film} core={core} project={project} route={route} shotId={shotId} seam={seam} head={head} onShot={selectShot} onSeam={openSeam} onSeek={seek} onOrder={(ids) => void op("update_route", { id: route?.id, ids })}
                    onTrim={(c, a, z) => story.setTrim(c.shot, c.take!, a <= 0 && z >= framesOf(c.take!) ? null : { in: a / FPS, out: z / FPS })} onSounds={story.setSounds} onDropFile={story.dropFile}
                    onDropFiles={(files, at) => void uploadFiles(files).then((made) => made.forEach((a) => story.dropFile(a.file, a.kind, at)))} openMenu={setMenu} shotMenu={shotMenu} gapMenu={story.gapMenu} soundMenu={story.soundMenu}
                    marks={[...story.findings.map((f) => ({ at: story.spot(f, f.a)!, title: `${project.shots[f.shot]?.name} · ${t(`chk.${f.what}` as Key)}`, onOpen: () => seek(Math.ceil(story.spot(f, f.a)!)), menu: story.findingMenu(f) })),
                      ...story.notes.flatMap((n) => { const at = story.spot(n, n.frame); return at === null ? [] : [{ at, note: true, done: n.done, title: n.text || t("note.title"), onOpen: () => story.setDialog({ kind: "note", note: n }) }]; })]} />
                    : !tree.full && storyTree}
                </div>
              </Panel>}
            </Group>
          </Panel>
          {show.right && <><Separator className="sep v" /><Panel id="pr" defaultSize="26" minSize="18">
            {staging ? <div className="pane right">
              <PanelHead title={<Tabs value="floor" onChange={() => {}} items={[["floor", t("fl.settings")]]} />} onCollapse={() => toggle("right")} side="right" />
              <div className="pbody insp floor-form">{floors.form}</div>
              {floors.has && <div className="render-bar">{floors.filming ? <button onClick={floors.stop}>{t("fl.filming", { n: Math.round((floors.filming.n / floors.filming.all) * 100) })}</button> : <>{shot && <button title={t("fl.handNew.h")} onClick={() => floors.hand("new")}>{t("fl.handNew")}</button>}{floors.cams > 1 && <button title={t("fl.handAll.h")} onClick={floors.handAll}>{t("fl.handAll", { n: floors.cams })}</button>}{floors.goesOn && <button title={t("fl.handOn.h")} onClick={() => floors.hand("on")}>{t("fl.handOn", { n: shot!.name })}</button>}<button className="primary" title={t(shot ? "fl.hand.h" : "fl.handNew.h")} onClick={() => floors.hand(shot ? "shot" : "new")}>{shot ? t("fl.hand", { n: shot.name }) : t("fl.hand.none")}</button></>}</div>}
            </div> : whole ? <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value="set" onChange={() => {}} items={[["set", t("film.settings")]]} />} onCollapse={() => toggle("right")} side="right"><button className={`ghost tiny ${help ? "on" : ""}`} title={t("ins.help")} onClick={() => setHelp(!help)}>?</button></PanelHead>
              <div className="pbody insp">{films.right}</div>
              <div className="render-bar"><button className="primary" disabled={!films.film || films.busy} title={t("film.all.h")} onClick={films.all}>{t("film.all")} <kbd>Ctrl+↵</kbd></button></div>
            </div> : loud ? <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value={sounds.tab} onChange={sounds.setTab} items={SOUND_TABS.map((k) => [k, t(`snd.tab.${k}`)])} />} onCollapse={() => toggle("right")} side="right"><button className={`ghost tiny ${help ? "on" : ""}`} title={t("ins.help")} onClick={() => setHelp(!help)}>?</button></PanelHead>
              <div className="pbody insp">{sounds.form}</div>
              <div className="render-bar"><button className="primary" onClick={sounds.render}>{t(`snd.go.${sounds.tab}`)} <kbd>Ctrl+↵</kbd></button></div>
            </div> : up ? <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value="up" onChange={() => {}} items={[["up", t("space.up")]]} />} onCollapse={() => toggle("right")} side="right"><button className="ghost tiny" onClick={openModels}>{t("sw.manager")}</button></PanelHead>
              <div className="pbody insp">{ups.form}</div>
              <div className="render-bar"><button onClick={() => void ups.command()}>{t("act.command")}</button><button className="primary" onClick={() => void ups.render()}>{t("up.go")} <kbd>Ctrl+↵</kbd></button></div>
            </div> : carding ? <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value="sheet" onChange={() => {}} items={[["sheet", t("space.sheet")]]} />} onCollapse={() => toggle("right")} side="right"><button className={`ghost tiny ${help ? "on" : ""}`} title={t("ins.help")} onClick={() => setHelp(!help)}>?</button></PanelHead>
              <div className="pbody insp">{sheets.form}</div>
              <div className="render-bar"><button onClick={sheets.command}>{t("act.command")}</button><button className="primary" onClick={sheets.render}>{t("sheet.go")} <kbd>Ctrl+↵</kbd></button></div>
            </div> : taking ? <div className="pane right">
              <PanelHead title={<Tabs value="take" onChange={() => {}} items={[["take", t("space.take")]]} />} onCollapse={() => toggle("right")} side="right" />
              <div className="pbody insp">{els.form}</div>
              <div className="render-bar"><button className="primary" disabled={els.busy} onClick={() => void els.render()}>{t(els.busy ? "el.busy" : "el.go")} <kbd>Ctrl+↵</kbd></button></div>
            </div> : still ? <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value="img" onChange={() => {}} items={[["img", t("space.image")]]} />} onCollapse={() => toggle("right")} side="right"><button className="ghost tiny" onClick={() => setRefmod({})}>RefMod</button><button className={`ghost tiny ${help ? "on" : ""}`} title={t("ins.help")} onClick={() => setHelp(!help)}>?</button></PanelHead>
              <div className="pbody insp">{pics.form}</div>
              <div className="render-bar"><button onClick={() => void pics.command()}>{t("act.command")}</button><button className="primary" onClick={() => void pics.render()}>{t("img.go")} <kbd>Ctrl+↵</kbd></button></div>
            </div> : <div className={`pane right ${help ? "help" : ""}`}>
              <PanelHead title={<Tabs value={curTab} onChange={setTab} items={shot ? [["shot", t("ins.shot")], ["takes", `${t("ins.takes")} ${shot.takes.length || ""}`], ...(index >= 0 ? [["cut", t("ins.cut")]] : []), ...(seamAt > 0 ? [["seam", t("seam.title")]] : []), ["project", t("ins.project")]] as [Tab, string][] : [["project", t("ins.project")]]} />} onCollapse={() => toggle("right")} side="right">
                <button className={`ghost tiny ${help ? "on" : ""}`} title={t("ins.help")} onClick={() => setHelp(!help)}>?</button>
              </PanelHead>
              <div className="pbody insp">
                {shot && take && currentTake(shot)?.id !== take.id && (curTab === "shot" || curTab === "takes") && <div className="warnbox peeking">{t(currentTake(shot) ? "take.peek" : "take.peek.none", { a: take.no, b: currentTake(shot)?.no ?? "" })} <button className="tiny primary" onClick={() => choose(shot, take)}>{t("take.peek.use", { n: take.no })}</button></div>}
                {shot?.empty && !peek && curTab === "shot" && <div className="warnbox peeking">{t("tree.todo.form", { n: shot.takes.length })}</div>}
                {curTab === "shot" && shot && floorOf && <div className="floor-from"><span className="clip1">{t("fl.from", { a: floorOf.f.name, b: floorOf.c?.name ?? "—" })}{floorOf.old && <b className="warn" title={t("fl.old.h")}> {t("fl.old")}</b>}</span><button className="tiny" onClick={() => { floors.open(floorOf.f.id, floorOf.c?.id); setSpace("floor"); }}>{t("fl.goto")}</button></div>}
                {curTab === "shot" && form && <>{firstKept && <div className="warnbox">{firstKept}</div>}<ShotForm key={shot!.id} api={form} /></>}
                {curTab === "takes" && shot && (shot.takes.length ? <div className="ver-grid">{shot.takes.map((k) => (
                  <div key={k.id} className={`ver ${k.id === currentTake(shot)?.id ? "on" : ""}`} onClick={() => look(k.id)} onDoubleClick={() => choose(shot, k)}
                    onContextMenu={(e) => { e.preventDefault(); setMenu({ x: e.clientX, y: e.clientY, items: takeMenu(shot, k), title: t("take.n", { n: k.no }) }); }}>
                    <div style={{ height: 110 }}><Thumb core={core} project={project} file={k.file} play /></div>
                    <span>#{k.no} {stageName(t, k)} · {k.size}{project.stars.includes(k.id) ? " ♥" : ""}</span>
                  </div>))}</div> : <div className="hint">{t("take.none")}</div>)}
                {curTab === "cut" && shot && route && <CutPanel key={shot.id} edit={route.overrides[shot.id]?.edit ?? {}} set={setEdit} first={index === 0} joined={!!story.cards[index]?.joined} transitions={story.tools.transitions}
                  ratio={(() => { const [w, h] = (take?.size ?? "").split("x").map(Number); return w && h ? w / h : 9 / 16; })()} trim={take?.trim ?? null} seconds={take ? framesOf(take) / FPS : 0} onTrim={(x) => take && story.setTrim(shot, take, x)} />}
                {curTab === "seam" && route && <SeamPanel key={seam} before={project.shots[route.ids[seamPrev]]} after={project.shots[route.ids[seamAt]]} join={story.joins[seamAt]} prev={story.joins[seamPrev]} cut={!story.cards[seamAt]?.joined} route={route}
                  set={story.setJoin} setRoute={(settings) => void op("update_route", { id: route.id, settings })} onPlay={() => void story.play(route.ids[seamPrev], route.ids[seamAt], route.ids[seamAt])} onBridge={() => story.bridge(seamAt)}
                  onRedo={() => void render(project.shots[route.ids[story.joins[seamAt]?.head ? seamAt : story.joins[seamPrev]?.tail ? seamPrev : seamAt]], false)} onMerge={() => void story.send(`/shots/${route.ids[seamPrev]}/merge`, { route: route.id })}
                  onBoth={(strength, width) => void story.send(`/shots/${route.ids[seamAt]}/seam`, { route: route.id, strength, width })} />}
                {curTab === "project" && <><h3 style={{ margin: "4px 0" }}>{project.name}</h3><div className="hint">{t("ins.shotsN", { a: all.length, b: all.reduce((n, s) => n + s.takes.length, 0) })}</div>{!shot && <div className="hint">{t("ins.pickShot")}</div>}
                  <ProjectCards core={core} project={project} route={route ?? null} op={op} open={(at) => void flush().then(() => setSetup({ at, isNew: false }))} /></>}
              </div>
              {shot && take?.half && <div className="half-bar"><span>#{take.no} · {t("half.at", { n: take.half.step, m: take.half.of || "?" })}</span><button className="tiny" title={t("half.over.h")} onClick={() => goOver(shot, take)}>{t("half.over")}</button><button className="tiny primary" title={t("half.go.h")} onClick={() => void goOn(shot, take)}>{t("half.go")}</button></div>}
              {shot && take?.segs_of && take.segs && <div className="half-bar"><span>#{take.no} · {t("parts.at", { n: take.segs.length, m: take.segs_of })}</span><button className="tiny" title={t("parts.again.h")} onClick={() => void lastPart(shot, take)}>{t("parts.again")}</button><button className="tiny" title={t("parts.rest.h")} onClick={() => void nextPart(shot, take, true)}>{t("parts.rest")}</button><button className="tiny primary" title={t("parts.next.h")} onClick={() => void nextPart(shot, take, false)}>{t("parts.next")}</button></div>}
              {shot && <div className="render-bar"><button onClick={() => void render(shot, false)}>{t("act.draft")} <kbd>Ctrl+↵</kbd></button><button className="primary" onClick={() => void render(shot, true)}>{t("act.final")}</button></div>}
            </div>}
          </Panel></>}
        </Group>
        {book && !focus && <ManualPanel core={core} at={book} onClose={() => setBook(null)} fail={fail} />}
        {helper && !focus && <AssistantPanel core={core} pid={pid} stamp={talk} jobs={jobs} shot={shot ? { id: shot.id, name: shot.name } : null} onClose={() => setHelper(false)} onManual={() => setBook({ to: "assistant", n: Date.now() })} fail={fail} />}
        {!show.right && !focus && <button className="handle r" onClick={() => toggle("right")}>⟨</button>}
        {!show.bottom && !focus && !other && <button className="handle b" onClick={() => toggle("bottom")}>⌃ {t("tl.title")}</button>}
      </div>

      {tree.full && <div className="tree-full-wrap">{storyTree}</div>}
      {past && <HistoryDialog core={core} pid={pid} fail={fail} onClose={() => setPast(false)} onBack={(id, when) => { setPast(false); void core.req("POST", `/api/projects/${encodeURIComponent(pid)}/revisions/${id}/restore`).then(async () => { await reload(); say(t("proj.history.done", { t: when })); }).catch(fail); }} />}
      {story.dialogs}{sounds.dialogs}
      {live && <LiveFloat core={core} job={live} onCancel={() => void cancel(live.id)} onHide={() => setLiveOff(live.id)} />}
      {panels.hw && <HwFloat engine={running?.kind ?? "tela"} busy={running ? jobStep(t, running) : ""} onHide={() => toggle("hw")} />}
      {queueOpen && <QueuePanel core={core} jobs={jobs} state={queue} onLog={(j) => void core.req<{ command: string[]; lines: string[] }>("GET", `/api/jobs/${j.id}/log`).then((x) => setText({ title: j.title, body: `${quote(x.command)}\n\n${x.lines.join("\n")}` })).catch(fail)} fail={fail} />}
      {workflow && shot && <WorkflowImport core={core} onClose={() => setWorkflow(false)} onUse={(p) => { setWorkflow(false); edit(shot.id, p); }} />}
      {gallery && <Gallery core={core} projects={list} stamp={jobs.filter((j) => j.status === "done").length} openMenu={setMenu} fail={fail} onClose={() => setGallery(false)}
        onUse={(path) => void importPaths([path])} onOpen={(r) => { setGallery(false); goal.current = r; if (r.project === pid) reach(); else openProject(r.project); }} />}
      {menu && <Menu state={menu} onClose={() => setMenu(null)} />}
      {setup && (setup.made ? setup.made === project.id : true) && <ProjectSetup key={setup.made ?? "p"} {...setup} project={setup.isNew && !setup.made ? null : project} core={core} route={route ?? null} models={models} recipes={recipes} video={defaults.video} op={op} files={{ pick, drop }} recipeTools={recipeTools}
        fromShot={shot && !setup.isNew ? ofShot : undefined} create={newProject} scan={() => void scanLibrary(true)} onOpenFolder={() => void reveal(`${project.folder}\\project.json`).catch(fail)} onClose={() => setSetup(null)} fail={fail} />}
      {ask && <Ask {...ask} onClose={() => setAsk(null)} />}
      {text && <Modal wide={!!text.rough} title={text.title} onClose={() => setText(null)} foot={<>{!text.rough && <button onClick={() => void navigator.clipboard.writeText(text.body)}>{t("cmd.copy")}</button>}<button className="primary" onClick={() => setText(null)}>{t("ui.close")}</button></>}>{text.rough ? <RoughCut core={core} x={text.rough} first={text.rough.first && fileUrl(core, project!, text.rough.first)} /> : <pre>{text.body}</pre>}</Modal>}
      {remind && <Modal title={t("remind.title")} onClose={() => setRemind(null)} foot={<><button onClick={() => { const { go } = remind; setRemind(null); go(); }}>{t("remind.go")}</button><button className="primary" onClick={() => setRemind(null)}>{t("remind.back")}</button></>}>
        {remind.list.map((r, i) => <div key={i} className="warnbox">{t(`remind.${r.code}` as Key, { ...r, file: r.file ? baseName(r.file) : "" } as Record<string, string | number>)}{r.code === "reframe_lora" && <Lacking ids={["lora_reframe_video"]} />}</div>)}
      </Modal>}
      {library && <Modal title={t("lib.title")} onClose={() => setLibrary(null)}>
        {!library.length && <div className="hint">{t("lib.empty")}</div>}
        {library.map((x) => <div key={x.id} className="queue-row"><span title={x.text}><b>{x.title}</b><div className="dim">{x.text.slice(0, 160)}</div></span><span>
          <button className="tiny" onClick={() => { if (still) pics.set({ prompt: x.text, _before: pics.p.prompt ?? "" }); else if (shot && sp) edit(shot.id, isSwap(sp) ? { custom_prompt: x.text } : { prompt: x.text, _before: sp.prompt ?? "" }); setLibrary(null); }}>{t("lib.use")}</button>
          <button className="ghost tiny" onClick={async () => await sure(t("ui.deleteAsk", { n: x.title })) && void core.req<typeof library>("DELETE", `/api/prompts/${x.id}`).then(() => openLibrary()).catch(fail)}>×</button></span></div>)}
      </Modal>}
      {upscale && <UpscaleDialog api={{ core, project, models, pick, drop, p: upscale.p, set: (x) => setUpscale({ ...upscale, p: { ...upscale.p, ...x } }) }} onClose={() => setUpscale(null)}
        onGo={() => { const u = upscale; setUpscale(null); core.req<Job>("POST", `/api/projects/${encodeURIComponent(pid)}/${u.asset ? `assets/${u.asset.id}` : `shots/${u.shot!.id}`}/upscale`, { take: u.take?.id, params: u.p, route: ridRef.current }).then((j) => say(t("ui.queued", { n: j.title }))).catch(fail); }} />}
      {some && route && <SomeShots shots={route.ids.map((id) => project.shots[id]).filter((s) => s && !s.clip)} states={raw?.states?.[route.id] ?? {}} on={shot?.id} onClose={() => setSome(false)} onGo={(ids, final) => void story.renderRoute(route, "all", final, ids)} />}
      {redoing?.take.segs && <RedoParts segs={redoing.take.segs} start={Number(redoing.take.params.guide_in) || 0} onClose={() => setRedoing(null)} onGo={(parts) => { const { shot: s, take: k } = redoing; void render(s, k.stage === "final", { parent: k.id, redo_parts: { take: k.id, parts } }); }} />}
      {painting !== null && shot && sp && <SwapStillDialog key={`still${shot.id}`} core={core} project={project} models={models} jobs={jobs} p={sp} shot={shot.id} route={ridRef.current} image={pics.p} given={painting} onSet={(x) => edit(shot.id, x)} onClose={() => setPainting(null)} onModels={openModels} fail={fail} />}
      {facing !== null && shot && sp && <FaceMotionDialog key={shot.id} core={core} project={project} models={models} jobs={jobs} p={sp} given={facing} people={namedIn(sp.prompt, project.characters)} files={{ pick, drop }} onSet={(x) => edit(shot.id, x)} onClose={() => setFacing(null)} fail={fail} />}
      {person && <CharacterDialog key={person.id ?? "new"} core={core} project={project} models={models} jobs={jobs} image={pics.p} setImage={pics.set} look={project.defaults?.style ?? ""} value={person} files={{ pick, drop }} op={op} reload={reload} openSettings={openPaths} onClose={() => setPerson(null)} onDelete={(c) => void op("delete_character", { id: c.id })} onRefmod={makeRefmod} fail={fail} say={say} />}
      {laying && <Modal wide title={t("pl.lay", { n: laying.name })} onClose={() => setLaying(null)}><div className="hint">{t("pl.lay.h")}</div><div className="floor-start"><Suspense fallback={null}><LayPlaces onPick={(k) => { const c = { ...laying, grade: (laying.grade || "grey") as "grey", layout: layoutOf(k) }; setLaying(null); void op("update_character", { id: c.id, grade: c.grade, layout: c.layout }).then((r) => { if (r !== undefined) void stageIn(c); }); }} /></Suspense></div></Modal>}
      {refmod && <RefmodDialog core={core} project={project} models={models} init={refmod} files={{ pick, drop }} onModels={onModels} onClose={() => setRefmod(null)} fail={fail} say={say} />}
      {mask && shot && <div className="imgspace"><MaskPainter src={mask.src} mask={mask.mask} onClose={() => setMask(null)} onSave={(png) => { const { save } = mask; setMask(null); void fetch(png).then((r) => r.blob()).then((blob) => upload([{ name: "mask.png", blob }], "mask")).then(([a]) => a && save(a.file)); }} /></div>}
    </div>
  );
}

/** Off when a version is worked over as a whole: tela takes no second pass for a face and no Spectral on a canvas, and it was enlarged once already. */
const PLAIN = { latent_upscaler: "off", upscaler: "off", spectral: "off" };
const CONTENT = new Set(["_before", "_floor", "brief_ref", "_alone", "_opens", "material", "explain", "prompt", "ref_image", "ref_items", "refmods", "first_frame", "last_frame", "mid_frames", "face_motion", "canvas_path", "mask_path", "dub_video", "dub_voices", "dub_out", "stop_after", "extend_clip", "extend_frames", "extend_at", "extend_no_audio", "extend_soft", "extend_join", "window_mode", "audio_file", "audio_mode", "audio_lock_start", "audio_lock_end",
  "control_media", "place_views", "seed", "video_submode", "guide_video", "motion_video", "motion_clip", "motion_from", "motion_colors", "motion_cut", "motion_role", "motion_role_of", "swap_wear", "_motion_files", "role_image", "extra_ref_images", "extra_ref_roles", "swap_people", "rf_tool", "rf_src", "rf_start", "rf_aspect", "rf_x", "rf_y", "rf_scale", "rf_regions", "rf_act", "rf_first", "ref_mask", "custom_prompt", "role_desc", "target_desc", "swap_scene_note", "pins", "guide_in", "guide_out", "seg_mode", "seg_cuts", "seg_scenes", "ref_trims", "shared_trims"]);

/** A frame of a video as a picture. */
async function frameOf(url: string, at = 0): Promise<string> {
  const v = document.createElement("video");
  v.crossOrigin = "anonymous"; v.muted = true; v.src = url;
  await new Promise((ok, bad) => { v.onloadeddata = () => { v.onseeked = ok; v.currentTime = Math.min(at + 0.5 / FPS, Math.max(0, (v.duration || 0) - 0.02)); }; v.onerror = () => bad(new Error("file not found")); });      // until it has moved, a video that is not on the page draws black
  const c = document.createElement("canvas");
  c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d")!.drawImage(v, 0, 0);
  return c.toDataURL("image/png");
}
const following = (p: Params) => !!p.face_motion?.mesh && modeOf(p) === "multiref";
const quote = (c: string[]) => c.map((a) => (/[\s"]/.test(a) || !a ? `"${a.replace(/"/g, '\\"')}"` : a)).join(" ");
