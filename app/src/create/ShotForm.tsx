import { createPortal } from "react-dom";
import { createContext, useContext, useRef, useState } from "react";
import { LangContext, useT, type Key } from "../i18n";
import { GuideDialog } from "./Dialogs";
import { spoken, talk, typeInto, withDialogue } from "./prompts";
import { pickSavePath } from "../lib/files";
import type { Core, Job, ModelFile, ModelIndex } from "../lib/api";
import { baseName, DRAG, editOf, EDITS, type Edit, fileKind, isSwap, joinRef, KINDS, kindOf, namedIn, toKind, type Kind, refTagOf, retag, settingsOf, splitRef, type Character, type DragItem, type Params, type Project, type RecipeRow } from "./model";
import { knotsFor } from "./schedules";
import { cardsOf, saidOf } from "./material";
import { AUTO_NAMES } from "../i18n/llm";
import { SwapForm } from "./SwapForm";
import { Absent, isAbsent } from "./absent";
import { GenForm } from "./GenForm";
import { Staged } from "./PlaceViews";
import { bringsOf, coverOf } from "./places";
import { useS } from "./webform";
import { ClipEditor, CutButton } from "./ClipEditor";
import { Look, useFileMenu } from "./preview";
import { Modal, Pick, Tabs, Thumb } from "./ui";

export interface FormApi {
  core: Core; project: Project; models: ModelIndex | null; recipes: RecipeRow[];
  p: Params; set: (patch: Params) => void; missing: string[];
  pick: (kind: "image" | "video" | "audio" | "media") => Promise<string>;          // imports the file, returns the project's path
  drop: (files: File[]) => Promise<string>;
  pickAll?: (kind: "image" | "video" | "audio" | "media") => Promise<string[]>;
  shared: string[];                                                 // the scene's references, numbered before the shot's own
  sharedParts?: Record<string, [number, number | null]>; sharedSound?: string;          // which seconds of them this shot uses; the scene's sound, when it drives the shot
  words?: () => void;                                               // shows the prompt as it is sent
  extra?: React.ReactNode; mode: string; joined: { head: boolean; tail: boolean; held?: [number, number] }; keepSound?: () => void;
  before?: { n: number; use: () => void };                          // the shot before has references, this one has none: takes them over
  own: (key: string) => boolean | null; follow: (key: string) => void;  // a setting shared by the scene: null = not shared, true = changed here
  writing: boolean; write: () => void; library: () => void; keepPrompt: () => void; frame?: () => string | Promise<string>; swap?: SwapTools;
  still?: { size: string; tag: (n: number) => string };             // a picture form: what a reference without a size gets ("" = sizes do not apply), and how the prompt names picture n
  motion?: { jobs: Job[]; job: (kind: string) => string; go: (body: Params) => void };      // makes the video a swap takes its movement from
  face?: (src?: string) => void;                                         // opens the face motion window
  shown?: string;                                                        // the version on screen, taken as the canvas when the shot is to be repainted
  reframe?: { look: () => void; first: () => void; paint: (i: number | null) => void; busy: boolean };      // the rough cut, the finished first moment, and the painted parts
  paintMask: () => void; saveRecipe: () => void; renameRecipe: (name: string) => void; importWorkflow: (() => void) | null; deleteRecipe: (name: string) => void;
  places?: { stage: (c: Character) => void; edit: (c: Character) => void; staged?: { place: string; /** filmed in the 3D set itself */ fine: boolean } };      // the places the prompt names: to the stage, and their window
  setRecipes?: (rows: RecipeRow[]) => void; say?: (text: string, bad?: boolean) => void;
}
/** What only the swap form can do. */
export interface SwapTools {
  wear: () => void; watch: () => void; polish: () => void; template: () => void; cuts: () => void;
  describe: (what: "role" | "target") => void; people: () => void; paint: (frame: number) => void; still: string; put: (what: "role_image" | "guide_video", file: string) => void;      // put: also describes it when that is wanted
  newRefmod: () => void; openModels: () => void;
}
/** The ways a shot is generated, whatever its material is. */
export const GEN = ["standard", "multiref", "fl2va", "extend"];
export const FormCtx = createContext<FormApi>(null as unknown as FormApi);
export const useForm = () => useContext(FormCtx);
/** Lets slots work outside the shot form (the scene's shared settings). */
export const SlotScope = ({ api, children }: { api: Pick<FormApi, "core" | "project" | "pick" | "drop">; children: React.ReactNode }) => <FormCtx.Provider value={api as FormApi}>{children}</FormCtx.Provider>;

export const SAMPLERS = ["lcm", "euler", "piflow", "euler_ancestral", "res_2s", "res_multistep", "dpmpp_2m", "dpmpp_2m_sde", "er_sde", "dpmpp_3m_sde", "unipc"];
export const TIERS = ["0.1", "0.38", "0.4", "0.5", "0.57", "0.7", "0.98", "1.5", "2.0"];
const ASPECTS = ["16:9", "21:9", "9:16", "4:3", "3:4", "1:1", "custom"];

// ---- fields -------------------------------------------------------------------------------------
export function Field({ name, children, hint, label, tip }: { name: string; children: React.ReactNode; hint?: string; label?: React.ReactNode; tip?: string }) {
  const t = useT();
  const { p, set, recipes, missing, own, follow } = useForm();
  const mine = own(name);
  const base = recipes.find((r) => r.name === p._recipe)?.fields;
  const changed = base && name in base && JSON.stringify(base[name]) !== JSON.stringify(p[name]);
  return (
    <div className={`field ${missing.includes(name) ? "miss" : ""}`} title={tip}>
      <span className="field-l">{label ?? t(`f.${name}` as Key)}{changed && <button type="button" className="changed" style={{ padding: 0, border: 0 }} title={t("recipe.changed")} onClick={() => set({ [name]: base[name] })} />}{mine && <button type="button" className="ghost tiny scope" title={t("scene.backHelp")} aria-label={t("scene.back")} onClick={() => follow(name)}>↺</button>}</span>
      <span className="field-c">{children}</span>
      {hint && <span className="field-h">{hint}</span>}
    </div>
  );
}

/** Number box. Empty is allowed (null) when `empty` is set: "not passed". */
export function Num({ name, step = 1, empty, hint, label, tip, placeholder }: { name: string; step?: number; empty?: boolean; hint?: string; label?: string; tip?: string; placeholder?: string }) {
  const { p, set } = useForm();
  const [text, setText] = useState<string | null>(null);          // what is being typed, e.g. "0." or "-"
  const value = p[name];
  return (
    <Field name={name} hint={hint} label={label} tip={tip}>
      <input inputMode="decimal" placeholder={placeholder} value={text ?? (value ?? "")} onFocus={() => setText(value === null || value === undefined ? "" : String(value))} onBlur={() => setText(null)}
        onKeyDown={(e) => {
          if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
          e.preventDefault();
          const v = Number((Number(value ?? 0) + (e.key === "ArrowUp" ? step : -step)).toFixed(4));
          setText(String(v)); set({ [name]: v });
        }}
        onChange={(e) => {
          setText(e.target.value);
          const s = e.target.value.trim();
          if (!s) { if (empty) set({ [name]: null }); } else if (Number.isFinite(Number(s))) set({ [name]: Number(s) });
        }} />
    </Field>
  );
}

export function Text({ name, area, hint, label, placeholder }: { name: string; area?: number; hint?: string; label?: string; placeholder?: string }) {
  const { p, set } = useForm();
  const props = { value: p[name] ?? "", placeholder, onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set({ [name]: e.target.value }) };
  return <Field name={name} hint={hint} label={label}>{area ? <textarea rows={area} {...props} /> : <input {...props} />}</Field>;
}

const OPT = new Set(["auto", "off", "on", "none", "default", "custom", "split", "refine", "upscale_only", "same_size", "generate", "forced", "custom_file", "ref2va",
  "viggle_swap", "viggle_edit", "realistic", "cartoon_3d", "anime", "concise", "h3_6section", "head_only", "full_body", "preview_5s", "full", "same", "branch", "fold", "ref", "sidecar", "host"]);

export function Sel({ name, options, names, hint, label, tip, off, onPick }: { name: string; options: string[]; names?: Record<string, string>; hint?: string; label?: string; tip?: string; off?: boolean; onPick?: (v: string) => void }) {
  const t = useT();
  const { p, set } = useForm();
  const v = String(p[name] ?? "");
  const all = v && !options.includes(v) ? [v, ...options] : options;        // a value from elsewhere stays selectable
  return (
    <Field name={name} hint={hint} label={label} tip={tip}>
      <select value={v} disabled={off} onChange={(e) => (onPick ? onPick(e.target.value) : set({ [name]: e.target.value }))}>
        {all.map((o) => <option key={o} value={o}>{names?.[o] ?? (OPT.has(o) ? t(`opt.${o}` as Key) : o)}</option>)}
      </select>
    </Field>
  );
}

/** What the prompt can name: the scene's material, then the shot's own, each with its tag. */
function tagged(api: FormApi): { tag: string; file: string; shared: boolean }[] {
  const { p, mode, shared, still } = api, list = (x: unknown) => ((x ?? []) as string[]).filter(Boolean);
  if (still) return still.size === "" ? [] : list(p.ref_images).map((f, i) => ({ tag: still.tag(i + 1), file: f, shared: false }));
  const own = mode === "dub" ? list(p.dub_voices) : list(p.ref_items), before = mode === "dub" ? [] : shared, name = (f: string) => saidOf(p, splitRef(f).file).name;
  const more = GEN.includes(mode) ? cardsOf(p).filter((c) => ["first", "last", "key"].includes(c.role) && name(c.file)).map((c) => ({ tag: `@${name(c.file)}`, file: c.file, shared: false })) : [];
  return [...before.map((f, i) => ({ tag: refTagOf(before, i), file: f, shared: true })), ...own.map((f, i) => ({ tag: mode !== "dub" && name(f) ? `@${name(f)}` : refTagOf(own, i, before), file: f, shared: false })), ...more];
}
/** Tags in the text that no material goes with. Frames, characters and the sound of a video are numbered too, so only what is past all of them counts. */
function loose(api: FormApi, text: string): string[] {
  const { p, project } = api;
  if (api.still || ![...GEN, "inpaint"].includes(api.mode)) return [];
  const kinds = [...api.shared, ...((p.ref_items ?? []) as string[]).filter(Boolean)].map((x) => fileKind(splitRef(x).file)), n = (k: string) => kinds.filter((x) => x === k).length;
  const cast = namedIn(text, project.characters), has = (k: string) => (String(p[k] ?? "").trim() ? 1 : 0);
  const room: Record<string, number> = { Picture: n("image") + has("ref_image") + has("first_frame") + has("last_frame") + (p.mid_frames ?? []).length + cast.reduce((a, c) => a + bringsOf(project, c, p), 0),
    Video: n("video") + (p.face_motion?.mesh ? 1 : 0) + has("canvas_path"), Audio: n("audio") + n("video") + has("audio_file") + has("canvas_path") + cast.filter((c) => c.voice).length };
  const names = new Set([...Object.values((p.material ?? {}) as Record<string, { name?: string }>), ...(project.characters ?? [])].map((x) => `@${x.name}`));       // a name the program gave to a file that is gone since
  return [...new Set([...[...text.matchAll(/<(Picture|Video|Audio) (\d+)>/g)].filter((m) => Number(m[2]) > room[m[1]]), ...[...text.matchAll(new RegExp(`@(?:${AUTO_NAMES})\\d+`, "g"))].filter((m) => !names.has(m[0]))].map((m) => m[0]))];
}

/** The prompt. "@" offers the material and the project's characters. */
/** long: how many seconds the shot has for speaking. */
export function PromptBox({ area, label, placeholder, long }: { area: number; label?: string; placeholder?: string; long?: number }) {
  const api = useForm(), { p, set, project, core } = api, t = useT();
  const ref = useRef<HTMLTextAreaElement>(null);
  const back = useRef<HTMLSpanElement>(null);
  const [at, setAt] = useState<{ from: number; to: number; i: number } | null>(null);
  const text = String(p.prompt ?? "");
  const typed = at ? text.slice(at.from + 1, at.to).toLowerCase() : "";
  const hits = at ? [...tagged(api).filter((x) => `${x.tag} ${baseName(splitRef(x.file).file)}`.toLowerCase().includes(typed)).map((x) => ({ key: x.tag, text: x.tag, label: x.tag, file: splitRef(x.file).file, desc: `${x.shared ? `${t("f.shared")} · ` : ""}${baseName(splitRef(x.file).file)}` })),
    ...(project.characters ?? []).filter((c) => c.name.toLowerCase().includes(typed)).map((c) => ({ key: c.id, text: `@${c.name}`, label: `@${c.name}`, file: coverOf(project, c), desc: c.desc }))] : [];
  const lost = loose(api, text);
  const see = (el: HTMLTextAreaElement) => {
    const to = el.selectionStart, m = /[@＠]([^@＠\s，。,.;；：:、]*)$/.exec(el.value.slice(0, to));
    setAt(m ? { from: to - m[0].length, to, i: 0 } : null);
  };
  const take = (name: string) => {
    if (!at) return;
    const end = at.from + name.length;
    const piece = `${name}${/^[A-Za-z0-9_]/.test(text.slice(at.to)) ? " " : ""}`;
    if (!ref.current || !typeInto(ref.current, at.from, at.to, piece, end)) set({ prompt: `${text.slice(0, at.from)}${piece}${text.slice(at.to)}` });
    setAt(null);
  };
  return <Field name="prompt" label={label}><span className="pick">
    <span className="says" ref={back} aria-hidden>{spoken(text).map((x, i) => (x.who ? <mark key={i} className={`s${x.who}`}>{x.text}</mark> : x.text))}{"\n "}</span>
    <textarea className="over" ref={ref} placeholder={placeholder} rows={area} style={{ width: "100%" }} value={text} onScroll={(e) => { if (back.current) back.current.scrollTop = e.currentTarget.scrollTop; }} onChange={(e) => { set({ prompt: e.target.value }); see(e.target); }} onClick={(e) => see(e.currentTarget)} onBlur={() => setTimeout(() => setAt(null), 150)}
      onKeyDown={(e) => {
        if (!at || !hits.length || e.nativeEvent.isComposing) return;
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt({ ...at, i: (at.i + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length }); }
        else if ((e.key === "Enter" && !e.ctrlKey) || e.key === "Tab") { e.preventDefault(); take(hits[at.i % hits.length].text); }
        else if (e.key === "Escape") { e.stopPropagation(); setAt(null); }
      }} />
    {at && hits.length > 0 && <span className="pick-list who">{hits.map((c, i) => <button type="button" key={c.key} className={i === at.i % hits.length ? "on" : ""} onMouseDown={(e) => { e.preventDefault(); take(c.text); }}>
      <Thumb core={core} project={project} file={c.file} /><b>{c.label}</b><span className="dim">{c.desc}</span></button>)}</span>}
  </span>{lost.length > 0 && <span className="field-h show warn">{t("f.lostTags", { x: lost.join(" ") })}</span>}<TalkNote text={text} have={long} /></Field>;
}

/** What the spoken lines come to. Only a note: nothing is held back by it. */
function TalkNote({ text, have }: { text: string; have?: number }) {
  const t = useT(), x = talk(text);
  if (!x.lines && !x.open) return null;
  return <span className="field-h show">{[x.lines ? t("talk.lines", { n: x.lines, s: x.seconds }) : "", have && x.seconds > have ? t("talk.long", { s: have }) : "", x.open ? t("talk.open") : ""].filter(Boolean).map((m, i) => <span key={i} className={i || !x.lines ? "warn" : ""}>{i ? " · " : ""}{m}</span>)}</span>;
}

export function Check({ name, label }: { name: string; label?: string }) {
  const t = useT();
  const { p, set } = useForm();
  return <label className="chk"><input type="checkbox" checked={!!p[name]} onChange={(e) => set({ [name]: e.target.checked })} /> {label ?? t(`f.${name}` as Key)}</label>;
}

export function Model({ name, kind, empty, only, names, extra = [], label, tip }: { label?: React.ReactNode; tip?: string; name: string; kind: keyof ModelIndex | "controlnet" | "plato_key"; empty?: string; only?: (n: string) => boolean; names?: (list: ModelFile[]) => string[]; extra?: string[] }) {
  const { p, set, models, recipes } = useForm();
  const v = extra.includes(p[name]) ? p[name] : ["none", "off", "auto"].includes(p[name]) ? "" : p[name] ?? "";
  const all = (models as Record<string, ModelFile[]> | null)?.[kind] ?? [], list = names ? names(all) : all.map((m) => m.name).filter((n) => !only || only(n));
  return <Field name={name} label={label} tip={tip}><Pick value={v} options={[...extra, ...list]} empty={empty} onChange={(x) => set({ [name]: x || (name === "controlnet" || name === "latent_upscaler" ? "off" : "") })} />
    {models && !extra.includes(v) && isAbsent(v, all) && !recipes.find((r) => r.name === p._recipe)?.absent?.includes(v) && <Absent names={[v]} />}</Field>;
}

export function Section({ title, children, open, badge }: { title: string; children: React.ReactNode; open?: boolean; badge?: React.ReactNode }) {
  const key = `fh.sec.${title}`;
  const [show, setShow] = useState(() => (localStorage.getItem(key) ?? (open ? "1" : "0")) === "1");
  return (
    <details className="sec" open={show} onToggle={(e) => { setShow(e.currentTarget.open); localStorage.setItem(key, e.currentTarget.open ? "1" : "0"); }}>
      <summary>{title}{badge && <span className="sec-badge">{badge}</span>}</summary>{show && <div>{children}</div>}
    </details>
  );
}

// ---- input slots ----------------------------------------------------------------------------------
export function Slot({ label, value, accept, onSet, onMany, children, off, miss, empty, wide }: { onMany?: (files: string[]) => void; empty?: string; wide?: boolean; label: string; value: string; accept: ("image" | "video" | "audio")[]; onSet: (file: string) => void; children?: React.ReactNode; off?: boolean; miss?: boolean }) {
  const t = useT();
  const { core, project, pick, pickAll, drop } = useForm();
  const [over, setOver] = useState(false);
  const take = (file: string) => { if (file && (accept as string[]).includes(fileKind(file))) onSet(file); };
  const [from, setFrom] = useState<DOMRect | null>(null);
  const all = (files: string[]) => { const ok = files.filter((f) => (accept as string[]).includes(fileKind(f))); if (ok.length > 1 && onMany) onMany(ok); else if (ok[0]) onSet(ok[0]); };
  const disk = () => { setFrom(null); if (onMany && pickAll) return void pickAll(accept.length > 1 ? "media" : accept[0]).then(all); void pick(accept.length > 1 ? "media" : accept[0]).then(take); };
  const own = ownFiles(project, accept), box = useRef<HTMLDivElement>(null), menu = useFileMenu(core, project), file = value ? splitRef(value).file : "", t2 = t(!file ? "slot.drop" : fileKind(file) === "image" ? "look2.tip.image" : "look2.tip.play");
  const choose = () => { if (own.length) setFrom(box.current!.getBoundingClientRect()); else disk(); };
  return (
    <div className={`${miss ? "miss" : ""} ${wide ? "wide" : ""}`}>
      {from && <SlotPicker at={from} files={own} title={label || empty || ""} onClose={() => setFrom(null)} onDisk={disk} onTake={(f) => { setFrom(null); take(f); }} />}
      <div className={`slot ${over ? "over" : ""} ${value ? "full" : ""} ${off ? "off" : ""}`} title={file ? `${baseName(file)}\n${t2}` : t2} onContextMenu={(e) => menu(e, file, { change: choose, clear: () => onSet("") })}
        onDragOver={(e) => { if (e.dataTransfer.types.includes(DRAG) || e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault(); e.stopPropagation(); setOver(false);
          const raw = e.dataTransfer.getData(DRAG);
          if (raw) take((JSON.parse(raw) as DragItem).file);
          else if (e.dataTransfer.files.length > 1 && onMany) void (async () => { const got: string[] = []; for (const f of [...e.dataTransfer.files]) { const x = await drop([f]); if (x) got.push(x); } all(got); })();
          else if (e.dataTransfer.files.length) void drop([...e.dataTransfer.files]).then(take);
        }}>
        <div ref={box} style={{ width: "100%", height: 52 }} onClick={value ? undefined : choose}>
          {value ? <Look core={core} project={project} file={file} /> : <div className="slot-empty">{empty ?? t("slot.drop")}</div>}
        </div>
        {label && <span className="slot-l">{label}</span>}
        {children}
        {value && <button className="ghost tiny" title={t("slot.clear")} onClick={() => onSet("")}>×</button>}
      </div>
    </div>
  );
}

export interface OwnFile { file: string; name: string }
/** What the project already has for a slot, newest first: its media and the versions its shots use now. */
export function ownFiles(project: Project | null | undefined, accept: string[]): OwnFile[] {
  if (!project) return [];
  const takes = Object.values(project.shots).flatMap((s) => s.takes.filter((k) => k.id === s.active).map((k) => ({ file: k.file, name: `${s.name} · #${k.no}` })));
  const all = [...takes, ...project.assets].filter((x) => accept.includes(fileKind(x.file))).reverse();
  return [...new Map(all.map((x) => [x.file, { file: x.file, name: x.name }])).values()];
}

function SlotPicker({ at, files, title, onTake, onDisk, onClose }: { at: DOMRect; files: OwnFile[]; title: string; onTake: (f: string) => void; onDisk: () => void; onClose: () => void }) {
  const t = useT();
  const w = 380, h = 330;
  const left = Math.max(8, Math.min(at.left, innerWidth - w - 8)), top = at.bottom + 4 + h < innerHeight ? at.bottom + 4 : Math.max(8, at.top - h - 4);
  return createPortal(
    <div className="slot-pick-back" onMouseDown={(e) => { e.stopPropagation(); if (e.target === e.currentTarget) onClose(); }} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") onClose(); }}>
      <div className="slot-pick" style={{ left, top, width: w, maxHeight: h }}>
        <div className="slot-pick-head"><b>{title}</b><button type="button" className="tiny" onClick={onDisk}>{t("slot.disk")}</button></div>
        <OwnGrid files={files} onTake={onTake} />
      </div>
    </div>, document.body);
}
/** The project's files to choose from. */
export function OwnGrid({ files, onTake }: { files: OwnFile[]; onTake: (f: string) => void }) {
  const t = useT(), { core, project } = useForm(), [q, setQ] = useState("");
  const hits = files.filter((x) => x.name.toLowerCase().includes(q.trim().toLowerCase()));
  return <><input autoFocus value={q} placeholder={t("slot.search")} onChange={(e) => setQ(e.target.value)} />
    <div className="slot-pick-grid">{hits.map((x) => <button type="button" key={x.file} title={x.name} onClick={() => onTake(x.file)}>
      <Thumb core={core} project={project} file={x.file} /><span>{x.name}</span></button>)}</div></>;
}

function RefControls({ item, onChange, tag }: { item: string; onChange: (v: string) => void; tag?: string }) {
  const t = useT();
  const { p, set, still } = useForm();
  const r = splitRef(item);
  const picture = fileKind(r.file) === "image";
  const cut: [number | null, number | null] = p.ref_trims?.[r.file] ?? [null, null], [open, setOpen] = useState(false);
  const trim = (from: number, to: number | null) => {
    const { [r.file]: _old, ...rest } = p.ref_trims ?? {};
    set({ ref_trims: !from && to === null ? rest : { ...rest, [r.file]: [from || null, to] } });
  };
  const prompt = r.tail.includes(":prompt");
  return <>
    {picture && still?.size !== "" && <select title={t("f.ref_size")} value={r.size || (still ? "" : "match")} onChange={(e) => onChange(joinRef({ ...r, size: e.target.value }))}>
      {still && <option value="">{t("img.refAuto", { s: still.size })}</option>}
      {["match", "512", "768", "1024", "max", ...(r.size && !["match", "512", "768", "1024", "max"].includes(r.size) ? [r.size] : [])].map((z) => <option key={z}>{z}</option>)}
    </select>}
    {picture && still?.size !== "" && <label className="chk slot-l" title={t("f.promptOnly.h")}><input type="checkbox" checked={prompt} onChange={() => onChange(joinRef({ ...r, tail: prompt ? r.tail.replace(":prompt", "") : `${r.tail}:prompt` }))} />{t("f.promptOnly")}</label>}
    {!picture && tag && <CutButton from={cut[0] ?? 0} to={cut[1]} onClick={() => setOpen(true)} />}
    {open && <ClipEditor file={r.file} cut={{ from: cut[0] ?? 0, to: cut[1] }} onSave={(x) => trim(x.from, x.to)} onClose={() => setOpen(false)} />}
    {tag && <button type="button" style={{ position: "static", background: "transparent" }} className="ghost tiny" title={t("f.insertTag")} onClick={() => set({ prompt: `${p.prompt ?? ""}${/\s$|^$/.test(p.prompt ?? "") ? "" : " "}${tag}` })}>{tag}</button>}
  </>;
}

/** Rows whose place is changed by dragging one onto another. */
export function useOrder(move: (from: number, to: number) => void) {
  const [drag, setDrag] = useState<number | null>(null), [over, setOver] = useState<number | null>(null);
  const done = () => { setDrag(null); setOver(null); };
  return (i: number) => ({
    draggable: true, className: `ordered ${drag === i ? "drag" : ""} ${over === i && drag !== null && drag !== i ? "drop" : ""}`,
    onDragStart: (e: React.DragEvent) => { if ((e.target as HTMLElement).closest("input, select, button")) return e.preventDefault(); e.stopPropagation(); e.dataTransfer.setData("text/x-order", String(i)); e.dataTransfer.effectAllowed = "move"; setDrag(i); },
    onDragEnd: done,
    onDragOverCapture: (e: React.DragEvent) => { if (drag === null) return; e.preventDefault(); e.stopPropagation(); setOver(i); },
    onDropCapture: (e: React.DragEvent) => { if (drag === null) return; e.preventDefault(); e.stopPropagation(); if (drag !== i) move(drag, i); done(); },
  });
}
export const moved = <T,>(list: T[], from: number, to: number): T[] => { const l = [...list], [x] = l.splice(from, 1); l.splice(to, 0, x); return l; };

/** The scene's own material as this shot has it: seen, named in the prompt, and cut for this shot; changed only where it belongs. */
export function SharedRef({ item, i }: { item: string; i: number }) {
  const { core, project, p, set, shared } = useForm(), t = useT();
  const f = splitRef(item).file, tag = refTagOf(shared, i), menu = useFileMenu(core, project);
  return <div className="slot full shared-ref" title={t("f.shared.h")} onContextMenu={(e) => menu(e, f, {})}><div style={{ width: "100%", height: 52 }}><Look core={core} project={project} file={f} /></div>
    <span className="slot-l">{t("f.shared")}</span>{fileKind(f) !== "image" && <SharedCut file={f} />}
    <button type="button" style={{ position: "static", background: "transparent" }} className="ghost tiny" title={t("f.insertTag")} onClick={() => set({ prompt: `${p.prompt ?? ""}${/\s$|^$/.test(p.prompt ?? "") ? "" : " "}${tag}` })}>{tag}</button></div>;
}
/** Which part of the scene's video or sound this shot uses: it goes on after the shot before, or is set by hand. */
export function SharedCut({ file }: { file: string }) {
  const { p, set, sharedParts } = useForm(), t = useT(), [open, setOpen] = useState(false);
  const own = p.shared_trims?.[file], [from, to] = sharedParts?.[file] ?? [0, null], { [file]: _old, ...rest } = p.shared_trims ?? {};
  const state = own === "all" ? "all" : own ? "own" : "auto";
  return <><CutButton from={from} to={to} note={t(`f.shared.${state}` as Key)} onClick={() => setOpen(true)} />
    {open && <ClipEditor file={file} cut={{ from, to }} auto={{ state, set: (how) => set({ shared_trims: how === "all" ? { ...rest, [file]: "all" } : rest }) }} onSave={(x) => set({ shared_trims: { ...rest, [file]: [x.from, x.to] } })} onClose={() => setOpen(false)} />}</>;
}

export function Refs({ name, label, add, accept }: { name: string; label: string; add?: string; accept: ("image" | "video" | "audio")[] }) {
  const { p, set, missing, shared, mode, still } = useForm();
  const before = name === "ref_items" ? shared : [];
  const items: string[] = (p[name] ?? []).filter(Boolean);
  // tela numbers pictures, then videos, then sounds
  const save = (next: string[]) => set({ [name]: next, ...(name === "ref_items" || (still && still.size) ? { prompt: retag(p.prompt ?? "", items, next, before) } : {}) });
  const put = (i: number, v: string) => save(v ? items.map((x, j) => (j === i ? v : x)) : items.filter((_, j) => j !== i));
  const off = name === "ref_items" && !["multiref", "inpaint", "fl2va"].includes(mode);
  const order = useOrder((a, b) => save(moved(items, a, b)));
  return <>
    {before.map((x, i) => <SharedRef key={`s${x}${i}`} item={x} i={i} />)}
    {items.map((it, i) => <div key={`${it}${i}`} {...order(i)}><Slot off={off} label={`${label} ${i + 1}`} value={it} accept={accept} onSet={(v) => put(i, v)}><RefControls item={it} onChange={(v) => put(i, v)} tag={still ? still.tag(i + 1) : name === "ref_items" || name === "dub_voices" ? refTagOf(items, i, before) : undefined} /></Slot></div>)}
    <Slot wide={!!add} empty={add} label={add ? "" : `＋ ${label}`} value="" accept={accept} miss={missing.includes(name)} onSet={(v) => v && save([...items, v])} onMany={(v) => save([...items, ...v])} />
  </>;
}

/** RefMods or steering vectors: files with a strength, as many as wanted. */
export function Files({ name, kind, label, add, always }: { name: "refmods" | "dials"; kind: "refmod" | "dial"; label?: React.ReactNode; add?: string; always?: boolean }) {
  const t = useT();
  const { p, set, models } = useForm();
  const names = (models?.[kind] ?? []).map((m) => m.name);
  const rows: { file: string; strength: number; hold?: boolean; copies?: number }[] = (p[name] ?? []).map((x: string | { file?: string; name?: string; strength?: number; hold?: boolean; copies?: number }) =>
    (typeof x === "string" ? { file: x, strength: 1 } : { file: x.file ?? x.name ?? "", strength: x.strength ?? 1, hold: x.hold, ...(x.copies ? { copies: x.copies } : {}) }));
  if (!always && !names.length && !rows.length) return null;
  const put = (i: number, x: Partial<(typeof rows)[0]>) => set({ [name]: rows.map((y, j) => (j === i ? { ...y, ...x } : y)) });
  return (
    <Field name={name} label={label}>
      {rows.map((r, i) => <div key={i} className="lora-row plain">
        <Pick value={r.file} options={names} onChange={(file) => put(i, { file })} />
        <input defaultValue={r.strength} key={`${r.file}${r.strength}`} onBlur={(e) => Number.isFinite(Number(e.target.value)) && Number(e.target.value) !== r.strength && put(i, { strength: Number(e.target.value) })} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
        {kind === "dial" ? <label title={t("f.dialHold")}><input type="checkbox" checked={!!r.hold} onChange={(e) => put(i, { hold: e.target.checked })} /></label>
          : <select title={t("f.refmodCopies")} value={r.copies ?? 1} onChange={(e) => put(i, { copies: Number(e.target.value) })}>{Array.from({ length: 10 }, (_, n) => <option key={n} value={n + 1}>×{n + 1}</option>)}</select>}
        <button className="ghost tiny" onClick={() => set({ [name]: rows.filter((_, j) => j !== i) })}>×</button>
      </div>)}
      <Pick value="" options={names.filter((n) => !rows.some((r) => r.file === n))} empty={add ?? `＋ ${t(`f.${name}`)}`} onChange={(file) => file && set({ [name]: [...rows, { file, strength: 1 }] })} />
    </Field>
  );
}

// ---- shared sections ----------------------------------------------------------------------------------
/** Steps and shift feed the schedule, so the sigma list follows them. */
export function useSchedule() {
  const { p, set } = useForm();
  const recompute = (x: Params) => {
    const n = { ...p, ...x };
    const s = n.scheduler_preset ?? "";
    set(s && s !== "custom" ? { ...x, knots: knotsFor(s, Number(n.steps), String(n.shift ?? "")) } : x);
  };
  const choose = (s: string) => {
    if (s === "") set({ scheduler_preset: "", knots: "" });
    else if (s === "custom") set({ scheduler_preset: "custom" });
    else recompute({ scheduler_preset: s, ...(s === "pika6" ? { steps: 6 } : {}) });
  };
  return { sched: String(p.scheduler_preset || (p.knots ? "custom" : "")), recompute, choose };
}

/** Recipe and size for a whole scene, also before it has a shot. */
export function SceneRender({ p, recipes, set }: { p: Params; recipes: RecipeRow[]; set: (p: Params) => void }) {
  const t = useT();
  return <>
    <label className="field"><span className="field-l">{t("recipe.pick")}</span><Pick value={p._recipe ?? ""} empty={t("recipe.none")} options={recipes.map((r) => r.name)} onChange={(name) => set(name ? { ...settingsOf(recipes.find((r) => r.name === name)?.fields ?? {}), _recipe: name } : {})} /></label>
    {Object.keys(p).length > 0 && <div className="row2">
      <label className="field"><span className="field-l">{t("vg.aspect")}</span><select value={p.aspect ?? "9:16"} onChange={(e) => set({ ...p, aspect: e.target.value })}>{ASPECTS.map((a) => <option key={a} value={a}>{t(`sw.aspect.${a}` as Key)}</option>)}</select></label>
      {p.aspect === "custom" ? <label className="field"><span className="field-l">{t("f.size")}</span><input value={p.size ?? ""} placeholder="768x1344" onChange={(e) => set({ ...p, size: e.target.value.trim() })} /></label>
        : <label className="field"><span className="field-l">{t("sw.mp")}</span><select value={p.mp ?? TIERS[0]} onChange={(e) => set({ ...p, mp: e.target.value })}>{TIERS.map((m) => <option key={m} value={m}>{m} MP</option>)}</select></label>}
    </div>}
  </>;
}

export function Recipe() {
  const t = useT();
  const { p, set, recipes, saveRecipe, renameRecipe, importWorkflow, deleteRecipe, setRecipes, say, core } = useForm();
  const chosen = recipes.find((r) => r.name === p._recipe), own = chosen?.source === "forgehub";
  const used = JSON.stringify(p), gone = (chosen?.absent ?? []).filter((n) => used.includes(JSON.stringify(n)));       // replaced by hand: no longer missed
  const bad = (e: unknown) => say?.(e instanceof Error ? e.message : String(e), true);
  const save = async () => {
    const path = await pickSavePath(`${chosen!.name.replace(/[\\/:*?"<>|]/g, "_")}.json`);
    if (path) await core.req("POST", "/api/recipes/export", { name: chosen!.name, path }).then(() => say?.(t("recipe.exported", { x: path })), bad);
  };
  const load = (f: File) => f.text().then((text) => core.req<{ names: string[]; recipes: RecipeRow[] }>("POST", "/api/recipes/import", { text })).then((r) => {
    setRecipes!(r.recipes);
    const first = r.recipes.find((x) => x.name === r.names[0]), fits = (first?.kind === "image") === "image_submode" in p;
    if (first && r.names.length === 1 && fits) set({ ...first.fields, _recipe: first.name });
    say?.(t(fits ? "recipe.imported" : first?.kind === "image" ? "recipe.importedStill" : "recipe.importedVideo", { x: r.names.join("、") }));
  }).catch(bad);
  const act = (label: string, on: () => void) => <button type="button" className="ghost tiny" onClick={on}>{label}</button>;
  return <Field name="_recipe" label={<>{t("recipe.pick")}<span className="grow" />{act(t("recipe.save"), saveRecipe)}
    {setRecipes && <label className="btnlike ghost tiny">{t("recipe.load")}<input type="file" accept=".json" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void load(f); }} /></label>}{setRecipes && chosen && act(t("recipe.export"), () => void save())}{importWorkflow && act(t("recipe.import"), importWorkflow)}
    {own && <>{act(t("recipe.rename"), () => renameRecipe(p._recipe))}{act(t("recipe.delete"), () => deleteRecipe(p._recipe))}</>}</>}>
    <Pick value={p._recipe ?? ""} empty={t("recipe.none")} options={recipes.map((r) => r.name)} onChange={(name) => set({ ...(recipes.find((r) => r.name === name)?.fields ?? {}), _recipe: name })} />
    <Absent names={gone} /></Field>;
}

/** Puts a line of dialogue into the prompt, where the caret is. */
export function SayButton() {
  const t = useT(), { p, set } = useForm(), lang = useContext(LangContext), { s } = useS();
  // The button does not take the focus, so the text box knows where the caret is.
  const say = (e: React.MouseEvent) => {
    e.preventDefault();
    const el = document.activeElement, box = el instanceof HTMLTextAreaElement && el.value === String(p.prompt ?? "") ? el : null, text = String(p.prompt ?? "");
    const from = box?.selectionStart ?? text.length, to = box?.selectionEnd ?? text.length;
    const x = withDialogue(text, from, to, lang.startsWith("zh") ? "Chinese" : "English");
    if (!box || !typeInto(box, from, to, x.text.slice(from, x.text.length - (text.length - to)), x.caret)) set({ prompt: x.text });
  };
  return <button type="button" className="ghost tiny" title={t("ai.say.h")} onMouseDown={say}>{s("say")}</button>;
}

/** `parts`: the prompt is written window by window, each with a dialogue button of its own. */
export function AiRow({ still, parts }: { still?: boolean; parts?: boolean }) {
  const t = useT();
  const { p, set, writing, write, library, keepPrompt, frame } = useForm();
  const { s } = useS();
  const [big, setBig] = useState(false);
  const [guide, setGuide] = useState(false);
  const tools = (inside: boolean) => <span className="ai-row sw-tools">
    <button type="button" className="ghost tiny" onClick={() => setGuide(true)}>{s("guide")}</button>
    {!still && !(parts && !inside) && (inside ? <SayButton /> : <Staged bare><SayButton /></Staged>)}
    {frame && <button type="button" className="ghost tiny" title={t("ai.frame.h")} onClick={() => void Promise.resolve(frame()).then((x) => x && set({ prompt: x, _before: p.prompt || "" }))}>{s("template")}</button>}
    <button type="button" className="ghost tiny" disabled={writing} title={t("ai.write.h")} onClick={write}>{s(writing ? "polish.busy" : parts ? "win.polish" : "polish")}</button>
    {p._before && <button type="button" className="ghost tiny" onClick={() => set({ prompt: p._before, _before: "" })}>↶ {t("ai.restore")}</button>}
    {!inside && <button type="button" className="ghost tiny" onClick={() => setBig(true)}>{s("big")}</button>}
    <button type="button" className="ghost tiny" onClick={library}>{s("reuse")}</button>
    <button type="button" className="ghost tiny" disabled={!String(p.prompt ?? "").trim()} onClick={keepPrompt}>{s("keep")}</button>
  </span>;
  return <>
    {big && <Modal wide title={s("prompt")} onClose={() => setBig(false)} foot={<button className="primary" onClick={() => setBig(false)}>{t("ui.close")}</button>}>{tools(true)}<PromptBox area={24} label={s("prompt")} placeholder={s("prompt.e")} /></Modal>}
    {guide && <GuideDialog onClose={() => setGuide(false)} />}
    {tools(false)}
  </>;
}

export function Bare({ name, placeholder }: { name: string; placeholder?: string }) {
  const { p, set } = useForm();
  return <input placeholder={placeholder} key={String(p[name])} defaultValue={p[name] ?? ""} onBlur={(e) => { const s = e.target.value.trim(); if (!s || Number.isFinite(Number(s))) set({ [name]: s ? Number(s) : null }); }} />;
}

export function ShotForm({ api }: { api: FormApi }) {
  const t = useT();
  const turn = (to: Kind, edit?: Edit) => { const x = toKind(api.p, to, edit), clip = api.shown;
    api.set({ ...x, ...(x.video_submode === "reframe" ? (!api.p.rf_src && (clip || api.p.canvas_path) ? { rf_src: clip || api.p.canvas_path } : {}) : clip && x._mode === "inpaint" && !api.p.canvas_path ? { canvas_path: clip, mask_path: "" } : clip && x._mode === "dub" && !api.p.dub_video ? { dub_video: clip } : {}) }); };
  const swap = isSwap(api.p), kind = kindOf(api.mode === "swap" ? api.p : { ...api.p, _mode: api.mode });
  return (
    <FormCtx.Provider value={api}>
      <div style={{ marginBottom: 10 }}><Tabs value={kind} onChange={(v) => turn(v)} items={KINDS.map((k) => [k, t(`ins.kind.${k}`)] as [Kind, string])} /></div>
      {kind === "edit" && <div className="sw-head"><Tabs value={editOf(api.p)} onChange={(v) => turn("edit", v)} items={EDITS.map((k) => [k, t(k === "viggle" ? "sw.engine.viggle_edit" : k === "inpaint" ? "vg.mode.inpaint" : `rf.tab.${k}`)] as [Edit, string])} /></div>}
      {swap ? <SwapForm /> : <GenForm />}
    </FormCtx.Provider>
  );
}
