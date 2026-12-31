// What a whole project is made with: its files, the settings of its shots, how they go on from one another, its style and material.
// The same four pages are the guide for a new project and, later, the settings of one; the project tab shows them as cards.
import { useContext, useEffect, useRef, useState } from "react";
import { LangContext, useT, type Key } from "../i18n";
import type { Core, ModelIndex } from "../lib/api";
import { pickFolder } from "../lib/files";
import { RenderForm } from "./GenForm";
import { baseName, fileKind, loraNames, refTagOf, splitRef } from "./model";
import type { Params, Project, RecipeRow, Route, RouteSettings } from "./model";
import { CarrySelect, N } from "./Panels";
import { moved, Slot, SlotScope, useOrder, type FormApi } from "./ShotForm";
import { ownScenes } from "./story";
import { Pick, sure } from "./ui";
import "../components/settings.css";

export const PAGES = ["files", "params", "joins", "words"] as const;
export type SetupPage = (typeof PAGES)[number];
type Op = (name: string, args?: Record<string, unknown>) => Promise<unknown>;
export interface SetupProps {
  core: Core; project: Project | null; route: Route | null; models: ModelIndex | null; recipes: RecipeRow[]; video: Params; op: Op; at: SetupPage; isNew: boolean;
  files: Files2; recipeTools: (p: Params, set: (patch: Params) => void) => Partial<FormApi>; fromShot?: () => Params;
  create: (name: string, place: string, library: string) => Promise<void>; scan: () => void; onOpenFolder: () => void; onClose: () => void; fail: (e: unknown) => void;
}
type Files2 = { pick: FormApi["pick"]; drop: FormApi["drop"] };

export function ProjectSetup(x: SetupProps) {
  const t = useT(), [at, setAt] = useState<SetupPage>(x.at), i = PAGES.indexOf(at), waits = !x.project;
  // What is being typed is kept when the field is left, so leave it first.
  const close = () => { (document.activeElement as HTMLElement | null)?.blur(); x.onClose(); };
  const shut = useRef(close);
  shut.current = close;
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.isComposing && !document.querySelector(".ctx") && document.querySelectorAll(".modal-back").length === 1) { e.stopImmediatePropagation(); shut.current(); } };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const draft = useRef({ name: "", place: "", library: "" }), [busy, setBusy] = useState(false), [ready, setReady] = useState(false);
  const make = async () => { setBusy(true); try { await x.create(draft.current.name.trim(), draft.current.place, draft.current.library); } finally { setBusy(false); } };
  return <div className="modal-back" onKeyDown={(e) => e.stopPropagation()}>
    <div className="set pset" role="dialog" aria-label={t(x.isNew ? "ps.new" : "ps.title")}>
      <nav><h3>{t(x.isNew ? "ps.new" : "ps.title")}</h3>{PAGES.map((k, n) => <button key={k} className={k === at ? "on" : ""} disabled={waits && k !== "files"} onClick={() => setAt(k)}>{x.isNew ? `${n + 1}. ` : ""}{t(`ps.${k}`)}</button>)}</nav>
      <main key={at}>
        <header><h2>{t(`ps.${at}`)}</h2><span className="grow" /><button className="ghost" title={t("ui.close")} onClick={close}>✕</button></header>
        <div className="set-body"><p className="set-lead">{t(`ps.${at}.h`)}</p>
          {at === "files" && (x.project ? <Files {...x} project={x.project} /> : <NewFiles core={x.core} draft={draft.current} onReady={setReady} onGo={() => void make()} fail={x.fail} />)}
          {at === "params" && x.project && <ParamsPage {...x} project={x.project} />}
          {at === "joins" && x.project && x.route && <Joins {...x} project={x.project} route={x.route} />}
          {at === "words" && x.project && <Words {...x} project={x.project} />}</div>
        {x.isNew && <footer className="setup-foot">{waits ? <><button className="ghost" onClick={close}>{t("act.cancel")}</button><span className="grow" /><button className="primary" disabled={!ready || busy} onClick={() => void make()}>{t("ps.create")}</button></>
          : <><span className="set-note">{t("ps.later")}</span><span className="grow" />{i > 0 && <button onClick={() => setAt(PAGES[i - 1])}>{t("setup.back")}</button>}
            {i < PAGES.length - 1 ? <><button onClick={close}>{t("ps.enough")}</button><button className="primary" onClick={() => setAt(PAGES[i + 1])}>{t("setup.next")}</button></> : <button className="primary" onClick={close}>{t("setup.done")}</button>}</>}</footer>}
      </main>
    </div>
  </div>;
}

const Part = ({ title, help, children }: { title: React.ReactNode; help?: string; children: React.ReactNode }) => <section className="set-row wide"><div className="set-l"><b>{title}</b>{help && <p>{help}</p>}</div><div className="set-c">{children}</div></section>;

// ---- 1 files ------------------------------------------------------------------------------------------------
function FolderInput({ value, onSet }: { value: string; onSet: (v: string) => void }) {
  const t = useT();
  return <div className="set-path"><input spellCheck={false} value={value} onChange={(e) => onSet(e.target.value)} /><button onClick={() => void pickFolder().then((p) => p && onSet(p))}>{t("set.browse")}</button></div>;
}
function NewFiles({ core, draft, onReady, onGo, fail }: { core: Core; draft: { name: string; place: string; library: string }; onReady: (v: boolean) => void; onGo: () => void; fail: (e: unknown) => void }) {
  const t = useT(), [name, setName] = useState(draft.name), [usual, setUsual] = useState(""), [place, setPlace] = useState(""), [outside, setOutside] = useState(false), [library, setLibrary] = useState("");
  useEffect(() => { core.req<{ path: string }>("GET", "/api/project-place").then((r) => { setUsual(r.path); setPlace((v) => v || r.path); }).catch(fail); }, [core, fail]);
  Object.assign(draft, { name, place: place.trim() === usual ? "" : place.trim(), library: outside ? library.trim() : "" });
  const ok = !!name.trim() && (!outside || !!library.trim());
  useEffect(() => onReady(ok), [ok, onReady]);
  return <>
    <Part title={t("proj.name")}><input autoFocus style={{ width: "100%" }} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing && ok) onGo(); }} /></Part>
    <Part title={t("ps.place")} help={t("ps.place.h")}><FolderInput value={place} onSet={setPlace} /></Part>
    <Part title={t("ps.lib")} help={t("ps.lib.h")}>
      <label className="ps-pick"><input type="radio" checked={!outside} onChange={() => setOutside(false)} /><span><b>{t("ps.lib.own")}</b><small>{t("ps.lib.own.h")}</small></span></label>
      <label className="ps-pick"><input type="radio" checked={outside} onChange={() => setOutside(true)} /><span><b>{t("ps.lib.out")}</b><small>{t("ps.lib.out.h")}</small></span></label>
      {outside && <><FolderInput value={library} onSet={setLibrary} /><div className="warnbox" style={{ margin: "8px 0 0" }}>{t("ps.lib.warn")}</div></>}
    </Part></>;
}
function Files({ project, op, scan, onOpenFolder }: SetupProps & { project: Project }) {
  const t = useT(), [name, setName] = useState(project.name), own = project.assets.some((a) => a.file.startsWith("media/"));
  useEffect(() => setName(project.name), [project.name]);
  const change = () => void pickFolder().then(async (p) => { if (p && await sure(t("ps.lib.warn"))) { await op("set_library", { path: p }); scan(); } });
  return <>
    <Part title={t("proj.name")}><input style={{ width: "100%" }} value={name} onChange={(e) => setName(e.target.value)} onBlur={() => { if (name.trim() && name.trim() !== project.name) void op("rename", { name }); else setName(project.name); }} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} /></Part>
    <Part title={t("ps.place")}><div className="set-path"><input readOnly value={project.folder} /><button onClick={onOpenFolder}>{t("set.open")}</button></div></Part>
    <Part title={t("ps.lib")} help={t("ps.lib.h")}>
      {project.library ? <><div className="set-path"><input readOnly value={project.library} /><button onClick={scan}>{t("set.rescan")}</button><button onClick={change}>{t("ps.lib.move")}</button></div><div className="set-note">{t("ps.lib.warn")}</div></>
        : <><div>{t("ps.lib.own")}</div><div className="btnrow" style={{ marginTop: 6 }}><button disabled={own} onClick={change}>{t("ps.lib.use")}</button>{own && <span className="set-note">{t("ps.lib.has")}</span>}</div></>}
    </Part></>;
}

// ---- 2 the settings of the shots -----------------------------------------------------------------------------
function ParamsPage({ core, project, models, recipes, video, op, files, recipeTools, fromShot, isNew }: SetupProps & { project: Project }) {
  const t = useT(), saved = (project.defaults?.params ?? {}) as Params, [mine, setMine] = useState<Params>(saved);
  const wait = useRef<{ p: Params; timer: ReturnType<typeof setTimeout> } | null>(null), send = useRef(op);
  send.current = op;
  const keep = () => { const w = wait.current; if (w) { clearTimeout(w.timer); wait.current = null; void send.current("set_defaults", { params: w.p }); } };
  useEffect(() => () => keep(), []);                                 // eslint-disable-line react-hooks/exhaustive-deps
  const now = JSON.stringify(saved);
  useEffect(() => { if (!wait.current) setMine(JSON.parse(now)); }, [now]);
  const put = (p: Params) => { setMine(p); clearTimeout(wait.current?.timer); wait.current = { p, timer: setTimeout(keep, 600) }; };
  const p = { ...video, _draft: "1", ...mine }, set = (patch: Params) => put({ ...mine, ...patch });
  const api = { core, project, models, recipes: recipes.filter((r) => r.kind !== "image"), p, set, missing: [], ...files, shared: [], mode: "film", joined: { head: false, tail: false }, own: () => null, follow: () => {}, writing: false,
    write: () => {}, library: () => {}, keepPrompt: () => {}, paintMask: () => {}, importWorkflow: null, ...recipeTools(p, set) } as unknown as FormApi;
  const shots = Object.values(project.shots), use = shots.filter((s) => s.params._shared).length;
  return <>
    {!isNew && <div className="ps-line"><span>{t("ps.used", { a: use, b: shots.length })}</span><button className="tiny" disabled={use === shots.length} onClick={() => { keep(); void op("set_defaults", { follow: true }); }}>{t("scene.all")}</button><button className="tiny" disabled={!use} onClick={() => void op("set_defaults", { follow: false })}>{t("scene.none")}</button>
      <span className="grow" />{fromShot && <button className="tiny" onClick={() => put(fromShot())}>{t("scene.fromShot")}</button>}{Object.keys(mine).length > 0 && <button className="tiny" onClick={() => put({})}>{t("ps.clear")}</button>}</div>}
    <div className="ps-form"><RenderForm api={api} plain /></div></>;
}

// ---- 3 how shots go on ----------------------------------------------------------------------------------------
function Item({ k, children }: { k: string; children: React.ReactNode }) {
  const t = useT();
  return <div className="ps-item"><div><b>{t(`pj.${k}` as Key)}</b><p>{t(`pj.${k}.what` as Key)}</p><p><i>{t("pj.when")}</i>{t(`pj.${k}.when` as Key)}</p></div><div>{children}</div></div>;
}
const Switch = ({ on, set }: { on: boolean; set: (v: boolean) => void }) => { const t = useT(); return <div className="set-seg"><button className={on ? "" : "on"} onClick={() => set(false)}>{t("opt.off")}</button><button className={on ? "on" : ""} onClick={() => set(true)}>{t("opt.on")}</button></div>; };
function Joins({ project, route, op, models }: SetupProps & { project: Project; route: Route }) {
  const t = useT(), s: RouteSettings = { ...project.defaults?.route, ...route.settings }, set = (route_patch: RouteSettings) => void op("set_defaults", { route_patch });
  const group = (k: string, x: React.ReactNode) => <section className="ps-group"><h4>{t(`pj.g.${k}` as Key)}</h4>{x}</section>;
  return <>
    {group("join", <>
      <Item k="join"><CarrySelect label="" value={project.defaults?.join ?? 0} onSet={(join) => void op("set_defaults", { join })} /></Item>
      <Item k="refs"><Switch on={!!project.defaults?.keep_refs} set={(keep_refs) => void op("set_defaults", { keep_refs })} /></Item>
      <Item k="overlap"><select value={s.seam_overlap ?? ""} onChange={(e) => set({ seam_overlap: e.target.value as "" | "smart" | "mix" })}><option value="">{t("route.overlap.off")}</option><option value="smart">{t("route.overlap.smart")}</option><option value="mix">{t("route.overlap.mix")}</option></select></Item>
      <Item k="loop"><Switch on={route.loop} set={(loop) => void op("update_route", { id: route.id, loop })} /></Item></>)}
    {group("drift", <>
      <Item k="anchor"><select value={s.anchor === "video" ? "video" : s.anchor ? "image" : ""} onChange={(e) => set({ anchor: e.target.value === "video" ? "video" : e.target.value === "image" })}><option value="">{t("route.anchor.off")}</option><option value="image">{t("route.anchor.image")}</option><option value="video">{t("route.anchor.video")}</option></select></Item>
      <Item k="lora"><Pick value={s.cont_lora?.file ?? ""} empty={t("opt.none")} options={loraNames(models?.lora ?? [])} onChange={(file) => set({ cont_lora: file ? { file, strength: s.cont_lora?.strength ?? 0.5 } : null })} />
        {s.cont_lora?.file && <N label={t("pj.strength")} step={0.05} value={s.cont_lora.strength} onSet={(strength) => set({ cont_lora: { file: s.cont_lora!.file, strength } })} />}</Item></>)}
    {group("seam", <>
      <Item k="color"><Switch on={s.seam_color !== false} set={(seam_color) => set({ seam_color })} /></Item>
      {s.seam_color !== false && <Item k="local"><Switch on={!!s.seam_local} set={(seam_local) => set({ seam_local })} /></Item>}
      <Item k="rife"><Switch on={!!s.seam_rife} set={(seam_rife) => set({ seam_rife })} /></Item></>)}
    {group("time", <Item k="exact"><Switch on={!!s.exact} set={(exact) => set({ exact })} /></Item>)}
  </>;
}

// ---- 4 style, wishes, material --------------------------------------------------------------------------------
interface Look { id: string; title: string; title_en?: string; text: string; kind?: string; builtin?: boolean }
function Text({ value, onSave, rows, placeholder }: { value: string; onSave: (v: string) => void; rows: number; placeholder?: string }) {
  const [v, setV] = useState(value), last = useRef({ v, value, onSave });
  last.current = { v, value, onSave };
  useEffect(() => setV(value), [value]);
  useEffect(() => () => { const x = last.current; if (x.v !== x.value) x.onSave(x.v); }, []);
  return <textarea style={{ width: "100%" }} rows={rows} value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)} onBlur={() => v !== value && onSave(v)} />;
}
function Words({ core, project, op, files, fail }: SetupProps & { project: Project }) {
  const t = useT(), d = project.defaults ?? {}, put = (x: Record<string, unknown>) => void op("set_defaults", x);
  const [looks, setLooks] = useState<Look[]>([]), [naming, setNaming] = useState<string | null>(null), en = useContext(LangContext) === "en";
  useEffect(() => { core.req<Look[]>("GET", "/api/prompts").then(setLooks).catch(fail); }, [core, fail]);
  const all = looks.filter((x) => x.kind === "look"), mine = all.filter((x) => !x.builtin), made = all.filter((x) => x.builtin), style = d.style ?? "", now = all.find((x) => x.text === style.trim());
  const save = () => { if (naming?.trim()) void core.req<Look[]>("POST", "/api/prompts", { title: naming.trim(), text: style.trim(), kind: "look" }).then(setLooks).catch(fail); setNaming(null); };
  const refs = d.ref_items ?? [], setRefs = (ref_items: string[]) => put({ ref_items }), order = useOrder((a, b) => setRefs(moved(refs, a, b)));
  const slot = (i: number, v: string) => setRefs(v ? refs.map((x, j) => (j === i ? v : x)) : refs.filter((_, j) => j !== i));
  const inLib = project.assets.filter((a) => a.file.startsWith("media/") && ["image", "video", "audio"].includes(a.kind)).map((a) => a.file.slice(6)).filter((x) => !refs.some((r) => splitRef(r).file === `media/${x}`));
  const opt = (x: Look) => <option key={x.id} value={x.id}>{en ? x.title_en ?? x.title : x.title}</option>;
  return <>
    <div className="ps-tell">{t("ps.ai.h")}</div>
    <Part title={t("ps.style")} help={t("ps.style.h")}>
      {naming === null ? <div className="lookrow"><select value={now?.id ?? ""} onChange={(e) => put({ style: all.find((x) => x.id === e.target.value)?.text ?? "" })}><option value="">{t(style.trim() ? "ps.style.own" : "ps.style.none")}</option><optgroup label={t("ps.style.made")}>{made.map(opt)}</optgroup>{mine.length > 0 && <optgroup label={t("look.title")}>{mine.map(opt)}</optgroup>}</select>
        <button disabled={!style.trim() || !!now} onClick={() => setNaming("")}>{t("look.save")}</button>{now && !now.builtin && <button className="ghost" title={t("look.delete")} onClick={async () => await sure(t("ui.deleteAsk", { n: now.title })) && void core.req<Look[]>("DELETE", `/api/prompts/${now.id}`).then(setLooks).catch(fail)}>×</button>}</div>
        : <div className="lookrow"><input autoFocus value={naming} placeholder={t("look.name")} onChange={(e) => setNaming(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) save(); if (e.key === "Escape") { e.stopPropagation(); setNaming(null); } }} /><button className="primary" disabled={!naming.trim()} onClick={save}>{t("ui.ok")}</button><button onClick={() => setNaming(null)}>{t("act.cancel")}</button></div>}
      <Text rows={3} value={style} placeholder={t("ps.style.e")} onSave={(v) => put({ style: v })} /></Part>
    <Part title={t("ps.wish")}><Text rows={3} value={d.wish ?? ""} placeholder={t("ps.wish.e")} onSave={(wish) => put({ wish })} /></Part>
    <Part title={t("ps.avoid")}><Text rows={3} value={d.avoid ?? ""} placeholder={t("ps.avoid.e")} onSave={(avoid) => put({ avoid })} /></Part>
    <Part title={t("ps.refs")} help={t("ps.refs.h")}><SlotScope api={{ core, project, ...files }}><div className="slots">{refs.map((x, i) => <div key={`${x}${i}`} {...order(i)}><Slot label={refTagOf(refs, i)} value={x} accept={["image", "video", "audio"]} onSet={(v) => slot(i, v)} /></div>)}
      <Slot label={`＋ ${t("f.refs")}`} value="" accept={["image", "video", "audio"]} onSet={(v) => v && setRefs([...refs, v])} onMany={(v) => setRefs([...refs, ...v])} /><Slot label={t("f.audio_file")} value={d.audio_file ?? ""} accept={["audio"]} onSet={(audio_file) => put({ audio_file })} /></div></SlotScope>
      {inLib.length > 0 && <div className="ps-lib"><Pick value="" empty={t("ps.refs.lib")} options={inLib} onChange={(v) => v && setRefs([...refs, `media/${v}`])} /></div>}
      {(refs.some((x) => fileKind(splitRef(x).file) !== "image") || d.audio_file) && <div className="hint">{t("scene.shared.av")}</div>}</Part>
  </>;
}

// ---- the project tab --------------------------------------------------------------------------------------------
export function ProjectCards({ core, project, route, open, op }: { core: Core; project: Project; route: Route | null; open: (at: SetupPage) => void; op: Op }) {
  const t = useT(), d = project.defaults ?? {}, p = d.params ?? {}, s: RouteSettings = { ...d.route, ...route?.settings }, shots = Object.values(project.shots);
  const [looks, setLooks] = useState<Look[]>([]), en = useContext(LangContext) === "en";
  useEffect(() => { if (d.style) core.req<Look[]>("GET", "/api/prompts").then(setLooks).catch(() => {}); }, [core, d.style]);
  const look = looks.find((x) => x.kind === "look" && x.text === d.style?.trim()), tail = (x: string) => <span title={x}>{x.split(/[\\/]/).length > 3 ? "…\\" : ""}{x.split(/[\\/]/).filter(Boolean).slice(-2).join("\\")}</span>;
  const none = <span className="dim">{t("ps.c.none")}</span>, row = (k: string, v: React.ReactNode) => v ? <div className="ps-kv"><span>{t(k as Key)}</span><span>{v}</span></div> : null;
  const on = ([["refs", d.keep_refs], ["loop", route?.loop], ["anchor", s.anchor], ["lora", s.cont_lora?.file], ["overlap", s.seam_overlap], ["color", s.seam_color !== false], ["local", s.seam_color !== false && s.seam_local], ["rife", s.seam_rife], ["exact", s.exact]] as [string, unknown][]).filter(([, v]) => v).map(([k]) => t(`pj.${k}.s` as Key));
  const loras = [p.lora && p.lora_enabled !== false, p.lora2 && p.lora2_enabled, ...(p.extra_loras ?? []).map((x: Params) => x.file && x.enabled !== false)].filter(Boolean).length, refs = (d.ref_items ?? []).length + (d.audio_file ? 1 : 0);
  const card = (k: SetupPage, body: React.ReactNode) => <button key={k} type="button" className="ps-card" onClick={() => open(k)}><span className="ps-card-h"><b>{t(`ps.${k}`)}</b><i>{t("ps.edit")} ›</i></span>{body}</button>;
  return <div className="ps-cards">
    {card("files", <>{row("ps.place", tail(project.folder))}{row("ps.lib", project.library ? tail(project.library) : t("ps.lib.own"))}</>)}
    {card("params", Object.values(p).some((v) => v !== "") ? <>{row("ps.c.recipe", p._recipe)}{row("ps.c.model", p.checkpoint && baseName(p.checkpoint))}{row("ps.c.lora", loras > 0 && String(loras))}
      {row("ps.c.size", [p.aspect === "custom" ? p.size : p.aspect, p.aspect !== "custom" && p.mp && `${p.mp} MP`, p._draft && p._draft !== "1" && t("ps.c.draft", { n: Math.round(Number(p._draft) * 100) })].filter(Boolean).join(" · "))}
      {row("ps.c.steps", [p.steps > 0 && p.steps, p.sampler].filter(Boolean).join(" · "))}{shots.length > 0 && row("ps.c.used", t("ps.used", { a: shots.filter((x) => x.params._shared).length, b: shots.length }))}</> : none)}
    {card("joins", <>{row("pj.join.s", d.join ? t("join.frames", { n: d.join, s: (d.join / 24).toFixed(1) }) : t("join.cut"))}{row("ps.c.on", on.join(t("setup.and")))}</>)}
    {card("words", d.style || d.wish || d.avoid || refs ? <>{row("ps.style", look ? (en ? look.title_en ?? look.title : look.title) : d.style)}{row("ps.wish", d.wish)}{row("ps.avoid", d.avoid)}{row("ps.refs", refs > 0 && String(refs))}</> : none)}
    {ownScenes(project).map((sc) => <div key={sc.id} className="hint">{t("ps.ownScene", { n: sc.name })} <button type="button" className="tiny" onClick={() => void op("update_scene", { id: sc.id, settings: { params: {}, ref_items: [], audio_file: "", style: "", avoid: "", wish: "" } })}>{t("ps.ownScene.go")}</button></div>)}
  </div>;
}
