// The painted frame of a swap: one frame of the clip with the new characters already in it, made here from their pictures.
import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core, Job, ModelIndex } from "../lib/api";
import { path, type Found, type Shape } from "./FaceMotion";
import { GetFinder, JobBar, useFinder } from "./finder";
import { fileUrl, keyframeAt, mainPeople, putKeyframe, splitRef, swapExtras, swapPeople, type Params, type Project } from "./model";
import { Modal, NumBox, Pick } from "./ui";

const LORA = "minimax_h3_image_character_swap_multiple_by_color_fro_v0.1.safetensors", MOST = 3;

export function SwapStillDialog({ core, project, models, jobs, p, shot, route, image, given, onSet, onClose, onModels, fail }: {
  core: Core; project: Project; models: ModelIndex | null; jobs: Job[]; p: Params; shot: string; route: string; image: Params; given: number;
  onSet: (patch: Params) => void; onClose: () => void; onModels: () => void; fail: (e: unknown) => void;
}) {
  const t = useT(), P = `/api/projects/${encodeURIComponent(project.id)}`;
  const checkpoints = (models?.checkpoint ?? []).filter((m) => m.role === "image" && m.family !== "ideogram").map((m) => m.name);
  const [checkpoint, setCheckpoint] = useState(checkpoints.includes(image.checkpoint) ? String(image.checkpoint) : checkpoints[0] ?? "");
  const [at, setAt] = useState(given);
  const [note, setNote] = useState("");
  const finder = useFinder({ core, pid: project.id, jobs, fail }), { parts, ready } = finder;
  const [found, setFound] = useState<Found | null>(null);
  const [picks, setPicks] = useState<(Shape | null)[]>([]);
  const [who, setWho] = useState(0);
  const place = !!p._swap_place;                                           // the background is swapped too: always by the prompt
  const [words, setWords] = useState(place);                                // by the prompt alone, without the LoRA
  const [choose, setChoose] = useState(false);
  const [looking, setLooking] = useState(false);
  const [scene, setScene] = useState({ new: "", old: "" }), [seeing, setSeeing] = useState(false);          // both places in words: without them the old one stays
  const [jid, setJid] = useState("");
  const cast = [{ who: String(p.target_desc ?? ""), image: String(p.role_image ?? "") }, ...swapPeople(p).map((x) => ({ who: x.who, image: x.image }))];
  cast.forEach((x, i) => { if (!x.image && i) x.image = cast[i - 1].image; });
  const src = splitRef(String(p.guide_video ?? "")).file, start = Number((Math.round(Math.max(Number(p.guide_in) || 0, p.duration_mode === "full" ? 0 : Number(p.start_sec) || 0) * 24) / 24).toPrecision(6));          // as the core counts it
  const rows = swapExtras(p).rows, mine = rows.find((x) => keyframeAt(x[1]) === at)?.[0] ?? "";
  const older = project.assets.filter((a) => a.label === "keyframe" && a.file && a.frame_of === `${src}#${start}+${at}`).slice(-12).reverse();
  const running = (id?: string) => { const j = jobs.find((x) => x.id === id); return !!id && (!j || j.status === "queued" || j.status === "running"); };
  const job = jobs.find((j) => j.id === jid), going = running(jid);
  const hasLora = (models?.lora ?? []).some((m) => m.name.endsWith(LORA));
  const marks = !words && (choose || cast.length > 1);                                // one person alone in the picture needs no outline
  useEffect(() => { if (!checkpoint && checkpoints[0]) setCheckpoint(checkpoints[0]); }, [checkpoints.length]);
  useEffect(() => { if (job?.status === "failed") { setJid(""); fail(new Error(job.error)); } }, [job?.status]);

  const ask = (point?: [number, number]) => finder.ask({ file: src, at: start + at / 24 + .001, ...(point ? { point } : {}) });
  const turn = useRef(0);
  const look = async (point?: [number, number]) => {
    const mineTurn = ++turn.current;
    setLooking(true);
    try {
      const x = await ask(point);
      if (mineTurn !== turn.current) return;
      if (point) { if (x.people[0]) setPicks((l) => cast.map((_, i) => (i === who ? x.people[0].shape : l[i] ?? null))); } else {
        setFound(x);
        setPicks(mainPeople(x.people.map((y) => y.shape), cast.length) ?? cast.map(() => null));      // to be put right by a click
      }
    } catch (e) { if (mineTurn === turn.current && (e as Error).message) fail(e); } finally { if (mineTurn === turn.current) setLooking(false); }
  };
  useEffect(() => {
    if (!marks || !ready || !src) return;
    const wait = setTimeout(() => void look(), 400);
    return () => clearTimeout(wait);
  }, [marks, ready, src, at]);

  const [asked, setAsked] = useState(false);
  const getLora = () => core.req("POST", "/api/library/download", { ids: ["lora_image_swap_color"] }).then(() => setAsked(true)).catch(fail);
  const see = async () => {
    setSeeing(true);
    try { const x = await core.req<typeof scene>("POST", `${P}/write/places`, { guide_video: p.guide_video, at: start + at / 24 + .001, images: [rows.find((y) => y[1] === "bg")?.[0] ?? ""] }); setScene(x); return x; } finally { setSeeing(false); }
  };
  const paint = async () => { try { const x = place && !scene.new.trim() ? await see() : scene; await send(x); } catch (e) { fail(e); } };
  const send = (x: typeof scene) => core.req<Job>("POST", `${P}/swap/keyframe`, { ...(place ? { place_new: x.new, place_old: x.old } : {}), shot, route, params: p, image, checkpoint, at, ...(words ? { by: "prompt" } : {}), ...(marks ? { picks: cast.map((_, i) => picks[i] ?? null) } : {}), note }).then((j) => setJid(j.id));
  const chosen = picks.filter(Boolean).length;
  const lacking = !checkpoints.length || (!words && !hasLora) || (marks && !ready);      // without these it cannot be painted
  const need = parts && lacking;
  return <Modal wide keep title={t("ss.title")} onClose={onClose} foot={<><span className="hint">{t("ss.auto")}</span><button className="primary" onClick={onClose}>{t("ss.done")}</button></>}>
    <div className="hint">{t(place ? "ss.h.place" : "ss.h")}</div>
    {need && <div className="fm-parts"><b>{t("ss.need")}</b>
      {marks && !ready && <GetFinder finder={finder} say="ss.need.find" />}
      {!words && !hasLora && <><div className="hint">{t("ss.need.lora")}</div><div className="btnrow"><button disabled={asked} onClick={() => void getLora()}>{t(asked ? "ss.asked" : "ss.getLora")}</button></div></>}
      {!checkpoints.length && <><div className="hint">{t("ss.need.model")}</div><div className="btnrow"><button onClick={onModels}>{t("ss.models")}</button></div></>}
    </div>}
    <div className="ss">
      <div>
        <div className="fm-step">{t(marks ? "ss.step1" : "ss.step1.one")}</div>
        {!marks && (src ? <div className="fm-pick"><Still src={fileUrl(core, project, src)} at={start + at / 24} /></div> : <div className="hint">{t("ss.noClip")}</div>)}
        {marks && <><div className={`fm-pick ${looking ? "busy" : ""}`}>{found && <><img src={core.mediaUrl(found.picture)} alt="" draggable={false} />
          <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" onClick={(e) => { if (looking) return; const r = e.currentTarget.getBoundingClientRect(); void look([(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]); }}>
            {found.people.filter((x) => !picks.some((y) => y && JSON.stringify(y) === JSON.stringify(x.shape))).map((x, i) => <path key={i} d={path(x.shape)} onClick={(e) => { e.stopPropagation(); setPicks(cast.map((_, j) => (j === who ? x.shape : picks[j] ?? null))); }} />)}
            {picks.map((x, i) => x && <path key={`p${i}`} className={`c${i}`} d={path(x)} onClick={(e) => { e.stopPropagation(); setPicks(picks.map((y, j) => (j === i ? null : y))); }} />)}
          </svg></>}{!found && <div className="slot-empty">{t(!src ? "ss.noClip" : looking ? (jobs.some((j) => j.status === "running" && j.kind !== "face") ? "ss.waits" : "ss.looking") : "ss.noFrame")}</div>}</div>
        <div className="ss-cast">{cast.map((x, i) => <button key={i} type="button" className={`${who === i && cast.length > 1 ? "on" : ""} c${i}`} onClick={() => setWho(i)}>
          {x.image ? <img src={fileUrl(core, project, splitRef(x.image).file)} alt="" /> : <span className="slot-empty">{t("ss.noRole")}</span>}<span>{x.who || t("ss.who", { n: i + 1 })}<small>{t(picks[i] ? "ss.picked" : "ss.pick")}</small></span></button>)}</div>
        <div className="hint">{t(cast.length > 1 ? "ss.pick.many" : "ss.pick.one")}{cast.length > MOST ? ` ${t("ss.most", { n: MOST })}` : ""}</div></>}
        {cast.length === 1 && !words && <label className="chk ss-choose"><input type="checkbox" checked={choose} onChange={(e) => setChoose(e.target.checked)} />{t("ss.choose")}</label>}
        {!marks && <div className="hint">{t(!words ? "ss.choose.h" : cast.length > 1 ? (place ? "ss.words.many" : "ss.words.miss") : cast[0].who ? "ss.words.who" : "ss.words.one", { x: cast.map((x) => x.who).join(" / ") })}</div>}
      </div>
      <div>
        <div className="fm-step">{t("ss.step2")}</div>
        {!place && <div className="sw-ways ss-ways">{([false, true] as const).map((w) => <button key={String(w)} type="button" className={words === w ? "on" : ""} aria-pressed={words === w} onClick={() => setWords(w)}><b>{t(w ? "ss.by.words" : "ss.by.lora")}</b><span>{t(w ? "ss.by.words.h" : "ss.by.lora.h")}</span></button>)}</div>}
        {place && <>
          <label className="field"><span className="field-l">{t("ss.new")}<span className="grow" /><button type="button" className="ghost tiny" disabled={seeing || !src} onClick={() => void see().catch(fail)}>{t(seeing ? "sw.see.busy" : "sw.see")}</button></span>
            <textarea rows={3} value={scene.new} placeholder={t("ss.new.e")} onChange={(e) => setScene({ ...scene, new: e.target.value })} /></label>
          <label className="field"><span className="field-l">{t("ss.old")}</span><input value={scene.old} placeholder={t("ss.old.e")} onChange={(e) => setScene({ ...scene, old: e.target.value })} /></label></>}
        <label className="field"><span className="field-l">{t("ss.note")}</span><textarea rows={2} value={note} placeholder={t("ss.note.e")} onChange={(e) => setNote(e.target.value)} /></label>
        <div className="row2"><label className="field"><span className="field-l">{t("ss.model")}</span><Pick value={checkpoint} options={checkpoints} onChange={setCheckpoint} /></label>
          <label className="field" title={t("ss.at.h")}><span className="field-l">{t("ss.at")}</span><NumBox value={at} step={1} onSet={(v) => { setAt(Math.max(0, Math.round(v))); setFound(null); setScene({ new: "", old: "" }); }} /></label></div>
        {going ? <JobBar j={job} busy="ss.painting" /> : <button type="button" className="primary fm-go" disabled={!parts || lacking || !src || !p.role_image || seeing || (marks && (!chosen || chosen > MOST || looking))} onClick={() => void paint()}>{t(seeing ? "sw.see.busy" : mine ? "ss.again" : "ss.paint")}</button>}
        <div className="fm-step">{t("ss.step3")}</div>
        <div className="ss-now">{mine ? <img src={fileUrl(core, project, splitRef(mine).file)} alt="" /> : <div className="slot-empty">{t("ss.none")}</div>}</div>
        {older.length > 0 && <div className="ss-old">{older.map((a) => <button key={a.id} type="button" className={mine === a.file ? "on" : ""} title={a.name} onClick={() => onSet(putKeyframe(p, at, a.file))}><img src={fileUrl(core, project, a.file)} alt="" /></button>)}</div>}
      </div>
    </div>
  </Modal>;
}

/** One frame of a clip. */
function Still({ src, at }: { src: string; at: number }) {
  const ref = useRef<HTMLVideoElement>(null);
  const go = () => { if (ref.current) ref.current.currentTime = at + .001; };
  useEffect(go, [src, at]);
  return <video ref={ref} src={src} muted preload="auto" onLoadedMetadata={go} />;
}
