import { useT, type Key } from "../i18n";
import { ratioOf } from "./frames";
import { fileKind } from "./model";
import { ExtraArgs, Inpaint } from "./GenForm";
import { AiRow, Field, FormCtx, Model, Num, PromptBox, Recipe, Refs, Section, Sel, Slot, useForm, type FormApi } from "./ShotForm";
import { Caches, Checkpoint, Choice, Dials, Dims, Guidance, isOn, Latent, LoraList, Negative, Ns, Pixel, Precision, RefModField, SamplerRows, SeedRow, sizeBadges, Sparse, useLook, useS } from "./webform";
import type { LayoutBox } from "./Stage";
import { NumBox, Tabs } from "./ui";

export const TOOLS = ["standard", "inpaint", "outpaint", "box", "layout"] as const;
const ASPECTS = ["9:16", "3:4", "4:3", "16:9", "21:9", "1:1", "source", "custom"];
const TIERS = ["1mp", "2mp", "4mp", "6mp", "8mp", "16mp"];
export const isIdeogram = (p: { checkpoint?: string }) => /ideogram/i.test(p.checkpoint ?? "");
export const toolOf = (p: { image_submode?: string }) => (TOOLS as readonly string[]).includes(p.image_submode ?? "") ? p.image_submode! : "standard";

export interface SongCover { film: boolean; name: string; cover: string; use: (() => void) | null; drop: () => void }

function Form({ sizes, looking, sel, onSel, song }: { song: SongCover | null; sizes: Record<string, Record<string, string>>; looking: string; sel: number; onSel: (i: number) => void }) {
  const t = useT(), { s, names } = useS();
  const { p, set, missing, project } = useForm();
  const look = useLook("/api/look", { image: true, project: project.id });
  const tool = toolOf(p), ideo = isIdeogram(p), up = isOn(p.upscaler), lu = !ideo && isOn(p.latent_upscaler), badge = sizeBadges(look, p, s, names);
  const here = looking && fileKind(looking) === "image" ? looking : "";
  /** One slot that takes the picture a tool works on. */
  const source = (label: string, value: string, put: (f: string) => void, miss: boolean, more?: React.ReactNode) => <>
    <div className={`sw-drops ${more ? "" : "one"}`}><Slot label={label} empty={s("canvas_path.e")} value={value} accept={["image"]} miss={miss} onSet={put} />{more}</div>
    {!value && here && <button className="ghost tiny" style={{ margin: "-6px 0 10px" }} onClick={() => put(here)}>{t("img.useShown")}</button>}
  </>;
  const outline = p.box_edit?.way === "outline";
  const boxes: LayoutBox[] = p.layout_boxes ?? [];
  const size = p.aspect === "custom" ? p.size : sizes[p.megapixels]?.[p.aspect];
  const locked = ideo && (tool === "inpaint" || ((p.ref_images ?? []).some(Boolean) && p.snapback !== "off"));      // an Ideogram edit keeps the size of its picture
  const kept = (p.aspect === "source" && (p.source_mp ?? "source") === "source") || locked, scaled = p.aspect === "source" && !kept, sized = !["outpaint", "box"].includes(tool);
  const encoder = ideo ? "text_encoder_8b" : "text_encoder";
  return <div className="sw">
    {song && <div className="cover-for"><span className="clip1" title={song.name}>{song.film ? "▶" : "♪"} {t("cover.for", { n: song.name })}</span>
      {song.use && <button className="tiny" disabled={looking === song.cover} onClick={song.use}>{t(looking === song.cover ? "cover.isSet" : "cover.useShown")}</button>}
      <button className="ghost tiny" title={t("cover.stop")} onClick={song.drop}>×</button></div>}
    <Section title={s("s1")} open badge={ideo ? "Ideogram" : undefined}>
      <Recipe /><Checkpoint page="image" />
      {ideo && tool !== "outpaint" && <Choice name="snapback" tip={s("snapback.h")} options={["auto", "on", "off"]} />}
      {!ideo && <Model name="image_vae" label={s("image_vae")} kind="vae" empty={s("auto")} only={(n) => /image/i.test(n) && !/qwen/i.test(n)} extra={["off"]} />}
      <Model name={encoder} label={s("text_encoder")} kind="text_encoder" empty={s("auto")} />
      {!ideo && <Model name="plato_key" label={s("plato_key")} tip={s("plato_key.h")} kind="plato_key" empty={s("off")} />}
      <LoraList ideogram={ideo} />
      {ideo ? <Choice name="dit_quant" options={["auto", "int8", "bf16"]} /> : <><Precision /><Dials /></>}
    </Section>
    <Section title={s("s2")} open badge={t(`img.${tool}` as Key)}>
      <div className="sw-head"><Tabs value={tool} onChange={(v) => set({ image_submode: v })} items={TOOLS.map((x) => [x, t(`img.${x}` as Key)] as [string, string])} /></div>
      {!["standard", "inpaint"].includes(tool) && !ideo && <div className="hint sw-note">{t("img.needIdeogram")}</div>}
      {tool === "inpaint" && <>
        {source(s("canvas_path"), p.canvas_path ?? "", (v) => set({ canvas_path: v, mask_path: "" }), missing.includes("canvas_path"), p.canvas_path && <Slot label={s("mask_path")} empty={s("mask_path.e")} value={p.mask_path ?? ""} accept={["image"]} miss={missing.includes("mask_path")} onSet={(v) => set({ mask_path: v })} />)}
        <Inpaint />
      </>}
      {tool === "outpaint" && <>
        {source(t("img.picture"), p.outpaint?.src ?? "", (src) => set({ outpaint: src ? { src, megapixels: p.outpaint?.megapixels ?? 1.4, strength: p.outpaint?.strength ?? 0.5 } : null }), missing.includes("outpaint"))}
        <div className="row2"><Part of="outpaint" name="strength" label={t("img.outStrength")} step={0.05} base={0.5} /><Part of="outpaint" name="megapixels" label={t("img.workSize")} step={0.1} base={1.4} /></div>
        <div className="hint sw-note">{t("img.outHelp")}</div>
      </>}
      {tool === "box" && <>
        <div className="sw-ways img-ways">{([false, true] as const).map((o) => <button key={String(o)} type="button" className={outline === o ? "on" : ""} aria-pressed={outline === o} onClick={() => outline !== o && set({ box_edit: { ...p.box_edit, way: o ? "outline" : undefined, context: undefined } })}><b>{t(o ? "img.way.outline" : "img.way.box")}</b><span>{t(o ? "img.way.outline.h" : "img.way.box.h")}</span></button>)}</div>
        {source(t("img.picture"), p.box_edit?.src ?? "", (src) => set({ box_edit: { ...p.box_edit, src: src || undefined, box: undefined, mask: undefined } }), missing.includes("box_edit"),
          outline && p.box_edit?.src && <Slot label={s("mask_path")} empty={s("mask_path.e")} value={p.box_edit?.mask ?? ""} accept={["image"]} miss={missing.includes("box_edit")} onSet={(v) => set({ box_edit: { ...p.box_edit, mask: v || undefined } })} />)}
        <div className="row2"><Part of="box_edit" name="context" label={t("img.context")} step={0.1} base={outline ? 1.5 : 1.3} /><Part of="box_edit" name="megapixels" label={t("img.workSize")} step={0.1} base={2} /></div>
        {outline && <Part of="box_edit" name="feather" label={t("img.partFeather")} step={2} base={16} />}
        <div className="hint sw-note">{t(outline ? "img.outlineHelp" : "img.boxHelp")}{!outline && p.box_edit?.box && <> <button type="button" className="ghost tiny" onClick={() => set({ box_edit: { ...p.box_edit, box: undefined } })}>{t("img.boxClear")}</button></>}</div>
      </>}
      {tool === "layout" && <>
        <div className="hint sw-note">{t("img.layoutHelp")}{boxes.length > 0 && <> <button type="button" className="ghost tiny" onClick={() => set({ layout_boxes: [] })}>{t("img.boxesClear")}</button></>}</div>
        {boxes.map((b, i) => <div key={i} className={`boxrow ${i === sel ? "on" : ""}`} onClick={() => onSel(i)}>
          <b>{i + 1}</b>
          <input placeholder={t("img.boxText")} value={b.text} onChange={(e) => set({ layout_boxes: boxes.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
          <input placeholder={t("img.boxDesc")} value={b.desc} onChange={(e) => set({ layout_boxes: boxes.map((x, j) => (j === i ? { ...x, desc: e.target.value } : x)) })} />
          <button className="ghost tiny" onClick={(e) => { e.stopPropagation(); set({ layout_boxes: boxes.filter((_, j) => j !== i) }); }}>×</button>
        </div>)}
      </>}
      <PromptBox area={6} label={s("prompt")} placeholder={ideo ? t("img.prompt.ideo") : s("prompt.e")} />
      <AiRow still />
      {tool !== "outpaint" && <div className="slots"><Refs name="ref_images" label={s("refs")} add={s("refs.add")} accept={["image"]} /></div>}
      {!ideo && <RefModField />}
    </Section>
    <Section title={s("s3")} open badge={kept ? t("img.sizeKept") : !sized ? undefined : scaled ? look?.size || t("img.noSource") : size}>
      {sized && !locked && <div className="row2">
        <Choice name="aspect" options={ASPECTS} onPick={(v) => set({ aspect: v, ...(v === "custom" && !p.size ? { size: size || "1536x2720" } : {}) })} />
        {p.aspect === "custom" ? <Dims base="1536x2720" max={6144} /> : p.aspect === "source" ? <Sel name="source_mp" label={s("megapixels")} options={["source", ...TIERS]} names={{ source: s("aspect.source"), ...names("megapixels", TIERS) }} /> : <Choice name="megapixels" options={TIERS} />}</div>}
      {ideo ? <Num name="steps" label={s("steps")} /> : <><SamplerRows /><Negative /></>}
      <SeedRow />
      <Choice name="color_match" options={["off", "reinhard"]} />
      {!ideo && <><Sparse still /><Caches><div className="sw-2"><Choice name="ref_cache" options={["off", "auto", "dna"]} /><Choice name="ref_vlm_drop" options={["auto", "off", "on"]} /></div></Caches></>}
      {ideo ? <Section title={s("adv")}><Choice name="metadata_mode" options={["embed", "sidecar", "none"]} /><Num name="gpu_limit" label={s("gpu_limit")} step={5} empty /></Section>
        : <Guidance><div className="sw-2"><Sel name="cuda_graph" label={s("cuda_graph")} options={["auto", "on", "off"]} names={names("cuda_graph", ["auto", "on", "off"])} /><Num name="gpu_limit" label={s("gpu_limit")} step={5} empty /></div></Guidance>}
      <ExtraArgs />
    </Section>
    <Section title={s("s4")} open badge={ideo ? undefined : badge.up}><Pixel on={up} chained={up && lu} /></Section>
    {!ideo && <Section title={s("s5")} badge={badge.lu}><Latent still look={look} on={lu} /></Section>}
  </div>;
}

/** A number inside a tool's own settings. */
function Part({ of, name, label, step, base }: { of: "outpaint" | "box_edit"; name: string; label: string; step: number; base: number }) {
  const { p, set } = useForm();
  return <Field name={`${of}.${name}`} label={label}><NumBox step={step} value={p[of]?.[name] ?? base} disabled={!p[of]} onSet={(v) => set({ [of]: { ...p[of], [name]: v } })} /></Field>;
}

export function ImageForm({ api, ...x }: { api: FormApi } & Parameters<typeof Form>[0]) {
  return <FormCtx.Provider value={api}><Ns.Provider value="im"><Form {...x} /></Ns.Provider></FormCtx.Provider>;
}
export const paperRatio = (p: { aspect?: string; size?: string }) => ratioOf(p.aspect ?? "1:1", p.size ?? "");
