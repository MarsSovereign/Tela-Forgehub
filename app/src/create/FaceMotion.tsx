// Face motion: a shot with references acts like the person in a video. The head (and the body, if wanted) is taken over as a plain 3D one without looks.
import { useEffect, useMemo, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core, Job, ModelIndex } from "../lib/api";
import { baseName, DRAG, FACE_HOW, faceFormat, faceWorks, faceLoras, faceLook, fileKind, fileUrl, joinRef, loraNames, setFace, sidesOf, splitRef, type Asset, type Character, type DragItem, type FaceHow, type FaceMotion, type FacePick, type Params, type Project } from "./model";
import { Slot, SlotScope, useForm } from "./ShotForm";
import { useFileMenu } from "./preview";
import { Modal, NumBox, Pick, Tabs, VideoStill } from "./ui";

const LONGEST = 532 / 24;                    // what H3 can place in time in one pass
interface Made { mesh: string; over: string; frames: number; seconds: number; sound?: boolean }
export interface Parts { libraries: string; models: boolean; job: string; parts: Record<string, { here: boolean; bytes: number }> }
export type Shape = FacePick["shape"];
export interface Found { at: number; picture: string; people: { score: number; shape: Shape }[] }
const COLORS = ["per_person", "gnm_studio", "photo", "wire"] as const;
export const path = (shape: Shape) => shape.map((c) => `M${c.map(([x, y]) => `${x * 1000} ${y * 1000}`).join("L")}Z`).join("");
const same = (a: Shape, b: Shape) => JSON.stringify(a) === JSON.stringify(b);
export const size = (bytes: number) => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.ceil(bytes / 1e6)} MB`);

/** The box under the references. */
export function FaceBox() {
  const t = useT(), { p, set, core, project, face, drop } = useForm(), [over, setOver] = useState(false), menu = useFileMenu(core, project);
  const f: FaceMotion | undefined = p.face_motion?.mesh ? p.face_motion : undefined;
  if (!face) return null;
  return <div className="slots fm-box"><div className={`wide slot ${f ? "full" : ""} ${over ? "over" : ""}`} title={t("fm.h")} onContextMenu={(e) => menu(e, f?.mesh ?? "", { change: () => face(), clear: () => set({ face_motion: {} }) })}
    onDragOver={(e) => { if (e.dataTransfer.types.includes(DRAG) || e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }} onDragLeave={() => setOver(false)}
    onDrop={(e) => {
      e.preventDefault(); e.stopPropagation(); setOver(false);
      const open = (file: string) => { if (file && fileKind(file) === "video") face(file); }, raw = e.dataTransfer.getData(DRAG);
      if (raw) open((JSON.parse(raw) as DragItem).file); else if (e.dataTransfer.files.length) void drop([...e.dataTransfer.files]).then(open);
    }}>
    <div style={{ width: "100%" }} onClick={() => face()}>{f ? <VideoStill url={fileUrl(core, project, f.mesh)} /> : <div className="slot-empty">{t("fm.box")}</div>}</div>
    <span className="slot-l">{f ? `${t("fm.title")} · ${t("fm.sec", { n: Number(f.seconds).toFixed(1) })} · ${baseName(f.lora).replace(/\.safetensors$/, "") || t("fm.noLora")} × ${f.strength}` : t("fm.title")}</span>
    {f && Number(p.seconds) > Number(f.seconds) + .5 && <span className="slot-l">{t("fm.shorter", { n: Number(f.seconds).toFixed(1) })}</span>}
    {f && <button type="button" className="ghost tiny" title={t("slot.clear")} onClick={() => set({ face_motion: {} })}>×</button>}
  </div></div>;
}

/** One frame with the people found in it: a click picks, a second one lets go. */
function Picker({ still, found, picks, at, who, busy, onPicks, onPoint }: { still: string; found: Found | null; picks: FacePick[]; at: number; who: 0 | 1; busy: boolean; onPicks: (p: FacePick[]) => void; onPoint: (x: number, y: number) => void }) {
  const here = picks.filter((p) => p.at === at), others = (found?.people ?? []).filter((x) => !here.some((p) => same(p.shape, x.shape)));
  return <div className={`fm-pick ${busy ? "busy" : ""}`}><img src={still} alt="" draggable={false} />
    <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" onClick={(e) => {
      if (busy) return;
      const r = e.currentTarget.getBoundingClientRect();
      onPoint((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
    }}>
      {others.map((x, i) => <path key={i} d={path(x.shape)} onClick={(e) => { e.stopPropagation(); if (!busy) onPicks([...picks.filter((p) => p.at !== at || p.who !== who), { who, at, shape: x.shape }]); }} />)}
      {here.map((x) => <path key={`p${x.who}`} className={`w${x.who}`} d={path(x.shape)} onClick={(e) => { e.stopPropagation(); if (!busy) onPicks(picks.filter((p) => p !== x)); }} />)}
    </svg></div>;
}

export function FaceMotionDialog({ core, project, models, jobs, p, given, files, people, onSet, onClose, fail }: {
  core: Core; project: Project; models: ModelIndex | null; jobs: Job[]; p: Params; given?: string; people: Character[]; onSet: (patch: Params) => void; onClose: () => void; fail: (e: unknown) => void;
  files: { pick: (kind: "image" | "video" | "audio" | "media") => Promise<string>; drop: (files: File[]) => Promise<string> };
}) {
  const t = useT(), P = `/api/projects/${encodeURIComponent(project.id)}`;
  const was: Partial<FaceMotion> = given ? {} : p.face_motion ?? {};          // given: a video dropped on the box
  const loras = useMemo(() => faceLoras(loraNames(models?.lora ?? [])), [models]);
  const howOf = (x: Partial<FaceHow>): FaceHow => Object.fromEntries(Object.entries(FACE_HOW).map(([k, v]) => [k, x[k as keyof FaceHow] ?? v])) as unknown as FaceHow;
  const [how, setHow] = useState<FaceHow>(() => ({ ...howOf(was), src: given || (was.src ?? "") }));
  const put = (x: Partial<FaceHow>) => setHow((h) => ({ ...h, ...x }));
  const { src, start } = how;
  const [take, setTake] = useState<number | null>(was.seconds ?? null);            // seconds; null = to the end
  const [length, setLength] = useState(0);
  const [lora, setLora] = useState(was.lora ?? "");
  const [strength, setStrength] = useState(was.strength ?? 1);
  const [look, setLook] = useState<FaceHow["look"] | "">(was.look ?? "");
  const [made, setMade] = useState<Made | null>(was.mesh ? { mesh: was.mesh, over: "", frames: Math.round((was.seconds ?? 0) * 24), seconds: was.seconds ?? 0 } : null);
  const refs = ((p.ref_items ?? []) as string[]).filter((x) => x.trim() && fileKind(splitRef(x).file) === "image").map((x) => splitRef(x).file);
  const photos = [...refs, ...people.filter((c) => !c.kind).flatMap((c) => [c.looks?.face, ...c.refs].filter((x): x is string => !!x).filter((x) => fileKind(splitRef(x).file) === "image").slice(0, 1).map((x) => splitRef(x).file))].slice(0, 2);
  const keyOf = (x: Partial<FaceHow>, seconds: number | null) => { const h = faceWorks(howOf(x)); return JSON.stringify([h, seconds, [h.look, h.shape, h.pose].includes("photo") ? photos : []]); };
  const [of, setOf] = useState(keyOf(was, was.seconds ?? null));      // what `made` was made from
  const [fresh, setFresh] = useState(false);                         // not a file of the project yet
  const [view, setView] = useState<"src" | "pick" | "mesh" | "over">(was.mesh ? "mesh" : "src");
  const [jid, setJid] = useState("");
  const [busy, setBusy] = useState(false);
  const [follow, setFollow] = useState(!was.mesh);
  const [sound, setSound] = useState(!was.mesh && p.audio_mode !== "custom_file");
  const [form, setForm] = useState(true);
  const [text, setText] = useState(String(p.prompt ?? ""));
  const [before, setBefore] = useState<string | null>(null);          // the text the AI wrote over
  const [writing, setWriting] = useState(false);
  const [asked, setAsked] = useState(false);
  const [parts, setParts] = useState<Parts | null>(null);
  const [at, setAt] = useState(was.picks?.[0]?.at ?? was.start ?? 0);
  const [found, setFound] = useState<Found | null>(null);
  const [slot, setSlot] = useState<0 | 1>(0);
  const [back, setBack] = useState<"" | "white" | "black">("");
  const [cuts, setCuts] = useState<Record<string, string>>({});         // reference picture -> the same without its background
  const [small, setSmall] = useState("");                               // the short job under way: people | cutout
  const file = lora || loras[0] || "", drawn = look || faceLook(file), how_ = faceWorks({ ...how, look: drawn }), wire = how_.look === "wire", still = how_.pose === "photo";
  const ended = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length;
  useEffect(() => { core.req<Parts>("GET", "/api/face").then(setParts).catch(fail); }, [core, ended]);
  const now = keyOf(how_, take);
  const job = jobs.find((j) => j.id === jid), going = !!jid && (!job || job.status === "queued" || job.status === "running");
  const ready = !!parts?.libraries && parts.models, install = jobs.find((j) => j.id === parts?.job);
  useEffect(() => {
    if (!job || job.status === "queued" || job.status === "running") return;
    setJid("");
    if (job.status === "done") { setMade(job.meta?.result as Made); setView("over"); } else if (job.status === "failed") fail(new Error(job.error));
  }, [job]);
  // Short jobs: the answer of one is its meta.result.
  const waits = useRef(new Map<string, { ok: (x: unknown) => void; no: (e: Error) => void }>()), open = useRef(true);
  useEffect(() => { open.current = true; return () => { open.current = false; }; }, []);
  useEffect(() => {
    for (const [id, w] of waits.current) {
      const j = jobs.find((x) => x.id === id);
      if (!j || j.status === "queued" || j.status === "running") continue;
      waits.current.delete(id);
      if (j.status === "done") w.ok(j.meta?.result); else w.no(new Error(j.status === "failed" ? j.error : ""));
    }
  });
  const ask = async <T,>(what: string, body: Params): Promise<T> => {
    const r = await core.req<{ result: T | null; job: Job | null }>("POST", `${P}/face/${what}`, body);
    return r.result ?? new Promise<T>((ok, no) => waits.current.set(r.job!.id, { ok: ok as (x: unknown) => void, no }));
  };
  const brief = async (what: string, run: () => Promise<void>) => {
    setSmall(what);
    try { await run(); } catch (e) { if ((e as Error).message) fail(e); } finally { setSmall(""); }
  };
  const end = Math.min(length || LONGEST, start + (take ?? LONGEST));
  const find = (when = at) => brief("people", async () => { const x = await ask<Found>("people", { file: src, at: when }); setFound({ ...x, at: when }); });
  const point = (x: number, y: number) => brief("people", async () => {
    const r = await ask<Found>("people", { file: src, at, point: [Number(x.toFixed(4)), Number(y.toFixed(4))] });
    if (r.people[0]) setHow((h) => ({ ...h, picks: [...h.picks.filter((k) => k.at !== at || k.who !== slot), { who: slot, at, shape: r.people[0].shape }] }));
  });
  const cutAll = (to: "" | "white" | "black") => {
    setBack(to); setCuts({});
    if (to) void brief("cutout", async () => { for (const x of refs) { const r = await ask<{ file: string }>("cutout", { file: x, back: to }); setCuts((c) => ({ ...c, [x]: r.file })); } });
  };
  const has = (x: string) => !!parts?.parts[x]?.here;
  const wants = (...x: string[]) => x.filter((k) => parts && !has(k));
  const missing = wants(...(how.who === "P" || how_.body ? ["people"] : []), ...(how_.body ? ["body"] : []), ...(how_.body === "gnm" ? ["gnm_body"] : []));
  const reused = project.assets.filter((a) => a.label === "face" && a.params?.face).reverse();
  const reuse = (a: Asset) => {
    const f = a.params!.face as Partial<FaceHow>, long = a.duration ? Math.round(a.duration * 1000) / 1000 : null;
    setMade({ mesh: a.file, over: "", frames: Math.round((a.duration ?? 0) * 24), seconds: a.duration ?? 0 }); setOf(keyOf(f, long)); setFresh(false); setView("mesh");
    setHow(howOf(f)); setTake(long); setLook(f.look ?? ""); setFound(null); setAt(f.picks?.[0]?.at ?? f.start ?? 0);
  };
  const extract = async () => {
    setBusy(true);
    try {
      const r = await core.req<{ result: Made | null; job: Job | null }>("POST", `${P}/face/extract`, { ...how_, file: src, seconds: take, photos });
      setOf(now); setFresh(true); setMade(r.result); setJid(r.job?.id ?? "");
      if (r.result) setView("over");
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const get = (gpu: boolean, only: string[] = []) => core.req<Job>("POST", "/api/face/install", { gpu, parts: only }).then((j) => setParts((x) => x && { ...x, job: j.id })).catch(fail);
  const getLora = () => core.req("POST", "/api/library/download", { ids: ["lora_face_motion_384p"] }).then(() => setAsked(true)).catch(fail);
  const write = async () => {
    setWriting(true);
    try {
      const r = await core.req<{ prompt: string }>("POST", `${P}/face/write`, { file: src, start, seconds: take ?? Math.min(LONGEST, Math.max(0.3, length - start)), pictures: photos, text, known: setFace(how_) });
      if (open.current) { setBefore(text); setText(r.prompt); }
    } catch (e) { fail(e); } finally { setWriting(false); }
  };
  const useIt = async () => {
    if (!made) return;
    setBusy(true);
    try {
      const prompt = form ? faceFormat(text, p.ref_items ?? [], people.map((c) => c.name), sidesOf(how_)) : text;
      const name = baseName(src).replace(/\.\w+$/, "");
      const mesh = fresh ? (await core.req<Asset>("POST", `${P}/face/import`, { mesh: made.mesh, name: `${name} · ${t("fm.title")}`, made: how_ })).file : made.mesh;
      const clean = new Map<string, string>();
      if (back) for (const x of refs) if (cuts[x] && !clean.has(x)) clean.set(x, (await core.req<Asset>("POST", `${P}/face/import`, { picture: cuts[x], name: `${baseName(x).replace(/\.\w+$/, "")} · ${t(`fm.refs.${back}`)}` })).file);
      const seconds = (17 * Math.floor((made.frames - 5) / 17) + 5) / 24;
      onSet({
        face_motion: { mesh, seconds: Number(made.seconds.toFixed(3)), lora: file, strength, ...how_ },
        ...(clean.size ? { ref_items: ((p.ref_items ?? []) as string[]).map((x) => { const r = splitRef(x), c = clean.get(r.file); return c ? joinRef({ ...r, file: c }) : x; }) } : {}),
        ...(follow ? { seconds: Number(seconds.toFixed(2)) } : {}),
        ...(sound && made.sound !== false && src ? { audio_mode: "custom_file", audio_file: src, audio_start: start } : {}),
        ...(prompt !== p.prompt ? { prompt, _before: p.prompt ?? "" } : {}),
      });
      onClose();
    } catch (e) { fail(e); setBusy(false); }
  };
  const stale = !!made && of !== now;
  const url = src && fileUrl(core, project, src);
  const shown = view === "src" ? url : view !== "pick" && made && (view === "over" ? made.over && core.mediaUrl(made.over) : fileUrl(core, project, made.mesh));
  const bar = (j?: Job) => <><div className="hint">{t(`fm.at.${j?.stage}` as Key).startsWith("fm.at.") ? t("queue.waiting") : t(`fm.at.${j?.stage}` as Key)} {j?.step}</div><span className="fm-bar"><i style={{ width: `${(j?.progress ?? 0) * 100}%` }} /></span></>;
  const more = (x: string[]) => x.length > 0 && <div className="fm-parts"><div className="hint">{t("fm.more", { n: size(x.reduce((a, k) => a + (parts?.parts[k]?.bytes ?? 0), 0)) })}</div>
    {parts?.job ? bar(install) : <button className="tiny" onClick={() => void get(true, x)}>{t("fm.more.go")}</button>}</div>;
  const choose = <K extends keyof FaceHow>(k: K, options: FaceHow[K][], help?: Key, words = k as string) => <label className="field" title={help && t(help)}><span className="field-l">{t(`fm.${words}` as Key)}</span>
    <select value={String(how_[k])} onChange={(e) => put({ [k]: e.target.value } as Partial<FaceHow>)}>{options.map((o) => <option key={String(o)} value={String(o)}>{t(`fm.${words}.${o || "none"}` as Key)}</option>)}</select></label>;
  const stamp = (x: number) => `${x.toFixed(2)}s`;
  return <SlotScope api={{ core, project, pick: files.pick, drop: files.drop }}><Modal wide keep title={t("fm.title")} onClose={onClose} foot={<>
    {stale && <span className="hint">{t("fm.stale")}</span>}
    <button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={!made || going || busy || stale || small === "cutout"} onClick={() => void useIt()}>{t("fm.use")}</button></>}>
    <div className="hint">{t("fm.h")}</div>
    {parts && !ready && <div className="fm-parts">
      <b>{t("fm.need")}</b><div className="hint">{t("fm.need.h")}</div>
      {parts.job ? bar(install) : <div className="btnrow">{parts.libraries ? <button onClick={() => void get(true)}>{t("fm.getModels")}</button>
        : <><button onClick={() => void get(true)}>{t(parts.models ? "fm.getGpu" : "fm.getGpuAll")}</button><button onClick={() => void get(false)}>{t(parts.models ? "fm.getCpu" : "fm.getCpuAll")}</button></>}</div>}
      {parts.job && <button className="ghost tiny" onClick={() => void core.req("DELETE", `/api/jobs/${parts.job}`).catch(fail)}>{t("act.cancel")}</button>}
    </div>}
    {ready && parts?.libraries === "cpu" && <div className="hint">{t("fm.slow")} {parts.job ? bar(install) : <button className="tiny" onClick={() => void get(true)}>{t("fm.getGpu")}</button>}</div>}
    <div className="fm">
      <div>
        <div className="fm-step">{t("fm.step1")}</div>
        <div className="slots fm-src"><Slot wide label={t("fm.src")} empty={t("fm.src.e")} value={src} accept={["video"]} onSet={(v) => { put({ src: v, start: 0, picks: [] }); setTake(null); setMade(null); setFound(null); setAt(0); setView(how.who === "P" ? "pick" : "src"); }} /></div>
        {reused.length > 0 && <div className="field"><span className="field-l">{t("fm.reuse")}</span><div className="fm-old">{reused.map((a) => <button key={a.id} type="button" className={made?.mesh === a.file ? "on" : ""} title={a.name} onClick={() => reuse(a)}><VideoStill url={fileUrl(core, project, a.file)} /></button>)}</div></div>}
        <div className="row3">
          <label className="field"><span className="field-l">{t("fm.start")}</span><NumBox value={start} step={0.5} onSet={(v) => { const x = Math.max(0, v); put({ start: x }); setAt((a) => Math.max(a, x)); }} /></label>
          <label className="field"><span className="field-l">{t("fm.take")}</span><NumBox value={take ?? Number(Math.min(LONGEST, Math.max(0, length - start)).toFixed(1))} step={0.5} onSet={(v) => setTake(Math.max(0.3, Math.min(LONGEST, v)))} /></label>
          <label className="field" title={t("fm.scale.h")}><span className="field-l">{t("fm.scale")}</span><NumBox value={how_.scale} step={0.1} disabled={wire} onSet={(v) => put({ scale: Math.max(0.1, Math.min(3, v)) })} /></label>
        </div>
        <label className="field" title={t("fm.who.h")}><span className="field-l">{t("fm.who")}</span><select value={how.who} onChange={(e) => { const who = e.target.value as FaceHow["who"]; put({ who }); setView(who === "P" ? "pick" : view === "pick" ? "src" : view); }}>
          {(["1", "L", "R", "LR", "RL", "P"] as const).map((k) => <option key={k} value={k}>{t(`fm.who.${k}`)}</option>)}</select></label>
        {choose("guide", ["black", "video", "erase"], "fm.guide.h")}
        {how.guide === "erase" && <div className="row3">{choose("fill", ["gray", "black", "blur", "background"])}
          <label className="field" title={t("fm.hair.h")}><span className="field-l">{t("fm.hair")}</span><NumBox value={how.hair} step={0.05} onSet={(v) => put({ hair: Math.max(0, Math.min(1.5, v)) })} /></label>
          <label className="field" title={t("fm.long.h")}><span className="field-l">{t("fm.long")}</span><NumBox value={how.long} step={0.05} onSet={(v) => put({ long: Math.max(0, Math.min(1.5, v)) })} /></label></div>}
        {!still && !wire && choose("body", ["", "mhr", "gnm"], "fm.body.h")}
        {!wire && <div className="row2">{choose("shape", how_.body === "gnm" ? ["original", "clean"] : ["original", "clean", "photo"], "fm.shape.h")}{choose("pose", ["video", "photo"], "fm.pose.h")}</div>}
        {!wire && (how_.shape === "clean" || still) && <div className="row2">
          {how_.shape === "clean" && <label className="field"><span className="field-l">{t("fm.seed")}</span><NumBox value={how.seed} onSet={(v) => put({ seed: Math.max(0, Math.round(v)) })} /></label>}
          {still && <label className="field" title={t("fm.move.h")}><span className="field-l">{t("fm.move")}</span><NumBox value={how.move} step={0.1} onSet={(v) => put({ move: Math.max(0, Math.min(3, v)) })} /></label>}</div>}
        <label className="field" title={t("fm.look.h")}><span className="field-l">{t("fm.look")}</span><select value={how_.look} onChange={(e) => setLook(e.target.value as FaceHow["look"])}>{COLORS.filter((k) => k !== "photo" || how_.body !== "gnm").map((k) => <option key={k} value={k}>{t(`fm.look.${k}`)}</option>)}</select></label>
        <div className="sw-checks col"><label className="chk"><input type="checkbox" checked={how.fine} onChange={(e) => put({ fine: e.target.checked })} /> {t("fm.fine")}</label></div>
        {ready && more(missing)}
        <button className="fm-go" disabled={!src || !ready || going || busy || missing.length > 0 || (how.who === "P" && !how.picks.length)} onClick={() => void extract()}>{t(made ? "fm.again" : "fm.extract")}</button>
        {going && <>{bar(job)}<button className="ghost tiny" onClick={() => void core.req("DELETE", `/api/jobs/${jid}`).catch(fail)}>{t("act.cancel")}</button></>}
        <div className="fm-step">{t("fm.step2")}</div>
        <div className="field"><span className="field-l">{t("fm.lora")}</span>{loras.length ? <Pick value={file} options={loras} onChange={(v) => { setLora(v); if (look === "per_person" || look === "gnm_studio") setLook(""); }} />
          : <div className="btnrow"><span className="hint">{t("fm.noLora.h")}</span><button className="tiny" disabled={asked} onClick={() => void getLora()}>{t("fm.getLora")}</button></div>}</div>
        <div className="row2">
          <label className="field"><span className="field-l">{t("fm.strength")}</span><NumBox value={strength} step={0.05} onSet={setStrength} /></label>
          <label className="field" title={t("fm.refs.h")}><span className="field-l">{t("fm.refs")}</span><select value={back} disabled={!refs.length || small === "cutout" || (!!parts && !parts.libraries)} onChange={(e) => { const v = e.target.value as typeof back; if (v && !has("matte")) setBack(v); else cutAll(v); }}>
            {(["", "white", "black"] as const).map((k) => <option key={k} value={k}>{t(`fm.refs.${k || "keep"}`)}</option>)}</select></label>
        </div>
        {!photos.length && <div className="hint">{t("fm.refs.none")}</div>}
        {back && more(wants("matte"))}
        {back && has("matte") && !small && refs.some((x) => !cuts[x]) && <button className="tiny" onClick={() => cutAll(back)}>{t(`fm.refs.${back}`)}</button>}
        {back && refs.length > 0 && <div className="fm-refs">{refs.map((x) => <img key={x} src={cuts[x] ? core.mediaUrl(cuts[x]) : fileUrl(core, project, x)} alt="" style={cuts[x] ? undefined : { opacity: 0.4 }} />)}</div>}
        <div className="field"><span className="field-l">{t("fm.text")}</span><textarea value={text} placeholder={t("fm.text.p")} onChange={(e) => { setText(e.target.value); setBefore(null); }} />
          <div className="btnrow"><button className="tiny" disabled={!src || writing} onClick={() => void write()}>{t(writing ? "fm.writing" : "fm.write")}</button>{before !== null && <button className="ghost tiny" onClick={() => { setText(before); setBefore(null); }}>{t("fm.undo")}</button>}</div></div>
        <div className="sw-checks col">
          <label className="chk" title={t("fm.format.h")}><input type="checkbox" checked={form} onChange={(e) => setForm(e.target.checked)} /> {t("fm.format")}</label>
          <label className="chk"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> {t("fm.follow")}</label>
          <label className="chk"><input type="checkbox" checked={sound} disabled={made?.sound === false} onChange={(e) => setSound(e.target.checked)} /> {t("fm.sound")}</label>
        </div>
      </div>
      <div className="fm-right">
        <Tabs value={view} onChange={setView} items={[["src", t("fm.v.src")], ...(how.who === "P" ? [["pick", t("fm.v.pick")] as ["pick", string]] : []), ["mesh", t("fm.v.mesh")], ["over", t("fm.v.over")]]} />
        <div className="fm-view">{view === "pick" && url ? <Picker still={found?.at === at && found.picture ? core.mediaUrl(found.picture) : `${url}&thumb=1&at=${at.toFixed(2)}`} found={found?.at === at ? found : null} picks={how.picks} at={at} who={slot} busy={!!small || !ready || !has("people")} onPicks={(picks) => put({ picks })} onPoint={(x, y) => void point(x, y)} />
          : shown ? <video key={shown} src={shown} controls loop autoPlay={view !== "src"} muted={view === "mesh"} /> : <span className="hint">{t(view === "src" || view === "pick" ? "fm.src.e" : view === "over" && made ? "fm.noOver" : "fm.none")}</span>}</div>
        {view === "pick" && url && <>
          <div className="framebar"><button className="ghost tiny" onClick={() => setAt((a) => Math.max(start, Number((a - 1 / 24).toFixed(3))))}>◀|</button>
            <input type="range" min={start} max={Math.max(start, end - 0.05)} step={0.001} value={at} onChange={(e) => setAt(Number(e.target.value))} />
            <button className="ghost tiny" onClick={() => setAt((a) => Math.min(Math.max(start, end - 0.05), Number((a + 1 / 24).toFixed(3))))}>|▶</button><span className="hint">{stamp(at)}</span></div>
          <div className="btnrow"><button disabled={!!small || !ready || !has("people")} onClick={() => void find()}>{t(small === "people" ? "fm.at.finding" : "fm.pick.find")}</button>
            <span className="hint">{t("fm.pick.for")}</span>{([0, 1] as const).map((k) => <button key={k} className={`tiny ${slot === k ? "primary" : ""}`} onClick={() => setSlot(k)}>{t(k ? "fm.pick.2" : "fm.pick.1")}{how.picks.some((x) => x.who === k) ? " ✓" : ""}</button>)}
            {how.picks.length > 0 && <button className="ghost tiny" onClick={() => put({ picks: [] })}>{t("fm.pick.clear")}</button>}</div>
          {found?.at === at && !found.people.length && <div className="hint">{t("fm.pick.none")}</div>}
          {([0, 1] as const).map((k) => { const x = how.picks.filter((y) => y.who === k); return x.length > 0 && <div key={k} className="hint">{t("fm.pick.at", { n: x.map((y) => stamp(y.at)).join("、"), x: t(k ? "fm.pick.2" : "fm.pick.1") })}</div>; })}
          <div className="hint">{t("fm.pick.h")}</div></>}
        {src && <video hidden preload="metadata" src={url || undefined} onLoadedMetadata={(e) => setLength(e.currentTarget.duration)} />}
        {view !== "pick" && <div className="hint">{t("fm.tip")}</div>}
      </div>
    </div>
  </Modal></SlotScope>;
}
