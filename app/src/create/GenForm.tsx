// The video form. Fields, texts, groups and their order follow Tela WebUI's video page (sections 01 to 06).
import { useState } from "react";
import { useT, type Key } from "../i18n";
import { ClipEditor, CutButton, EditCut, SegTexts } from "./ClipEditor";
import { newClip, type Seg } from "./segments";
import { AiRow, Check, Field, FormCtx, GEN, Model, Num, PromptBox, Recipe, Refs, Section, Sel, SharedCut, Slot, TIERS, useForm, type FormApi } from "./ShotForm";
import { cardsOf, shortName } from "./material";
import { Explains, Materials } from "./MaterialBoxes";
import { PlaceViews, Staged } from "./PlaceViews";
import { baseName, dwdNames, editOf } from "./model";
import { Reframe } from "./Reframe";
import { fileKind, splitRef } from "./model";
import { usePlan, WindowCards, WindowLength, WindowSettings } from "./WindowForm";
import { framesFor } from "./windows";
import { Caches, Checkpoint, Choice, Control, Dials, Dims, Group, Guidance, isOn, Latent, LockRange, LoraList, Negative, Ns, Pixel, Precision, RefModField, RelayRows, SamplerRows, SeedRow, sizeBadges, Sparse, AutoNum, useLook, useS, type Look } from "./webform";

const MODES = ["standard", "multiref", "fl2va"];         // made from nothing or from references, not tied to a clip

function Models() {
  const { p } = useForm(), { s } = useS();
  return <>
    <Recipe /><Checkpoint /><Precision />
    <Model name="text_encoder" label={s("text_encoder")} kind="text_encoder" empty={s("auto")} />
    <Model name="plato_key" label={s("plato_key")} tip={s("plato_key.h")} kind="plato_key" empty={s("off")} />
    <LoraList />
    <Section title={s("more")} badge={p.dwd_adapter ? "DWD" : undefined}>
      <Model name="dwd_adapter" label={s("dwd_adapter")} kind="lora" names={dwdNames} empty={s("off")} />
      <div className="sw-2"><Choice name="vae_enc_quant" options={["auto", "int8", "fp16"]} /><Choice name="vae_dec_quant" options={["auto", "int8", "int8:bf16", "int4", "fp16"]} /></div>
    </Section>
    <Dials />
  </>;
}

/** What the shot is made from: the three boxes, or the clip that is edited or dubbed. */
function Material({ segs }: { segs: Seg[] }) {
  const { p, set, mode, missing, paintMask } = useForm(), { s } = useS();
  const file = (name: string, accept: ("image" | "video" | "audio")[], more?: React.ReactNode) =>
    <Slot label={s(name)} empty={s(`${name}.e`)} value={p[name] ?? ""} accept={accept} miss={missing.includes(name)} onSet={(v) => set({ [name]: v })}>{more}</Slot>;
  const { on: windows } = usePlan(), clip = !windows && (p.ref_items ?? []).some((x: string) => x && fileKind(splitRef(x).file) === "video");
  const refs = <><div className="slots"><Refs name="ref_items" label={s("refs")} add={s("refs.add")} accept={["image", "video", "audio"]} /></div>
    {clip && mode !== "inpaint" && mode !== "reframe" && <><div className="sw-2"><Choice name="ref_tokens" options={["full", "codec", "pcrg"]} />
      <Field name="ref_mask" label={s("ref_mask")}><span className="sw-mask"><Slot label="" empty={s("ref_mask.e")} value={p.ref_mask ?? ""} accept={["image", "video"]} onSet={(v) => set({ ref_mask: v })} /></span></Field></div>
      <div className="hint sw-note">{s("ref_clip.h")}</div></>}</>;
  return <>
    {GEN.includes(mode) && <Materials />}
    {mode === "inpaint" && <>
      <div className="sw-drops"><Slot label={s("canvas_path")} empty={s("canvas_path.e")} value={p.canvas_path ?? ""} accept={["image", "video"]} miss={missing.includes("canvas_path")} onSet={(v) => set({ canvas_path: v, ...(v !== p.canvas_path ? newClip(p) : {}) })}>
        {p.canvas_path && fileKind(p.canvas_path) === "video" && <EditCut file={p.canvas_path} segs={segs} cut={{ from: Number(p.guide_in) || 0, to: p.guide_out ?? null }} fields={(x) => ({ guide_in: x.from, guide_out: x.to })} />}</Slot>{file("mask_path", ["image", "video"], p.canvas_path && <button type="button" className="ghost tiny" onClick={paintMask}>{s("paint")}</button>)}</div>
      <Inpaint />{refs}
    </>}
    {mode === "reframe" && <><Reframe segs={segs} />{(p.rf_tool === "paint" && p.rf_act === "replace" || (p.ref_items ?? []).some(Boolean)) && refs}</>}
    {mode === "dub" && <div className="sw-drops one">{file("dub_video", ["video"])}</div>}
    {mode === "dub" && <><div className="slots"><Refs name="dub_voices" label={s("dub_voices")} add={s("dub_voices.e")} accept={["audio"]} /></div><Choice name="dub_out" options={["video", "wav", "flac", "mp3"]} /></>}
  </>;
}

export function Inpaint() {
  const { p } = useForm(), { s } = useS();
  return <><div className="row3"><Num name="denoise" label={s("denoise")} step={0.05} /><Num name="mask_grow" label={s("mask_grow")} /><Num name="mask_feather" label={s("mask_feather")} /></div>
    <div className="row2"><Choice name="diff_diffusion" options={["auto", "on", "off"]} /><span className="sw-checks"><Check name="mask_invert" label={s("mask_invert")} /><Check name="facefix" label={s("facefix")} /></span></div>
    {p.facefix && <Num name="facefix_mp" label={s("facefix_mp")} hint={s("facefix_mp.h")} step={0.1} empty placeholder={s("auto")} />}</>;
}

function Sound() {
  const t = useT(), { s } = useS();
  const { p, set, missing, keepSound, mode, sharedSound } = useForm(), [open, setOpen] = useState(false), scene = !String(p.audio_file ?? "").trim() && sharedSound;
  if (GEN.includes(mode)) {                                        // a recording is given in the sound box; here only what there is without one
    const lock = p.audio_mode === "custom_file" && !scene ? cardsOf(p).find((c) => c.file === p.audio_file) : undefined;
    return <><Choice name="audio_mode" options={["generate", ...(sharedSound || p.audio_mode === "custom_file" ? ["custom_file"] : []), "none"]} />
      {lock && <div className="hint sw-note">{t("mat.locked", { n: shortName(p, lock) })}</div>}{p.audio_mode === "custom_file" && !lock && !scene && <div className="hint warn sw-note">{t("mat.locked.none")}</div>}
      {p.audio_mode === "custom_file" && scene && <div className="hint shared-sound">♪ {t("f.shared.sound", { n: baseName(scene) })} <SharedCut file={scene} /></div>}</>;
  }
  return <>
    <Choice name="audio_mode" options={[...(mode === "inpaint" || mode === "reframe" ? ["auto"] : []), "generate", "forced", "custom_file", "none"]} />
    {p.audio_mode === "custom_file" && <><div className="sw-drops one"><Slot label={s("audio_file")} empty={s("audio_file.e")} value={p.audio_file ?? ""} accept={["audio"]} miss={missing.includes("audio_file")} onSet={(v) => set({ audio_file: v, audio_start: 0 })}>
        {p.audio_file && <CutButton from={Number(p.audio_start) || 0} to={(Number(p.audio_start) || 0) + (Number(p.seconds) || 5)} onClick={() => setOpen(true)} />}</Slot></div>
      {open && <ClipEditor file={p.audio_file} cut={{ from: Number(p.audio_start) || 0, to: null }} length={Number(p.seconds) || 5} onSave={(x) => set({ audio_start: x.from })} onClose={() => setOpen(false)} />}
      {scene ? <div className="hint shared-sound">♪ {t("f.shared.sound", { n: baseName(scene) })} <SharedCut file={scene} /></div> : <div className="row2"><Num name="audio_start" step={0.5} hint={t("f.audio_start.h")} />{keepSound ? <label className="field"><span className="field-l">&nbsp;</span><button onClick={keepSound}>{t("f.audio_follow")}</button></label> : <span />}</div>}</>}
  </>;
}

const SECONDS = [2.5, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120];
/** The length: one of the usual ones, or typed. */
function Length() {
  const { p, set } = useForm(), { s } = useS();
  const v = Number(p.seconds) || 5, n = framesFor(p.seconds);
  const [typed, setTyped] = useState(false);
  const own = typed || !SECONDS.includes(v);
  return <div className="row2">
    <Field name="seconds" label={s("seconds")}><select value={own ? "custom" : v} onChange={(e) => { setTyped(e.target.value === "custom"); if (e.target.value !== "custom") set({ seconds: Number(e.target.value) }); }}>
      {SECONDS.map((x) => <option key={x} value={x}>{x}s ({framesFor(x)}f)</option>)}<option value="custom">{s("seconds.custom")}</option></select></Field>
    {own ? <Num name="seconds" label={s("seconds.own")} step={0.5} hint={s("seconds.n", { n, s: (n / 24).toFixed(2) })} /> : <span />}
  </div>;
}

function Size({ look, film, plain }: { look: Look | null; film?: boolean; plain?: boolean }) {
  const { p, set, mode } = useForm(), { s, names } = useS(), { on } = usePlan();
  const lock = ["forced", "custom_file", ...(mode === "inpaint" || mode === "reframe" ? ["auto"] : [])].includes(p.audio_mode), follows = mode === "inpaint" && p.aspect === "auto";
  return <>
    <Group title={s(plain ? "g.size.plain" : "g.size")}>
      {mode !== "reframe" && <div className="row2">
        <Choice name="aspect" options={[...(mode === "extend" || mode === "inpaint" ? ["auto"] : []), "16:9", "21:9", "9:16", "4:3", "3:4", "1:1", "custom"]} onPick={(v) => set({ aspect: v, ...(v === "custom" && !p.size ? { size: look?.size ?? "1280x736" } : {}) })} />
        {p.aspect === "custom" ? <Dims base="1280x736" /> : follows ? <span /> : <Sel name="mp" label={s("mp")} options={TIERS} names={Object.fromEntries(TIERS.map((m) => [m, s(`mp.${m}`).startsWith("sw.") ? `${m} MP` : s(`mp.${m}`)]))} />}
      </div>}
      {!film && (on ? <WindowLength /> : <Length />)}
      <Sel name="_draft" label={s("draft")} options={["1", "0.75", "0.5", "0.35"]} names={{ "1": "100%", "0.75": "75%", "0.5": "50%", "0.35": "35%" }} />
      {!film && lock && <LockRange />}
    </Group>
    {!film && MODES.includes(mode) && <WindowSettings />}
    <Section title={s("enc")}>
      <div className="row3"><Num name="crf" label={s("crf")} /><Choice name="pix_fmt" options={["yuv420p", "yuv444p"]} /><Sel name="cuda_graph" label={s("cuda_graph")} options={["auto", "on", "off"]} names={names("cuda_graph", ["auto", "on", "off"])} /></div>
      <div className="sw-2"><Choice name="ref_vlm_drop" options={["auto", "off", "on"]} /><Num name="gpu_limit" label={s("gpu_limit")} step={5} empty /></div>
    </Section>
  </>;
}

/** How far the render goes before it shows itself; the version it makes can be gone on with. */
function StopAfter() {
  const { p, mode, joined } = useForm(), { s } = useS(), { on } = usePlan();
  if (!MODES.includes(mode)) return null;
  const why = joined.head || joined.tail ? "joined" : on ? "windows" : isOn(p.spectral) ? "spectral" : isOn(p.dwd_adapter) ? "dwd" : "";
  return <><AutoNum name="stop_after" tip={s("stop_after.h")} empty={s("stop_after.e")} />{Number(p.stop_after) > 0 && <div className="hint sw-note">{s(why ? `stop_after.${why}` : isOn(p.latent_upscaler) ? "stop_after.latent" : "stop_after.on", { n: p.stop_after })}</div>}</>;
}

function Sampling({ film }: { film?: boolean }) {
  const { s } = useS(), { p, mode, joined } = useForm(), { on } = usePlan();
  const why = joined.head || joined.tail ? "joined" : isOn(p.latent_upscaler) ? "latent" : Number(p.stop_after) > 0 ? "stop" : on ? "windows" : isOn(p.spectral) ? "spectral" : isOn(p.dwd_adapter) ? "dwd" : "";
  return <>
    <Group title={s("g.sampling")}><SamplerRows />{!film && <><SeedRow /><StopAfter /></>}</Group>
    {!film && MODES.includes(mode) && <RelayRows why={why} />}
    <Sparse topk />
    <Caches><Choice name="ref_cache" options={["off", "auto", "dna"]} /></Caches>
    <Guidance><ExtraArgs /></Guidance>
  </>;
}
export function ExtraArgs() {
  const { p, set } = useForm(), { s } = useS();
  return <Field name="extra_args" label={s("extra_args")}><input value={p.extra_args ?? ""} placeholder={s("extra_args.e")} onChange={(e) => set({ extra_args: e.target.value })} /></Field>;
}

/** `film`: what a whole film renders with; its shots bring prompt, material and length. `plain`: without what only fits a single shot. */
function Form({ film, plain }: { film?: boolean; plain?: boolean }) {
  const { project, p, extra, mode, joined } = useForm(), { s, names } = useS(), t = useT();
  const { on, plan } = usePlan(), windows = !film && on && plan.spans.length > 1;
  const look = useLook("/api/look", { project: project.id, video_submode: mode }), badge = sizeBadges(look, p, s, names), lu = isOn(p.latent_upscaler), up = isOn(p.upscaler);
  const segs = !film && (mode === "inpaint" || mode === "reframe") ? look?.segs ?? [] : [];
  const title = (k: string) => (film ? s(k).replace(/^\d+ /, "") : s(k));
  const size = look && `${mode === "extend" && p.aspect === "auto" ? s("aspect.auto") : look.size}${film ? "" : mode === "extend" ? ` · +${p.seconds}s` : ` · ${framesFor(p.seconds)}f${windows ? ` · ${s("win.count", { n: plan.spans.length })}` : ""}`}`;
  const after = <><Section title={title("s5")} open badge={badge.lu}><Latent look={look} on={lu} /></Section>
    <Section title={title("s6")} open badge={badge.up}><Pixel on={up} chained={up && lu} /></Section></>;
  if (plain) return <div className="sw"><div><Section title={title("s1")} open><Models /></Section>{after}</div>
    <div><Section title={s("s3.plain")} open badge={size}><Size look={look} film plain /></Section><Section title={title("s4")} open><Sampling film /></Section></div></div>;
  return <div className="sw">
    {extra}
    <Section title={title("s1")} open><Models /></Section>
    {!film && <Section title={s("s2")} open badge={mode === "reframe" ? t(`rf.tab.${editOf(p)}` as Key) : GEN.includes(mode) ? undefined : s(`mode.${mode}`)}>
      {(joined.head || joined.tail) && <div className="mode-line"><span className="badge big join">{t(joined.head && joined.tail ? "join.bridge" : joined.head ? "act.continue" : "act.before")}</span></div>}
      {!GEN.includes(mode) && <div className="hint sw-note">{s(mode === "reframe" ? `mode.${editOf(p)}.h` : `mode.${mode}.h`)}</div>}
      <Material segs={segs} /><RefModField />{!GEN.includes(mode) && <Control />}
      {segs.length > 1 ? <SegTexts segs={segs} name="prompt" empty={s("prompt.e")} /> : windows ? <><div className="field-l">{s("win.texts")}</div><WindowCards /></> : <Staged><PromptBox area={6} label={s("prompt")} placeholder={s(mode === "reframe" ? `prompt.${p.rf_tool === "paint" ? p.rf_act || "remove" : "outpaint"}.e` : "prompt.e")} long={mode === "dub" || mode === "inpaint" || mode === "reframe" ? undefined : Number(p.seconds) || 5} /></Staged>}{GEN.includes(mode) && <PlaceViews />}{GEN.includes(mode) && <Explains />}<AiRow parts={windows} /><Negative always /><Sound />
    </Section>}
    {!plain && <Section title={title("s3")} open badge={size}><Size look={look} film={film} />{film && <><RefModField /><Control /></>}</Section>}
    {!plain && <Section title={title("s4")} open><Sampling film={film} /></Section>}
    {!plain && after}
  </div>;
}

export const GenForm = () => <Ns.Provider value="vg"><Form /></Ns.Provider>;
export const RenderForm = ({ api, plain }: { api: FormApi; plain?: boolean }) => <FormCtx.Provider value={api}><Ns.Provider value="vg"><Form film plain={plain} /></Ns.Provider></FormCtx.Provider>;
