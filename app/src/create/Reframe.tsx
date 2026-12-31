// A clip in another shape, and things in it taken out or replaced: the material part of the shot form for both.
import { useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { fileKind, fileUrl, has, loraNames, loraPatch, loraRows, splitRef, type Params } from "./model";
import { EditCut } from "./ClipEditor";
import { newClip, type Seg as Piece } from "./segments";
import { Num, Slot, useForm } from "./ShotForm";
import { Pick } from "./ui";
import { Choice, Seg, useS } from "./webform";

export interface Region { mask: string; from?: number | null; to?: number | null }
export const RF_ASPECTS = ["9:16", "16:9", "1:1", "4:3", "3:4", "21:9"];
/** Where the clip stands in the new picture, in parts of it (the same rule as `place` in reframe.py, without its grid). */
export function placed(p: Params, w: number, h: number) {
  const [a, b] = String(p.rf_aspect || "9:16").split(":").map(Number), A = a / b, r = w / h, k = Math.min(4, Math.max(0.1, Number(p.rf_scale) || 1));
  const fw = (r >= A ? 1 : r / A) * k, fh = (r >= A ? A / r : 1) * k;
  return { A, w: fw, h: fh, x: (1 - fw) * Number(p.rf_x ?? 0.5), y: (1 - fh) * Number(p.rf_y ?? 0.5) };
}
/** The LoRA's own way of rendering, as its author gives it. */
export function authorsWay(p: Params, loras: string[]): Params {
  const pika = loras.find((n) => /pika_h3_flex_ref2va/i.test(n)), isPika = (f: string) => /pika_h3_flex_ref2va/i.test(f);
  // two speed-up LoRAs at once spoil the picture: the others are unticked, not removed
  const rows = loraRows(p).map((r) => (isPika(r.file) ? { ...r, strength: 1, mode: "branch", enabled: true } : /turbo|\d+_?step|distill|lightning/i.test(r.file) ? { ...r, enabled: false } : r));
  if (pika && !rows.some((r) => isPika(r.file))) rows.push({ file: pika, strength: 1, mode: "branch", enabled: true });
  return { steps: 6, sampler: "res_multistep", cfg: 1, shift: "", knots: "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0", rf_short: 768, latent_upscaler: "off", ...loraPatch(rows) };
}

export function Reframe({ segs }: { segs: Piece[] }) {
  const { p, set, missing, models, reframe } = useForm(), { s } = useS(), t = useT();
  const paint = p.rf_tool === "paint", loras = loraNames(models?.lora ?? []);
  return <>
    <div className="sw-drops one"><Slot label={s("rf_src")} empty={s("rf_src.e")} value={p.rf_src ?? ""} accept={["video"]} miss={missing.includes("rf_src")} onSet={(v) => set({ rf_src: v, rf_first: "", rf_regions: [], ...newClip(p) })}>
      {p.rf_src && <EditCut file={p.rf_src} segs={segs} cut={{ from: Number(p.rf_start) || 0, to: (Number(p.rf_start) || 0) + (Number(p.seconds) || 5) }} fields={(x) => ({ rf_start: x.from, ...(x.to === null ? {} : { seconds: Number((x.to - x.from).toFixed(2)) }) })} />}</Slot></div>
    <div className="row2"><Num name="rf_start" label={s("rf_start")} step={0.5} /><Choice name="rf_short" options={["512", "640", "768", "1024"]} onPick={(v) => set({ rf_short: Number(v), rf_first: "" })} /></div>
    {paint ? <Regions /> : <Outpaint />}
    <div className="field-l">{s("rf_first")}</div>
    <div className="sw-drops one"><Slot label="" empty={s("rf_first.e")} value={p.rf_first ?? ""} accept={["image"]} onSet={(v) => set({ rf_first: v })} /></div>
    <div className="ai-row sw-tools">
      <button type="button" className="ghost tiny" disabled={!has(p.rf_src) || reframe?.busy} onClick={reframe?.look}>{t(reframe?.busy ? "rf.busy" : "rf.look")}</button>
      <button type="button" className="ghost tiny" disabled={!has(p.rf_src) || reframe?.busy} title={t("rf.make.h")} onClick={reframe?.first}>{t("rf.make")}</button>
    </div>
    <div className="row2">
      <label className="field"><span className="field-l">{s("rf_lora")}</span><Pick value={p.rf_lora === "off" ? s("rf_lora.off") : p.rf_lora ?? ""} options={[s("rf_lora.off"), ...loras]} empty="ReFrameVideo-H3-LoRA-v1" onChange={(v) => set({ rf_lora: v === s("rf_lora.off") ? "off" : v })} /></label>
      <Num name="rf_lora_strength" label={s("rf_lora_strength")} step={0.05} /></div>
    <div className="hint sw-note">{t("rf.way.h")} <button type="button" className="ghost tiny" onClick={() => set(authorsWay(p, loras))}>{t("rf.way")}</button></div>
  </>;
}

/** The new picture with the clip in it: dragged to its place. */
function Outpaint() {
  const { core, project, p, set } = useForm(), { s } = useS(), t = useT();
  const box = useRef<HTMLDivElement>(null), [size, setSize] = useState({ w: 16, h: 9 }), [move, setMove] = useState<Params | null>(null), from = useRef<{ x: number; y: number; at: { x: number; y: number } } | null>(null);
  const now: Params = { ...p, ...(move ?? {}) }, g = placed(now, size.w, size.h), pc = (v: number) => `${v * 100}%`;
  const start = (e: React.PointerEvent) => { e.currentTarget.setPointerCapture(e.pointerId); from.current = { x: e.clientX, y: e.clientY, at: { x: Number(now.rf_x ?? 0.5), y: Number(now.rf_y ?? 0.5) } }; };
  const drag = (e: React.PointerEvent) => {
    const f = from.current, r = box.current?.getBoundingClientRect();
    if (!f || !r) return;
    const to = (old: number, d: number, room: number) => (Math.abs(room) < 0.01 ? old : Math.round(Math.min(1, Math.max(0, old + d / room)) * 100) / 100);
    setMove({ rf_x: to(f.at.x, (e.clientX - f.x) / r.width, 1 - g.w), rf_y: to(f.at.y, (e.clientY - f.y) / r.height, 1 - g.h) });
  };
  const drop = () => { from.current = null; if (move) set({ ...move, rf_first: "" }); setMove(null); };
  return <>
    <div className="row2"><Choice name="rf_aspect" options={RF_ASPECTS} onPick={(v) => set({ rf_aspect: v, rf_first: "" })} />
      <label className="field"><span className="field-l">{s("rf_scale")}<span className="grow" />{Math.round((Number(now.rf_scale) || 1) * 100)}%</span>
        <input type="range" min={0.3} max={2} step={0.01} value={Number(now.rf_scale) || 1} onChange={(e) => setMove({ ...(move ?? {}), rf_scale: Number(e.target.value) })} onPointerUp={drop} onKeyUp={drop} onBlur={drop} /></label></div>
    {has(p.rf_src) && <><div className="rf-wrap"><div className="rf-stage" ref={box} style={{ aspectRatio: String(g.A), width: `min(100%, ${Math.round(260 * g.A)}px)` }}>
      <video key={p.rf_src} src={`${fileUrl(core, project, p.rf_src)}#t=${Number(p.rf_start) || 0.05}`} muted preload="metadata" style={{ left: pc(g.x), top: pc(g.y), width: pc(g.w), height: pc(g.h) }}
        onLoadedMetadata={(e) => setSize({ w: e.currentTarget.videoWidth || 16, h: e.currentTarget.videoHeight || 9 })} onPointerDown={start} onPointerMove={drag} onPointerUp={drop} /></div></div>
      <div className="hint sw-note">{t("rf.drag")} <button type="button" className="ghost tiny" onClick={() => set({ rf_x: 0.5, rf_y: 0.5, rf_scale: 1, rf_first: "" })}>{t("rf.centre")}</button></div></>}
  </>;
}

/** The painted parts, each for all of the shot or a stretch of it. */
function Regions() {
  const { core, project, p, set, missing, reframe } = useForm(), { s } = useS(), t = useT();
  const list: Region[] = p.rf_regions ?? [];
  const put = (i: number, x: Partial<Region> | null) => set({ rf_first: "", rf_regions: x ? list.map((r, j) => (j === i ? { ...r, ...x } : r)) : list.filter((_, j) => j !== i) });
  const time = (r: Region, i: number, k: "from" | "to") => <input key={`${k}${r[k]}`} defaultValue={r[k] ?? ""} placeholder={t(`rf.${k}`)} inputMode="decimal"
    onBlur={(e) => { const x = e.target.value.trim(), n = Number(x), v = x && Number.isFinite(n) && n >= 0 ? n : null; if (v !== (r[k] ?? null)) put(i, { [k]: v }); }} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />;
  return <>
    <div className="field-l">{s("rf_act")}</div>
    <Seg on={p.rf_act === "replace"} off={t("rf.remove")} yes={t("rf.replace")} set={(on) => set({ rf_act: on ? "replace" : "remove", rf_first: "" })} />
    <div className={`field-l rf-gap ${missing.includes("rf_regions") ? "miss" : ""}`}>{s("rf_regions")}</div>
    {list.map((r, i) => <div className="rf-region" key={i}>
      <img src={fileUrl(core, project, splitRef(r.mask).file)} alt="" onClick={() => reframe?.paint(i)} />
      <button type="button" className="ghost tiny" onClick={() => reframe?.paint(i)}>{t("rf.edit")}</button>
      {time(r, i, "from")}<span>–</span>{time(r, i, "to")}<span className="dim">{t("rf.sec")}</span>
      <span className="grow" /><button type="button" className="ghost tiny" onClick={() => put(i, null)}>×</button></div>)}
    <div className="ai-row sw-tools"><button type="button" className="ghost tiny" disabled={!has(p.rf_src)} onClick={() => reframe?.paint(null)}>{t("rf.add")}</button></div>
    <div className="hint sw-note">{t("rf.regions.h")}</div>
  </>;
}
export interface Rough { base: string; mask: string; still: string; at: number; size: string; frames: number; sound: boolean; prompt: string }
/** What "AI write" is told: it sees the first moment, finished or still with its grey part, and the words built from the form. */
export function reframeRequest(p: Params, x: Rough): Params {
  const pics = (p.ref_items ?? []).filter((f: string) => has(f) && fileKind(splitRef(f).file) === "image"), first = has(p.rf_first);
  return { mode: "video_multiref", images: first ? [p.rf_first, ...pics] : [...pics, x.still], other_refs: ["<Video 1>"], seconds: x.frames / 24, windows: [], user_text:
    `This is a video edit, not a new scene: <Video 1> is the source clip, its flat grey area is empty and has to be filled, everything else stays as it is.\n${first ? "<Picture 1> is the finished first moment." : `The last picture (<Picture ${pics.length + 1}>) is the first moment with the area still grey. It is only for you to look at and is not a reference of the prompt: never mention it.`}\nKeep the sections, tags and meaning of this draft. Put into words what is concretely to be seen in the filled area, going by the picture: place, things, materials, light.\n\n${x.prompt}` };
}
/** The rough cut to look at before anything is rendered. */
export function RoughCut({ core, x, first }: { core: Core; x: Rough; first?: string }) {
  const t = useT();
  return <div className="rf-rough"><video src={core.mediaUrl(x.base)} controls loop autoPlay muted /><img src={first || core.mediaUrl(x.still)} alt="" />
    <span>{t("rf.base")} · {x.size} · {x.frames}f</span><span>{t(first ? "rf.first.done" : "rf.first.grey")}</span></div>;
}
