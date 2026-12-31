// What a swap takes the movement from: the clip itself, a grey body made from it (or made elsewhere), the clip with its depth beside it, or a motion transfer LoRA.
import { useEffect, useState } from "react";
import { useT } from "../i18n";
import type { Job } from "../lib/api";
import { size, type Parts } from "./FaceMotion";
import { JobBar } from "./finder";
import { baseName, loraNames, swapPeople, type Params } from "./model";
import { Num, Slot, useForm } from "./ShotForm";
import { NumBox, Pick } from "./ui";
import { useS } from "./webform";

export const MOTIONS = ["", "grey", "depth", "lora"] as const;
export const motionOf = (p: Params): string => (String(p.swap_engine || "ref2va") === "ref2va" ? String(p.motion ?? "") : "");
/** The clip whose length counts: a grey video may stand alone. */
export const clipOf = (p: Params): string => String(p.guide_video || (motionOf(p) === "grey" ? p.motion_video : "") || "");
const FILES = ["motion_video", "motion_clip", "motion_from", "motion_colors"] as const;
/** Colours a body can have: the first four are what is made here, the others for videos made elsewhere. */
const COLORS: Record<string, string> = { red: "#d2433b", blue: "#3f6fe0", green: "#3f9e4d", yellow: "#dcb22e", white: "#f2f2f2", grey: "#9a9a9a", orange: "#e08a35", purple: "#8d55cc" };
/** Another way: each keeps the videos it had. */
export function motionPatch(p: Params, to: string): Params {
  const of = Object.fromEntries(FILES.map((k) => [k, p[k]])), kept = { ...(p._motion_files ?? {}), ...(p.motion ? { [p.motion]: of } : {}) };
  return { motion: to, motion_video: "", motion_clip: "", motion_from: 0, motion_colors: [], ...(kept[to] ?? {}), _motion_files: kept };
}
export const motionLoras = (names: string[]) => names.filter((n) => /motion[ _-]?transfer/i.test(baseName(n)));

export function Motion({ clip, children }: { clip?: [number, number]; children?: React.ReactNode }) {
  const { p, set, missing, core, models, motion } = useForm(), { s } = useS(), t = useT();
  const kind = motionOf(p), making = kind === "grey" || kind === "depth", jobs = motion?.jobs ?? [];
  const [parts, setParts] = useState<Parts | null>(null), [asked, setAsked] = useState(false);
  const ended = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length;
  useEffect(() => { if (making) core.req<Parts>("GET", "/api/face").then(setParts).catch(() => {}); }, [core, making, ended]);
  const head = p._mo_head !== false, alone = !!p._mo_alone, loras = motionLoras(loraNames(models?.lora ?? []));
  const cast = swapPeople(p).length ? [{ who: p.target_desc, desc: p.role_desc }, ...swapPeople(p)] : [], who = p._mo_who ?? (cast.length ? "all" : "main");
  const paint = (i: number) => String(p.motion_colors?.[i] ?? "");
  const job = jobs.find((j) => j.id === motion?.job(kind)), install = jobs.find((j) => j.id === parts?.job);
  const wants = !parts ? [] : (kind === "grey" ? ["people", "body"] : ["depth", ...(alone ? ["people"] : [])]).filter((k) => !parts.parts[k]?.here), noHead = kind === "grey" && head && !!parts && !parts.models;
  const bytes = wants.reduce((a, k) => a + (parts?.parts[k]?.bytes ?? 0), 0), ready = !!parts?.libraries && !wants.length && !noHead;
  const install_ = (body: Params) => core.req<Job>("POST", "/api/face/install", body).then((j) => setParts((x) => x && { ...x, job: j.id })).catch(() => {});
  const get = () => void install_(wants.length ? { gpu: true, libraries: true, parts: wants } : { gpu: true });          // the reading of faces is a set of its own: asked for after the others
  return <div className="field mo"><span className="field-l">{s("motion")}</span>
    <div className="sw-ways">{MOTIONS.map((k) => <button key={k} type="button" className={kind === k ? "on" : ""} aria-pressed={kind === k} onClick={() => kind !== k && set(motionPatch(p, k))}><b>{s(`motion.${k || "clip"}`)}</b><span>{s(`motion.${k || "clip"}.h`)}</span></button>)}</div>
    {making && <>
      <div className="sw-drops one"><Slot label={s(`motion_video.${kind}`)} empty={s(`motion_video.${kind}.e`)} value={p.motion_video ?? ""} accept={["video"]} miss={missing.includes("motion_video")}
        onSet={(v) => set({ motion_video: v, motion_clip: "", motion_colors: [], motion_from: v && p.guide_video ? clip?.[0] ?? 0 : 0 })}>{children}</Slot></div>
      <div className="row2">
        {(kind === "grey" || alone) && <label className="field"><span className="field-l">{s("mo_who")}</span><select value={who} onChange={(e) => set({ _mo_who: e.target.value })}>{["main", "all"].map((k) => <option key={k} value={k}>{s(`mo_who.${k}`)}</option>)}</select></label>}
        {kind === "grey" && head && <label className="field" title={s("mo_scale.h")}><span className="field-l">{s("mo_scale")}</span><NumBox value={p._mo_scale ?? 0.8} step={0.1} onSet={(v) => set({ _mo_scale: Math.max(0.1, Math.min(2, v)) })} /></label>}
      </div>
      <div className="sw-checks col">{kind === "grey" ? <label className="chk"><input type="checkbox" checked={head} onChange={(e) => set({ _mo_head: e.target.checked })} /> {s("mo_head")}</label>
        : <label className="chk"><input type="checkbox" checked={alone} onChange={(e) => set({ _mo_alone: e.target.checked })} /> {s("mo_alone")}</label>}</div>
      {kind === "grey" && cast.length > 1 && p.motion_video && <div className="field"><span className="field-l">{s("mo_colors")}</span>
        {cast.map((x, i) => <label key={i} className="mo-color"><i style={{ background: COLORS[paint(i)] ?? "transparent" }} /><span title={x.who || x.desc}>{i + 1} · {x.who || x.desc || s("mo_colors.one", { n: i + 1 })}</span>
          <select value={paint(i)} onChange={(e) => set({ motion_colors: cast.map((_, j) => (j === i ? e.target.value : paint(j))) })}><option value="">{s("mo_color.none")}</option>{Object.keys(COLORS).map((c) => <option key={c} value={c}>{s(`mo_color.${c}`)}</option>)}</select></label>)}
        <span className="field-h">{s("mo_colors.h")}</span></div>}
      {parts && !ready && <div className="fm-parts"><div className="hint">{s("mo_parts", { n: size(bytes + (parts.libraries ? 0 : 2e9) + (noHead ? 1.96e9 : 0)) })}</div>
        {parts.job ? <JobBar j={install} /> : <button type="button" className="tiny" onClick={get}>{t("fm.more.go")}</button>}</div>}
      {job ? <div className="mo-job"><JobBar j={job} /><button type="button" className="ghost tiny" onClick={() => void core.req("DELETE", `/api/jobs/${job.id}`).catch(() => {})}>{t("act.cancel")}</button></div>
        : <button type="button" className={p.motion_video ? "" : "primary"} disabled={!ready || !p.guide_video} title={p.guide_video ? "" : s("mo_noClip")}
          onClick={() => motion?.go({ file: p.guide_video, kind, start: clip?.[0] ?? 0, seconds: clip ? clip[1] - clip[0] : undefined, who, head, scale: p._mo_scale ?? 0.8, alone })}>{s(p.motion_video ? `mo_again.${kind}` : `mo_go.${kind}`)}</button>}
    </>}
    {kind === "lora" && <>
      <div className="row2"><label className={`field ${missing.includes("motion_lora") ? "miss" : ""}`}><span className="field-l">{s("motion_lora")}</span><Pick value={p.motion_lora ?? ""} options={loras} empty={baseName(loras[0] ?? "") || s("motion_lora.none")} onChange={(v) => set({ motion_lora: v })} /></label>
        <Num name="motion_strength" label={s("motion_strength")} step={0.05} /></div>
      {models && !loras.length && <div className="fm-parts"><div className="hint">{s("motion_lora.get")}</div><button type="button" className="tiny" disabled={asked} onClick={() => void core.req("POST", "/api/library/download", { ids: ["lora_motion_transfer"] }).then(() => setAsked(true)).catch(() => {})}>{t("fm.getLora")}</button></div>}
    </>}
  </div>;
}
