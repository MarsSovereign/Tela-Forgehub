import { openTextFile } from "../lib/textfiles";
import { useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import { frameAt } from "../components/Monitor";
import type { Core } from "../lib/api";
import { pickSavePath } from "../lib/files";
import type { CardState, Params, Project, Publish, RecipeRow, Route, Shot, Take } from "./model";
import { activeTake, fileUrl, routeLabel } from "./model";
import { N, SeamOptions } from "./Panels";
import { SceneRender } from "./ShotForm";
import { useLangs } from "./SoundForm";
import { shotsFrom } from "./prompts";
import { briefOf, currentTake, forRoute, FPS, framesOf, redoSpan } from "./story";
import { Tabs, Modal, Pick } from "./ui";

/** Redraws a stretch of a version, or cleans the whole of it up. */
export function RedoDialog({ core, project, shot, take, start, onGo, onClose }: {
  core: Core; project: Project; shot: Shot; take: Take; start: "moment" | "whole"; onGo: (b: { a: number; b: number; strength: number; whole: boolean; prompt: string }) => void; onClose: () => void;
}) {
  const t = useT();
  const total = framesOf(take);
  const [whole, setWhole] = useState(start === "whole");
  const [r, setR] = useState<[number, number]>(() => { const m = Math.floor(total / 2); return [Math.max(0, m - 12), Math.min(total, m + 12)]; });
  const [strength, setStrength] = useState(start === "whole" ? 0.3 : 1);
  const [prompt, setPrompt] = useState(String(take.params?.prompt ?? shot.params.prompt ?? ""));
  const v = useRef<HTMLVideoElement>(null);
  const [now, setNow] = useState(0);
  const real = whole ? [0, total] : redoSpan(r[0], r[1], total);
  const mark = (i: 0 | 1) => { const f = frameAt(v.current?.currentTime ?? 0); setR(i ? [Math.min(r[0], f), Math.max(f + 1, r[0] + 1)] : [f, Math.max(r[1], f + 1)]); };
  return (
    <Modal keep title={`${shot.name} #${take.no} · ${t(whole ? "act.whole" : "act.redo")}`} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" onClick={() => onGo({ a: r[0], b: r[1], strength, whole, prompt })}>{t("redo.go")}</button></>}>
      <div className="ptabs" style={{ marginBottom: 8 }}><button className={whole ? "" : "on"} onClick={() => { setWhole(false); setStrength(1); }}>{t("act.redo")}</button><button className={whole ? "on" : ""} onClick={() => { setWhole(true); setStrength(0.3); }}>{t("act.whole")}</button></div>
      <video ref={v} className="dlg-video" src={fileUrl(core, project, take.file)} controls crossOrigin="anonymous" onTimeUpdate={(e) => {
        const el = e.currentTarget; setNow(el.currentTime); if (!whole && !el.paused && el.currentTime * FPS >= real[1]) el.currentTime = real[0] / FPS; }} />
      {!whole && <>
        <div className="spanbar"><i className="real" style={{ left: `${(real[0] / total) * 100}%`, width: `${((real[1] - real[0]) / total) * 100}%` }} /><i className="want" style={{ left: `${(r[0] / total) * 100}%`, width: `${((r[1] - r[0]) / total) * 100}%` }} /><i className="at" style={{ left: `${((now * FPS) / total) * 100}%` }} /></div>
        <div className="btnrow"><button onClick={() => mark(0)}>{t("mon.in")}</button><button onClick={() => mark(1)}>{t("mon.out")}</button><span className="dim">{t("redo.span", { a: real[0] + 1, b: real[1], n: total })}</span></div>
        <div className="row2" style={{ marginTop: 8 }}><N label={t("redo.from")} value={r[0] + 1} onSet={(x) => setR([Math.max(0, Math.min(r[1] - 1, x - 1)), r[1]])} /><N label={t("redo.to")} value={r[1]} onSet={(x) => setR([r[0], Math.max(r[0] + 1, Math.min(total, x))])} /></div></>}
      <N label={t("redo.strength")} step={0.05} value={strength} onSet={(x) => setStrength(Math.max(0.05, Math.min(1, x)))} /><div className="hint">{t(whole ? "redo.wholeHelp" : "redo.help")}</div>
      <label className="field"><span className="field-l">{t("f.prompt")}</span><textarea rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
    </Modal>
  );
}

/** An existing video becomes shots of the route: one part, or one per cut. */
export function ClipDialog({ core, project, file, size, busy, onGo, onClose, single }: {
  core: Core; project: Project; file: string; size: string; busy: boolean; single?: { start: number; end: number | null }; onGo: (parts: { start: number; end: number | null }[], size: string) => void; onClose: () => void;
}) {
  const t = useT();
  const v = useRef<HTMLVideoElement>(null);
  const [dur, setDur] = useState(0);
  const [range, setRange] = useState<[number, number | null]>([single?.start ?? 0, single?.end ?? null]);
  const [parts, setParts] = useState<{ start: number; end: number; on: boolean }[] | null>(null);
  const [th, setTh] = useState(0.3);
  const [finding, setFinding] = useState(false);
  const [fit, setFit] = useState(!!size);
  const find = () => {
    setFinding(true);
    void core.req<{ segments: { start: number; end: number }[] }>("POST", `/api/projects/${encodeURIComponent(project.id)}/cuts`, { file, threshold: th }).then((r) => setParts(r.segments.map((x) => ({ ...x, on: true })))).catch(() => setParts([])).finally(() => setFinding(false));
  };
  const play = (s: number) => { if (v.current) { v.current.currentTime = s; void v.current.play(); } };
  const go = () => onGo(parts?.length ? parts.filter((x) => x.on).map(({ start, end }) => ({ start, end })) : [{ start: range[0], end: range[1] }], fit ? size : "");
  return (
    <Modal keep title={t("clip.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={busy || (!!parts?.length && !parts.some((x) => x.on))} onClick={go}>{t(busy ? "clip.busy" : single ? "ui.ok" : "clip.go")}</button></>}>
      <video ref={v} className="dlg-video" src={fileUrl(core, project, file)} controls crossOrigin="anonymous" onLoadedMetadata={(e) => setDur(e.currentTarget.duration)} />
      {!parts?.length && <div className="row2"><N label={t("mon.in")} unit="s" step={0.1} value={range[0]} onSet={(x) => setRange([Math.max(0, x), range[1]])} /><N label={t("mon.out")} unit="s" step={0.1} value={Number((range[1] ?? dur).toFixed(2))} onSet={(x) => setRange([range[0], x >= dur ? null : x])} />
        <button onClick={() => setRange([Number((v.current?.currentTime ?? 0).toFixed(3)), range[1]])}>{t("clip.setIn")}</button><button onClick={() => setRange([range[0], Number((v.current?.currentTime ?? 0).toFixed(3))])}>{t("clip.setOut")}</button></div>}
      {!single && <div className="btnrow"><button disabled={finding} onClick={find}>{t(finding ? "clip.finding" : "clip.find")}</button><label className="chk">{t("clip.sense")}<input type="range" min={0.1} max={0.6} step={0.05} value={th} onChange={(e) => setTh(Number(e.target.value))} /> {th.toFixed(2)}</label></div>}
      {parts && <div className="parts">{parts.map((x, i) => <div key={i} className="queue-row"><label className="chk"><input type="checkbox" checked={x.on} onChange={() => setParts(parts.map((y, j) => (j === i ? { ...y, on: !y.on } : y)))} /> {i + 1}. {x.start.toFixed(2)}–{x.end.toFixed(2)} s</label><button className="ghost tiny" onClick={() => play(x.start)}>▶</button></div>)}</div>}
      {size && !single && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={fit} onChange={(e) => setFit(e.target.checked)} /> {t("clip.fit", { s: size })}</label>}
      <div className="hint" style={{ marginTop: 8 }}>{t("clip.help")}</div>
    </Modal>
  );
}

const GUIDE = [4, 3, 8, 3, 4, 4, 4];             // notes per chapter
/** `code` and **strong** in a line of text. */
const marked = (s: string) => s.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((x, i) => (x.startsWith("`") ? <code key={i}>{x.slice(1, -1)}</code> : x.startsWith("**") ? <b key={i}>{x.slice(2, -2)}</b> : x));
/** How to write a prompt for H3 (from the WebUI's guide). */
export function GuideDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  return <Modal wide title={t("guide.title")} onClose={onClose}>
    <div className="guide">{GUIDE.map((n, c) => <details key={c} open={!c}><summary>{t(`guide.${c + 1}` as Key)}</summary><ul>{Array.from({ length: n }, (_, i) => <li key={i}>{marked(t(`guide.${c + 1}.${i + 1}` as Key))}</li>)}</ul></details>)}</div>
  </Modal>;
}

interface Written { title: string; seconds: number; join: string; prompt: string }
export interface NewPerson { kind?: "" | "place" | "prop"; name: string; desc: string; head?: { text: string; of: string }; style: string; voice: string; line: string }
/** What the picture page is set to, so a dialog that draws can show and change it. */
export interface PictureSet { p: Params; set: (x: Params) => void; recipes: RecipeRow[] }
function DrawWith({ picture, models }: { picture: PictureSet; models: string[] }) {
  const t = useT();
  return <div className="row2">
    <label className="field"><span className="field-l">{t("script.drawRecipe")}</span><Pick value={picture.p._recipe ?? ""} empty={t("recipe.none")} options={picture.recipes.map((r) => r.name)} onChange={(name) => picture.set({ ...(picture.recipes.find((r) => r.name === name)?.fields ?? {}), _recipe: name })} /></label>
    <label className="field"><span className="field-l">{t("script.drawModel")}</span><Pick value={picture.p.checkpoint ?? ""} empty={t("script.drawNone")} options={models} onChange={(checkpoint) => picture.set({ checkpoint })} /></label></div>;
}

/** Stills for the shots of a route, before anything is rendered. `only`: one shot, with the words its picture is drawn from. */
export function BoardDialog({ project, route, only, picture, models, onGo, onClose }: { project: Project; route: Route; only?: Shot; picture: PictureSet; models: string[]; onGo: (b: Record<string, unknown>) => void; onClose: () => void }) {
  const t = useT();
  const all = route.ids.filter((id) => project.shots[id] && !project.shots[id].clip), left = all.filter((id) => !project.shots[id].board), old = all.filter((id) => project.old_stills?.[route.id]?.includes(id));
  const [which, setWhich] = useState(left.length ? "left" : old.length ? "old" : "all");
  const [count, setCount] = useState(1);
  const [use, setUse] = useState(false);
  const [words, setWords] = useState(() => String(project.assets.find((a) => a.file === only?.board)?.params?.prompt ?? ""));
  const shots = only ? [only.id] : which === "left" ? left : which === "old" ? old : all;
  return (
    <Modal title={only ? `${t("board.title")} · ${only.name}` : t("board.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button>
      <button className="primary" disabled={!shots.length} onClick={() => onGo({ shots, count, use, image: picture.p, ...(only && words.trim() ? { prompts: { [only.id]: words.trim() } } : {}) })}>{t("board.go", { n: shots.length * count })}</button></>}>
      <p className="hint" style={{ marginTop: 0 }}>{t("board.h")}</p>
      {only ? <label className="field"><span className="field-l">{t("board.words")}</span><textarea rows={5} value={words} placeholder={t("board.words.ph")} onChange={(e) => setWords(e.target.value)} /></label>
        : <div className="field"><Tabs value={which} onChange={setWhich} items={[["left", t("board.left", { n: left.length })], ...(old.length ? [["old", t("board.old", { n: old.length })] as [string, string]] : []), ["all", t("board.all", { n: all.length })]]} /></div>}
      <DrawWith picture={picture} models={models} />
      <div className="row2"><N label={t("board.count")} value={count} empty={1} onSet={(v) => setCount(Math.max(1, Math.min(8, Math.round(v))))} /><label className="chk" style={{ alignSelf: "center" }} title={t("board.use.h")}><input type="checkbox" checked={use} onChange={(e) => setUse(e.target.checked)} /> {t("board.use")}</label></div>
    </Modal>
  );
}

export function ScriptDialog({ picture, models, recipes, setParams, core, project, onUse, onClose, fail }: { picture: PictureSet; models: string[]; recipes: RecipeRow[]; setParams: (p: Params) => void; core: Core; project: Project; onUse: (look: string, shots: Written[], people: NewPerson[], make: boolean, draft: boolean, voices: boolean, music: boolean, boards: boolean) => void; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT();
  const own = (project.characters ?? []).filter((c) => c.name);
  const [find, setFind] = useState(() => localStorage.getItem("fh.script.find") !== "0");
  useEffect(() => localStorage.setItem("fh.script.find", find ? "1" : "0"), [find]);
  const [make, setMake] = useState(true);
  const [draft, setDraft] = useState(false);
  const [boards, setBoards] = useState(false);
  const [voices, setVoices] = useState(false);
  const [music, setMusic] = useState(false);
  const [people, setPeople] = useState<NewPerson[] | null>(null);        // found in the script, not made yet
  const person = (i: number, x: Partial<NewPerson>) => people && setPeople(people.map((p, j) => (j === i ? { ...p, ...x } : p)));
  const [script, setScript] = useState(() => localStorage.getItem(`fh.script.${project.id}`) ?? "");
  const [before, setBefore] = useState(() => localStorage.getItem(`fh.before.${project.id}`) ?? project.before ?? "");       // what the last episode told
  useEffect(() => { if (project.before) localStorage.setItem(`fh.before.${project.id}`, before); }, [before, project]);
  const [count, setCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<{ look: string; shots: Written[] } | null>(null);
  useEffect(() => localStorage.setItem(`fh.script.${project.id}`, script), [script, project.id]);
  const split = () => {
    const ready = shotsFrom(script);          // a shot list needs no writing
    if (ready) return setOut(ready);
    setBusy(true);
    void (async () => {
      let found = people;
      if (find && !found) { found = (await core.req<{ people: NewPerson[] }>("POST", `/api/projects/${encodeURIComponent(project.id)}/cast/write`, { text: script, many: true })).people; setPeople(found); }
      setOut(await core.req<typeof out>("POST", "/api/script/split", { script, count, ...(project.before ? { before } : {}), look: project.defaults?.style ?? "", rules: briefOf(project), people: [...own, ...(find ? found ?? [] : [])].map((c) => ({ name: c.name, desc: c.desc, kind: c.kind ?? "" })) }));
    })().catch(fail).finally(() => setBusy(false)); };
  const fresh = find ? (people ?? []).filter((p) => p.name.trim() && !own.some((c) => c.name === p.name)) : [];
  const put = (i: number, x: Partial<Written>) => out && setOut({ ...out, shots: out.shots.map((s, j) => (j === i ? { ...s, ...x } : s)) });
  return (
    <Modal keep title={t("script.title")} onClose={onClose} foot={<>{out && <div className="foot-ticks"><label className="chk" title={t("board.h")}><input type="checkbox" checked={boards} onChange={(e) => { setBoards(e.target.checked); if (e.target.checked) setDraft(false); }} /> {t("script.boards")}</label><label className="chk" title={t("script.draft.h")}><input type="checkbox" checked={draft} onChange={(e) => { setDraft(e.target.checked); if (e.target.checked) setBoards(false); }} /> {t("script.draft")}</label>{(draft || boards) && <label className="chk" title={t(boards ? "script.voices.boards" : "voice.first.h")}><input type="checkbox" checked={voices} onChange={(e) => setVoices(e.target.checked)} /> {t("script.voices")}</label>}{draft && <label className="chk" title={t("script.music.h")}><input type="checkbox" checked={music} onChange={(e) => setMusic(e.target.checked)} /> {t("script.music")}</label>}</div>}<button onClick={onClose}>{t("act.cancel")}</button><button disabled={busy || !script.trim()} className={out ? "" : "primary"} onClick={split}>{t(busy ? "ai.busy" : out ? "script.again" : shotsFrom(script) ? "script.read" : "script.split")}</button>
      {out && <button className="primary" disabled={!out.shots.length} onClick={() => onUse(out.look, out.shots, fresh, make, draft, voices, music, boards)}>{t("script.use", { n: out.shots.length })}</button>}</>}>
      {!out && <><textarea autoFocus rows={12} placeholder={t("script.ph")} value={script} onChange={(e) => setScript(e.target.value)} /><div className="row2" style={{ marginTop: 8 }}><N label={t("script.count")} value={count || null} empty={0} onSet={(v) => setCount(Math.max(0, Math.round(v)))} /><span className="hint" style={{ alignSelf: "end" }}>{t("script.help")}</span></div>
        <button className="tiny" title={t("script.open.h")} onClick={() => void openTextFile(core).then(setScript).catch(fail)}>{t("script.open")}</button>
        <label className="chk" title={t("script.find.h")}><input type="checkbox" checked={find} onChange={(e) => setFind(e.target.checked)} /> {t("script.find")}</label>
        {own.length > 0 && <div className="hint">{t("script.known", { n: own.map((c) => `@${c.name}`).join(" ") })}</div>}
        {project.before && <label className="field" style={{ marginTop: 8 }}><span className="field-l">{t("script.before")}</span><textarea rows={5} value={before} title={t("script.before.h")} onChange={(e) => setBefore(e.target.value)} /></label>}</>}
      {out && fresh.length > 0 && <div className="script-cast"><span className="field-l">{t("script.cast", { n: fresh.length })}</span>
        {people!.map((p, i) => fresh.includes(p) && <div key={i} className="script-shot"><div className="row3" style={{ gridTemplateColumns: "140px 1fr auto" }}><input value={p.name} readOnly title={t("script.nameIn")} />{p.kind ? <span className="dim">{t(`char.k.${p.kind}`)}</span> : <input value={p.voice} title={t("char.voiceSay")} placeholder={t("char.voiceSay")} onChange={(e) => person(i, { voice: e.target.value })} />}
          <button className="ghost tiny" title={t("script.noPerson")} onClick={() => setPeople(people!.filter((_, j) => j !== i))}>×</button></div>
          <textarea rows={2} value={p.desc} onChange={(e) => person(i, { desc: e.target.value })} /></div>)}
        <label className="chk" title={t("char.all.h")}><input type="checkbox" checked={make} onChange={(e) => setMake(e.target.checked)} /> {t("script.make")}</label>
        </div>}
      {out && ((fresh.length > 0 && make) || boards) && <DrawWith picture={picture} models={models} />}
      {out && !Object.keys(project.shots).length && <SceneRender p={project.defaults?.params ?? {}} recipes={recipes} set={setParams} />}
      {out && <><label className="field"><span className="field-l">{t("script.look")}</span><textarea rows={2} value={out.look} onChange={(e) => setOut({ ...out, look: e.target.value })} /></label>
        {out.shots.map((s, i) => <div key={i} className="script-shot"><div className="row3" style={{ gridTemplateColumns: "1fr 70px 110px auto" }}><input value={s.title} onChange={(e) => put(i, { title: e.target.value })} /><input inputMode="decimal" value={s.seconds} onChange={(e) => put(i, { seconds: Number(e.target.value) || 0 })} />
          <select value={i ? s.join : "cut"} disabled={!i} onChange={(e) => put(i, { join: e.target.value })}><option value="cut">{t("join.cut")}</option><option value="continue">{t("act.continue")}</option></select><button className="ghost tiny" onClick={() => setOut({ ...out, shots: out.shots.filter((_, j) => j !== i) })}>×</button></div>
          <textarea rows={3} value={s.prompt} onChange={(e) => put(i, { prompt: e.target.value })} /></div>)}</>}
    </Modal>
  );
}

/** The music engine as it is set on the sound page. */
export function musicEngine(pid: string): Record<string, unknown> {
  let form: Record<string, unknown> = {};
  try { form = JSON.parse(localStorage.getItem(`fh.sound.${pid}`) ?? "{}").music ?? {}; } catch { /* nothing kept */ }
  return Object.fromEntries(["model", "lora", "lora_scale", "dit_lora", "dit_lora_scale", "precision", "staged"].flatMap((k) => (form[k] === undefined ? [] : [[k, form[k]]])));
}

/** Music for the whole route: a wish, or a finished description; empty: written from what happens in the film. */
export function ScoreDialog({ core, project, route, onGo, onClose, fail }: { core: Core; project: Project; route: Route; onGo: (b: Record<string, unknown>) => void; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT();
  const [b, setB] = useState({ wish: "", style: "", title: "", duck: true, volume: 60 });
  const [busy, setBusy] = useState(false);
  const go = () => {
    onGo({ ...b, volume: b.volume / 100, params: musicEngine(project.id) });
  };
  return (
    <Modal keep title={t("score.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={busy} onClick={go}>{t("score.go")}</button></>}>
      <label className="field"><span className="field-l">{t("score.wish")}</span><input autoFocus value={b.wish} placeholder={t("score.wish.ph")} onChange={(e) => setB({ ...b, wish: e.target.value })} /></label>
      <label className="field"><span className="field-l">{t("score.style")}</span><textarea rows={5} value={b.style} placeholder={t("score.style.ph")} onChange={(e) => setB({ ...b, style: e.target.value })} /></label>
      <button className="tiny" disabled={busy} onClick={() => { setBusy(true); void core.req<{ title: string; style: string }>("POST", `/api/projects/${encodeURIComponent(project.id)}/routes/${route.id}/score/write`, { wish: b.wish }).then((r) => setB((x) => ({ ...x, ...r }))).catch(fail).finally(() => setBusy(false)); }}>{busy ? t("score.busy") : `✦ ${t("score.write")}`}</button>
      <div className="row2" style={{ marginTop: 10 }}><N label={t("score.volume")} value={b.volume} onSet={(volume) => setB({ ...b, volume: Math.max(1, Math.min(200, volume)) })} />
        <label className="field"><span className="field-l">&nbsp;</span><span className="chk" title={t("score.duck.h")}><input type="checkbox" checked={b.duck} onChange={(e) => setB({ ...b, duck: e.target.checked })} /> {t("score.duck")}</span></label></div>
    </Modal>
  );
}

/** Titles, description, tags and cover of the film on this route; kept with the route. */
export function PublishDialog({ core, project, route, save, pickPicture, draw, reload, onClose, fail }: { reload: () => Promise<unknown>; core: Core; project: Project; route: Route; save: (p: Partial<Publish>) => void; pickPicture: () => Promise<string>; draw: (prompt: string, on: string) => void; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT();
  const { names, LANGS } = useLangs();
  const [p, setP] = useState<Publish>({ titles: [], text: "", tags: [], cover: "", ...route.publish });
  const [ask, setAsk] = useState({ wish: "", language: "" });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const put = (x: Partial<Publish>) => { setP((o) => ({ ...o, ...x })); };
  const copy = (k: string, text: string) => void navigator.clipboard.writeText(text).then(() => { setDone(k); setTimeout(() => setDone(""), 1200); }).catch(fail);
  const button = (k: string, text: string) => <button type="button" className="ghost tiny" disabled={!text} onClick={() => copy(k, text)}>{t(done === k ? "pub.copied" : "cmd.copy")}</button>;
  const keep = () => save({ ...p, titles: p.titles.map((x) => x.trim()).filter(Boolean) });
  const write = () => { setBusy(true); void core.req<Publish>("POST", `/api/projects/${encodeURIComponent(project.id)}/routes/${route.id}/publish/write`, ask).then(put).catch(fail).finally(() => setBusy(false)); };
  const tags = p.tags.map((x) => `#${x}`).join(" ");
  const [frames, setFrames] = useState(false);
  const [words, setWords] = useState(() => project.films?.find((f) => f.route === route.id)?.name ?? project.name);
  const view = forRoute(project, route.id), shown = route.ids.map((id) => view.shots[id]).flatMap((s) => { const k = s && activeTake(s); return k?.kind === "video" ? [{ s, k }] : []; });
  const moments = shown.flatMap(({ s, k }) => { const from = k.trim?.in ?? 0, to = k.trim?.out ?? (k.frames ?? 24) / 24; return (shown.length > 12 ? [0.5] : [0.12, 0.5, 0.88]).map((x) => ({ s, k, at: from + (to - from) * x })); });
  const frame = (m: (typeof moments)[number]) => void core.req<{ file: string }>("POST", `/api/projects/${encodeURIComponent(project.id)}/frame`, { shot: m.s.id, take: m.k.id, route: route.id, at: Math.round(m.at * 24) }).then((a) => { put({ picture: a.file }); setFrames(false); return reload(); }).catch(fail);
  const letter = () => { keep(); draw(`Keep the picture exactly as it is: the same people, faces, poses, place, light and style. Add the title "${words.trim()}" in large, bold hand-lettered characters inside the emptiest part of the picture, beside the people and not touching them, on two lines if it is long; cream white with a dark outline, easy to read at a small size. No other text.`, p.picture ?? ""); onClose(); };
  return (
    <Modal keep title={t("pub.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={busy} onClick={() => { keep(); onClose(); }}>{t("pub.save")}</button></>}>
      <div className="row3" style={{ gridTemplateColumns: "1fr 120px auto", alignItems: "end" }}>
        <label className="field"><span className="field-l">{t("pub.wish")}</span><input value={ask.wish} placeholder={t("pub.wish.ph")} onChange={(e) => setAsk({ ...ask, wish: e.target.value })} /></label>
        <label className="field"><span className="field-l">{t("snd.language")}</span><select value={ask.language} onChange={(e) => setAsk({ ...ask, language: e.target.value })}>{["", ...LANGS].map((l) => <option key={l} value={l}>{l ? names[l] : t("snd.auto")}</option>)}</select></label>
        <button className={p.titles.length ? "" : "primary"} style={{ marginBottom: 10 }} disabled={busy} onClick={write}>{busy ? t("ai.busy") : `✦ ${t(p.titles.length ? "pub.again" : "pub.write")}`}</button></div>
      <div className="field"><span className="field-l">{t("pub.titles")}</span>{[0, 1, 2].map((i) => <div key={i} className="lookrow" style={{ marginBottom: 4 }}><input value={p.titles[i] ?? ""} onChange={(e) => put({ titles: Array.from({ length: Math.max(3, p.titles.length) }, (_, j) => (j === i ? e.target.value : p.titles[j] ?? "")) })} />{button(`t${i}`, p.titles[i] ?? "")}</div>)}</div>
      <label className="field"><span className="field-l">{t("pub.text")} {button("text", p.text)}</span><textarea rows={4} value={p.text} onChange={(e) => put({ text: e.target.value })} /></label>
      <label className="field"><span className="field-l">{t("pub.tags")} {button("tags", tags)}</span><input value={p.tags.join(" ")} onChange={(e) => put({ tags: e.target.value.split(/[\s,，#]+/) })} onBlur={() => put({ tags: p.tags.filter(Boolean) })} /></label>
      <div className="row2" style={{ gridTemplateColumns: "1fr 150px" }}>
        <label className="field"><span className="field-l">{t("pub.cover")}</span><textarea rows={5} value={p.cover} onChange={(e) => put({ cover: e.target.value })} />
          <span className="btnrow" style={{ marginTop: 6 }}><button type="button" className="tiny" disabled={!p.cover.trim()} title={t("pub.draw.h")} onClick={() => { keep(); draw(p.cover.trim(), ""); onClose(); }}>{t("pub.draw")}</button></span></label>
        <div className="field"><span className="field-l">{t("pub.picture")}</span>{p.picture && <img src={fileUrl(core, project, p.picture)} alt="" style={{ width: "100%", borderRadius: 6 }} />}
          <span className="btnrow"><button className="tiny" onClick={() => void pickPicture().then((picture) => picture && put({ picture }))}>{t("pub.pick")}</button>{!!moments.length && <button className={`tiny ${frames ? "on" : ""}`} onClick={() => setFrames(!frames)}>{t("pub.fromFilm")}</button>}{p.picture && <button className="tiny" onClick={() => put({ picture: "" })}>×</button>}</span></div></div>
      {frames && <div className="pub-frames">{moments.map((m, i) => <img key={i} src={`${fileUrl(core, project, m.k.file)}&thumb=1&at=${m.at.toFixed(2)}`} alt="" loading="lazy" title={m.s.name} onClick={() => frame(m)} />)}</div>}
      {p.picture && <div className="lookrow"><input value={words} aria-label={t("pub.words")} placeholder={t("pub.words")} onChange={(e) => setWords(e.target.value)} /><button className="tiny" disabled={!words.trim() || busy} title={t("pub.letter.h")} onClick={letter}>{t("pub.letter")}</button></div>}
    </Modal>
  );
}

const hasKit = (r: Route) => !!(r.publish?.titles?.length || r.publish?.picture);
interface Caps { how: "" | "burn" | "srt" | "both"; font: string; size: number; color: string; bottom: number; names: boolean; lang: string; both: boolean; fill: boolean }
const CAPS: Caps = { how: "", font: "", size: 0, color: "#ffffff", bottom: 0, names: false, lang: "", both: false, fill: false };

export function ExportDialog({ project, route, first, last, size, onGo, onClose }: {
  project: Project; route: Route; first?: string; last?: string; size: string; onGo: (b: Record<string, unknown>) => void; onClose: () => void;
}) {
  const t = useT();
  const s = route.settings ?? {};
  const [as, setAs] = useState<"film" | "xml">("film"), xml = as === "xml";
  const [b, setB] = useState({ first: first ?? route.ids[0], last: last ?? route.ids[route.ids.length - 1], crf: 16, size: "", fit: localStorage.getItem("fh.fit") ?? "", clear: "", kit: hasKit(route), loudness: Number(localStorage.getItem("fh.loudness") ?? 0), gaps: !route.ids.some((id) => currentTake(project.shots[id])), names: localStorage.getItem("fh.names") === "1" });
  const open = route.ids.filter((id) => !currentTake(project.shots[id])).length;
  const [seam, setSeam] = useState(s);
  const { names, LANGS } = useLangs();
  const [caps, setCaps] = useState<Caps>(() => { try { return { ...CAPS, ...JSON.parse(localStorage.getItem("fh.captions") ?? "{}") }; } catch { return CAPS; } });
  const cap = (x: Partial<Caps>) => { const n = { ...caps, ...x }; setCaps(n); localStorage.setItem("fh.captions", JSON.stringify(n)); };
  const pick = (k: "first" | "last") => <label className="field"><span className="field-l">{t(`export.${k}`)}</span><select value={b[k]} onChange={(e) => setB({ ...b, [k]: e.target.value })}>{route.ids.map((id, i) => <option key={id} value={id}>{i + 1}. {project.shots[id]?.name}</option>)}</select></label>;
  const go = async () => { const dst = await pickSavePath(`${project.name}_${routeLabel(project, route)}.${xml ? "xml" : b.clear ? "webm" : "mp4"}`.replace(/[\\/:*?"<>|#]/g, "_")); if (dst) onGo({ ...b, color: seam.seam_color !== false, rife: !!seam.seam_rife, local: !!seam.seam_local, overlap: seam.seam_overlap ?? "", captions: caps, dst }); };
  return (
    <Modal title={t("export.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" onClick={() => void go()}>{t("export.go")}</button></>}>
      <Tabs value={as} onChange={setAs} items={[["film", t("export.film")], ["xml", t("export.xml")]]} />
      {xml && <div className="hint" style={{ marginBottom: 10 }}>{t("export.xml.h")}</div>}
      <div className="row2">{pick("first")}{pick("last")}</div>
      {!xml && <><div className="row2"><label className="field"><span className="field-l">{t("f.size")}</span><input value={b.size} list="export-sizes" placeholder={size || "768x1344"} onChange={(e) => setB({ ...b, size: e.target.value.trim() })} /></label><N label={t("f.crf")} value={b.crf} onSet={(crf) => setB({ ...b, crf })} /></div>
      <datalist id="export-sizes">{["1080x1920", "1920x1080", "1080x1080", "1080x1440", "720x1280", "1280x720"].map((v) => <option key={v} value={v} />)}</datalist>
      {b.size && <label className="field" title={t("export.fit.h")}><span className="field-l">{t("export.fit")}</span><select value={b.fit} onChange={(e) => { localStorage.setItem("fh.fit", e.target.value); setB({ ...b, fit: e.target.value }); }}>{(["", "blur", "pad"] as const).map((k) => <option key={k} value={k}>{t(`export.fit.${k || "cut"}`)}</option>)}</select></label>}
      <div className="row2"><label className="field"><span className="field-l">{t("export.back")}</span><select value={b.clear} onChange={(e) => setB({ ...b, clear: e.target.value })}><option value="">{t("export.back.keep")}</option><option value="flat">{t("export.back.flat")}</option><option value="black">{t("export.back.black")}</option></select>{b.clear && <span className="field-h">{t("export.back.h")}</span>}</label><label className="field" title={t("export.loud.h")}><span className="field-l">{t("export.loud")}</span><select value={b.loudness} onChange={(e) => { localStorage.setItem("fh.loudness", e.target.value); setB({ ...b, loudness: Number(e.target.value) }); }}>{([0, -14, -16, -23] as const).map((l) => <option key={l} value={l}>{t(`export.loud.${-l}` as Key)}</option>)}</select></label></div>
      <SeamOptions s={seam} set={(x) => setSeam({ ...seam, ...x })} /></>}
      {open > 0 && <label className="chk" style={{ marginBottom: 10 }} title={t("export.gaps.h")}><input type="checkbox" checked={b.gaps} onChange={(e) => setB({ ...b, gaps: e.target.checked })} /> {t("export.gaps", { n: open })}</label>}
      {!xml && open > 0 && b.gaps && <label className="chk" style={{ marginBottom: 10 }} title={t("export.names.h")}><input type="checkbox" checked={b.names} onChange={(e) => { localStorage.setItem("fh.names", e.target.checked ? "1" : ""); setB({ ...b, names: e.target.checked }); }} /> {t("export.names")}</label>}
      {!xml && hasKit(route) && <label className="chk" style={{ marginBottom: 10 }} title={t("export.kit.h")}><input type="checkbox" checked={b.kit} onChange={(e) => setB({ ...b, kit: e.target.checked })} /> {t("export.kit")}</label>}
      <label className="field"><span className="field-l">{t("cap.title")}</span><select value={xml && caps.how ? "srt" : caps.how} onChange={(e) => cap({ how: e.target.value as Caps["how"] })}>{((xml ? ["", "srt"] : ["", "burn", "srt", "both"]) as Caps["how"][]).map((k) => <option key={k} value={k}>{t(`cap.${k || "none"}`)}</option>)}</select>{caps.how && <span className="field-h">{t("cap.h")}</span>}</label>
      {caps.how && <div className="row2"><label className="field"><span className="field-l">{t("cap.lang")}</span><select value={caps.lang} onChange={(e) => cap({ lang: e.target.value })}>{["", ...LANGS].map((l) => <option key={l} value={l}>{l ? names[l] : t("cap.asSaid")}</option>)}</select></label>
        {caps.lang ? <label className="chk" style={{ alignSelf: "center" }}><input type="checkbox" checked={caps.both} onChange={(e) => cap({ both: e.target.checked })} /> {t("cap.twoRows")}</label> : <span />}</div>}
      {caps.how && <label className="chk" style={{ marginBottom: 10 }}><input type="checkbox" checked={caps.names} onChange={(e) => cap({ names: e.target.checked })} /> {t("cap.names")}</label>}
      {!xml && ["burn", "both"].includes(caps.how) && (!caps.lang || caps.both) && <label className="chk" style={{ marginBottom: 10 }} title={t("cap.fill.h")}><input type="checkbox" checked={caps.fill} onChange={(e) => cap({ fill: e.target.checked })} /> {t("cap.fill")}</label>}
      {!xml && ["burn", "both"].includes(caps.how) && <div className="row2">
        <label className="field"><span className="field-l">{t("cap.font")}</span><input value={caps.font} placeholder="Microsoft YaHei" onChange={(e) => cap({ font: e.target.value })} /></label>
        <label className="field"><span className="field-l">{t("cap.color")}</span><input type="color" value={caps.color} onChange={(e) => cap({ color: e.target.value })} /></label>
        <N label={t("cap.size")} value={caps.size || null} empty={0} onSet={(size) => cap({ size: Math.max(0, Math.min(30, size)) })} /><N label={t("cap.bottom")} value={caps.bottom || null} empty={0} onSet={(bottom) => cap({ bottom: Math.max(0, Math.min(90, bottom)) })} />
      </div>}
    </Modal>
  );
}

interface Revision { id: string; time: number; shots: number; takes: number; changed: string[] }
/** Earlier states of the project, newest first. */
export function HistoryDialog({ core, pid, onBack, onClose, fail }: { core: Core; pid: string; onBack: (id: string, when: string) => void; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT();
  const [rows, setRows] = useState<Revision[] | null>(null);
  useEffect(() => { void core.req<Revision[]>("GET", `/api/projects/${encodeURIComponent(pid)}/revisions`).then(setRows).catch(fail); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const when = (r: Revision) => new Date(r.time * 1000).toLocaleString(undefined, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return <Modal title={t("proj.history")} onClose={onClose}>
    <div className="hint">{t("proj.history.h")}</div>
    <div className="revs">{!rows && <span className="dim">{t("proj.history.wait")}</span>}{rows?.map((r, i) => <div key={r.id} className="rev"><b>{when(r)}</b><span title={r.changed.join("，")}>{r.changed.join("，") || <span className="dim">{t("ins.shotsN", { a: r.shots, b: r.takes })}</span>}</span>
      {i ? <button className="tiny" onClick={() => onBack(r.id, when(r))}>{t("proj.history.back")}</button> : <span className="dim">{t("proj.history.now")}</span>}</div>)}</div>
  </Modal>;
}

/** Only the ticked shots of a route are rendered. */
export function SomeShots({ shots, states, on, onGo, onClose }: { shots: Shot[]; states: Record<string, CardState>; on?: string; onGo: (ids: string[], final: boolean) => void; onClose: () => void }) {
  const t = useT(), [picked, setPicked] = useState<string[]>(() => (on && shots.some((s) => s.id === on) ? [on] : []));
  const go = (final: boolean) => { onClose(); onGo(shots.map((s) => s.id).filter((x) => picked.includes(x)), final); };
  return <Modal title={t("some.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button disabled={!picked.length} onClick={() => go(false)}>{t("act.draft")}</button><button className="primary" disabled={!picked.length} onClick={() => go(true)}>{t("act.final")}</button></>}>
    <div className="btnrow"><button className="tiny" onClick={() => setPicked(shots.map((s) => s.id))}>{t("some.all")}</button><button className="tiny" onClick={() => setPicked([])}>{t("some.none")}</button><span className="dim">{t("some.n", { n: picked.length })}</span></div>
    <div className="seg-list some">{shots.map((s, i) => <div key={s.id}><label className="chk"><input type="checkbox" checked={picked.includes(s.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, s.id] : picked.filter((x) => x !== s.id))} /> {i + 1} · {s.name}</label><span className="grow" /><span className="dim">{states[s.id] && states[s.id] !== "ok" ? t((states[s.id] === "none" ? "some.empty" : `some.${states[s.id]}`) as Key) : ""}</span></div>)}</div>
  </Modal>;
}
