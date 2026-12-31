import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import { ApiError, type Core, type Job, type Voice, type VoiceEngine } from "../lib/api";
import { pickSavePath } from "../lib/files";
import { baseName, fileKind, isSong, type Asset, type Heard, type Params, type Project } from "./model";
import { Slot, SlotScope, type FormApi } from "./ShotForm";
import { SoundDesk, type DeskHandle } from "./SoundDesk";
import { SoundForm, useLangs, type SoundTab } from "./SoundForm";
import { Modal, type MenuItem, type MenuState, sure } from "./ui";

export interface DubLine { id: string; start: number; end: number; text: string; original: string }
type Box = Partial<Record<SoundTab, Params>> & { tab?: SoundTab };
const START: Record<SoundTab, Params> = {
  music: { prompt: "", lyrics: "", duration: 0, seed: -1, batch_count: 1, lora_scale: 1, dit_lora_scale: 1 },
  speech: { text: "", voice: "", speed: 1, seed: -1, batch_count: 1 },
  dub: { src: "", target: "", source: "", quality: "fast", background: true },
};

/** The sound workspace: songs, voices, and what a recording's menu offers. The forms are kept per project. */
export function useSounds(x: {
  core: Core; pid: string; project: Project | null; jobs: Job[]; shown: Asset | null; show: (a: Asset | null) => void; enter: () => void; pick: FormApi["pick"]; drop: FormApi["drop"]; op: (name: string, args: Params) => Promise<unknown>;
  openMenu: (m: MenuState) => void; menuOf: (a: Asset) => MenuItem[]; drawCover: (a: Asset) => void; makeFilm: (a: Asset) => MenuItem[]; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, project, say, fail } = x;
  const { names, LANGS } = useLangs();
  const key = `fh.sound.${x.pid}`;
  const [own, setOwn] = useState<{ key: string; b: Box }>({ key: "", b: {} });
  const [missing, setMissing] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [voices, setVoices] = useState<{ list: Voice[] | null; engines: VoiceEngine[] }>({ list: null, engines: [] });
  const [dialog, setDialog] = useState<{ kind: "clone" | "design"; name: string; audio: string; text: string; busy?: boolean } | { kind: "convert"; file: string; keep?: boolean } | null>(null);
  const [lang, setLang] = useState("");
  const desk = useRef<DeskHandle>(null);
  const waiting = useRef<{ id: string; kind: "plan" | "words" } | null>(null);
  useEffect(() => { try { setOwn({ key, b: JSON.parse(localStorage.getItem(key) ?? "{}") }); } catch { setOwn({ key, b: {} }); } setMissing([]); }, [key]);
  useEffect(() => { if (own.key === key) localStorage.setItem(key, JSON.stringify(own.b)); }, [own, key]);
  const tab: SoundTab = own.b.tab ?? "music";
  const setTab = (v: SoundTab) => { setMissing([]); setOwn((o) => ({ ...o, b: { ...o.b, tab: v } })); };
  const p: Params = useMemo(() => ({ ...START[tab], ...own.b[tab] }), [own, tab]);
  const put = useCallback((which: SoundTab, patch: Params) => { setOwn((o) => ({ ...o, b: { ...o.b, [which]: { ...o.b[which], ...patch } } })); setMissing((m) => m.filter((k) => !(k in patch))); }, []);
  const P = `/api/projects/${encodeURIComponent(x.pid)}/audio`;

  const refused = (e: unknown) => {
    const need = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
    if (need) { setMissing(need); return say(t("need.title", { x: need.map((k) => t(`snd.need.${k}` as Key)).join(" / ") })); }
    const m = e instanceof Error ? /missing:(\w+)/.exec(e.message) : null;
    if (m) say(t(`snd.no.${m[1]}` as Key)); else fail(e);
  };
  const send = async (path: string, body: Params) => {
    try {
      const r = await core.req<Job | Job[]>("POST", `${P}/${path}`, body);
      const first = Array.isArray(r) ? r[0] : r;
      say(t("ui.queued", { n: Array.isArray(r) && r.length > 1 ? `${first.title} (+${r.length - 1})` : first.title }));
      return first;
    } catch (e) { refused(e); return null; }
  };
  const clean = (q: Params) => { const { _before: _b, songName: _n, job: _j, ...rest } = q; return rest; };
  const render = () => void (tab === "music" ? send("music", { params: clean(p) }) : tab === "speech" ? send("speak", { params: clean(p) }) : send("dub", { params: clean(p), job: p.segments?.length ? p.job : "" }));

  // a plan or a translation asked for comes back into the form
  useEffect(() => {
    const w = waiting.current, j = w && x.jobs.find((y) => y.id === w.id);
    if (!w || !j || j.status === "queued" || j.status === "running") return;
    waiting.current = null;
    setBusy("");
    if (j.status !== "done") return;
    const got = j.meta?.result as Params | undefined;
    if (w.kind === "plan" && got) put("music", { plan: got });
    if (w.kind === "words" && got) put("dub", { segments: got.segments, job: got.job });
  }, [x.jobs, put]);
  const ask = async (kind: "plan" | "words") => {
    setBusy(kind);
    const j = kind === "plan" ? await send("plan", { params: clean({ ...p, plan: {} }) }) : await send("dub", { params: clean({ ...p, segments: [] }), words: true });
    if (j) waiting.current = { id: j.id, kind }; else setBusy("");
  };
  const write = async () => {
    setBusy("write");
    try {
      const r = await core.req<{ title: string; style: string; lyrics: string }>("POST", "/api/audio/lyrics", { idea: p.prompt, lyrics: p.lyrics, seconds: p.duration });
      put("music", { prompt: r.style || p.prompt, lyrics: r.lyrics, title: r.title, _before: { prompt: p.prompt, lyrics: p.lyrics, title: p.title ?? "" } });
      say(t("ai.done"));
    } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const loadVoices = async () => {
    setBusy("voices");
    try {
      const list = await core.req<Voice[]>("GET", "/api/voices");
      setVoices((v) => ({ ...v, list }));
      const engines = await core.req<VoiceEngine[]>("GET", "/api/voices/engines");
      setVoices({ list, engines });
    } catch (e) { refused(e); } finally { setBusy(""); }
  };

  // the newest recording shows itself
  const made = useMemo(() => (project?.assets ?? []).filter((a) => a.kind === "audio").sort((a, b) => (b.created ?? 0) - (a.created ?? 0)), [project]);
  const newest = useRef<string | null>(null);
  useEffect(() => {
    if (!project) return;
    const id = `${project.id}/${made[0]?.id ?? ""}`;
    if (newest.current?.startsWith(`${project.id}/`) && newest.current !== id && made[0]?.source === "generated") x.show(made[0]);
    newest.current = id;
  }, [made, project]);          // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (name: string, path: string, body: Params) => {
    try { const dst = await pickSavePath(name); if (dst) { await core.req("POST", `${P}/${path}`, { ...body, dst }); say(t("act.saved", { p: dst })); } } catch (e) { fail(e); }
  };
  const has = (a: Asset) => a.kind === "audio" || a.kind === "video";
  const tools = (a: Asset): MenuItem[] => (!has(a) ? [] : [
    { label: t("snd.separate"), help: t("snd.separate.h"), on: () => void send("separate", { file: a.file }) },
    { label: t("snd.listen"), help: t("snd.listen.h"), on: () => void send("listen", { file: a.file, lang, speech: a.label === "speech" || a.kind === "video" }) },
    { label: `${t("snd.convert")}…`, help: t("snd.convert.h"), on: () => { setDialog({ kind: "convert", file: a.file }); if (!voices.list) void loadVoices(); } },
  ]);
  const goTo = (which: SoundTab, patch: Params) => { put(which, patch); setTab(which); x.enter(); };
  const retake = (a: Asset, at: number) => goTo("music", { song: a.params!.song, songName: a.name, at: Math.round(at * 10) / 10 || 1, seed: -1 });
  /** What can be done with a recording in this workspace. */
  const items = (a: Asset): MenuItem[] => (!has(a) ? [] : [
    ...tools(a),
    { label: `${t("snd.clone")}…`, on: () => { x.enter(); setDialog({ kind: "clone", name: a.name, audio: a.file, text: a.heard?.lines.map((l) => l.text).join(" ") ?? "" }); } },
    ...(a.kind === "audio" ? [{ label: t("snd.toCover"), on: () => goTo("music", { cover: a.file, score: "", plan: {}, song: "" }) }] : []),
    ...(a.kind === "audio" && !Object.keys(a.params?.scores ?? {}).length ? [{ label: t("snd.transcribe"), help: t("snd.transcribe.h"), on: () => void send("transcribe", { file: a.file }) }] : []),
    { label: t("snd.toDub"), on: () => goTo("dub", { src: a.file, segments: [], job: "" }) },
    ...(a.params?.song ? [{ label: t("snd.load"), help: t("snd.load.h"), on: () => { const { song: _s, at: _a, made_plan: _m, scores: _c, ...rest } = a.params!; goTo("music", { ...rest, song: "" }); } },
      { label: t("snd.usePlan"), on: () => goTo("music", { plan: a.params!.made_plan ?? {}, song: "" }) }] : []),
    ...Object.entries((a.params?.scores ?? {}) as Record<string, string>).map(([k, f]) => ({ label: `${t("snd.saveScore")} · ${k === "abc" ? "ABC" : k === "midi" ? "MIDI" : "MusicXML"}…`, on: () => void save(baseName(f), "score", { file: f }) })),
    ...(a.params?.scores?.abc ? [{ label: t("snd.useScore"), on: () => void core.req<{ text: string }>("POST", `${P}/score/read`, { file: a.params!.scores.abc }).then((r) => goTo("music", { score: r.text, cover: "", plan: {}, song: "" })).catch(fail) }] : []),
    ...(a.params?.text && a.label === "speech" ? [{ label: t("snd.load"), help: t("snd.load.h"), on: () => goTo("speech", { ...a.params }) }] : []),
  ]);

  const api: FormApi | null = project && {
    core, project, models: null, recipes: [], p, set: (patch) => put(tab, patch), missing, pick: x.pick, drop: x.drop, shared: [], mode: "sound", joined: { head: false, tail: false }, own: () => null, follow: () => {},
    writing: false, write: () => {}, library: () => {}, keepPrompt: () => {}, paintMask: () => {}, saveRecipe: () => {}, renameRecipe: () => {}, importWorkflow: null, deleteRecipe: () => {},
  };
  const a = x.shown && has(x.shown) ? project?.assets.find((y) => y.id === x.shown!.id) ?? null : null;
  const keep = (heard: Heard) => a && void x.op("update_asset", { id: a.id, heard });
  const stage = !project ? null : a ? <SoundDesk key={a.id} ref={desk} core={core} project={project} asset={a} openMenu={x.openMenu} menu={x.menuOf(a)} tools={tools(a)} onRetake={a.params?.song ? (at) => retake(a, at) : null} onLines={keep}
    cover={isSong(a) && api && <><SlotIn api={api} value={a.cover ?? ""} label={t("cover.name")} accept={["image"]} put={(f) => void x.op("update_asset", { id: a.id, cover: f })} />
      <button className="ghost tiny" onClick={() => x.drawCover(a)}>{t("cover.draw")}</button>
      <button className="ghost tiny" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); x.openMenu({ x: r.left, y: r.bottom + 4, title: a.name, items: x.makeFilm(a) }); }}>{t("film.makeInto")}…</button></>}
    onSrt={(h) => void save(`${a.name}.srt`, "subtitles", { lines: h.lines })} /> : <div className="desk"><div className="empty">{t(made.length ? "snd.pick" : "snd.empty")}</div></div>;

  const made2 = async (path: string, body: Params) => {
    setDialog((d) => d && { ...d, busy: true });
    try {
      const list = await core.req<Voice[]>("POST", `/api/voices/${path}`, { ...body, project: x.pid });
      setVoices((v) => ({ ...v, list }));
      const v = list.find((y) => y.name === body.name);
      if (v) put(tab === "music" ? "speech" : tab, { voice: v.id });
      setDialog(null);
    } catch (e) { refused(e); setDialog((d) => d && { ...d, busy: false }); }
  };
  const d = dialog;
  const dialogs = api && d && (d.kind === "convert"
    ? <Modal keep title={t("snd.convert")} onClose={() => setDialog(null)}>
      <label className="chk" title={t("snd.keep.h")}><input type="checkbox" checked={!!d.keep} onChange={(e) => setDialog({ ...d, keep: e.target.checked })} /> {t("snd.keep")}</label>
      {busy === "voices" ? <div className="hint">{t("snd.loading")}</div> : !(voices.list ?? []).length ? <div className="hint">{t("snd.noVoices")}</div> : (voices.list ?? []).map((v) => <button key={v.id} className="wide" style={{ marginBottom: 4 }} onClick={() => { setDialog(null); void send("convert", { file: d.file, voice: v.id, keep: !!d.keep, lang }); }}>{v.name}</button>)}
    </Modal>
    : <Modal keep title={t(d.kind === "clone" ? "snd.clone" : "snd.design")} onClose={() => setDialog(null)} foot={<><button onClick={() => setDialog(null)}>{t("snd.cancel")}</button>
      <button className="primary" disabled={d.busy} onClick={() => void (d.kind === "clone" ? made2("clone", { name: d.name, audio: d.audio, ref_text: d.text }) : made2("design", { name: d.name, desc: d.text }))}>{t(d.busy ? "snd.loading" : "ui.ok")}</button></>}>
      <label className="field"><span className="field-l">{t("char.name")}</span><input value={d.name} onChange={(e) => setDialog({ ...d, name: e.target.value })} /></label>
      {d.kind === "clone" && <SlotIn api={api} value={d.audio} label={t("snd.cloneFrom")} put={(audio) => setDialog({ ...d, audio })} />}
      {d.kind === "clone" && (project!.characters ?? []).some((c) => c.voice) && <div className="hint">{t("snd.charVoices")} {project!.characters!.filter((c) => c.voice).map((c) => <button key={c.id} className="tiny" onClick={() => setDialog({ ...d, name: d.name || c.name, audio: c.voice })}>{c.name}</button>)}</div>}
      <label className="field"><span className="field-l">{t(d.kind === "clone" ? "snd.refText" : "snd.voiceDesc")}</span><textarea rows={3} value={d.text} onChange={(e) => setDialog({ ...d, text: e.target.value })} /></label>
    </Modal>);

  return {
    send, voices: voices.list, loadVoices: () => void loadVoices(), tab, setTab, render, items, stage, dialogs, made, toggle: () => desk.current?.toggle(),
    listenIn: <select className="tiny" title={t("snd.listenIn")} value={lang} onChange={(e) => setLang(e.target.value)}>{["", ...LANGS].map((l) => <option key={l} value={l}>{names[l]}</option>)}</select>,
    form: api && <SoundForm key={tab} api={api} tab={tab} busy={busy} voices={voices} on={{
      write: () => void write(), plan: () => void ask("plan"), notRetake: () => put("music", { song: "", at: 0 }), voices: () => void loadVoices(), words: () => void ask("words"),
      clone: () => setDialog({ kind: "clone", name: "", audio: a?.kind === "audio" ? a.file : "", text: "" }), design: () => setDialog({ kind: "design", name: "", audio: "", text: "" }),
      removeVoice: async (id) => await sure(t("snd.removeVoiceAsk", { n: voices.list?.find((v) => v.id === id)?.name ?? id })) && void core.req<Voice[]>("DELETE", `/api/voices/${encodeURIComponent(id)}`).then((list) => { setVoices((v) => ({ ...v, list })); put(tab, { voice: "" }); }).catch(refused),
    }} />,
  };
}

function SlotIn({ api, value, label, put, accept = ["audio", "video"] }: { accept?: ("image" | "video" | "audio")[]; api: FormApi; value: string; label: string; put: (f: string) => void }) {
  return <SlotScope api={api}><div className="slots"><Slot label={label} value={value} accept={accept} onSet={(f) => (!f || (accept as string[]).includes(fileKind(f))) && put(f)} /></div></SlotScope>;
}
