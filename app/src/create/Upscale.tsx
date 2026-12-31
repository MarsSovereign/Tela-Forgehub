// Enlarging and interpolating clips and pictures, as a page and as a dialog. Fields, texts and their order follow Tela WebUI's upscale page (sections 01 and 02).
import { useT } from "../i18n";
import { ENLARGERS, Lacking, UPSCALER_FILES } from "./absent";
import { ExtraArgs } from "./GenForm";
import type { Params } from "./model";
import { Field, FormCtx, Model, Num, Section, Sel, Slot, Text, useForm, type FormApi } from "./ShotForm";
import { Modal } from "./ui";
import { Choice, Ns, SeedRow, useS } from "./webform";

const SCALES = ["2", "1", "4"];

/** 48 and 60 frames a second, or twice what the clip has. */
export function FpsSelect({ value, set, none }: { value: number; set: (v: number) => void; none?: string }) {
  const t = useT();
  return <select value={Number(value) || 0} onChange={(e) => set(Number(e.target.value))}>{none && <option value={0}>{none}</option>}<option value={60}>60 fps</option><option value={48}>48 fps</option><option value={2}>{t("up.fps.2")}</option></select>;
}

/** `input`: the page's own drop box and what lies in it; the dialog has its clip already. */
function Form({ input }: { input?: React.ReactNode }) {
  const { p, set, models } = useForm(), { s, names } = useS();
  const u = String(p.upscaler), relay = u.startsWith("relayvsr"), seed = u.startsWith("seedvr2"), h3 = u === "refvsr", rife = u === "rife";
  const list = [...ENLARGERS, "rife", "refvsr"], scale = String(Number(p.scale) || 2);
  return <div className="sw">
    <Section title={s(input ? "s1.page" : "s1")} open>
      {input}
      <Sel name="upscaler" label={s("upscaler")} options={list} names={names("upscaler", [...list, u])} onPick={(v) => set({ upscaler: v, scale: v.includes("x4") ? 4 : 2 })} />
      <Lacking ids={UPSCALER_FILES[u] ?? []} again={models} />
      {rife && <Field name="interp_fps" label={s("interp_fps")}><FpsSelect value={p.interp_fps} set={(interp_fps) => set({ interp_fps })} /></Field>}
      {(relay || seed) && <div className="sw-2">
        <Field name="scale" label={s("upscaler_scale")}><select value={scale} disabled={relay} onChange={(e) => set({ scale: Number(e.target.value) })}>{[...(SCALES.includes(scale) ? [] : [scale]), ...SCALES].map((x) => <option key={x} value={x}>{names("scale", SCALES)[x] ?? `${x}×`}</option>)}</select></Field>
        <Choice name="quant" options={["int8", "bf16"]} /></div>}
      {h3 && <>
        <div className="hint sw-note">{s("refvsr.h")}</div>
        <Model name="refvsr_checkpoint" label={s("refvsr_checkpoint")} kind="checkpoint" names={(l) => l.filter((m) => m.family !== "ideogram").map((m) => m.name)} empty={s("refvsr_checkpoint.e")} />
        <div className="sw-drops one"><Slot label={s("refvsr_ref")} empty={s("refvsr_ref.e")} value={p.refvsr_ref ?? ""} accept={["image"]} onSet={(v) => set({ refvsr_ref: v })} /></div>
        <Text name="refvsr_prompt" area={3} label={s("refvsr_prompt")} />
        <div className="sw-2"><Field name="refvsr_steps" label={s("refvsr_steps")}><select value={p.refvsr_steps} onChange={(e) => set({ refvsr_steps: Number(e.target.value) })}><option value={2}>{s("refvsr_steps.2")}</option><option value={1}>{s("refvsr_steps.1")}</option></select></Field>
          {p.refvsr_steps !== 1 && <Num name="refvsr_denoise" label={s("refvsr_denoise")} step={0.05} />}</div></>}
      {!rife && <Field name="then_fps" label={s("then_fps")}><FpsSelect value={p.then_fps} set={(then_fps) => set({ then_fps })} none={s("then_fps.0")} /></Field>}
    </Section>
    <Section title={s("s2")} open>
      {relay && <div className="sw-2"><Num name="detail" label={s("detail")} step={0.05} /><Num name="interval" label={s("interval")} /></div>}
      {relay && <><Choice name="parts" options={["auto", "custom", "off"]} />
        {p.parts === "custom" && <div className="sw-2"><Num name="part_sec" label={s("part_sec")} step={5} /><Num name="part_overlap" label={s("part_overlap")} /></div>}
        <div className="hint sw-note">{s("parts.h")}</div></>}
      {seed && <><div className="row3"><Choice name="color_fix" options={["lab", "wavelet", "adain", "off"]} /><Num name="batch_size" label={s("batch_size")} step={4} /><Num name="overlap" label={s("overlap")} /></div>
        <div className="row3"><Num name="tile" label={s("tile")} step={16} /><Num name="tile_overlap" label={s("tile_overlap")} step={8} /><Num name="noise" label={s("noise")} step={0.1} /></div></>}
      <div className="row3"><Num name="crf" label={s("crf")} />{(relay || seed) && <Choice name="pix_fmt" options={["yuv420p", "yuv444p"]} />}{!rife && !input && <Num name="seed" label={s("seed")} />}</div>
      {input && !rife && <SeedRow />}
      {!rife && <ExtraArgs />}
      {input && <Text name="out_name" label={s("out_name")} placeholder={s("out_name.e")} />}
    </Section>
  </div>;
}

const wrap = (api: FormApi, x: React.ReactNode) => <FormCtx.Provider value={api}><Ns.Provider value="pu">{x}</Ns.Provider></FormCtx.Provider>;

/** The page's form. The drop box has a file picker of its own: it takes any number of files. */
export function UpscaleForm({ api, input, onAdd, rows }: { api: FormApi; input: FormApi; onAdd: (file: string) => void; rows: React.ReactNode }) {
  return wrap(api, <Form input={<><FormCtx.Provider value={input}><Drop onAdd={onAdd} /></FormCtx.Provider><div className="up-items">{rows}</div></>} />);
}
function Drop({ onAdd }: { onAdd: (file: string) => void }) {
  const { s } = useS();
  return <div className="sw-drops one up-drop"><Slot label="" empty={s("drop")} value="" accept={["video", "image"]} onSet={onAdd} /><div className="hint sw-note">{s("drop.h")}</div></div>;
}

export function UpscaleDialog({ api, onGo, onClose }: { api: Pick<FormApi, "core" | "project" | "models" | "pick" | "drop"> & { p: Params; set: (p: Params) => void }; onGo: () => void; onClose: () => void }) {
  const t = useT(), { p } = api;
  const ready = p.upscaler !== "refvsr" || (p.refvsr_checkpoint && String(p.refvsr_prompt).trim());
  return <Modal title={t("up.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={!ready} onClick={onGo}>{t("up.go")}</button></>}>
    {wrap({ ...api, missing: [], recipes: [], own: () => null, follow: () => {} } as unknown as FormApi, <Form />)}</Modal>;
}
