// What the video, swap and picture forms have in common. Fields, texts, groups and their order follow Tela WebUI.
import { Absent, ENLARGERS, isAbsent, Lacking, UPSCALER_FILES } from "./absent";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { LangContext, translate, useT, type Key } from "../i18n";
import { baseName, checkpointNames, joinRef, loraNames, loraPatch, loraRows, splitRef, type LoraRow, type Params } from "./model";
import { LoraReach } from "./LoraReach";
import { noiseOf, SCHEDULES } from "./schedules";
import type { Seg as Part } from "./segments";
import { Bare, Field, Files, Model, Num, SAMPLERS, Section, Sel, Slot, Text, useForm, useSchedule } from "./ShotForm";
import { Pick } from "./ui";

type Vars = Record<string, string | number>;
/** Whose texts a form shows: a key of its own ("vg.", "im.") first, else the one all forms share ("sw."). Words follow Tela WebUI's. */
export const Ns = createContext("sw");
export function useS() {
  const lang = useContext(LangContext), ns = useContext(Ns);
  const s = (key: string, vars?: Vars) => { const own = `${ns}.${key}`, x = translate(lang, own as Key, vars); return ns === "sw" || x !== own ? x : translate(lang, `sw.${key}` as Key, vars); };
  /** An option's text, or the option itself when it needs none. */
  const opt = (field: string, o: string) => { const x = s(`${field}.${o}`); return x === `sw.${field}.${o}` ? o : x; };
  return { s, opt, names: (field: string, options: string[]) => Object.fromEntries(options.map((o) => [o, opt(field, o)])) };
}

export interface Look {
  first: string; size: string; final: string; frames: number; split: [number, number] | null; refine: { base: number; steps: number };
  clip?: [number, number]; segs?: Part[];
  files: Record<"guide_video" | "role_image", { width?: number; height?: number; duration?: number }>;
}
/** Sizes, frames and steps as the core works them out from the fields. */
export function useLook(url: string, more: Params = {}): Look | null {
  const { core, p } = useForm();
  const [look, setLook] = useState<Look | null>(null);
  const body = JSON.stringify({ ...Object.fromEntries(Object.entries(p).filter(([k]) => !k.startsWith("_") && !/prompt|desc|note/.test(k))), ...more });
  useEffect(() => {
    let on = true;
    const wait = setTimeout(() => void core.req<Look>("POST", url, JSON.parse(body)).then((x) => on && setLook(x)).catch(() => {}), 250);
    return () => { on = false; clearTimeout(wait); };
  }, [core, url, body]);
  return look;
}

/** A select with this form's label and option texts. */
export function Choice({ name, options, tip, off, onPick }: { name: string; options: string[]; tip?: string; off?: boolean; onPick?: (v: string) => void }) {
  const { s, names } = useS();
  return <Sel name={name} label={s(name)} options={options} names={names(name, options)} tip={tip} off={off} onPick={onPick} />;
}
export const Group = ({ title, children }: { title: string; children: React.ReactNode }) => <div className="grp"><div className="grp-t">{title}</div>{children}</div>;
export const Seg = ({ on, off, yes, set }: { on: boolean; off: string; yes: string; set: (v: boolean) => void }) => <span className="sw-seg">
  <button type="button" className={on ? "" : "on"} onClick={() => set(false)}>{off}</button><button type="button" className={on ? "on" : ""} onClick={() => set(true)}>{yes}</button></span>;

/** A whole number, 0 shown as an empty box: "automatic". */
export function AutoNum({ name, tip, put, empty }: { name: string; tip?: string; empty?: string; put?: (n: number) => void }) {
  const { p, set } = useForm();
  const { s } = useS();
  return <Field name={name} label={s(name)} tip={tip}><input inputMode="numeric" value={Number(p[name]) || ""} placeholder={empty ?? s("auto")}
    onChange={(e) => { const n = Math.max(0, Math.round(Number(e.target.value))); if (Number.isFinite(n)) (put ?? ((v) => set({ [name]: v })))(n); }} /></Field>;
}

/** `steps`: the noise at each step of the run it is for; empty: not known. */
function LoraLine({ r, names, empty, put, steps }: { steps: number[]; r: LoraRow; names: string[]; empty?: string; put: (x: Partial<LoraRow> | null) => void }) {
  const { s } = useS();
  return <><div className="lora-row">
    <input type="checkbox" title={s("lora.on")} checked={r.enabled} onChange={(e) => put({ enabled: e.target.checked })} />
    <Pick value={r.file} options={names} empty={empty} onChange={(file) => put(file ? { file } : null)} />
    <input defaultValue={r.strength} key={`${r.file}${r.strength}`} onBlur={(e) => Number.isFinite(Number(e.target.value)) && Number(e.target.value) !== r.strength && put({ strength: Number(e.target.value) })} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
    <select title={s("lora.mode")} value={r.mode} onChange={(e) => put({ mode: e.target.value })}>{["auto", "branch", "fold", "ref"].map((m) => <option key={m} value={m}>{s(`lora.${m}`)}</option>)}</select>
    <button type="button" className="ghost tiny" onClick={() => put(null)}>×</button></div>
    {r.file && <LoraReach r={r} put={put} steps={steps} />}</>;
}

/** Two passes at one size, the second with LoRAs and sampling of its own. `why`: what stands in the way here. */
export function RelayRows({ why }: { why: string }) {
  const { p, set, models } = useForm(), { s } = useS(), t = useT();
  const names = loraNames(models?.lora ?? []), rows: LoraRow[] | null = p.relay_loras ?? null;
  const put = (list: LoraRow[] | null) => set({ relay_loras: list });
  const n = p.knots ? String(p.knots).split(",").filter((x) => x.trim()).length - 1 : Number(p.steps) || 0, k = n > 1 ? Math.min(n - 1, Math.max(1, Number(p.relay_at) || Math.round(n / 2))) : 0;
  return <Group title={t("relay.t")}>
    <Seg on={!!p.relay} off={s("off")} yes={t("relay.on")} set={(relay) => set({ relay })} />
    {!p.relay ? <div className="hint sw-note">{t("relay.h")}</div> : <>
      {why ? <div className="hint sw-note warn">{t(`remind.relay_${why}` as Key)}</div> : k > 0 && <div className="sw-said sw-line">{t("relay.steps", { a: k, b: n - k })}</div>}
      <div className="sw-2"><Field name="relay_at" label={t("relay.at")}><input inputMode="numeric" value={Number(p.relay_at) || ""} placeholder={t("relay.half")} onChange={(e) => set({ relay_at: Math.max(0, Math.round(Number(e.target.value)) || 0) })} /></Field>
        <Sel name="relay_sampler" label={s("latent_upscaler_sampler")} options={["", ...SAMPLERS]} names={{ "": s("latent_upscaler_sampler.") }} /></div>
      <div className="sw-2"><Num name="relay_cfg" label={t("relay.cfg")} step={0.5} empty placeholder={s("latent_upscaler_sampler.")} /><Sel name="relay_spark" label={t("relay.spark")} options={["", "on", "off"]} names={{ "": s("latent_upscaler_sampler."), on: t("relay.sparkOn"), off: s("off") }} /></div>
      <label className="chk"><input type="checkbox" checked={!!rows} onChange={(e) => put(e.target.checked ? loraRows(p) : null)} /> {t("relay.loras")}</label>
      {rows && <Field name="relay_loras" label="LoRA">{rows.map((r, i) => <LoraLine key={i} steps={noiseOf(p)} r={r} names={names} put={(x) => put(x ? rows.map((y, j) => (j === i ? { ...y, ...x } : y)) : rows.filter((_, j) => j !== i))} />)}
        <Pick value="" options={names.filter((f) => !rows.some((r) => r.file === f))} empty={s("loras.add")} onChange={(file) => file && put([...rows, { file, strength: 1, mode: "auto", enabled: true }])} /></Field>}
    </>}
  </Group>;
}

/** The main LoRA and any number of others. */
export function LoraList({ ideogram }: { ideogram?: boolean }) {
  const { p, set, models, recipes } = useForm();
  const { s } = useS();
  const rows = loraRows(p);
  const names = loraNames(models?.lora ?? [], ideogram);
  const put = (i: number, x: Partial<LoraRow> | null) => set(loraPatch(x ? rows.map((y, j) => (j === i ? { ...y, ...x } : y)) : rows.filter((_, j) => j !== i)));
  const add = (file: string) => file && set(loraPatch([...rows, { file, strength: 1, mode: "auto", enabled: true }]));
  const row = (r: LoraRow, i: number) => <LoraLine key={i} steps={ideogram ? [] : noiseOf(p)} r={r} names={names} empty={i ? undefined : s("lora.none")} put={(x) => put(i, x)} />;
  const inRecipe = recipes.find((r) => r.name === p._recipe)?.absent ?? [], gone = rows.map((r) => r.file).filter((f) => isAbsent(f, models?.lora) && !inRecipe.includes(f));
  return <>
    <Field name="lora" label={s("lora")}>{rows[0] ? row(rows[0], 0) : <Pick value="" options={names} empty={s("lora.none")} onChange={add} />}</Field>
    <Field name="extra_loras" label={s("loras")}>{rows.slice(1).map((r, i) => row(r, i + 1))}
      <Pick value="" options={names.filter((n) => !rows.some((r) => r.file === n))} empty={s("loras.add")} onChange={add} /><Absent names={gone} /></Field>
  </>;
}

/** Size and "text only" of one reference picture, as tela writes them behind the file. */
export function RefMods({ item, onChange }: { item: string; onChange: (v: string) => void }) {
  const { s } = useS();
  const r = splitRef(item), only = r.tail.includes(":prompt"), sizes = ["match", "max"];
  return <><select value={r.size} onChange={(e) => onChange(joinRef({ ...r, size: e.target.value }))}><option value="">Auto</option>{[...sizes, ...(r.size && !sizes.includes(r.size) ? [r.size] : [])].map((z) => <option key={z} value={z}>:{z}</option>)}</select>
    <button type="button" className={`tiny ${only ? "on" : "ghost"}`} title={s("extras.prompt")} onClick={() => onChange(joinRef({ ...r, tail: only ? r.tail.replace(":prompt", "") : `${r.tail}:prompt` }))}>:prompt</button></>;
}

/** Width and height, brought to multiples of 32 when the box is left. */
export function Dims({ base = "768x1344", max = 2560 }: { base?: string; max?: number }) {
  const { p, set } = useForm();
  const { s } = useS();
  const [w, h] = (/^(\d+)x(\d+)$/.exec(String(p.size ?? ""))?.slice(1).map(Number) ?? base.split("x").map(Number));
  const snap = (v: string, old: number) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? Math.min(max, Math.max(256, Math.round(n / 32) * 32)) : old; };
  const box = (v: number, put: (n: number) => void) => <input key={v} inputMode="numeric" defaultValue={v} onBlur={(e) => { const n = snap(e.target.value, v); e.target.value = String(n); if (n !== v) put(n); }} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />;
  return <Field name="size" label={s("size")}><span className="sw-range">{box(w, (n) => set({ size: `${n}x${h}` }))} × {box(h, (n) => set({ size: `${w}x${n}` }))}<button type="button" className="ghost tiny" title={s("size.turn")} onClick={() => set({ size: `${h}x${w}` })}>⇄</button></span>
    <span className="sw-said">{w}x{h} · {(w * h / 1e6).toFixed(2)}MP</span></Field>;
}

// ---- models ------------------------------------------------------------------------------------------
export function Precision() { return <div className="sw-2"><Choice name="dit_quant" options={["auto", "nvfp4", "nvfp4a8", "w4a8", "int8", "bf16"]} /><Choice name="attn_quant" options={["auto", "fp4", "fp8", "int8"]} /></div>; }
export function Checkpoint({ page = "video" }: { page?: Parameters<typeof checkpointNames>[1] }) {
  const { swap } = useForm(), { s } = useS();
  return <Model name="checkpoint" label={<>{s("checkpoint")}<span className="grow" />{swap && <button type="button" className="ghost tiny" onClick={swap.openModels}>{s("manager")}</button>}</>} kind="checkpoint" names={(l) => checkpointNames(l, page)} />;
}
export function Dials() {
  const { p } = useForm(), { s } = useS();
  return <Section title={s("dials")} badge={(p.dials ?? []).length || s("off")}><Files name="dials" kind="dial" label={s("dials.h")} always /></Section>;
}
export function RefModField() {
  const { swap } = useForm(), { s } = useS();
  return <Files name="refmods" kind="refmod" always add={s("refmods.add")} label={<>{s("refmods")}<span className="grow" />{swap && <button type="button" className="ghost tiny" onClick={swap.newRefmod}>{s("refmods.new")}</button>}</>} />;
}
export function Control() {
  const { p, set, missing, models } = useForm(), { s } = useS();
  const nets = (models as unknown as Record<string, unknown[]> | null)?.controlnet;
  const cn = !["", "off", "none"].includes(String(p.controlnet ?? "off"));
  return <Section title={s("cn")} badge={cn ? p.controlnet_strength : s("off")}>
    <Model name="controlnet" label={s("controlnet")} kind="controlnet" empty={s("off")} />
    {!!models && !nets?.length && <Lacking ids={["controlnet_union_v2_int8"]} again={models} />}
    {cn && <><div className="sw-drops one"><Slot label={s("control_media")} empty={s("control_media.e")} value={p.control_media ?? ""} accept={["image", "video"]} miss={missing.includes("control_media")} onSet={(v) => set({ control_media: v })} /></div>
      <div className="row3">{(["controlnet_strength", "controlnet_start", "controlnet_end"] as const).map((k, i) => <Num key={k} name={k} label={s(k)} step={i ? 0.05 : 0.1} />)}</div></>}
  </Section>;
}

// ---- sampling ----------------------------------------------------------------------------------------
/** Sampler, scheduler, steps, CFG and shift, with the sigmas they lead to. */
export function SamplerRows() {
  const { p } = useForm(), { s } = useS();
  const { sched, recompute, choose } = useSchedule();
  const steps = (n: number) => recompute({ steps: n, latent_upscaler_s1: 0 });          // the small picture's part follows from the rest
  return <>
    <div className="sw-2"><Choice name="sampler" options={["auto", ...SAMPLERS]} />
      <Field name="scheduler_preset" label={s("scheduler")}><select value={sched} onChange={(e) => choose(e.target.value)}>{["", ...SCHEDULES, "pika6", "custom"].map((x) => <option key={x} value={x}>{s(`scheduler.${x}`)}</option>)}</select></Field></div>
    <div className="row3"><Field name="steps" label={s("steps")}><input type="number" min={0} value={p.steps ?? 0} onChange={(e) => steps(Number(e.target.value))} /></Field>
      <Num name="cfg" label={s("cfg")} step={0.5} /><Field name="shift" label={s("shift")}><input value={p.shift ?? ""} placeholder={s("shift.e")} onChange={(e) => recompute({ shift: e.target.value })} /></Field></div>
    <Knots />
  </>;
}
export function Knots() {
  const { p, set } = useForm(), { s } = useS();
  return <Field name="knots" label={s("knots")}><input value={p.knots ?? ""} placeholder={s("knots.e")} onChange={(e) => set({ knots: e.target.value, scheduler_preset: e.target.value ? "custom" : "" })} /></Field>;
}
export function SeedRow() {
  const { p } = useForm(), { s } = useS();
  return <><div className="row2"><Num name="seed" label={s("seed")} /><Num name="batch_count" label={s("batch_count")} /></div>
    {Number(p.batch_count) > 1 && <Choice name="batch_seed_mode" options={["random", "increment", "same"]} />}</>;
}
export function Negative({ always }: { always?: boolean }) {
  const { p, set, missing } = useForm(), { s } = useS();
  if (!always && !(Number(p.cfg) > 1 || p.prompt_neg || missing.includes("prompt_neg"))) return null;
  return <Field name="prompt_neg" label={s("prompt_neg")}><textarea rows={2} value={p.prompt_neg ?? ""} placeholder={s("prompt_neg.e")} onChange={(e) => set({ prompt_neg: e.target.value })} /></Field>;
}
export function Sparse({ topk, still }: { topk?: boolean; still?: boolean }) {
  const { p } = useForm(), { s } = useS();
  return <Group title={s("g.sparse")}>
    <div className="sw-2"><Choice name="spark_mode" options={still ? ["off", "on"] : ["auto", "on", "off"]} /><Choice name="spark_reblock_reuse" options={["on", "off"]} /></div>
    {p.spark_mode !== "off" && <><div className="row2"><Num name="spark_warmup" label={s("spark_warmup")} step={0.05} empty placeholder="0.2" /><Num name="spark_min_rows" label={s("spark_min_rows")} step={1024} empty placeholder="12288" /></div>
      {topk && <Num name="spark_topk" label={s("spark_topk")} step={0.05} empty placeholder={s("auto")} />}</>}
  </Group>;
}
export function Caches({ children }: { children?: React.ReactNode }) {
  const { p } = useForm(), { s } = useS();
  return <Group title={s("g.cache")}>
    <Choice name="spectral" options={["off", "on", "speed"]} /><div className="hint sw-note">{s("spectral.h")}</div>
    <div className="sw-2"><Choice name="step_cache" options={["off", "tea", "taylor", "reuse", "reuse+tea", "reuse+taylor", "liteca"]} />{isOn(p.step_cache) && <Num name="step_cache_thresh" label={s("step_cache_thresh")} step={0.01} empty placeholder={s("auto")} />}</div>
    {/taylor/.test(p.step_cache) && <Num name="step_cache_alpha" label={s("step_cache_alpha")} step={0.05} empty placeholder="-0.15" />}
    {children}
  </Group>;
}
export function Guidance({ children }: { children?: React.ReactNode }) {
  const { s } = useS();
  return <Section title={s("adv")}>
    <Text name="guidance" label={s("guidance")} placeholder={s("guidance.e")} /><Text name="slg" label={s("slg")} placeholder={s("slg.e")} />
    <div className="sw-2"><Choice name="refiner_residency" options={["auto", "host"]} /><Choice name="metadata_mode" options={["embed", "sidecar", "none"]} /></div>
    {children}
  </Section>;
}
/** From second a to second b of the dialogue is kept. */
export function LockRange() {
  const { s } = useS();
  return <Field name="audio_lock" label={s("audio_lock")} tip={s("audio_lock.h")}><span className="sw-range"><Bare name="audio_lock_start" placeholder={s("from")} /> – <Bare name="audio_lock_end" placeholder={s("to")} /></span></Field>;
}
export const isOn = (v: unknown) => !["", "off", "none"].includes(String(v ?? "off"));
export const sizeBadges = (look: Look | null, p: Params, s: (k: string, v?: Vars) => string, names: (f: string, o: string[]) => Record<string, string>) => ({
  lu: look && (isOn(p.latent_upscaler) ? s("lu.path", { x: luName(String(p.latent_upscaler), s), a: look.first, b: look.size }) : s("lu.direct", { a: look.size })),
  up: isOn(p.upscaler) && look ? s("up.path", { x: names("upscaler", [p.upscaler])[p.upscaler], a: look.size, b: look.final }) : s("off"),
});

// ---- the second pass ---------------------------------------------------------------------------------------------
export const luName = (file: string, s: (k: string) => string) => (file === "same_size" ? s("lu.same") : /lms/i.test(file) ? "LMS v0.1" : /3d.?conv/i.test(file) ? "3D-Conv v1" : baseName(file));

/** Another model or other LoRAs for the refining pass: in the core that makes two renders of one. */
function OtherRefiner({ page }: { page: Parameters<typeof checkpointNames>[1] }) {
  const { p, set, models } = useForm(), { s } = useS();
  const names = loraNames(models?.lora ?? []), rows: LoraRow[] | null = p.latent_upscaler_loras ?? null, put = (list: LoraRow[] | null) => set({ latent_upscaler_loras: list });
  return <>
    <Model name="latent_upscaler_checkpoint" label={s("lu.model")} kind="checkpoint" names={(l) => checkpointNames(l, page)} empty={s("latent_upscaler_sampler.")} />
    <label className="chk"><input type="checkbox" checked={!!rows} onChange={(e) => put(e.target.checked ? [] : null)} /> {s("lu.loras")}</label>
    {rows && <Field name="latent_upscaler_loras" label="LoRA">{rows.map((r, i) => <LoraLine key={i} steps={[]} r={r} names={names} put={(x) => put(x ? rows.map((y, j) => (j === i ? { ...y, ...x } : y)) : rows.filter((_, j) => j !== i))} />)}
      <Pick value="" options={names.filter((n) => !rows.some((r) => r.file === n))} empty={s("loras.add")} onChange={(file) => file && put([...rows, { file, strength: 1, mode: "auto", enabled: true }])} /></Field>}
    {(p.latent_upscaler_checkpoint || rows) && <div className="hint sw-note">{s("lu.other.h")}</div>}
  </>;
}
export function Latent({ look, on, still }: { look: Look | null; on: boolean; still?: boolean }) {
  const { p, set, models } = useForm();
  const { s } = useS();
  const have = (models?.latent_upscaler ?? []).map((m) => m.name).filter((n) => !/refvsr/i.test(n)), v = String(p.latent_upscaler ?? "off"), same = v === "same_size";
  const mode = same ? "refine" : ["refine", "upscale_only"].includes(p.latent_upscaler_mode) ? p.latent_upscaler_mode : "split";
  const last = useRef(on ? v : "");
  if (on) last.current = v;
  const first = have.find((n) => /3d.?conv/i.test(n)) ?? have.find((n) => /lms/i.test(n)) ?? have[0] ?? "same_size";
  const text = (f: string) => (f === "same_size" ? s("latent_upscaler.same_size") : /3d.?conv/i.test(f) ? `${s("latent_upscaler.3d")} (${baseName(f)})` : /lms/i.test(f) ? `${s("latent_upscaler.lms")} (${baseName(f)})` : baseName(f));
  const options = ["same_size", ...have];
  const x = s(same ? "lu.re.same" : "lu.re.up"), by = Number(p.latent_upscaler_steps) || 0;
  return <>
    <Seg on={on} off={s("off")} yes={s("lu.on")} set={(yes) => set(yes ? { latent_upscaler: last.current || p._lu || first } : { latent_upscaler: "off", _lu: on ? v : p._lu })} />
    {on && <>
      <Sel name="latent_upscaler" label={s("latent_upscaler")} options={options} names={Object.fromEntries([...options, v].map((f) => [f, text(f)]))} />
      {!have.length && <><div className="hint sw-note">{s("latent_upscaler.none")}</div><Lacking ids={["latent_upscaler_3d_conv", "latent_upscaler_lms_v01"]} again={models} /></>}
      <div className="sw-2">
        <Field name="latent_upscaler_mode" label={s("latent_upscaler_mode")}><select value={mode} disabled={same} onChange={(e) => set({ latent_upscaler_mode: e.target.value })}>{["split", "refine", "upscale_only"].map((m) => <option key={m} value={m}>{s(`latent_upscaler_mode.${m}`)}</option>)}</select></Field>
        {!same && <Num name="latent_upscaler_ratio" label={s("latent_upscaler_ratio")} tip={s("latent_upscaler_ratio.h")} step={0.05} />}
      </div>
      <div className="hint sw-note">{s(`lu.h.${mode}`)}</div>
      {mode === "split" && <><AutoNum name="latent_upscaler_s2" tip={s("latent_upscaler_s2.h")} put={(n) => set({ latent_upscaler_s2: n, latent_upscaler_s1: 0 })} />
        {look && <div className="sw-said sw-line">{look.split ? s("lu.split", { a: look.first, b: look.size, n: look.split[0], m: look.split[1] }) : s("lu.split.need", { a: look.first, b: look.size })}</div>}</>}
      {mode === "refine" && <><div className="sw-2"><Num name="latent_upscaler_denoise" label={s("latent_upscaler_denoise")} step={0.05} /><AutoNum name="latent_upscaler_steps" tip={s("latent_upscaler_steps.h")} /></div>
        {look && <div className="sw-said sw-line">{by ? s("lu.re.set", { x, n: by }) : !still && (p.latent_upscaler_checkpoint || p.latent_upscaler_loras) ? s("lu.re.own") : s("lu.re.auto", { x, n: look.refine.steps, b: look.refine.base, d: Number(p.latent_upscaler_denoise ?? 0.45).toFixed(2) })}</div>}</>}
      {mode !== "upscale_only" && <Sel name="latent_upscaler_sampler" label={s("latent_upscaler_sampler")} tip={s("latent_upscaler_sampler.h")} options={["", ...SAMPLERS]} names={{ "": s("latent_upscaler_sampler.") }} />}
      {!still && mode === "refine" && <OtherRefiner page="video" />}
      {!still && mode === "split" && <div className="hint sw-note">{s("lu.other.split")}</div>}
      {!same && <Section title={s("lu.more")}><div className="sw-2">{mode === "split" && <Num name="latent_upscaler_split_sigma" label={s("latent_upscaler_split_sigma")} step={0.05} empty />}
        <Field name="latent_upscaler_size" label={s("latent_upscaler_size")}><input value={p.latent_upscaler_size ?? ""} placeholder="1280x720" onChange={(e) => set({ latent_upscaler_size: e.target.value.trim() })} /></Field></div></Section>}
    </>}
  </>;
}

// ---- the upscale after it ---------------------------------------------------------------------------------------------
export function Pixel({ on, chained }: { on: boolean; chained?: boolean }) {
  const { p, set, models } = useForm();
  const { s, names } = useS();
  const have = (models?.pixel_upscaler ?? []).map((m) => m.name), all = ENLARGERS, v = String(p.upscaler ?? "off"), relay = v.includes("relay");
  const last = useRef("");
  if (on) last.current = v;
  const scales = { "2": "2×", "4": "4×" }, scale = relay ? (v.includes("x4") ? "4" : "2") : String(Number(p.upscaler_scale) || 2);
  const number = (k: string) => (x: string) => set({ [k]: Number(x) } as Params);
  return <>
    <Seg on={on} off={s("off")} yes={s("up.on")} set={(yes) => set(yes ? { upscaler: last.current || p._up || have[0] || "relayvsr" } : { upscaler: "off", _up: on ? v : p._up })} />
    {on && <>
      {chained && <div className="hint sw-note">{s("up.chain")}</div>}
      <Sel name="upscaler" label={s("upscaler")} options={all} names={names("upscaler", [...all, v])} />
      <Lacking ids={UPSCALER_FILES[v] ?? []} again={models} />
      <div className="sw-2"><Field name="upscaler_scale" label={s("upscaler_scale")}><select value={scale} disabled={relay} onChange={(e) => number("upscaler_scale")(e.target.value)}>{Object.entries({ ...(scale in scales ? {} : { [scale]: `${scale}×` }), ...scales }).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Choice name="upscaler_quant" options={["int8", "bf16"]} /></div>
      <div className="sw-2">{relay ? <><Num name="upscaler_detail" label={s("upscaler_detail")} step={0.05} /><Num name="upscaler_interval" label={s("upscaler_interval")} /></>
        : <><Choice name="upscaler_color_fix" options={["lab", "wavelet", "adain", "off"]} /><Choice name="upscaler_tile" options={["0", "512", "768", "1024"]} onPick={number("upscaler_tile")} /></>}</div>
    </>}
  </>;
}
