import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type Core, type Job, type ModelIndex } from "../lib/api";
import { useT, type Key } from "../i18n";
import { FaceDialog, findingName, NoteDialog, placeOf, useFindings, type Finding, type Note } from "./Finish";
import { BoardDialog, ClipDialog, ExportDialog, musicEngine, type PictureSet, PublishDialog, ScoreDialog, RedoDialog, ScriptDialog, type NewPerson } from "./Dialogs";
import type { MonitorHandle, View } from "./Monitor";
import { materialOf, absPath, baseName, fileKind, modeOf, splitRef, type Params, type Project, type RecipeRow, type Route, type Shot, type SoundClip, type Take } from "./model";
import { besideOf, childrenOf, currentTake, FPS, framesOf, isVideoTake, lay, spanOf, under } from "./story";
import type { MenuItem } from "./ui";
import { srcOf } from "./versions";

type Dialog =
  | { kind: "redo"; shot: Shot; take: Take; start: "moment" | "whole" } | { kind: "clip"; file: string; index: number } | { kind: "recut"; shot: Shot } | { kind: "script"; after: string }
  | { kind: "board"; only?: Shot } | { kind: "score" } | { kind: "publish" } | { kind: "export"; first?: string; last?: string } | { kind: "note"; note: Note } | { kind: "face"; shot: Shot; take: Take; at: number };

/** Everything a route can do, in one place: joins, branches, redone moments, imported clips, films. Used by the timeline, the
 *  tree, the inspector and the menus, so an action has the same name and effect everywhere. */
export function useStory(x: {
  core: Core; pid: string; models: unknown; raw: Project | null; project: Project | null; jobs: Job[]; shot: Shot | null; take: Take | null; mon: React.RefObject<MonitorHandle | null>;
  op: (name: string, args?: Record<string, unknown>) => Promise<unknown>; flush: () => Promise<void>; full: (s: Shot) => Params; selectShot: (id: string | null) => void;
  render: (s: Shot, final: boolean) => Promise<void>; onRenderError: (e: unknown, again: () => void, shot?: string) => void; say: (m: string) => void; fail: (e: unknown) => void;
  recipes: RecipeRow[]; picture: PictureSet; drawCover: (prompt: string, size: string, film: string, on: string) => void; setAsk: (a: { title: string; initial: string; onDone: (v: string) => void } | null) => void; pick: (kind: "image" | "video" | "audio" | "media") => Promise<string>; drop: (files: File[]) => Promise<string>; bringIn: (people: NewPerson[], make: boolean, look: string) => Promise<void>; reload: () => Promise<unknown>;
}) {
  const t = useT();
  const { core, project, raw, op, say, fail } = x;
  const P = `/api/projects/${encodeURIComponent(x.pid)}`;
  const route = project?.routes.find((r) => r.id === project.current_route);
  const cards = useMemo(() => (project ? lay(project, route) : []), [project, route]);
  const joins = project?.joins?.[route?.id ?? ""] ?? [];
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [busy, setBusy] = useState(false);
  const [drafts, setDrafts] = useState<{ ids: string[]; voices: boolean; music: boolean; boards: boolean } | null>(null);
  const [film, setFilm] = useState<{ path: string; from: number; loop?: { in: number; out: number } } | null>(null);       // from: its first frame on the timeline
  const [making, setMaking] = useState(false);
  const [tools, setTools] = useState<{ transitions: string[] }>({ transitions: [] });
  const jobsRef = useRef(x.jobs);
  jobsRef.current = x.jobs;
  useEffect(() => { core.req<typeof tools>("GET", "/api/storyboard/tools").then(setTools).catch(() => {}); }, [core, x.pid, x.models]);     // other model folders, other tools
  useEffect(() => { setFilm(null); setDialog(null); }, [x.pid, project?.current_route]);

  const post = <T,>(path: string, body: unknown) => core.req<T>("POST", P + path, body);
  const send = async (path: string, body: Record<string, unknown>): Promise<void> => {
    await x.flush();
    try { const got = await post<(Job & { count?: number; shot?: string }) | Job[]>(path, body); const j: Job & { count?: number; shot?: string } = Array.isArray(got) ? { ...got[0], count: got.length } : got; if (path.endsWith("/merge") && j.shot) { await x.reload(); x.selectShot(j.shot); } if (j.title) say(t("ui.queued", { n: j.count && j.count > 1 ? `${j.title} (+${j.count - 1})` : j.title })); else if (!body.quiet) say(t("route.nothing")); }
    catch (e) { x.onRenderError(e, () => void send(path, { ...body, confirmed: true })); }
  };
  const name = () => t("shot.default", { n: Object.keys(raw?.shots ?? {}).length + 1 });

  // ---- new shots beside others --------------------------------------------------------------------
  /** The song goes on where the shot before left it. */
  const soundAfter = (s: Shot): Params => {
    const p = x.full(s);
    if (p.audio_mode !== "custom_file" || !p.audio_file) return {};
    const c = cards.find((y) => y.shot.id === s.id);
    return { audio_mode: "custom_file", audio_file: p.audio_file, audio_start: Number(((Number(p.audio_start) || 0) + (c ? c.frames / FPS : Number(p.seconds) || 5)).toFixed(3)) };
  };
  const add = async (args: Record<string, unknown>, from?: Shot) => {
    await x.flush();
    const id = await op("add_shot", { name: name(), route: route?.id, scene: route?.scene, ...args, params: { ...(from && project?.defaults?.keep_refs ? materialOf(from.params) : {}), ...(from ? { seconds: x.full(from).seconds, ...((args.join as { head?: number })?.head ? soundAfter(from) : {}) } : {}), ...(args.params as Params) } });
    if (typeof id === "string") x.selectShot(id);
    return typeof id === "string" ? id : "";
  };
  const continueAfter = (s: Shot, r?: Route) => add({ after: s.id, like: s.id, scene: s.scene, join: { head: 22 }, ...(r ? { route: r.id } : {}) }, s);
  const before = (s: Shot) => add({ before: s.id, like: s.id, scene: s.scene, join: { tail: 22 } }, s);
  const at = (i: number) => (project && route?.ids[i] ? project.shots[route.ids[i]] : undefined);
  /** The shot before (-1) or after (1) card i on this line; what the line does without is passed over. */
  const next = (i: number, way: -1 | 1) => { const k = project && route ? besideOf(project, route, i, way) : null; return k === null ? undefined : at(k); };
  const bridge = (i: number) => { const a = next(i, -1); if (a) void add({ after: a.id, like: a.id, scene: a.scene, join: { head: 22, tail: 22 } }, a); };
  /** The next shot leaves this version at second `at`. The whole version stays, with all that goes on from it. */
  const goFrom = async (s: Shot, k: Take, at_: number) => {
    await x.flush();
    if (!await op("cut_take", { shot: s.id, take: k.id, at: Number(at_.toFixed(4)), route: route?.id })) return;
    const i = route?.ids.indexOf(s.id) ?? -1, b = i < 0 ? undefined : at(i + 1);
    if (!b || b.clip) return void continueAfter(s);
    await op("set_join", { route: route?.id, shot: b.id, head: 22 });
    x.selectShot(b.id);
  };
  /** Made once more between the same neighbours: what it hung on, and what hangs on it, is held. */
  const regen = async (s: Shot, k: Take) => {
    const i = route?.ids.indexOf(s.id) ?? -1, b = i < 0 ? undefined : next(i, 1), after = currentTake(b);
    await op("set_join", { route: route?.id, shot: s.id, head: srcOf(k, "prev")?.ctx ?? 0, tail: srcOf(k, "next")?.ctx ?? (after?.srcs?.find((y) => y.dir === "prev" && y.shot === s.id)?.ctx ?? 0) });
    x.selectShot(s.id);
  };
  /** Two versions one after the other: with a cut, with the second made again from the first, or with a new shot between them. */
  const link = async (a: { shot: string; take: string }, b: { shot: string; take: string }, how: "cut" | "bridge" | "redo") => {
    await x.flush();
    if (await op("link_takes", { route: route?.id, first: a.shot, first_take: a.take, second: b.shot, second_take: b.take }) === undefined) return;
    if (how === "redo") await op("set_join", { route: route?.id, shot: b.shot, head: 22 });
    if (how === "bridge") { const s = raw?.shots[a.shot]; if (s) await add({ after: s.id, like: s.id, scene: s.scene, join: { head: 22, tail: 22 } }, s); } else x.selectShot(b.shot);
  };
  const setJoin = (shot: string, j: Record<string, unknown>) => void op("set_join", { route: route?.id, shot, ...j });

  // ---- films ------------------------------------------------------------------------------------------
  const wait = (id: string) => new Promise<Job>((done) => { const h = setInterval(() => { const j = jobsRef.current.find((y) => y.id === id); if (j && j.status !== "queued" && j.status !== "running") { clearInterval(h); done(j); } }, 150); });
  const makeFilm = async (body: Record<string, unknown>) => {
    await x.flush();
    const r = await post<{ path: string; skipped: string[]; job: Job | null }>(`/routes/${route!.id}/film`, body);
    if (r.job) { const j = await wait(r.job.id); if (j.status !== "done") throw new Error(j.status === "canceled" ? t("status.canceled") : j.error); const notes = (j.meta as { notes?: string[] } | undefined)?.notes ?? []; if (notes.includes("no_rife")) say(t("route.noRife")); if (notes.includes("no_lines")) setTimeout(() => say(t("cap.noLines")), 50); }
    if (r.skipped.length) say(t("film.skipped", { x: r.skipped.join(" / ") }));
    return r.path;
  };
  const play = async (first?: string, last?: string, seam?: string) => {
    if (!route || making) return;
    setMaking(true);
    try {
      const path = await makeFilm({ first, last, gaps: true });
      const from = cards.find((c) => c.shot.id === (first ?? route.ids[0]))?.start ?? 0;
      const cut = seam ? (cards.find((c) => c.shot.id === seam)!.start - from) / FPS : 0;
      setFilm({ path, from, ...(seam ? { loop: { in: Math.max(0, cut - 1.2), out: cut + 1.2 } } : {}) });
    } catch (e) { fail(e); } finally { setMaking(false); }
  };
  const playTo = (s: Shot) => void play(route?.ids[0], s.id);
  const exportFilm = (body: Record<string, unknown>) => { setDialog(null); void makeFilm(body).then(() => say(t("act.saved", { p: String(body.dst) }))).catch(fail); };
  const filmView: View | null = film && project ? { url: core.mediaUrl(film.path), file: film.path, caption: `${route?.name ?? ""} · ${t("film.title")}`, trim: film.loop ?? null, canTrim: true, film: true } : null;

  // ---- sound tracks --------------------------------------------------------------------------------------
  const setSounds = (sounds: SoundClip[]) => void op("update_route", { id: route?.id, sounds });
  const addSound = async (file: string, track: string, start: number) => {
    try {
      const info = await core.req<{ duration?: number }>("GET", `/api/files/info?path=${encodeURIComponent(absPath(project!, file))}`);
      const len = info.duration ?? 5;
      setSounds([...(route?.sounds ?? []), { file, name: raw?.assets.find((a) => a.file === file)?.name ?? baseName(file).replace(/\.\w+$/, ""), track, start: Number(start.toFixed(3)), in: 0, out: len, len, volume: 1, fade_in: 0, fade_out: 0 }]);
    } catch (e) { fail(e); }
  };
  const editSound = (s: SoundClip, patch: Partial<SoundClip>) => setSounds((route?.sounds ?? []).map((y) => (y.id === s.id ? { ...y, ...patch } : y)));
  const askNumber = (title: string, initial: number, done: (v: number) => void) => x.setAsk({ title, initial: String(initial), onDone: (v) => Number.isFinite(Number(v)) && done(Number(v)) });
  const soundMenu = (s: SoundClip): MenuItem[] => {
    const hit = under(cards, Math.round(s.start * FPS));
    return [
      { label: `${t("cut.volume")}…`, on: () => askNumber(`${t("cut.volume")} (%)`, Math.round(s.volume * 100), (v) => editSound(s, { volume: Math.max(0, v / 100) })) },
      { label: `${t("cut.fadeIn")}…`, on: () => askNumber(`${t("cut.fadeIn")} (s)`, s.fade_in, (v) => editSound(s, { fade_in: Math.max(0, v) })) },
      { label: `${t("cut.fadeOut")}…`, on: () => askNumber(`${t("cut.fadeOut")} (s)`, s.fade_out, (v) => editSound(s, { fade_out: Math.max(0, v) })) },
      { label: t(s.curve ? "tl.noCurve" : "tl.curve"), help: s.curve ? undefined : t("tl.curve.h"), on: () => editSound(s, { curve: s.curve ? undefined : [[s.in, 1], [s.out, 1]] }) },
      ...(s.track === "dialogue" ? [] : [{ label: t("tl.duck"), help: t("score.duck.h"), on: () => void send(`/routes/${route?.id}/duck`, { sound: s.id }) }]),
      { label: t(s.mute ? "tl.unmute" : "tl.mute"), on: () => editSound(s, { mute: !s.mute }) }, "-",
      { label: t("tl.drive"), help: hit ? t("tl.drive.h", { n: hit.card.shot.name }) : undefined, disabled: hit ? undefined : t("menu.disabled.noTake"), on: () => {
        const c = hit!.card;
        void op("update_shot", { id: c.shot.id, route: route?.id, params: { audio_mode: "custom_file", audio_file: s.file, audio_start: Number(Math.max(0, s.in + c.start / FPS - s.start).toFixed(3)) } }).then(() => x.selectShot(c.shot.id));
      } }, "-",
      { label: t("tl.remove"), danger: true, on: () => setSounds((route?.sounds ?? []).filter((y) => y.id !== s.id)) },
    ];
  };

  // ---- marks and checks ----------------------------------------------------------------------------------------
  const all = useFindings(core, x.pid, route, cards);
  const seen = new Set(route?.ignored ?? []);
  const spot = (y: { shot: string; take: string }, frame: number) => placeOf(cards, y.shot, y.take, frame);
  const findings = all.filter((y) => !seen.has(y.key) && spot(y, y.a) !== null);
  const notes = route?.notes ?? [];
  const setNotes = (list: Note[]) => void op("update_route", { id: route?.id, notes: list });
  const note = () => {
    const time = x.mon.current?.time() ?? 0;
    const h = film ? under(cards, Math.floor(time * FPS + 0.01) + film.from) : null;
    const s = film ? h?.card.shot : x.shot, k = film ? h?.card.take : x.take;
    if (!s || !k || !isVideoTake(k)) return say(noTake);
    x.mon.current?.seek(time);
    setDialog({ kind: "note", note: { shot: s.id, take: k.id, frame: Math.min(framesOf(k) - 1, Math.floor((h ? h.time : time) * FPS + 0.01)), box: null, text: "" } });
  };
  const ignore = (list: Finding[]) => void op("update_route", { id: route?.id, ignored: [...seen, ...list.map((y) => y.key)] });
  const secs = (y: Finding) => (y.what.startsWith("seam") || y.what === "cut" ? `${(spot(y, y.a)! / FPS).toFixed(1)} s` : `${(spot(y, y.a)! / FPS).toFixed(1)}–${((spot(y, y.b - 1) ?? spot(y, y.a)!) / FPS).toFixed(1)} s`);
  const findingMenu = (y: Finding): MenuItem[] => [{ label: t("chk.ignore"), help: t(findingName(y.what)), on: () => ignore([y]) }];
  const checkMenu = (seek: (frame: number) => void): MenuItem[] => [
    ...findings.slice(0, 24).map((y) => ({ label: `${project!.shots[y.shot]?.name} · ${t(findingName(y.what))}`, key: secs(y), on: () => seek(Math.ceil(spot(y, y.a)!)) })), "-" as const,
    ...notes.map((n) => ({ label: `${n.done ? "✓" : "✎"} ${n.text || t("note.title")}`, key: project?.shots[n.shot]?.name, on: () => setDialog({ kind: "note", note: n }) })), "-" as const,
    { label: t("note.add"), key: "N", on: note }, ...(findings.length ? [{ label: t("chk.ignoreAll"), on: () => ignore(findings) }] : []),
    ...(all.some((y) => seen.has(y.key)) ? [{ label: t("chk.back"), on: () => void op("update_route", { id: route?.id, ignored: [] }) }] : []),
  ];

  // ---- cutting -----------------------------------------------------------------------------------------------
  const setTrim = (s: Shot, k: Take, trim: { in: number; out: number } | null) => void op("update_take", { shot: s.id, id: k.id, trim, route: route?.id });
  const back17 = (s: Shot, k: Take) => { const [a, b] = spanOf(k); if (b - 17 > a + 4) setTrim(s, k, { in: a / FPS, out: (b - 17) / FPS }); };
  const split = (s: Shot, time: number) => void op("split_shot", { route: route?.id, shot: s.id, at: time });
  const splitHere = () => {
    if (film) { const h = under(cards, Math.round((x.mon.current?.time() ?? 0) * FPS) + film.from); if (h) split(h.card.shot, h.time); }
    else if (x.shot && x.take) split(x.shot, x.mon.current?.time() ?? 0);
  };
  const offTimeline = (s: Shot) => void op("update_route", { id: route?.id, ids: route!.ids.filter((y) => y !== s.id) });

  const importClip = async (index: number) => { const f = await x.pick("video"); if (f) setDialog({ kind: "clip", file: f, index }); };
  const sizeNow = () => { const k = cards.map((c) => c.take).find((y) => y?.size.includes("x")); return k?.size ?? ""; };

  // ---- menus ---------------------------------------------------------------------------------------------------
  const noTake = t("menu.disabled.noTake");
  const redoItems = (s: Shot, k: Take | null): MenuItem[] => {
    const need = isVideoTake(k) ? undefined : noTake;
    return [
      { label: `${t("act.redo")}…`, help: t("act.redo.h"), disabled: need, on: () => setDialog({ kind: "redo", shot: s, take: k!, start: "moment" }) },
      { label: `${t("act.whole")}…`, help: t("act.whole.h"), disabled: need, on: () => setDialog({ kind: "redo", shot: s, take: k!, start: "whole" }) },
      { label: `${t("face.title")}…`, help: t("face.h"), disabled: need, on: () => { const now = x.mon.current?.time() ?? 0; x.mon.current?.seek(now); setDialog({ kind: "face", shot: s, take: k!, at: x.shot?.id === s.id && x.take?.id === k!.id && !film ? Math.min(framesOf(k!) - 1, Math.floor(now * FPS + 0.01)) : 0 }); } },
    ];
  };
  /** 生成▾ on the timeline, and part of a shot's menu. */
  const makeMenu = (s: Shot): MenuItem[] => {
    const i = route?.ids.indexOf(s.id) ?? -1;
    const off = i < 0 ? t("act.notOnRoute") : undefined;
    const after = i < 0 ? undefined : next(i, 1);
    return [
      { label: t("act.continue"), help: t("act.continue.h"), disabled: off, on: () => void continueAfter(s) },
      { label: t("act.before"), help: t("act.before.h"), disabled: off, on: () => void before(s) },
      { label: t("act.bridgeNext"), help: t("act.bridge.h"), disabled: off ?? (after ? undefined : t("act.noNext")), on: () => bridge(i + 1) },
      { label: t("act.landNext"), help: t("act.landNext.h"), disabled: off ?? (after ? undefined : t("act.noNext")), on: () => setJoin(s.id, { tail: 22 }) },
      { label: t("seam.merge"), help: t("seam.merge.h"), disabled: off ?? (after ? undefined : t("act.noNext")), on: () => void send(`/shots/${s.id}/merge`, { route: route?.id }) },
      ...redoItems(s, currentTake(s)),
      { label: route?.loop ? t("route.unloop") : t("route.loop"), help: t("route.loop.h"), disabled: off ?? ((route?.ids.length ?? 0) > 1 ? undefined : t("act.noNext")), on: () => void op("update_route", { id: route?.id, loop: !route?.loop }) },
    ];
  };
  /** The still of a shot. */
  const opensWith = (s: Shot) => !!s.board && (s.params.first_frame === s.board || (s.params.mid_frames ?? []).some((m: { file: string; at: number }) => m.file === s.board && !m.at));
  const boardItems = (s: Shot): MenuItem[] => {
    if (s.clip) return [];
    const off = route?.ids.includes(s.id) ? undefined : t("act.notOnRoute");
    const tied = joins[route?.ids.indexOf(s.id) ?? -1]?.head ? t("board.tied") : undefined;
    const draw: MenuItem = { label: `${t(s.board ? "board.again" : "board.one")}…`, help: t("board.h"), disabled: off, on: () => setDialog({ kind: "board", only: s }) };
    if (!s.board) return [draw];
    return [opensWith(s) ? { label: t("board.useOff"), on: () => void op("use_boards", { route: route?.id, shots: [s.id], on: false }) } : { label: t("board.useOne"), help: t("board.use.h"), disabled: off ?? tied, on: () => void op("use_boards", { route: route?.id, shots: [s.id] }) },
      draw, { label: t("board.drop"), on: () => void op("set_board", { shot: s.id }) }];
  };
  /** Frame work on a version: also on the monitor. */
  const frameMenu = (s: Shot, k: Take): MenuItem[] => [
    { label: t("tree.back17"), help: t("tree.back17.h"), on: () => back17(s, k) },
    { label: t("mon.whole"), disabled: k.trim ? undefined : "—", on: () => setTrim(s, k, null) },
    { label: t("tree.fromHere"), help: t("tree.from.go.h"), disabled: route?.ids.includes(s.id) ? undefined : t("act.notOnRoute"), on: () => void goFrom(s, k, (x.mon.current?.time() ?? 0) + 1 / FPS) },
    { label: t("act.splitHere"), key: "S", disabled: route?.ids.includes(s.id) ? undefined : t("act.notOnRoute"), on: () => split(s, x.mon.current?.time() ?? 0) },
    { label: t("act.lastFrame"), on: () => void post<{ name: string }>("/frame", { shot: s.id, take: k.id, route: route?.id, at: "last" }).then((a) => { say(t("mon.grabbed", { n: a.name })); return x.reload(); }).catch(fail) },
  ];
  const pickRoute = async (id: string) => { if (id !== project?.current_route) { await x.flush(); await op("switch_route", { id }); } };
  const gapMenu = (i: number): MenuItem[] => {
    const a = next(i, -1), b = at(i);
    return [
      ...(a && b ? [{ label: t("act.bridge"), help: t("act.bridge.h"), on: () => bridge(i) }, { label: t("seam.merge"), help: t("seam.merge.h"), on: () => void send(`/shots/${a.id}/merge`, { route: route?.id }) }, { label: `▶ ${t("seam.play")}`, on: () => void play(a.id, b.id, b.id) }] as MenuItem[] : []),
      ...(a ? [{ label: t("act.continue"), help: t("act.continue.h"), on: () => void continueAfter(a) }] as MenuItem[] : []), ...(b ? [{ label: t("act.before"), help: t("act.before.h"), on: () => void before(b) }] as MenuItem[] : []),
      { label: t("act.newHere"), on: () => void add({ ...(b ? { before: b.id } : {}), ...(a ? { like: a.id } : {}) }, a) }, { label: `${t("clip.title")}…`, on: () => void importClip(i) }, { label: `${t("script.title")}…`, on: () => setDialog({ kind: "script", after: a?.id ?? "" }) },
    ];
  };

  // ---- rendering a route -------------------------------------------------------------------------------------------
  const routeBody = (r: Route, which: "missing" | "stale" | "all", final: boolean, shots?: string[]) => {
    const on = Object.fromEntries(r.ids.flatMap((id) => (raw?.shots[id] ? [[id, x.full(raw.shots[id])]] : [])));
    return {
      which, ...(shots ? { shots } : {}), stage: final ? "final" : "draft", modes: Object.fromEntries(Object.entries(on).map(([id, p]) => [id, modeOf(p)])),
      scales: final ? {} : Object.fromEntries(Object.entries(on).map(([id, p]) => [id, Number(p._draft) || 1])),
    };
  };
  const renderRoute = (r: Route, which: "missing" | "stale" | "all", final: boolean, shots?: string[]) => send(`/routes/${r.id}/render`, routeBody(r, which, final, shots));
  /** The characters speak their lines first; the recordings then drive the shots (and set their length). */
  const voicesFirst = (r: Route, render: boolean, shots?: string[]) => send(`/routes/${r.id}/voices`, { ...(shots ? { shots } : {}), ...(render ? { render: routeBody(r, "stale", false, shots) } : {}) });

  useEffect(() => {                      // shots of a script that go straight to the queue, as soon as they are here
    if (!drafts || !route || !drafts.ids.every((id) => raw?.shots[id] && route.ids.includes(id))) return;
    setDrafts(null);
    if (drafts.boards) {
      const { ids, voices } = drafts;
      return void send(`/routes/${route.id}/boards`, { shots: ids, image: x.picture.p }).then(() => (voices ? send(`/routes/${route.id}/voices`, { shots: ids, quiet: true }) : undefined));
    }
    const music = drafts.music ? { score: { params: musicEngine(x.pid) } } : {};
    void send(`/routes/${route.id}/${drafts.voices ? "voices" : "render"}`, drafts.voices ? { shots: drafts.ids, render: { ...routeBody(route, "stale", false, drafts.ids), ...music } } : { ...routeBody(route, "missing", false, drafts.ids), ...music });
  }, [drafts, raw, route]);

  const dropFile = (file: string, kind: string, where: { track: string; frame: number; index: number }) => {
    const i = where.index < 0 ? route?.ids.length ?? 0 : where.index;
    if (where.track !== "pic") return void addSound(file, where.track, where.frame / FPS);
    if (kind === "video") return setDialog({ kind: "clip", file, index: i });
    if (kind === "audio") return void addSound(file, "music", where.frame / FPS);
    const b = at(i), a = at(i - 1);
    void add({ ...(b ? { before: b.id } : {}), ...(a ? { like: a.id } : {}), params: { first_frame: file } }, a);
  };

  const d = dialog;
  const dialogs = project && route && d && (
    d.kind === "redo" ? <RedoDialog core={core} project={project} shot={d.shot} take={d.take} start={d.start} onClose={() => setDialog(null)}
      onGo={(b) => { setDialog(null); void send(`/shots/${d.shot.id}/redo`, { take: d.take.id, route: route.id, ...b, params: x.full(d.shot), overrides: { video_submode: modeOf(x.full(d.shot)) } }); }} />
    : d.kind === "clip" ? <ClipDialog core={core} project={project} file={d.file} size={sizeNow()} busy={busy} onClose={() => setDialog(null)} onGo={(parts, size) => {
      setBusy(true);
      void post<{ shots: string[] }>("/clips", { file: d.file, parts, size, route: route.id, after: at(d.index - 1)?.id ?? "" }).then(async (r) => { setDialog(null); await x.reload(); x.selectShot(r.shots[0]); }).catch(fail).finally(() => setBusy(false)); }} />
    : d.kind === "recut" ? <ClipDialog core={core} project={project} file={d.shot.clip!.file} size="" single={d.shot.clip!} busy={busy} onClose={() => setDialog(null)} onGo={([part]) => {
      setBusy(true);
      void post(`/shots/${d.shot.id}/recut`, { ...part, route: route.id }).then(async () => { setDialog(null); await x.reload(); }).catch(fail).finally(() => setBusy(false)); }} />
    : d.kind === "script" ? <ScriptDialog picture={x.picture} models={(x.models as ModelIndex | null)?.checkpoint.map((m) => m.name) ?? []} recipes={x.recipes} setParams={(params) => void op("set_defaults", { params })} core={core} project={project} fail={fail} onClose={() => setDialog(null)} onUse={(lookText, shots, people, make, draft, voices, music, boards) => {
      setDialog(null);
      void x.bringIn(people, make, lookText).then(() => op("apply_script", { look: lookText, shots, like: d.after || route.ids[route.ids.length - 1] || "", route: route.id, after: d.after })).then((ids) => { const [first] = (ids as string[]) ?? []; if (first) x.selectShot(first); if ((draft || boards) && ids) setDrafts({ ids: ids as string[], voices, music, boards }); }); }} />
    : d.kind === "note" ? <NoteDialog core={core} project={project} note={d.note} onClose={() => setDialog(null)} onDelete={d.note.id ? () => { setDialog(null); setNotes(notes.filter((n) => n.id !== d.note.id)); } : undefined}
      onSave={(n) => { setDialog(null); setNotes(n.id ? notes.map((y) => (y.id === n.id ? n : y)) : [...notes, n]); }} />
    : d.kind === "face" ? <FaceDialog core={core} project={project} shot={d.shot} take={d.take} at={d.at} prompt={String(x.full(d.shot).prompt ?? "")} refs={((x.full(d.shot).ref_items ?? []) as string[]).filter((f) => fileKind(splitRef(f).file) === "image")} pick={x.pick} drop={x.drop} onClose={() => setDialog(null)}
      onGo={(b) => { setDialog(null); void send(`/shots/${d.shot.id}/face`, { route: route.id, ...b, params: x.full(d.shot) }); }} />
    : d.kind === "publish" ? <PublishDialog core={core} project={project} route={route} fail={fail} onClose={() => setDialog(null)} save={(publish) => void op("update_route", { id: route.id, publish })} pickPicture={() => x.pick("image")} reload={x.reload} draw={(prompt, on) => x.drawCover(prompt, sizeNow(), route.id, on)} />
    : d.kind === "board" ? <BoardDialog project={project} route={route} only={d.only} picture={x.picture} models={(x.models as ModelIndex | null)?.checkpoint.map((m) => m.name) ?? []} onClose={() => setDialog(null)} onGo={(b) => { setDialog(null); void send(`/routes/${route.id}/boards`, b); }} />
    : d.kind === "score" ? <ScoreDialog core={core} project={project} route={route} fail={fail} onClose={() => setDialog(null)} onGo={(b) => { setDialog(null); void send(`/routes/${route.id}/score`, b); }} />
    : <ExportDialog project={project} route={route} first={d.first} last={d.last} size={sizeNow()} onClose={() => setDialog(null)} onGo={exportFilm} />);

  return {
    shotBefore: (id: string) => { const i = route?.ids.indexOf(id) ?? -1; return i < 0 ? undefined : next(i, -1); },
    voicesFirst, boardItems, importClip, route, cards, joins, dialogs, setDialog, film, setFilm, filmView, making, play, playTo, tools, send, setJoin, goFrom, regen, link, next, continueAfter, bridge, splitHere, setTrim, offTimeline,
    findings, notes, note, findingMenu, checkMenu, spot, editSound, makeMenu, frameMenu, gapMenu, soundMenu, setSounds, dropFile, renderRoute, pickRoute, redoItems, soundAfter,
    childCount: (k: Take) => (raw ? childrenOf(raw, k.id) : 0), isRenderError: (e: unknown) => e instanceof ApiError, keyOf: (k: string) => k as Key, fileKind,
  };
}
