import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import { ApiError, type Core, type Job, type ModelIndex, type Voice } from "../lib/api";
import { pickSavePath } from "../lib/files";
import { fileUrl, isSong, saidIn, wordsOf, type Asset, type Character, type Film, type Params, type Place, type Project, type RecipeRow, type Shot, type Take } from "./model";
import { Check, Field, FormCtx, Num, Section, Sel, Slot, Text, type FormApi } from "./ShotForm";
import { RenderForm } from "./GenForm";
import { musicEngine } from "./Dialogs";
import { useLangs, VoiceOptions } from "./SoundForm";
import { ratioOf } from "./frames";
import { currentTake, FPS, forRoute } from "./story";
import { Thumb, type MenuItem, type MenuState } from "./ui";

const KINDS = ["lipsync", "mood", "story"] as const;
type Found = Record<string, { what: "black" | "still"; start: number; end: number }[]>;

/** Whole films: what goes in on the left, the shots in the middle, what they render with on the right. */

/** The list comes from VoiceStudio and takes a few seconds, so it is asked for as soon as the field shows. */
function VoicePick({ value, voices, people, load, onChange }: { value: string; voices: Voice[] | null; people: Character[]; load: () => void; onChange: (id: string) => void }) {
  const t = useT();
  useEffect(() => { if (!voices) load(); }, []);
  return <select value={value} onFocus={() => !voices && load()} onChange={(e) => onChange(e.target.value)}>
    <option value="">{t(voices ? "snd.pickVoice" : "snd.loading")}</option>
    <VoiceOptions value={value} voices={voices} people={people} />
  </select>;
}

export function useFilms(x: {
  enter: () => void; core: Core; pid: string; raw: Project | null; jobs: Job[]; models: ModelIndex | null; recipes: RecipeRow[]; defaults: Params | undefined; image: Params; pick: FormApi["pick"]; drop: FormApi["drop"]; op: (name: string, args: Params) => Promise<unknown>;
  recipeTools: (p: Params, set: (patch: Params) => void) => Pick<FormApi, "setRecipes" | "say" | "saveRecipe" | "renameRecipe" | "deleteRecipe">; voices: Voice[] | null; loadVoices: () => void; openMenu: (m: MenuState) => void; openShot: (film: Film, shot: string | null, take?: Take) => void; render: (shot: Shot, route: string) => void;
  shotMenu: (s: Shot, k: Take | null) => MenuItem[]; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, raw, say, fail } = x;
  const { names, LANGS } = useLangs();
  const key = `fh.film.${x.pid}`;
  const [fid, setFid] = useState("");
  const [missing, setMissing] = useState<string[]>([]);
  const [local, setLocal] = useState<{ id: string; patch: Params } | null>(null);
  const [found, setFound] = useState<Found>({});
  const [checking, setChecking] = useState(false);
  const pending = useRef<{ id: string; patch: Params } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => setFid(localStorage.getItem(key) ?? ""), [key]);
  const films = raw?.films ?? [];
  const saved = films.find((f) => f.id === fid) ?? films[films.length - 1] ?? null;
  const film = useMemo(() => (saved && local?.id === saved.id ? ({ ...saved, ...local.patch } as Film) : saved), [saved, local]);
  const choose = (id: string) => { setFid(id); localStorage.setItem(key, id); setMissing([]); setFound({}); };
  const opRef = useRef(x.op);
  opRef.current = x.op;
  // typing is collected for a moment and saved as one edit
  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const e = pending.current;
    pending.current = null;
    if (e) { await opRef.current("update_film", { id: e.id, ...e.patch }); setLocal((l) => (l === null || pending.current ? l : null)); }
  }, []);
  useEffect(() => () => void flush(), [flush, x.pid]);
  const edit = (patch: Params) => {
    if (!film) return;
    if (pending.current && pending.current.id !== film.id) void flush();
    pending.current = { id: film.id, patch: { ...pending.current?.patch, ...patch } };
    setLocal({ id: film.id, patch: pending.current.patch });
    setMissing((m) => m.filter((k) => !(k in patch) && !(k === "story" && "idea" in patch)));
    clearTimeout(timer.current);
    timer.current = setTimeout(() => void flush(), 600);
  };
  const add = (kind: string, more: Params = {}) => void x.op("add_film", { kind, ...(kind === "lipsync" ? {} : { min: 2, max: kind === "mood" ? 6 : 8 }), ...more }).then((id) => id && choose(id as string));
  /** What a sound can become a film of: a song its video or a story's music, something spoken a story's narrator. */
  const fromSound = (a: Asset): MenuItem[] => {
    const go = (kind: typeof KINDS[number], more: Params, help = t(`film.kind.${kind}.h`)): MenuItem => ({ label: `${t("film.makeInto")} · ${t(`film.kind.${kind}`)}`, help, on: () => { add(kind, { name: a.name, ...more }); x.enter(); } });
    if (a.kind !== "audio") return [];
    if (!isSong(a)) return [go("story", { narration: a.file, narration_text: saidIn(a) }, t("film.asNarration"))];
    const words = wordsOf(a);
    return [...(a.params?.song && !words ? [] : [go("lipsync", { song: a.file, lyrics: words })]), go("mood", { song: a.file, lyrics: words }), go("story", { song: a.file }, t("film.asMusic"))];
  };
  const P = film ? `/api/projects/${encodeURIComponent(x.pid)}/films/${film.id}` : "";

  const run = async (steps: string[], more: Params = {}) => {
    if (!film) return;
    await flush();
    try {
      const r = await core.req<{ count: number; job?: Job }>("POST", `${P}/run`, { steps, image: x.image, ...more });
      say(r.job ? t("ui.queued", { n: r.job.title }) : t("film.queued", { n: r.count }));
    } catch (e) {
      const need = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
      const m = e instanceof Error ? /missing:(\w+)/.exec(e.message) : null;
      if (need) { setMissing(need); say(t("need.title", { x: need.map((k) => t(`film.need.${k}` as Key)).join(" / ") })); } else if (m) say(t(`snd.no.${m[1]}` as Key)); else fail(e);
    }
  };
  const look = (body: Params) => void core.req("POST", `${P}/look`, body).catch(fail);
  const check = async () => {
    setChecking(true);
    try { const r = await core.req<Found>("GET", `${P}/check`); setFound(r); say(t(Object.keys(r).length ? "film.found" : "film.clean", { n: Object.keys(r).length })); } catch (e) { fail(e); } finally { setChecking(false); }
  };
  const subtitles = async (ext: string) => {
    try { const dst = await pickSavePath(`${film!.name}.${ext}`); if (dst) { await core.req("POST", `${P}/subtitles`, { dst }); say(t("act.saved", { p: dst })); } } catch (e) { fail(e); }
  };

  const seen = useMemo(() => (raw && film?.route && raw.routes.some((r) => r.id === film.route) ? forRoute(raw, film.route) : null), [raw, film?.route]);
  const ids = seen?.routes.find((r) => r.id === film!.route)?.ids ?? [];
  const mine = x.jobs.filter((j) => j.status === "queued" || j.status === "running");
  const work = film && mine.find((j) => (j.meta as { film_id?: string } | undefined)?.film_id === film.id);
  const jobOf = (sid: string) => mine.find((j) => j.meta?.shot === sid && j.meta?.project === x.pid);
  const placeJob = (p: Place) => mine.find((j) => { const m = (j.meta as { place?: { film: string; id: string } } | undefined)?.place; return m?.film === film?.id && m?.id === p.id; });
  const pct = (j: Job) => (j.status === "running" ? `${Math.round(j.progress * 100)}%` : t("film.waiting"));

  const api = (p: Params, set: (patch: Params) => void): FormApi | null => raw && {
    core, project: raw, models: x.models, recipes: x.recipes.filter((r) => r.kind !== "image"), p, set, missing, pick: x.pick, drop: x.drop, shared: [], mode: "film", joined: { head: false, tail: false }, own: () => null, follow: () => {}, writing: false,
    write: () => {}, library: () => {}, keepPrompt: () => {}, paintMask: () => {}, importWorkflow: null, ...x.recipeTools(p, set),
  };
  const story = film?.kind === "story";
  const inputs = film && api(film as unknown as Params, edit);
  const useSong = (song: string) => {              // a song made here brings its words
    const a = raw?.assets.find((y) => y.file === song);
    edit({ song, ...(a && wordsOf(a) && !film!.lyrics ? { lyrics: wordsOf(a) } : {}) });
  };
  const cast = film?.cast ?? [];
  const left = <div className="pbody film-in">
    <div className="film-list">{films.map((f) => <button key={f.id} className={f.id === film?.id ? "on" : ""} onClick={() => choose(f.id)} onContextMenu={(e) => { e.preventDefault(); x.openMenu({ x: e.clientX, y: e.clientY, title: f.name, items: [{ label: t("film.delete"), help: t("film.delete.h"), danger: true, on: () => void x.op("delete_film", { id: f.id }) }] }); }}>{f.name}</button>)}</div>
    <div className="btnrow">{KINDS.map((k) => <button key={k} title={t(`film.kind.${k}.h`)} onClick={() => add(k)}>＋ {t(`film.kind.${k}`)}</button>)}</div>
    {!film && <div className="hint">{t("film.none")}</div>}
    {inputs && film && <FormCtx.Provider value={inputs}>
      <div className="row2"><Text name="name" label={t("char.name")} /><Sel name="kind" label={t("film.kind")} options={[...KINDS]} names={Object.fromEntries(KINDS.map((k) => [k, t(`film.kind.${k}`)]))} /></div>
      <div className="slots"><Slot label={t(story ? "film.music" : "film.song")} value={film.song} accept={["audio"]} miss={missing.includes("song")} onSet={useSong} />
        {story && <Slot label={t("film.narration")} value={film.narration} accept={["audio"]} onSet={(narration) => { const a = raw?.assets.find((q) => q.file === narration), said = a ? saidIn(a) : ""; edit({ narration, ...(said && !film.narration_text ? { narration_text: said } : {}) }); }} />}
        {film.refs.map((r, i) => <Slot key={`${r}${i}`} label={film.kind === "lipsync" ? t(i ? "film.sheet" : "film.face") : `<Picture ${i + 1}>`} value={r} accept={["image"]} onSet={(v) => edit({ refs: v ? film.refs.map((y, j) => (j === i ? v : y)) : film.refs.filter((_, j) => j !== i) })} />)}
        {film.refs.length < (film.kind === "lipsync" ? 2 : 6) && <Slot label={`＋ ${t(film.kind === "lipsync" ? "film.singer" : "f.refs")}`} value="" accept={["image"]} onSet={(v) => v && edit({ refs: [...film.refs, v] })} />}</div>
      {raw?.characters.some((c) => !c.kind || film.kind !== "lipsync") && <Field name="cast" label={t("film.cast")} hint={film.kind === "lipsync" ? t("film.cast.one") : undefined}><span className="film-cast">{raw!.characters.filter((c) => !c.kind || film.kind !== "lipsync").map((c) => <button type="button" key={c.id} className={cast.includes(c.id) ? "on" : ""}
        onClick={() => edit({ cast: cast.includes(c.id) ? cast.filter((y) => y !== c.id) : film.kind === "lipsync" ? [c.id] : [...cast, c.id] })}><Thumb core={core} project={raw!} file={c.refs[0] ?? ""} />{c.name}</button>)}</span></Field>}
      {film.kind === "lipsync" && <Text name="looks" area={2} label={t("film.looks")} hint={t("film.looks.h")} />}
      <Text name="idea" area={story ? 8 : 3} label={t(story ? "film.story" : "film.idea")} />
      {story ? <><Text name="narration_text" area={5} label={t("film.told")} hint={t("film.told.h")} /><div className="row2">{film.narration_text && (!film.narration || film.spoken?.[0] === film.narration) ? <Field name="voice" label={t("snd.voice")}><VoicePick value={String(film.voice ?? "")} voices={x.voices} people={raw?.characters ?? []} load={x.loadVoices} onChange={(voice) => edit({ voice })} /></Field> : <span />}<Num name="music_volume" step={0.05} label={t("film.musicVolume")} /></div></>
        : <Text name="lyrics" area={8} label={t("snd.lyrics")} hint={t("film.lyrics.h")} />}
      <div className="row3"><Num name="min" step={0.5} label={t("film.min")} /><Num name="max" step={0.5} label={t("film.max")} />{story ? <Num name="seconds" step={5} label={t("film.seconds")} hint={t("film.seconds.h")} /> : <Sel name="lang" label={t("snd.language")} options={["", ...LANGS]} names={names} />}</div>
      {story && !!(film.narration || film.narration_text) && <Sel name="lang" label={t("snd.language")} options={["", ...LANGS]} names={names} />}
      {!story && <Check name="beats" />}
      {film.kind === "lipsync" && <Section title={t("film.lip")} open><Sel name="layout" label={t("film.layout")} options={["auto", "one", "sections", "outfits"]} names={Object.fromEntries(["auto", "one", "sections", "outfits"].map((k) => [k, t(`film.layout.${k}` as Key)]))} />
        <div className="row2"><Sel name="idle" label={t("film.idle")} options={["act", "empty"]} names={{ act: t("film.idle.act"), empty: t("film.idle.empty") }} /><Sel name="drive" label={t("film.drive")} options={["vocals", "song"]} names={{ vocals: t("film.drive.vocals"), song: t("film.song") }} /></div></Section>}
      <Check name="pictures" />
      {story && !film.song && <label className="chk" title={t("script.music.h")}><input type="checkbox" checked={!!film.score} onChange={(e) => edit({ score: e.target.checked ? musicEngine(x.pid) : null })} /> {t("script.music")}</label>}
    </FormCtx.Provider>}
  </div>;

  const d = film?.direction;
  const ratio = ratioOf(String(film?.settings.aspect ?? "9:16"), String(film?.settings.size ?? "")), wide = ratio > 1;
  const time = film?.timing;
  const seconds = (n: number) => `${Math.floor(n / 60)}:${(n % 60).toFixed(1).padStart(4, "0")}`;
  const stage = !film ? <div className="desk"><div className="empty">{t("film.none")}</div></div> : <div className="film">
    <div className="film-bar"><button disabled={!!work} onClick={() => void run(["listen"])}>{t("film.do.listen")}</button><button disabled={!!work} onClick={() => void run(["direct"])}>{t(ids.length ? "film.do.again" : "film.do.direct")}</button>
      <button disabled={!d} onClick={() => void run(["pictures"])}>{t("film.do.pictures")}</button><button disabled={!ids.length} onClick={() => void run(["render"])}>{t("film.do.render")}</button>
      <span className="grow" />{work && <span className="dim">{work.title} {pct(work)}</span>}{film.auto && <span className="dim">{t("film.auto")}<button className="ghost tiny" onClick={() => void x.op("update_film", { id: film.id, auto: false })}>×</button></span>}
      <button disabled={!ids.length || checking} title={t("film.check.h")} onClick={() => void check()}>{t(checking ? "film.checking" : "film.check")}</button>
      {time && <button onClick={(e) => x.openMenu({ x: e.clientX, y: e.clientY, items: [{ label: "SRT", on: () => void subtitles("srt") }, { label: `ASS · ${t("film.karaoke")}`, on: () => void subtitles("ass") }] })}>{t("film.subtitles")} ▾</button>}
      <button disabled={!ids.length} onClick={() => x.openShot(film, null)}>{t("film.open")}</button></div>
    <div className="film-body">
      {time && <div className="dim">{time.lines.length ? t("film.timing", { s: seconds(time.duration), n: time.lines.length, m: t(`film.method.${time.method}` as Key) }) : `${seconds(time.duration)} · ${t("film.method.none")}`}{time.bpm ? ` · ${time.bpm} BPM` : ""}</div>}
      {!!ids.length && <div className="dim">{t("film.shots", { n: ids.length })} · {seconds(ids.reduce((n, id) => n + (film.cards[id]?.frames ?? 0), 0) / FPS)}</div>}
      {time && !ids.length && time.lines.map((l, i) => <div key={i} className={`film-line ${l.heard < 0.5 ? "unsure" : ""}`}><code>{seconds(l.start)}</code> {l.text}</div>)}
      {d && <><Area className="film-style" title={t("film.style")} value={d.style} rows={2} onSave={(style) => look({ style })} />
        <div className="film-places">{d.places.map((p) => { const j = placeJob(p); return <div key={p.id} className="film-place">
          {inputs && <FormCtx.Provider value={inputs}><Slot label={j ? pct(j) : t("film.placePic")} value={p.picture} accept={["image"]} onSet={(picture) => look({ place: p.id, picture })} /></FormCtx.Provider>}
          <div><div className="film-place-h"><b>{p.name}</b><button className="ghost tiny" disabled={!!j} onClick={() => void run(["pictures"], { places: [p.id] })}>↻ {t("film.pic")}</button></div><Area value={p.text} rows={4} onSave={(text) => look({ place: p.id, text })} /></div></div>; })}</div></>}
      <div className={`film-cards ${wide ? "wide" : ""}`} style={wide ? { ["--ar" as string]: ratio } : undefined}>{ids.map((sid) => {
        const s = seen!.shots[sid], c = film.cards[sid], k = currentTake(s), j = jobOf(sid), bad = found[sid];
        if (!s) return null;
        return <div key={sid} className={`film-card ${c?.joined ? "joined" : ""}`} onContextMenu={(e) => { if ((e.target as HTMLElement).closest("textarea")) return; e.preventDefault(); x.openMenu({ x: e.clientX, y: e.clientY, title: s.name, items: x.shotMenu(s, k) }); }}>
          <div className="film-pic" onDoubleClick={() => x.openShot(film, sid)}>{j?.status === "running" && j.preview_n ? <img src={`${core.mediaUrl(j.preview)}&n=${j.preview_n}`} alt="" /> : <Thumb core={core} project={seen!} file={k?.file ?? ""} play />}
            {j && <span className="film-state">{pct(j)}</span>}{bad && <span className="film-state bad">{bad.map((b) => t(`film.${b.what}`)).join(" ")}</span>}</div>
          <div className="film-text"><div className="film-place-h"><b className="clip1">{s.name}</b><span className="dim">{c ? `${seconds(c.start)} · ${(c.frames / FPS).toFixed(1)}s` : ""}{c?.section ? ` · ${c.section}` : ""}</span></div>
            {c?.lines.length ? <div className="film-words">{c.lines.map((l) => l.text).join(" / ")}</div> : null}
            <Area value={String(s.params.prompt ?? "")} rows={4} onSave={(prompt) => void x.op("update_shot", { id: sid, params: { prompt }, route: film.route })} />
            <div className="btnrow"><button className="tiny" disabled={!!j} onClick={() => x.render(s, film.route)}>{t(k ? "film.redo" : "act.draft")}</button><button className="ghost tiny" onClick={() => x.openShot(film, sid)}>{t("film.openShot")}</button></div></div>
        </div>;
      })}</div>
    </div>
  </div>;

  const settings = film && api({ ...x.defaults, _draft: "1", ...film.settings }, (patch) => edit({ settings: { ...film.settings, ...patch } }));
  const imageModel = String(x.image.checkpoint ?? "").split("/").pop();
  const right = settings && film ? <><div className={missing.includes("checkpoint") ? "miss" : ""}><RenderForm key={film.id} api={settings} /></div>
    {film.pictures && <div className={`hint ${missing.includes("image_model") ? "miss" : ""}`}>{t("film.imageModel", { n: imageModel || t("opt.none") })}</div>}</> : null;
  const all = () => void run(["listen", "direct", ...(film?.pictures ? ["pictures"] : []), "render"]);
  return { left, stage, right, all, film, fromSound, busy: !!work, url: (f: string) => (raw ? fileUrl(core, raw, f) : "") };
}

/** A text that is stored when it loses the focus. */
function Area({ value, onSave, rows, className, title }: { value: string; onSave: (v: string) => void; rows: number; className?: string; title?: string }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return <textarea className={className} title={title} rows={rows} value={v} onChange={(e) => setV(e.target.value)} onBlur={() => v !== value && onSave(v)} />;
}
