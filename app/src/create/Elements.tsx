// The extraction page: what to take out of a video, the ways of taking it side by side, which stretch and who.
import { useEffect, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Job } from "../lib/api";
import { ClipEditor, CutButton } from "./ClipEditor";
import { FOLLOWS, GROUPS, NEEDS, partsOf, gives, type Group, type Take } from "./takeout";
import { path, size, type Found, type Parts, type Shape } from "./FaceMotion";
import { JobBar, useFinder } from "./finder";
import { fileKind, fileUrl } from "./model";
import { clock } from "./segments";
import { FormCtx, Section, Slot, useForm, type FormApi } from "./ShotForm";
import { NumBox } from "./ui";

export interface Pick { at: number; shapes: Shape[]; text?: string }
export interface Note { id: string; name: string; text: string }

function Choice({ name, options }: { name: string; options: string[] }) {
  const { p, set } = useForm(), t = useT();
  return <label className="field"><span className="field-l">{t(`el.${name}` as Key)}</span><select value={String(p[name])} onChange={(e) => set({ [name]: e.target.value })}>{options.map((o) => <option key={o} value={o}>{t(`el.${name}.${o}` as Key)}</option>)}</select></label>;
}

export function ElementsForm({ api, jobs, fail, on, notes, onNote }: { api: FormApi; jobs: Job[]; fail: (e: unknown) => void; on: Take[]; notes: Note[]; onNote: (n: Note, what: "drop" | "prompt") => void }) {
  return <FormCtx.Provider value={api}><Form jobs={jobs} fail={fail} on={on} notes={notes} onNote={onNote} /></FormCtx.Provider>;
}

function Form({ jobs, fail, on, notes, onNote }: { jobs: Job[]; fail: (e: unknown) => void; on: Take[]; notes: Note[]; onNote: (n: Note, what: "drop" | "prompt") => void }) {
  const { core, project, p, set } = useForm(), t = useT();
  const file = String(p.file ?? ""), kind = fileKind(file), video = kind === "video", image = kind === "image", length = Number(p.length) || 0;
  const [cutting, setCutting] = useState(false), [looking, setLooking] = useState(false);
  const group = (p.group ?? "motion") as Group, parts = partsOf(p, length);
  const flip = (k: Take) => set({ on: on.includes(k) ? on.filter((x) => x !== k) : [...on, k] });
  const cuts = () => { setLooking(true); void core.req<{ cuts: number[] }>("POST", `/api/projects/${encodeURIComponent(project.id)}/cuts`, { file }).then((r) => set({ cuts: r.cuts, cuts_of: file })).catch(fail).finally(() => setLooking(false)); };
  const wantsCuts = !!file && video && p.split === "cuts" && p.cuts_of !== file;
  useEffect(() => { if (wantsCuts && !looking) cuts(); }, [wantsCuts]);          // eslint-disable-line react-hooks/exhaustive-deps
  const follows = on.some((k) => FOLLOWS.includes(k));
  return <div className="sw el">
    <Section title={t("el.s1")} open>
      <div className="sw-drops one"><Slot label="" empty={t("el.file.e")} value={file} accept={["video", "image", "audio"]} onSet={(v) => set({ file: v, from: 0, to: null, length: 0, cuts: [], cuts_of: "", pick: null, pick_at: undefined, who: "main" })}>
        {file && !image && <CutButton from={Number(p.from) || 0} to={p.to ?? null} onClick={() => setCutting(true)} />}</Slot></div>
      {file && !image && !length && <Length url={fileUrl(core, project, file)} video={video} onLength={(n) => set({ length: n })} />}
      {cutting && <ClipEditor file={file} cut={{ from: Number(p.from) || 0, to: p.to ?? null }} onSave={(c) => set({ from: c.from, to: c.to })} onClose={() => setCutting(false)} />}
      {file && !image && <>
        <div className="row2"><label className="field"><span className="field-l">{t("el.split")}</span><select value={String(p.split)} onChange={(e) => set({ split: e.target.value })}>{["off", ...(video ? ["cuts"] : []), "fixed"].map((o) => <option key={o} value={o}>{t(`el.split.${o}` as Key)}</option>)}</select></label>
          {p.split === "fixed" && <label className="field"><span className="field-l">{t("el.split_sec")}</span><NumBox value={Number(p.split_sec)} step={1} onSet={(v) => v >= 1 && set({ split_sec: v })} /></label>}</div>
        <div className="hint sw-note">{looking ? t("el.looking") : p.split === "off" ? t("el.one", { n: clock((parts[0]?.to ?? 0) - (parts[0]?.from ?? 0)) }) : t("el.parts", { n: parts.length })}</div>
        {parts.length > 1 && <div className="el-parts">{parts.map((x, i) => <span key={i} className="mono">{i + 1} · {x.from.toFixed(1)}–{x.to.toFixed(1)}s</span>)}</div>}</>}
    </Section>
    <Section title={t("el.s2")} open badge={on.length || undefined}>
      <div className="el-groups">{(Object.keys(GROUPS) as Group[]).map((g) => { const n = GROUPS[g].filter((k) => on.includes(k as Take)).length; return <button key={g} type="button" className={g === group ? "on" : ""} aria-pressed={g === group} onClick={() => set({ group: g })}>{t(`el.g.${g}`)}{n ? <i>{n}</i> : null}</button>; })}</div>
      <div className="hint sw-note">{t(`el.g.${group}.h`)}</div>
      <div className="el-ways">{(GROUPS[group] as readonly Take[]).map((k) => { const off = !!file && !gives(kind).includes(k); return <button key={k} type="button" disabled={off} className={on.includes(k) && !off ? "on" : ""} aria-pressed={on.includes(k)} onClick={() => flip(k)}>
        <b>{t(`el.${k}`)}</b>
        {(["good", "bad", "use"] as const).map((x) => <span key={x} className={x}><em>{t(`el.${x}`)}</em>{t(`el.${k}.${x}` as Key)}</span>)}</button>; })}</div>
      <Options on={on} group={group} still={image} />
    </Section>
    {follows && (video || image) && <Section title={t("el.s3")} open><Who jobs={jobs} fail={fail} parts={image ? 1 : parts.length} still={image} /></Section>}
    <Missing on={on} jobs={jobs} fail={fail} />
    {notes.length > 0 && <Section title={t("el.camera")} open>{notes.map((n) => <div key={n.id} className="el-note"><div className="row"><b className="grow clip1" title={n.name}>{n.name}</b>
      <button type="button" className="ghost tiny" onClick={() => void navigator.clipboard.writeText(n.text)}>{t("cmd.copy")}</button><button type="button" className="ghost tiny" title={t("el.toPrompt.h")} onClick={() => onNote(n, "prompt")}>{t("el.toPrompt")}</button><button type="button" className="ghost tiny" onClick={() => onNote(n, "drop")}>×</button></div>
      <pre>{n.text}</pre></div>)}</Section>}
  </div>;
}

/** How long it is, read once. */
function Length({ url, video, onLength }: { url: string; video: boolean; onLength: (n: number) => void }) {
  const read = (e: React.SyntheticEvent<HTMLMediaElement>) => { const d = e.currentTarget.duration; if (Number.isFinite(d) && d > 0) onLength(d); };
  return video ? <video src={url} preload="metadata" hidden onLoadedMetadata={read} /> : <audio src={url} preload="metadata" onLoadedMetadata={read} />;
}

function Options({ on, group, still }: { on: Take[]; group: Group; still: boolean }) {
  const { p, set } = useForm(), t = useT(), has = (k: Take) => on.includes(k) && (GROUPS[group] as readonly string[]).includes(k);
  return <>
    {has("grey") && !still && <><label className="chk"><input type="checkbox" checked={!!p.head} onChange={(e) => set({ head: e.target.checked })} /> {t("sw.mo_head")}</label>
      {p.head && <label className="field" title={t("sw.mo_scale.h")}><span className="field-l">{t("sw.mo_scale")}</span><NumBox value={Number(p.scale)} step={.1} onSet={(v) => set({ scale: Math.max(.1, Math.min(2, v)) })} /></label>}</>}
    {has("edges") && <Choice name="detail" options={["few", "normal", "many"]} />}
    {has("cut") && <div className="row2"><Choice name="as" options={["thing", "mask", "rest"]} />{p.as !== "mask" && <Choice name="back" options={["green", "black", "white", "grey"]} />}</div>}
    {has("camera") && <Choice name="tongue" options={["en", "zh"]} />}
    {has("frame") && <div className="row2"><Choice name="which" options={["first", "last", "at"]} />{p.which === "at" && <label className="field"><span className="field-l">{t("el.which.sec")}</span><NumBox value={Number(p.which_at)} step={.1} onSet={(v) => set({ which_at: Math.max(0, v) })} /></label>}</div>}
    {has("words") && <Choice name="lang" options={["", "zh", "en", "ja", "ko", "yue"]} />}
  </>;
}

/** Who or what is meant: the main person, everyone, or what is picked by a click or a few words; what was found is shown before anything is taken. */
function Who({ jobs, fail, parts, still }: { jobs: Job[]; fail: (e: unknown) => void; parts: number; still: boolean }) {
  const { core, project, p, set } = useForm(), t = useT();
  const own = p.who === "pick", finder = useFinder({ core, pid: project.id, jobs, fail, on: own });
  const [found, setFound] = useState<Found | null>(null), [busy, setBusy] = useState(false), [none, setNone] = useState(false), [called, setCalled] = useState("");
  const at = still ? 0 : Number(p.pick_at ?? p.from) || 0, pick: Pick | null = p.pick ?? null, text = String(p.pick_text ?? "");
  const ask = async (q: { point?: [number, number]; text?: string }) => {
    setBusy(true); setNone(false); setCalled("");
    try {
      const named = q.text ? (await core.req<{ text: string }>("POST", "/api/elements/name", { text: q.text })).text : "";
      const x = await finder.ask({ file: p.file, at, ...q, ...(named ? { text: named } : {}), ...(q.point ? { thing: !!p.pick_thing } : {}) });
      if (!q.point && !q.text) return setFound(x);
      if (named && named !== q.text) setCalled(named);
      if (!x.people.length) return setNone(true);
      const had = pick && pick.at === at ? pick.shapes : [];
      set({ pick: { at, shapes: (q.text ? x.people.map((y) => y.shape) : [...had, x.people[0].shape]).slice(0, 4), ...(q.text ? { text: q.text } : {}) } });
    } catch (e) { if ((e as Error).message) fail(e); } finally { setBusy(false); }
  };
  useEffect(() => { if (!own || !finder.ready || !p.file) return; setFound(null); const wait = setTimeout(() => void ask({}), 300); return () => clearTimeout(wait); }, [own, finder.ready, p.file, at]);          // eslint-disable-line react-hooks/exhaustive-deps
  return <>
    <label className="field"><select aria-label={t("el.s3")} value={String(p.who)} onChange={(e) => set({ who: e.target.value })}>{["main", "all", "pick"].map((k) => <option key={k} value={k}>{t(`el.who.${k}` as Key)}</option>)}</select></label>
    {own && finder.parts && finder.ready && <>
      <form className="el-find" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) void ask({ text: text.trim() }); }}><input value={text} placeholder={t("el.find.e")} onChange={(e) => set({ pick_text: e.target.value })} /><button type="submit" className="tiny" disabled={!text.trim() || busy}>{t("el.find")}</button></form>
      <div className="row2">{!still && <label className="field"><span className="field-l">{t("el.pick_at")}</span><NumBox value={Number(at.toFixed(2))} step={.5} onSet={(v) => set({ pick_at: Math.max(0, v), pick: null })} /></label>}
        <label className="chk el-thing"><input type="checkbox" checked={!!p.pick_thing} onChange={(e) => set({ pick_thing: e.target.checked })} /> {t("el.pick_thing")}</label></div>
      <div className={`fm-pick el-pick ${busy ? "busy" : ""}`}>{found?.picture ? <><img src={core.mediaUrl(found.picture)} alt="" draggable={false} />
        <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" onClick={(e) => { if (busy) return; const r = e.currentTarget.getBoundingClientRect(); void ask({ point: [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height] }); }}>
          {!p.pick_thing && found.people.map((x, i) => <path key={i} d={path(x.shape)} onClick={(e) => { e.stopPropagation(); if (!busy) set({ pick: { at, shapes: [...(pick?.at === at ? pick.shapes : []), x.shape].slice(-4) } }); }} />)}
          {pick?.at === at && pick.shapes.map((x, i) => <path key={`p${i}`} className="c0" d={path(x)} onClick={(e) => { e.stopPropagation(); const left = pick.shapes.filter((_, j) => j !== i); set({ pick: left.length ? { at, shapes: left } : null }); }} />)}
        </svg></> : <div className="slot-empty">{t("el.looking.who")}</div>}</div>
      <div className={`hint sw-note ${none || !pick ? "warn" : ""}`}>{called ? `${called} · ` : ""}{none ? t("el.none") : pick ? t("el.picked", { n: pick.shapes.length }) : t("el.pick.h")}</div>
    </>}
    {parts > 1 && <div className="hint sw-note">{t("el.within")}</div>}
  </>;
}

/** What is not installed yet, for what is chosen. */
function Missing({ on, jobs, fail }: { on: Take[]; jobs: Job[]; fail: (e: unknown) => void }) {
  const { core, p } = useForm(), t = useT();
  const [parts, setParts] = useState<Parts | null>(null), ended = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length;
  const wants = [...new Set(on.flatMap((k) => NEEDS[k] ?? []).concat(on.includes("grey") && p.head ? ["face"] : [], p.who === "pick" && on.some((k) => FOLLOWS.includes(k)) ? ["people"] : []))];
  useEffect(() => { if (wants.length) core.req<Parts>("GET", "/api/face").then(setParts).catch(fail); }, [core, ended, wants.length > 0]);          // eslint-disable-line react-hooks/exhaustive-deps
  if (!parts || !wants.length) return null;
  const lack = wants.filter((k) => k !== "face" && !parts.parts[k]?.here), noFace = wants.includes("face") && !parts.models;
  if (parts.libraries && !lack.length && !noFace) return null;
  const bytes = lack.reduce((a, k) => a + (parts.parts[k]?.bytes ?? 0), 0) + (parts.libraries ? 0 : 2e9) + (noFace ? 1.96e9 : 0), install = jobs.find((j) => j.id === parts.job);
  const get = () => core.req<Job>("POST", "/api/face/install", lack.length ? { gpu: true, libraries: true, parts: lack } : { gpu: true }).then((j) => setParts({ ...parts, job: j.id })).catch(fail);
  return <div className="fm-parts"><div className="hint">{t("sw.mo_parts", { n: size(bytes) })}</div>{parts.job ? <JobBar j={install} /> : <button type="button" className="tiny" onClick={() => void get()}>{t("fm.more.go")}</button>}</div>;
}
