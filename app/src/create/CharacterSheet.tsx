// The character sheet page: one picture of a character from several sides. What can be chosen follows H3-Character-Sheet-Designer (MIT, ukr8b3g-cmyk); the figures come from the core.
import { useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import { ExtraArgs } from "./GenForm";
import type { Params } from "./model";
import { FormCtx, Model, Num, Section, Slot, useForm, type FormApi } from "./ShotForm";
import { Checkpoint, Choice, LoraList, Ns, Precision, SamplerRows, SeedRow, useS } from "./webform";
import { Modal, NumBox, Tabs } from "./ui";

type Shape = [number, "o" | "p", ...number[]];
export interface Figures { figures: Record<string, Shape[]>; wide: Record<string, number> }
export interface Column { id: string; x: number; w: number; base: number }
export interface Panel { id: string; rect: [number, number, number, number]; usual: number }
export interface Made { sheet: { guide: boolean }; prompt: string; width: number; height: number; columns: Column[]; panels: Panel[]; defaults: Record<string, string>; says: { id: string; text: string }[] }
export interface Sheet {
  moods: boolean; views: string[]; hand_state: string; clothing_type: string; footwear_state: string; style: string; part_prompts: Record<string, string>; view_prompts: Record<string, string>; widths: Record<string, number>;
  guide: boolean; refs: { file: string; role: string }[]; sizing: string; body_height: number; profile: string; width: number; height: number; person: string;
}
const BODIES = ["body_front", "body_left", "body_back"], FACES = ["face_front", "face_left", "face_right", "face_3q_left", "face_3q_right", "face_back"];
export const VIEWS = [...FACES, ...BODIES, "clothing_front", "clothing_back", "hands", "feet"];
export const MOODS = ["neutral", "joy", "surprise", "anger", "sadness", "confusion"].map((x) => `expression_${x}`);
export const PRESETS: Record<string, string[]> = {
  three: BODIES, four: ["face_front", ...BODIES], five: ["face_front", "face_left", ...BODIES], seven: ["face_front", "face_left", ...BODIES, "hands", "feet"],
  heads: FACES, clothes: ["clothing_front", "clothing_back"], all: VIEWS,
};
const ROLES = ["clothing", "clothing_front", "clothing_back", "head", "face", "hands", "footwear", "same_character"];
const STYLES = ["none", "photo", "anime", "semi_realistic_anime", "realistic_painting", "oil_painting", "watercolor", "gouache", "colored_pencil", "3d"];
const PARTS = ["head_hair", "face", "upper_clothing", "back_clothing", "lower_body", "hands", "footwear", "other"];
export const SHEET: Sheet = { moods: false, views: PRESETS.four, hand_state: "reference", clothing_type: "reference", footwear_state: "reference", style: "none", part_prompts: {}, view_prompts: {}, widths: {}, guide: false, refs: [],
  sizing: "auto", body_height: 1120, profile: "current", width: 2560, height: 1280, person: "" };
const same = (a: string[], b: string[]) => a.length === b.length && b.every((x) => a.includes(x));

function Drawn({ shapes }: { shapes: Shape[] }) {
  return <>{shapes.map(([tone, kind, ...n], i) => (kind === "o" ? <ellipse key={i} className={`fig${tone}`} cx={n[0]} cy={n[1]} rx={n[2]} ry={n[3]} /> : <polygon key={i} className={`fig${tone}`} points={n.join(" ")} />))}</>;
}
export const Figure = ({ of, view, style }: { of: Figures | null; view: string; style?: React.CSSProperties }) => <svg style={style} preserveAspectRatio={style ? "none" : undefined} viewBox={`0 0 ${of?.wide[view] ?? 100} 100`} aria-hidden>{of?.figures[view] && <Drawn shapes={of.figures[view]} />}</svg>;

/** The line right of column i moved to x (parts of the canvas): that column changes, all those further right share the rest as before. None gets below 40% of its usual width. */
export function moveCut(cols: Column[], i: number, x: number): Column[] {
  const rest = cols.slice(i + 1), sum = rest.reduce((n, c) => n + c.w, 0), room = 1 - cols[i].x;
  const least = Math.max(...rest.map((c) => (c.base * 0.4) / c.w));
  const w = Math.min(room - Math.min(1, least) * sum, Math.max(Math.min(cols[i].w, cols[i].base * 0.4), x - cols[i].x)), k = (room - w) / sum;
  let at = cols[i].x + w;
  return cols.map((c, j) => { if (j <= i) return j === i ? { ...c, w } : c; const y = { ...c, x: at, w: c.w * k }; at += y.w; return y; });
}
/** The views moved along with their columns. */
export function moveViews(panels: Panel[], from: Column[], to: Column[]): Panel[] {
  return panels.map((p) => { const i = Math.max(0, from.filter((c) => c.x <= p.rect[0] + 1e-6).length - 1), a = from[i], b = to[i], k = b.w / a.w; return { ...p, rect: [b.x + (p.rect[0] - a.x) * k, p.rect[1], p.rect[2] * k, p.rect[3]] }; });
}
export const widthsOf = (cols: Column[]) => (cols.some((c) => Math.abs(c.w - c.base) > 0.002) ? Object.fromEntries(cols.map((c) => [c.id, +(c.w / c.base).toFixed(4)])) : {});
/** A full figure as the layout picture has it: as tall as in its usual column, slimmer in a narrower one. */
function bodyBox(p: Panel, w: number, h: number, wide: number) {
  const pw = p.rect[2] * w, ph = p.rect[3] * h, fit = (x: number) => Math.min(ph * 0.86, (x * 0.94 * 100) / wide);
  const tall = Math.max(fit(pw), fit(p.usual * w)), across = ((tall * wide) / 100) * Math.min(1, p.rect[2] / p.usual);
  return { position: "absolute", padding: 0, height: `${(tall / ph) * 100}%`, width: `${(across / pw) * 100}%`, left: `${(1 - across / pw) * 50}%`, bottom: "3.5%" } as const;
}

/** A portrait given more room fills it down to the lower edge, the shoulders may run out at the sides. */
function headBox(p: Panel, w: number, h: number) {
  const pw = p.rect[2] * w, ph = p.rect[3] * h, side = Math.min(ph * 0.96, pw * 1.2);
  return { position: "absolute", padding: 0, height: `${(side / ph) * 100}%`, width: `${(side / pw) * 100}%`, left: `${(1 - side / pw) * 50}%`, bottom: 0 } as const;
}

/** Where each view goes on the picture. The lines between the columns can be dragged. */
export function SheetStage({ made, figures, onWidths }: { made: Made | null; figures: Figures | null; onWidths: (w: Record<string, number>) => void }) {
  const t = useT();
  const paper = useRef<HTMLDivElement>(null), [live, setLive] = useState<Column[] | null>(null), grab = useRef<number | null>(null);
  useEffect(() => { if (grab.current === null) setLive(null); }, [made]);
  if (!made?.width) return <div className="desk"><div className="empty">{t("sheet.need.views")}</div></div>;
  const { width: w, height: h } = made, cols = live ?? made.columns, panels = live ? moveViews(made.panels, made.columns, live) : made.panels;
  const x = (e: React.PointerEvent) => { const r = paper.current!.getBoundingClientRect(); return (e.clientX - r.left) / r.width; };
  const done = (c: Column[]) => { setLive(c); onWidths(widthsOf(c)); }, reset = () => onWidths({});
  const end = () => { if (grab.current === null) return; grab.current = null; if (live) done(live); };
  return <div className="sheet-stage">
    <div ref={paper} className="sheet-paper" style={{ aspectRatio: `${w} / ${h}`, maxWidth: `calc((100vh - 330px) * ${w / h})` }}>
      {panels.map((p) => <div key={p.id} className="sheet-spot" style={{ left: `${p.rect[0] * 100}%`, top: `${p.rect[1] * 100}%`, width: `${p.rect[2] * 100}%`, height: `${p.rect[3] * 100}%` }}>
        <Figure of={figures} view={p.id} style={BODIES.includes(p.id) ? bodyBox(p, w, h, figures?.wide[p.id] ?? 44) : FACES.includes(p.id) && p.rect[2] > p.usual * 1.02 ? headBox(p, w, h) : undefined} /><span>{t(`sheet.v.${p.id}` as Key)}</span></div>)}
      {cols.slice(0, -1).map((c, i) => <div key={c.id} className="sheet-cut" role="separator" aria-orientation="vertical" aria-label={t("sheet.cut")} aria-valuenow={Math.round((c.x + c.w) * 100)} tabIndex={0} title={t("sheet.cut.h")} style={{ left: `${(c.x + c.w) * 100}%` }}
        onPointerDown={(e) => { if (e.button) return; e.currentTarget.setPointerCapture(e.pointerId); grab.current = i; }}
        onPointerMove={(e) => { if (grab.current === i) setLive(moveCut(made.columns, i, x(e))); }} onPointerUp={end} onPointerCancel={end} onDoubleClick={reset}
        onKeyDown={(e) => { const d = e.key === "ArrowLeft" ? -0.01 : e.key === "ArrowRight" ? 0.01 : 0; if (d) { e.preventDefault(); e.stopPropagation(); done(moveCut(cols, i, c.x + c.w + d)); } }}><i>{live && grab.current !== null && `${Math.round(c.w * 100)}%`}</i></div>)}
    </div>
    <div className="dim">{w} × {h} · {(w * h / 1e6).toFixed(1)} MP{Object.keys(widthsOf(made.columns)).length > 0 && <> · <button type="button" className="ghost tiny" onClick={reset}>{t("sheet.cut.reset")}</button></>}</div>
    <details className="sheet-words"><summary>{t("sheet.words")}</summary><pre>{made.prompt}</pre></details>
  </div>;
}

/** The preset words of every view, to look at and to change, and what each view on the sheet ends up with. */
function Presets({ q, put, made, figures, onClose }: { q: Sheet; put: (x: Partial<Sheet>) => void; made: Made | null; figures: Figures | null; onClose: () => void }) {
  const t = useT();
  const list = q.moods ? MOODS : VIEWS, on = (v: string) => q.moods || q.views.includes(v), own = (v: string) => q.view_prompts[v] !== undefined;
  const [at, setAt] = useState(list.find(on) ?? list[0]);
  const base = made?.defaults[at] ?? "", drop = (which: string[]) => put({ view_prompts: Object.fromEntries(Object.entries(q.view_prompts).filter(([k]) => !which.includes(k))) });
  return <Modal wide title={t(q.moods ? "sheet.presets.moods" : "sheet.presets.views")} onClose={onClose}
    foot={<><button disabled={!list.some(own)} onClick={() => drop(list)}>{t("sheet.presets.resetAll")}</button><button className="primary" onClick={onClose}>{t("ui.close")}</button></>}>
    <div className="hint">{t(q.moods ? "sheet.presets.hm" : "sheet.presets.h")}</div>
    <div className="grp-t">{t(q.moods ? "sheet.presets.pickMood" : "sheet.presets.pick")}</div>
    <div className="sheet-pick" role="radiogroup">{list.map((v) => <button key={v} type="button" role="radio" aria-checked={v === at} className={v === at ? "on" : ""} onClick={() => setAt(v)}>
      <Figure of={figures} view={v} /><span>{t(`sheet.v.${v}` as Key)}{own(v) && <b>{t("sheet.presets.own")}</b>}{!on(v) && <i>{t("sheet.presets.off")}</i>}</span></button>)}</div>
    <textarea rows={4} spellCheck={false} aria-label={t(`sheet.v.${at}` as Key)} value={q.view_prompts[at] ?? base} onChange={(e) => (e.target.value === base ? drop([at]) : put({ view_prompts: { ...q.view_prompts, [at]: e.target.value } }))} />
    <div className="sheet-under"><span className="hint grow">{t(q.moods ? "sheet.presets.editMood" : "sheet.presets.edit")}</span><button type="button" disabled={!own(at)} onClick={() => drop([at])}>{t("sheet.presets.reset")}</button></div>
    <details className="sheet-words" open><summary>{t("sheet.presets.says")}</summary>
      <dl>{(made?.says ?? []).map((x) => <div key={x.id}><dt>{t(`sheet.v.${x.id}` as Key)}</dt><dd>{x.text || "—"}</dd></div>)}</dl></details>
  </Modal>;
}

function Form({ made, figures, ideogram, onTakeModel }: { made: Made | null; figures: Figures | null; ideogram: boolean; onTakeModel: () => void }) {
  const t = useT(), { s } = useS(), { p, set, missing } = useForm();
  const q = p.sheet as Sheet, put = (x: Partial<Sheet>) => set({ sheet: { ...q, ...x } });
  const [part, setPart] = useState("other"), [presets, setPresets] = useState(false);
  const changed = (q.moods ? MOODS : VIEWS).filter((v) => q.view_prompts[v] !== undefined).length;
  const pick = (name: "style" | "hand_state" | "clothing_type" | "footwear_state" | "profile", options: string[]) => <label className="field"><span className="field-l">{t(`sheet.${name}`)}</span>
    <span className="field-c"><select value={q[name]} onChange={(e) => put({ [name]: e.target.value })}>{options.map((o) => <option key={o} value={o}>{t(`sheet.${name}.${o}` as Key)}</option>)}</select></span></label>;
  const size = (name: "body_height" | "width" | "height", step: number) => <label className="field"><span className="field-l">{t(`sheet.${name}`)}</span><span className="field-c"><NumBox step={step} value={q[name]} onSet={(v) => put({ [name]: v })} /></span></label>;
  return <div className="sw">
    <Section title={t("sheet.s1")} open>
      <div className="sw-drops one"><Slot label={t("sheet.person")} empty={t("sheet.person.e")} value={q.person} accept={["image"]} miss={missing.includes("sheet_person")} onSet={(person) => put({ person })} /></div>
      <div className="hint sw-note">{t("sheet.person.h")}</div>
      <div className="grp-t">{t("sheet.refs")}</div>
      <div className="sw-drops">
        {q.refs.map((r, i) => <div key={i}><Slot label="" value={r.file} accept={["image"]} onSet={(file) => put({ refs: file ? q.refs.map((y, j) => (j === i ? { ...y, file } : y)) : q.refs.filter((_, j) => j !== i) })} />
          <select title={t("sheet.role")} value={r.role} onChange={(e) => put({ refs: q.refs.map((y, j) => (j === i ? { ...y, role: e.target.value } : y)) })}>{ROLES.map((x) => <option key={x} value={x}>{t(`sheet.role.${x}` as Key)}</option>)}</select></div>)}
        {q.refs.length < 7 && <Slot key={`new${q.refs.length}`} label="" empty={t("sheet.refs.add")} value="" accept={["image"]} onSet={(file) => file && put({ refs: [...q.refs, { file, role: "clothing" }] })} />}
      </div>
      <div className="hint sw-note">{t("sheet.refs.h")}</div>
    </Section>
    <Section title={t("sheet.s2")} open badge={q.moods ? undefined : t("sheet.count", { n: q.views.length })}>
      <div className="sw-head"><Tabs value={q.moods ? "moods" : "views"} onChange={(v) => put({ moods: v === "moods" })} items={[["views", t("sheet.views")], ["moods", t("sheet.moods")]]} /></div>
      {q.moods ? <div className="hint sw-note">{t("sheet.moods.h")}</div> : <>
        <div className="sheet-sets">{Object.entries(PRESETS).map(([k, v]) => <button key={k} type="button" className={`tiny ${same(q.views, v) ? "on" : ""}`} aria-pressed={same(q.views, v)} title={t(`sheet.set.${k}.h` as Key)} onClick={() => put({ views: v })}>{t(`sheet.set.${k}` as Key)}</button>)}</div>
        <div className={`sheet-views ${missing.includes("sheet_views") ? "miss" : ""}`}>{VIEWS.map((v) => { const on = q.views.includes(v); return <button key={v} type="button" className={on ? "on" : ""} aria-pressed={on}
          onClick={() => put({ views: on ? q.views.filter((x) => x !== v) : VIEWS.filter((x) => x === v || q.views.includes(x)) })}><Figure of={figures} view={v} /><span>{t(`sheet.v.${v}` as Key)}</span></button>; })}</div>
      </>}
    </Section>
    <Section title={t("sheet.s3")} open>
      {pick("style", STYLES)}
      {!q.moods && !same(q.views, FACES) && <div className="row3">{pick("clothing_type", ["reference", "pants", "skirt_robe", "short_skirt"])}{pick("hand_state", ["reference", "bare", "gloved"])}{pick("footwear_state", ["reference", "shod", "unshod"])}</div>}
      {!q.moods && <label className="field"><span className="field-l">{t("sheet.part")}</span><select value={part} onChange={(e) => setPart(e.target.value)}>{PARTS.map((x) => <option key={x} value={x}>{q.part_prompts[x]?.trim() ? "● " : ""}{t(`sheet.part.${x}` as Key)}</option>)}</select>
        <textarea style={{ marginTop: 6 }} rows={2} value={q.part_prompts[part] ?? ""} placeholder={t("sheet.part.e")} onChange={(e) => put({ part_prompts: { ...q.part_prompts, [part]: e.target.value } })} /></label>}
      {!q.moods && <div className="hint sw-note">{t("sheet.part.h")}</div>}
      <button type="button" className="sheet-presets" onClick={() => setPresets(true)}>{t("sheet.presets")}{changed > 0 && <span className="sec-badge">{t("sheet.presets.n", { n: changed })}</span>}</button>
      {presets && <Presets q={q} put={put} made={made} figures={figures} onClose={() => setPresets(false)} />}
    </Section>
    <Section title={t("sheet.s4")} open badge={made?.width ? `${made.width}×${made.height}` : undefined}>
      <div className="sw-head"><Tabs value={q.sizing} onChange={(sizing) => put({ sizing, ...(sizing === "manual" && made?.width ? { width: made.width, height: made.height } : {}) })} items={[["auto", t("sheet.auto")], ["manual", t("sheet.manual")]]} /></div>
      <div className="row2">{q.sizing === "manual" ? <>{size("width", 32)}{size("height", 32)}</> : <>{pick("profile", ["current", "high", "max_8mp", "max_16mp"])}{size("body_height", 32)}</>}</div>
      <div className="hint sw-note">{t(q.sizing === "manual" ? "sheet.manual.h" : "sheet.auto.h")}</div>
      <label className="chk"><input type="checkbox" checked={q.guide} onChange={(e) => put({ guide: e.target.checked })} /> {t("sheet.guide")}</label>
      <div className="hint">{t(made?.sheet.guide && !q.guide ? "sheet.guide.auto" : "sheet.guide.h")}</div>
    </Section>
    <Section title={t("sheet.s5")} open badge={ideogram ? "Ideogram" : undefined}>
      <div className="ai-row"><button type="button" className="ghost tiny" title={t("sheet.takeModel.h")} onClick={onTakeModel}>{t("sheet.takeModel")}</button></div>
      <Checkpoint page="image" />
      <div className="hint sw-note">{t("sheet.model.h")}</div>
      <LoraList ideogram={ideogram} />
      {ideogram ? <Num name="steps" label={s("steps")} /> : <SamplerRows />}
      <SeedRow />
      <Section title={s("adv")}>
        {!ideogram && <Model name="image_vae" label={s("image_vae")} kind="vae" empty={s("auto")} only={(n) => /image/i.test(n) && !/qwen/i.test(n)} extra={["off"]} />}
        <Model name={ideogram ? "text_encoder_8b" : "text_encoder"} label={s("text_encoder")} kind="text_encoder" empty={s("auto")} />
        {ideogram ? <Choice name="dit_quant" options={["auto", "int8", "bf16"]} /> : <Precision />}
        <Num name="gpu_limit" label={s("gpu_limit")} step={5} empty />
        <ExtraArgs />
      </Section>
    </Section>
  </div>;
}

export function SheetForm({ api, ...x }: { api: FormApi } & Parameters<typeof Form>[0]) {
  return <FormCtx.Provider value={api}><Ns.Provider value="im"><Form {...x} /></Ns.Provider></FormCtx.Provider>;
}
export const sheetOf = (a: { params?: Params } | null | undefined): Sheet | null => (a?.params?.sheet as Sheet | undefined) ?? null;
