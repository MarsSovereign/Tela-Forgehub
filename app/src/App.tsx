import { noModel, noTela, readable } from "./lib/errors";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { setSys } from "./lib/sys";
import { Core, getCoreInfo, type AskItem, type Job, type ModelIndex, type Need, type QueueState, type Settings, type Space, type SystemInfo, type StageAsk } from "./lib/api";
import { LangContext, translate, type Key, type Lang } from "./i18n";
import { catchDrops } from "./lib/textfiles";
import { Asks } from "./components/Asks";
import { SettingsPage } from "./components/Settings";
import { NeedStrip, Setup } from "./components/Setup";
import { LibraryCtx } from "./create/absent";
import { Studio } from "./create/Studio";
import { likeAProgram, Previews } from "./create/preview";
import { Sure } from "./create/ui";


/** Connection, settings and the queue; the workspaces are below. */
export default function App() {
  const [core, setCore] = useState<Core | null>(null);
  const [connected, setConnected] = useState(false);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [models, setModels] = useState<ModelIndex | null>(null);
  const [jobs, setJobs] = useState<Record<string, Job>>({});
  const [queue, setQueue] = useState<QueueState>({ paused: false, order: [], shutdown: { armed: false, delay: 180, due: 0, error: "" } });
  const [event, setEvent] = useState({ id: "", n: 0 });
  const [talk, setTalk] = useState(0);
  const [asks, setAsks] = useState<AskItem[]>([]);
  const [staging, setStaging] = useState<StageAsk | null>(null);            // another program wants a shot staged
  const [space, setSpace] = useState<Space>("create");
  const [showSettings, setShowSettings] = useState(false);
  const [need, setNeed] = useState<Need | null>(null);
  const [setup, setSetup] = useState(false), asked = useRef(false);
  const [toast, setToast] = useState("");
  const [seek, setSeek] = useState<string | undefined>();              // the model the library is opened for
  const [act, setAct] = useState<(() => void) | null>(null);           // what a click on the message does
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const seen = useRef<Record<string, string>>({});

  const lang = (settings?.language ?? "zh-CN") as Lang;
  const t = useCallback((k: Key, v?: Record<string, string | number>) => translate(lang, k, v), [lang]);
  const say = useCallback((m: string, stay = false, on?: () => void) => {              // stay: until it is clicked away or the next one comes
    setToast(m);
    setAct(() => on ?? null);
    clearTimeout(timer.current);
    if (!stay) timer.current = setTimeout(() => setToast(""), 4500);
  }, []);
  const openPaths = useCallback(() => { localStorage.setItem("fh.settings", "paths"); setSeek(undefined); setShowSettings(true); }, []);
  const openModels = useCallback((name?: string) => { localStorage.setItem("fh.settings", "library"); setSeek(name); setShowSettings(true); }, []);
  const fail = useCallback((e: unknown) => {
    const model = noModel(e);
    say(t("common.error", { e: readable(e, t) }), true, model || noTela(e) ? () => openModels(model) : undefined);
  }, [say, t, openModels]);
  const library = useMemo(() => ({ core, open: openModels }), [core, openModels]);
  const live = useRef({ say, fail, t, openModels });
  live.current = { say, fail, t, openModels };
  const told = useRef(false);

  useEffect(() => (core ? catchDrops(core, (e) => live.current.fail(e)) : undefined), [core]);
  useEffect(likeAProgram, []);
  useEffect(() => { getCoreInfo().then((i) => setCore(new Core(i))).catch((e) => live.current.fail(e)); }, []);
  useEffect(() => {
    if (!core) return;
    const load = () => {
      const err = (e: unknown) => live.current.fail(e);
      core.req<Settings>("GET", "/api/settings").then((s) => { setSettings(s); if (s.mcp_enabled) void core.req<{ asks: AskItem[] }>("GET", "/api/mcp").then((m) => setAsks(m.asks)).catch(() => {}); }).catch(err);
      core.req<ModelIndex>("GET", "/api/models").then(setModels).catch(err);
      core.req<QueueState>("GET", "/api/queue").then((q) => { setQueue(q); if (q.left?.length && !told.current) { told.current = true; live.current.say(live.current.t("queue.leftSay", { n: q.left.reduce((a, x) => a + x.count, 0) })); } }).catch(err);
      core.req<Job[]>("GET", "/api/jobs").then((js) => { js.forEach((j) => { seen.current[j.id] = j.status; }); setJobs(Object.fromEntries(js.map((j) => [j.id, j]))); }).catch(err);
    };
    const poll = () => { if (!document.hidden) core.req<SystemInfo>("GET", "/api/system").then(setSys).catch(() => {}); };
    poll();
    const every = setInterval(poll, 2000);
    const stop = core.events((ev) => {
      if (ev.type === "models") return void core.req<ModelIndex>("GET", "/api/models").then(setModels).catch(() => {});
      if (ev.type === "assistant") return setTalk((n) => n + 1);
      if (ev.type === "asks") return setAsks(ev.items);
      if (ev.type === "stage") return setStaging(ev);
      if (ev.type === "project") return setEvent((x) => ({ id: ev.id, n: x.n + 1 }));
      if (ev.type === "shutdown") return setQueue((q) => ({ ...q, shutdown: { armed: ev.armed, delay: ev.delay, due: ev.due, error: ev.error } }));
      if (ev.type === "left") return setQueue((q) => ({ ...q, left: ev.left }));
      if (ev.type === "queue") {
        setQueue((q) => ({ ...q, paused: ev.paused, order: ev.order, expect: ev.expect }));
        return setJobs((js) => Object.fromEntries(Object.entries(js).filter(([id]) => ev.ids.includes(id))));
      }
      setJobs((js) => ({ ...js, [ev.job.id]: ev.job }));
      const { id, status, title, error } = ev.job;
      if (seen.current[id] !== status) {
        seen.current[id] = status;
        if (status === "done" && ev.job.meta?.part) void core.req<Settings>("GET", "/api/settings").then(setSettings).catch(() => {});       // the job wrote down where it put it
        if (status === "done" && !ev.job.meta?.brief) live.current.say(live.current.t("ui.done", { n: title }));
        if (status === "failed") { const model = noModel(error); live.current.say(live.current.t("ui.failed", { n: title, e: readable(error, live.current.t) }), !!model || noTela(error), model || noTela(error) ? () => live.current.openModels(model) : undefined); }
      }
    }, (open) => { setConnected(open); if (open) load(); });
    return () => { clearInterval(every); stop(); };
  }, [core]);

  const theme = settings?.theme ?? "dark";
  useEffect(() => {
    const sun = window.matchMedia("(prefers-color-scheme: light)");
    const apply = () => { document.documentElement.dataset.theme = theme === "auto" ? (sun.matches ? "light" : "dark") : theme; };
    apply();
    sun.addEventListener("change", apply);
    return () => sun.removeEventListener("change", apply);
  }, [theme]);
  // Once per start: is a newer tela out?
  const check = settings?.update_check;
  useEffect(() => { if (core && check) core.req<{ newer: boolean; latest: string; tela: string; version: string; own: { newer: boolean; latest: string } }>("GET", "/api/updates").then((u) => u.own.newer ? live.current.say(live.current.t("sys.ownNewer", { a: u.own.latest, b: u.version })) : u.newer && live.current.say(live.current.t("sys.newer", { a: u.latest, b: u.tela }))).catch(() => {}); }, [core, check]);

  // What is still missing: asked again when something was fetched, chosen or found.
  const fetching = Object.values(jobs).some((j) => j.kind === "download" && (j.status === "running" || j.status === "queued"));
  const roots = settings?.model_roots.join("|");
  useEffect(() => { if (core && settings) core.req<Need>("GET", "/api/need").then(setNeed).catch(() => {}); }, [core, settings?.tela_exe, settings?.ffmpeg, roots, models, fetching]);          // eslint-disable-line react-hooks/exhaustive-deps
  // The first steps come by themselves once, and only where something is missing.
  useEffect(() => { if (need && settings && !asked.current) { asked.current = true; if (!need.ok && !settings.setup_done) setSetup(true); } }, [need, settings]);

  const jobList = useMemo(() => Object.values(jobs).sort((a, b) => a.created - b.created), [jobs]);
  const spaces = <nav className="spaces">{(["create", "floor", "image", "sheet", "sound", "film", "take", "up"] as const).map((s) => <button key={s} className={s === space ? "on" : ""} onClick={() => setSpace(s)}>{t(`space.${s}`)}</button>)}</nav>;
  const gear = <button className="ghost icon" title={t("top.settings")} disabled={!settings} onClick={() => setShowSettings(true)}>⚙</button>;

  return (
    <LangContext.Provider value={lang}>
      {core ? (
        <LibraryCtx.Provider value={library}>{need && !need.ok && !setup && !fetching && <NeedStrip need={need} onOpen={() => setSetup(true)} />}<Studio staging={staging} core={core} connected={connected} jobs={jobList} queue={queue} projectEvent={event} talk={talk} models={models} topRight={gear} spaces={spaces} space={space} setSpace={setSpace} onModels={setModels} openModels={() => openModels()} openPaths={openPaths} say={say} fail={fail} /></LibraryCtx.Provider>
      ) : (
        <div className="studio"><header className="top"><span className="brand">Tela <b>Forgehub</b></span>{spaces}<span className="grow" />{gear}</header></div>
      )}
      {toast && <div className={`toast ${act ? "act" : ""}`} onClick={() => { setToast(""); act?.(); }}>{toast}</div>}
      {showSettings && core && settings && <SettingsPage core={core} settings={settings} jobs={jobList} onChange={setSettings} onModels={setModels} onSetup={() => { setShowSettings(false); setSetup(true); }} onClose={() => { setShowSettings(false); setSeek(undefined); }} fail={fail} seek={seek} />}
      {setup && core && settings && <Setup core={core} settings={settings} jobs={jobList} need={need} onChange={setSettings} onModels={setModels} onClose={() => setSetup(false)} fail={fail} />}
      {core && <Asks core={core} items={asks} fail={fail} />}
      <Previews />
      <Sure />
    </LangContext.Provider>
  );
}
