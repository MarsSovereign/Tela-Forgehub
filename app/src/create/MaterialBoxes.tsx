// The three boxes of a generated shot (pictures, videos, sounds) and the settings window of one file.
// The windows are laid out after the H3 Context Image / Video / Audio nodes of MiniMaxH3-Director, and hold what this form had outside as well.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { LangContext, useT, type Key } from "../i18n";
import type { Job } from "../lib/api";
import { ClipEditor, CutButton } from "./ClipEditor";
import { Lacking } from "./absent";
import { Look, useFileMenu } from "./preview";
import { baseName, DRAG, fileKind, fileUrl, joinRef, refTagOf, retag, splitRef, type Asset, type DragItem, type Params } from "./model";
import { addCard, BEINGS, cardsOf, changeFile, changeUse, counted, fileOf, found, freeName, HARD, KEEP, KEEP0, ownersFor, quarrels, removeCard, renamed, saidOf, say, setSound, shortName, soundOf, useOf, USES, WHAT, type Card, type Media, type Said } from "./material";
import { Check, Field, FormCtx, Model, moved, Num, OwnGrid, ownFiles, SharedRef, Slot, useForm, useOrder } from "./ShotForm";
import { Wave } from "./Timeline";
import { Modal } from "./ui";
import { Choice, LockRange, useS } from "./webform";

type T = ReturnType<typeof useT>;
const say_ = (t: T, k: string, v?: Record<string, string | number>) => t(`mat.${k}` as Key, v);
/** Opens the settings of a card, or of a new file of that kind. */
const Opens = createContext<(c: Card | { kind: Media; file?: string }) => void>(() => {});
const MEDIA: Media[] = ["image", "video", "audio"];
const wordOf = (t: T, kind: Media) => say_(t, `word.${kind}`);
const madeFor = (a?: Asset) => String((a?.params?.element as { what?: string } | undefined)?.what ?? "");
export const isControl = (assets: Asset[], file: string) => ["pose", "depth", "edges", "gray"].includes(madeFor(assets.find((a) => a.file === file)));

export function Materials() {
  const api = useForm(), { p, shared, joined, project, before, face } = api, t = useT();
  const [open, setOpen] = useState<{ card?: Card; kind: Media; file?: string } | null>(null);
  const show = (c: Card | { kind: Media; file?: string }) => { if ("role" in c && c.role === "face") return face?.(); setOpen("role" in c ? { card: c, kind: c.kind } : c); };
  const n = counted(p, shared, joined), bad = quarrels(p, { shared, joined, taken: (f) => isControl(project.assets, f) });
  const cast = (project.characters ?? []).filter((c) => String(p.prompt ?? "").includes(`@${c.name}`)).length;
  const parts = [...(joined.head ? [say_(t, "now.join")] : []), ...n.map(([k, x]) => say_(t, `n.${k}`, { n: x })), ...(cast ? [say_(t, "n.cast", { n: cast })] : []), ...((p.refmods ?? []).length ? [`RefMod × ${p.refmods.length}`] : [])];
  return <Opens.Provider value={show}>
    <div className="mat-now"><b>{say_(t, "now")}</b>{parts.length ? parts.join(" + ") : say_(t, "now.text")}</div>
    {bad.map((k) => <div key={k} className="hint warn sw-note">{say_(t, `no.${k}`)}</div>)}
    {before && <button type="button" className="tiny ref-before" title={t("f.before.h")} onClick={before.use}>↶ {t("f.before", { n: before.n })}</button>}
    <div className="mat-boxes">{MEDIA.map((k) => <Box key={k} kind={k} />)}</div>
    {open && <MaterialDialog key={open.card ? `${open.card.role}${open.card.i}${open.card.file}` : open.kind} card={open.card} kind={open.kind} file={open.file} onClose={() => setOpen(null)} />}
  </Opens.Provider>;
}

function Box({ kind }: { kind: Media }) {
  const api = useForm(), { p, set, shared, drop, missing } = api, t = useT(), open = useContext(Opens), [over, setOver] = useState(false);
  const all = cardsOf(p).filter((c) => c.kind === kind), given = shared.map((x, i) => ({ x, i })).filter(({ x }) => fileKind(fileOf(x)) === kind), refs: string[] = (p.ref_items ?? []).filter(Boolean);
  const order = useOrder((a, b) => { const next = moved(refs, a, b); set({ ref_items: next, prompt: retag(p.prompt ?? "", refs, next, shared) }); });
  // one file asks what it is for; several are put down as references and can be asked about later
  const take = (files: string[]) => {
    const ok = files.filter((f) => f && fileKind(f) === kind);
    if (ok.length < 2) return ok[0] ? open({ kind, file: ok[0] }) : undefined;
    const q = ok.reduce((q: Params, f) => ({ ...q, ...put(q, f, "ref", t, api) }), p);
    set({ ref_items: q.ref_items, material: q.material, prompt: q.prompt });
  };
  const onDrop = (e: React.DragEvent) => {
    e.preventDefault(); e.stopPropagation(); setOver(false);
    const raw = e.dataTransfer.getData(DRAG), files = [...e.dataTransfer.files];
    if (raw) return take([(JSON.parse(raw) as DragItem).file]);
    void (async () => { const got: string[] = []; for (const f of files) got.push(await drop([f])); take(got); })();
  };
  const miss = kind === "video" ? missing.some((k) => ["control_media", "extend_clip"].includes(k)) : kind === "audio" ? missing.includes("audio_file") : missing.some((k) => ["first_frame", "ref_items"].includes(k));
  return <div className={`mat-box ${over ? "over" : ""} ${miss ? "miss" : ""}`} onDragOver={(e) => { if (e.dataTransfer.types.includes(DRAG) || e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
    onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }} onDrop={onDrop}>
    <div className="mat-title">{say_(t, `box.${kind}`)}{all.length + given.length > 0 && <span className="dim">{all.length + given.length}</span>}</div>
    <div className="mat-thumbs">
      {given.map(({ x, i }) => <SharedRef key={`s${x}${i}`} item={x} i={i} />)}
      {all.map((c) => { const thumb = <Tile card={c} />; return c.role === "ref" ? <div key={`r${c.i}${c.file}`} {...order(c.i)}>{thumb}</div> : <div key={`${c.role}${c.i}`}>{thumb}</div>; })}
      <button type="button" className={`mat-add ${all.length + given.length ? "small" : ""}`} title={say_(t, `add.${kind}.h`)} onClick={() => open({ kind })}><b>＋</b>{!(all.length + given.length) && <span>{say_(t, `add.${kind}`)}</span>}</button>
    </div>
  </div>;
}

/** A new file with a name of its own to be called by. */
function put(p: Params, file: string, use: string, t: T, api: Pick<ReturnType<typeof useForm>, "shared" | "models" | "project">): Params {
  const nets = ((api.models as unknown as Record<string, { name: string }[]> | null)?.controlnet ?? []).map((m) => m.name), kind = fileKind(fileOf(file)) as Media;
  const x = addCard(p, file, use, { shared: api.shared, nets }), q = { ...p, ...x };
  return saidOf(q, fileOf(file)).name ? x : { ...x, ...say(q, fileOf(file), { name: freeName(q, wordOf(t, kind), api.project.characters) }) };
}

/** One file in its box: small, a click looks at it, its label or a right click opens its settings. */
function Tile({ card: c }: { card: Card }) {
  const api = useForm(), { core, project, p, set, shared } = api, t = useT(), menu = useFileMenu(core, project), open = useContext(Opens);
  const said = saidOf(p, c.file), use = useOf(p, c), refs: string[] = (p.ref_items ?? []).filter(Boolean), tag = said.name ? `@${said.name}` : c.role === "ref" ? refTagOf(refs, c.i, shared) : "";
  const cut = c.role === "lock" ? [Number(p.audio_start) || 0, null] : c.role === "ref" ? p.ref_trims?.[c.file] ?? [null, null] : [null, null], at = c.role === "key" ? Number(p.mid_frames?.[c.i]?.at) || 0 : 0;
  const edit = () => open(c), gone = () => set(removeCard(p, c, shared)), insert = () => set({ prompt: `${p.prompt ?? ""}${/\s$|^$/.test(p.prompt ?? "") ? "" : " "}${tag}` });
  const label = c.role === "key" ? `${at} s` : use === "ref" ? (said.what?.length ? say_(t, `what.${said.what[0]}`) : say_(t, "use.ref")) : say_(t, c.role === "control" && c.kind === "image" ? "use.control.image" : `use.${use}`);
  return <div className="slot full mat-tile" title={`${baseName(c.file)}\n${said.desc ? `${said.desc}\n` : ""}${say_(t, "tile.h")}`} onContextMenu={(e) => menu(e, c.file, { change: undefined, clear: gone, also: [{ label: say_(t, "edit"), on: edit }] })}>
    <div style={{ width: "100%", height: 52 }}><Look core={core} project={project} file={c.file} /></div>
    <button type="button" className={`mat-use ${HARD.includes(use) ? "hard" : ""}`} title={say_(t, "edit")} onClick={edit}>{label}{c.kind === "video" && c.role === "ref" && soundOf(p, c.file) === "lock" ? " ♪" : ""}</button>
    {(cut[0] || cut[1] !== null && cut[1] !== undefined) ? <span className="slot-l">✂ {Number(cut[0] ?? 0).toFixed(1)}–{cut[1] === null || cut[1] === undefined ? "" : Number(cut[1]).toFixed(1)} s</span> : null}
    {tag && !["face", "control", "extend", "lock"].includes(c.role) && <button type="button" className="ghost tiny mat-tag" title={t("f.insertTag")} onClick={insert}>{tag}</button>}
    <button type="button" className="ghost tiny mat-x" title={t("slot.clear")} onClick={gone}>×</button>
  </div>;
}

const Pane = ({ title, right, children, className }: { title: string; right?: React.ReactNode; children: React.ReactNode; className?: string }) => <section className={`mat-pane ${className ?? ""}`}><h4><span>{title}</span>{right}</h4>{children}</section>;

/** The settings of one file. What is changed counts when the window is closed; `cancel` takes it back. */
export function MaterialDialog({ card: given, kind, file: first, onClose }: { card?: Card; kind: Media; file?: string; onClose: () => void }) {
  const api = useForm(), t = useT(), { core, project, shared, say: tell } = api, lang = useContext(LangContext);
  const start = first && !given ? put(api.p, first, "ref", t, api) : {};
  const [patch, setPatch] = useState<Params>(start), [card, setCard] = useState<Card | undefined>(() => given ?? (first ? found({ ...api.p, ...start }, first) : undefined)), [busy, setBusy] = useState(false), [other, setOther] = useState(false);
  const p: Params = { ...api.p, ...patch }, now = useRef(p); now.current = p;
  const set = (x: Params) => setPatch((y) => ({ ...y, ...x }));
  const go = (x: Params, file: string, use?: string) => { set(x); setCard(found({ ...p, ...x }, file, use)); };
  const c = card, said: Said = c ? saidOf(p, c.file) : {}, use = c ? useOf(p, c) : "ref", tellOf = (x: Said) => c && set(say(p, c.file, x));
  const name = c ? said.name || (c.role === "ref" ? refTagOf((p.ref_items ?? []).filter(Boolean), c.i, shared) : baseName(c.file)) : "";
  const opened = useRef(String(api.p.prompt ?? "")), names = useRef<[string, string][]>([]);
  const known = (q: Params) => [...Object.values((q.material ?? {}) as Record<string, Said>).map((x) => x.name), ...project.characters.map((x) => x.name)];
  const done = () => {
    const text = String(api.p.prompt ?? ""), refs = (q: Params) => ((q.ref_items ?? []) as string[]).filter(Boolean);
    if (c && Object.keys(patch).length) api.set(text === opened.current ? patch : { ...patch, prompt: names.current.reduce((x, [a, b]) => renamed(x, a, b, known(p)), retag(text, refs(api.p), refs(p), shared)) });      // written anew while this was open
    onClose();
  };
  const pickUse = (u: string) => {
    if (!c || u === use) return;
    if (u === "face") { onClose(); return api.face?.(c.file); }                     // it has a window of its own, with the video already in it
    go(changeUse(p, c, u, { shared, nets: ((api.models as unknown as Record<string, { name: string }[]> | null)?.controlnet ?? []).map((m) => m.name) }), c.file, u);
  };
  const choose = (f: string) => { if (!f || fileKind(f) !== kind) return; setOther(false); if (c) go(changeFile(p, c, f), f, use); else go(put(p, f, "ref", t, api), f); };
  const disk = () => void api.pick(kind).then(choose);
  const look = async () => {
    if (!c) return;
    setBusy(true);
    const cut = p.ref_trims?.[c.file] ?? [0, null], from = Number(cut[0]) || 0;
    try {
      const r = await core.req<Said & { what: string[] }>("POST", `/api/projects/${encodeURIComponent(project.id)}/write/material`, { file: c.file, start: from, seconds: cut[1] === null ? 0 : Number(cut[1]) - from, language: lang.startsWith("zh") ? "Chinese" : "English" });
      const q = now.current, old = saidOf(q, c.file), auto = !old.name || new RegExp(`^${wordOf(t, kind)}\\d+$`).test(old.name), fits = r.name && ![...Object.values(q.material ?? {}) as Said[], ...project.characters].some((x) => x.name === r.name);
      set(say(q, c.file, { what: r.what, desc: r.desc, ...(auto && fits ? { name: r.name } : {}), ...(!old.use && r.use && c.role === "ref" ? { use: r.use } : {}) }));
      if (auto && fits && old.name) rename(q, old.name, r.name!);
    } catch (e) { tell?.(e instanceof Error ? e.message : String(e), true); } finally { setBusy(false); }
  };
  const rename = (q: Params, from: string, to: string) => { if (!from || !to || from === to) return; names.current.push([from, to]); const was = String(q.prompt ?? ""), text = renamed(was, from, to, known(q)); if (text !== was) set({ prompt: text }); };
  const own = ownFiles(project, [kind]);
  const head = c && <div className="mat-head">
    <label title={say_(t, "name.h")}><span>@</span><NameBox key={c.file + (said.name ?? "")} value={said.name ?? ""} onSet={(v) => { const v2 = v.replace(/[@＠<>|\s]+/g, ""); if (v2 && v2 !== said.name && [...Object.entries((p.material ?? {}) as Record<string, Said>).filter(([f]) => f !== c.file).map(([, x]) => x), ...project.characters].some((x) => x.name === v2)) return tell?.(say_(t, "name.taken", { n: v2 }), true); tellOf({ name: v2 }); if (said.name) rename(p, said.name, v2 || said.name); }} /></label>
    <span className="mat-file" title={c.file}>{baseName(c.file)}</span><button type="button" className="tiny" onClick={() => setOther(!other)}>{say_(t, "other")}</button>
  </div>;
  const body = c && (kind === "image" ? <Picture c={c} use={use} said={said} tell={tellOf} pick={pickUse} look={look} busy={busy} onMade={(f) => go(changeFile(now.current, c, f), f, "control")} /> : kind === "video" ? <Video c={c} use={use} said={said} tell={tellOf} pick={pickUse} look={look} busy={busy} onMade={(f) => go(changeFile(now.current, c, f), f, "control")} /> : <Sound c={c} use={use} said={said} tell={tellOf} pick={pickUse} leave={(then) => { done(); then(); }} />);
  return <FormCtx.Provider value={{ ...api, p, set, own: () => null, follow: () => {} }}>
    <Modal wide title={`${say_(t, `box.${kind}`)}${name ? ` · ${name}` : ""}`} onClose={done} foot={<><button className="ghost" onClick={onClose}>{t("ui.no")}</button>{c && <button className="primary" onClick={done}>{say_(t, "done")}</button>}</>}>
      <div className="mat-dialog">
        {head}
        {(!c || other) && <div className="mat-choose" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const raw = e.dataTransfer.getData(DRAG); if (raw) choose((JSON.parse(raw) as DragItem).file); else if (e.dataTransfer.files.length) void api.drop([...e.dataTransfer.files]).then(choose); }}>
          <div className="btnrow"><button type="button" className={c ? "" : "primary"} onClick={disk}>{t("slot.disk")}</button><span className="hint">{say_(t, own.length ? "choose" : "choose.none")}</span></div>
          {own.length > 0 && <OwnGrid files={own} onTake={choose} />}</div>}
        {!other && body}
      </div>
    </Modal>
  </FormCtx.Provider>;
}

function NameBox({ value, onSet }: { value: string; onSet: (v: string) => void }) {
  return <input defaultValue={value} onBlur={(e) => e.target.value.trim() !== value && onSet(e.target.value.trim())} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />;
}

interface Part { c: Card; use: string; said: Said; tell: (x: Said) => void; pick: (use: string) => void; look?: () => void; busy?: boolean; leave?: (then: () => void) => void }

function What({ kind, said, tell, look, busy }: { kind: Media; said: Said; tell: (x: Said) => void; look?: () => void; busy?: boolean }) {
  const t = useT(), on = said.what ?? [];
  return <Pane title={say_(t, "what")} right={look && <button type="button" className="tiny mat-ai" disabled={busy} title={say_(t, "look.h")} onClick={look}>✦ {say_(t, busy ? "looking" : "look")}</button>}>
    <div className={`mat-checks ${kind}`}>{WHAT[kind].map((w) => <label key={w} className={on.includes(w) ? "on" : ""}><input type="checkbox" checked={on.includes(w)} onChange={(e) => tell({ what: e.target.checked ? [...on, w] : on.filter((x) => x !== w) })} />{say_(t, `what.${w}`)}</label>)}</div>
    <div className="hint">{say_(t, `what.h.${kind}`)}</div></Pane>;
}

function Uses({ kind, use, pick, children }: { kind: Media; use: string; pick: (u: string) => void; children?: React.ReactNode }) {
  const t = useT();
  return <Pane title={say_(t, "use")}><div className="mat-uses">{USES[kind].map((u) => <label key={u} className={u === use ? "on" : ""}><input type="radio" checked={u === use} onChange={() => pick(u)} /><span>{say_(t, `use.${u}${u === "ref" || u === "control" && kind === "image" ? `.${kind}` : ""}`)}</span>{HARD.includes(u) && <i title={say_(t, "hard.h")}>{say_(t, "hard")}</i>}</label>)}</div>
    <div className="hint">{say_(t, `use.${u_(use, kind)}.h`)}</div>{children}</Pane>;
}
const u_ = (use: string, kind: Media) => (use === "ref" ? `ref.${kind}` : use);

function Owner({ c, said, tell, voice }: { c: Card; said: Said; tell: (x: Said) => void; voice?: boolean }) {
  const { p, project } = useForm(), t = useT(), here = ownersFor(p, c.file), film = c.kind === "video";
  return <Pane title={say_(t, voice ? "whose" : film ? "owner.video" : "owner")}><select value={said.owner ?? ""} onChange={(e) => tell({ owner: e.target.value })}>
    <option value="">{say_(t, voice ? "whose.none" : film ? "owner.video.none" : "owner.none")}</option>
    {here.length > 0 && <optgroup label={say_(t, "owner.shot")}>{here.map((x) => <option key={x.file} value={x.file}>{shortName(p, x)}</option>)}</optgroup>}
    {project.characters.length > 0 && <optgroup label={say_(t, "owner.cast")}>{project.characters.filter((x) => !voice || !x.kind).map((x) => <option key={x.id} value={x.id}>@{x.name}</option>)}</optgroup>}</select>
    <div className="hint">{say_(t, voice ? "whose.h" : film ? "owner.video.h" : said.owner ? "owner.h" : "owner.none.h", { n: said.name ?? "" })}</div></Pane>;
}
function Describe({ said, tell, kind }: { said: Said; tell: (x: Said) => void; kind: Media }) {
  const t = useT();
  return <Pane title={say_(t, "desc")}><textarea rows={4} value={said.desc ?? ""} placeholder={say_(t, `desc.${kind}`)} onChange={(e) => tell({ desc: e.target.value })} /><div className="hint">{say_(t, "desc.h")}</div></Pane>;
}
const More = ({ children }: { children: React.ReactNode }) => { const t = useT(); return <details className="mat-more"><summary>{say_(t, "more")}</summary><div>{children}</div></details>; };

function Picture({ c, use, said, tell, pick, look, busy, onMade }: Part & { onMade: (file: string) => void }) {
  const { core, project, p, set } = useForm(), t = useT(), [dims, setDims] = useState("");
  const refs: string[] = (p.ref_items ?? []).filter(Boolean), item = c.role === "ref" ? refs[c.i] ?? "" : "", r = splitRef(item || c.file), only = r.tail.includes(":prompt"), keep = said.keep ?? {}, what = said.what ?? [];
  const put_ = (v: string) => set({ ref_items: refs.map((x, j) => (j === c.i ? v : x)) }), being = !what.length || what.some((w) => BEINGS.includes(w)), sizes = ["match", "512", "768", "1024", "max"];
  const mid = (p.mid_frames ?? []) as { file: string; at: number }[];
  return <>
    <div className="mat-2 wide-left"><div className="mat-view"><img src={fileUrl(core, project, c.file)} alt="" onLoad={(e) => setDims(`${e.currentTarget.naturalWidth}×${e.currentTarget.naturalHeight}`)} /><span>{dims}</span></div><What kind="image" said={said} tell={tell} look={look} busy={busy} /></div>
    <div className="mat-2"><Uses kind="image" use={use} pick={pick}>
      {c.role === "key" && <label className="mat-at">{say_(t, "at")} <input key={mid[c.i]?.at} defaultValue={mid[c.i]?.at ?? 0} onBlur={(e) => { const v = Number(e.target.value); if (Number.isFinite(v)) set({ mid_frames: mid.map((m, j) => (j === c.i ? { ...m, at: Math.max(0, v) } : m)) }); }} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} /> {say_(t, "seconds", { n: p.seconds ?? 5 })}</label>}</Uses>
      {c.role === "ref" && use !== "storyboard" ? <Pane title={say_(t, "keep")}>{Object.entries(KEEP).filter(([k]) => being || ["identity", "background"].includes(k)).map(([k, levels]) => <div key={k} className="mat-keep"><span>{say_(t, k === "identity" && !being ? "keep.look" : `keep.${k}`)}</span>
        <div>{levels.map((l) => <button key={l} type="button" className={`${(keep[k] ?? KEEP0[k]) === l ? "on" : ""} ${keep[k] ? "" : "auto"}`} onClick={() => tell({ keep: { ...keep, [k]: l } })}>{say_(t, `level.${l}`)}</button>)}</div></div>)}<div className="hint">{say_(t, "keep.h")}</div></Pane>
        : c.role === "control" ? <Make c={c} from={0} to={null} onMade={onMade} /> : <Pane title={say_(t, "keep")}><div className="hint">{say_(t, use === "storyboard" ? "keep.board" : "keep.frame")}</div></Pane>}</div>
    <div className={c.role === "ref" && use !== "storyboard" ? "mat-2" : ""}>{c.role === "ref" && use !== "storyboard" && <Owner c={c} said={said} tell={tell} />}<Describe said={said} tell={tell} kind="image" /></div>
    {c.role === "ref" && <More><div className="row2"><label className="field"><span className="field-l">{t("f.ref_size")}</span><select value={r.size || "match"} onChange={(e) => put_(joinRef({ ...r, size: e.target.value === "match" && !r.size ? "" : e.target.value }))}>{[...sizes, ...(r.size && !sizes.includes(r.size) ? [r.size] : [])].map((z) => <option key={z} value={z}>{z === "match" || z === "max" ? say_(t, `size.${z}`) : z}</option>)}</select><span className="field-h show">{say_(t, "size.h")}</span></label>
      <label className="chk" title={t("f.promptOnly.h")}><input type="checkbox" checked={only} onChange={() => put_(joinRef({ ...r, tail: only ? r.tail.replace(":prompt", "") : `${r.tail}:prompt` }))} /> {say_(t, "promptOnly")}</label></div></More>}
  </>;
}

/** The seconds of a file that are used: drag across the strip, or set them to the frame. `length`: it runs that long from where it starts. */
function Strip({ file, from, to, length, onSet, note }: { file: string; from: number; to: number | null; length?: number; onSet: (from: number, to: number | null) => void; note: string }) {
  const { core, project } = useForm(), t = useT(), box = useRef<HTMLDivElement>(null), [w, setW] = useState(600), [dur, setDur] = useState(0), [fine, setFine] = useState(false), url = fileUrl(core, project, file);
  const [live, setLive] = useState<[number, number] | null>(null);
  useEffect(() => { if (!box.current) return; const o = new ResizeObserver(([e]) => setW(Math.max(80, Math.round(e.contentRect.width)))); o.observe(box.current); return () => o.disconnect(); }, []);
  const [a, b] = live ?? [from, length ? Math.min(dur, from + length) : to ?? dur], x = (s: number) => `${dur ? Math.min(100, (s / dur) * 100) : 0}%`;
  const down = (e: React.PointerEvent) => {
    if (e.button || !dur) return;
    const r = box.current!.getBoundingClientRect(), at = (q: number) => Math.max(0, Math.min(dur, ((q - r.left) / r.width) * dur)), p0 = at(e.clientX), near = (8 / r.width) * dur;
    const fixed = length ? null : Math.abs(p0 - a) < near ? b : Math.abs(p0 - b) < near ? a : p0;                       // an edge is moved, elsewhere a new stretch is drawn
    let last: [number, number] | null = null;
    const move = (q: PointerEvent) => { const s = at(q.clientX); last = fixed === null ? [Math.min(s, Math.max(0, dur - .1)), Math.min(dur, s + (length ?? 0))] : [Math.min(fixed, s), Math.max(fixed, s)]; setLive(last); };
    const up = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); setLive(null); if (length && !last) last = [p0, p0]; if (last && (length || last[1] - last[0] > .1)) onSet(last[0] < .05 ? 0 : Number(last[0].toFixed(2)), length || last[1] > dur - .05 ? null : Number(last[1].toFixed(2))); };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
  };
  return <Pane title={say_(t, "part")} right={<span className="dim">{a.toFixed(1)}–{b.toFixed(1)} / {dur.toFixed(1)} s {(from > 0 || to !== null) && <button type="button" className="ghost tiny" onClick={() => onSet(0, null)}>{say_(t, "part.all")}</button>} <CutButton from={from} to={to} onClick={() => setFine(true)} /></span>}>
    <video hidden preload="metadata" src={url} onLoadedMetadata={(e) => setDur(e.currentTarget.duration || 0)} />
    <div className="mat-strip" ref={box} onPointerDown={down}><Wave url={url} from={0} to={dur || 1} width={w} height={48} /><i style={{ left: x(a), width: `calc(${x(b)} - ${x(a)})` }} /></div>
    <div className="hint">{note}</div>
    {fine && <ClipEditor file={file} cut={{ from, to }} length={length} onSave={(v) => onSet(v.from, length ? null : v.to)} onClose={() => setFine(false)} />}</Pane>;
}
const useTrim = (c: Card) => {
  const { p, set } = useForm(), [from, to] = p.ref_trims?.[c.file] ?? [null, null];
  return { from: Number(from) || 0, to: (to ?? null) as number | null, set: (a: number, b: number | null) => { const { [c.file]: _x, ...rest } = p.ref_trims ?? {}; set({ ref_trims: !a && b === null ? rest : { ...rest, [c.file]: [a || null, b] } }); } };
};

function Video({ c, use, said, tell, pick, look, busy, onMade }: Part & { onMade: (file: string) => void }) {
  const { core, project, p, set } = useForm(), { s } = useS(), t = useT(), cut = useTrim(c), ref = c.role === "ref", many = (p.ref_items ?? []).filter((x: string) => x && fileKind(fileOf(x)) === "video").length > 1;
  return <>
    <div className="mat-view film"><video src={fileUrl(core, project, c.file)} controls /></div>
    {(ref || c.role === "control" && !isControl(project.assets, c.file)) && <Strip file={c.file} from={cut.from} to={cut.to} onSet={(a, b) => { cut.set(a, b); if (ref && soundOf(p, c.file) === "lock") set({ audio_start: a }); }} note={say_(t, c.role === "control" ? "part.control" : "part.video")} />}
    <div className="mat-2"><What kind="video" said={said} tell={tell} look={look} busy={busy} /><Uses kind="video" use={use} pick={pick} /></div>
    {c.role === "control" && <Make c={c} from={cut.from} to={cut.to} onMade={onMade} />}
    {c.role === "extend" && <Pane title={say_(t, "extend")}><div className="row2"><Num name="extend_frames" label={s("extend_frames")} /><Num name="extend_at" label={s("extend_at")} empty placeholder={s("extend_at.e")} /></div>
      <div className="sw-checks col"><Check name="extend_no_audio" label={s("extend_no_audio")} /><Check name="extend_soft" label={s("extend_soft")} /><label className="chk"><input type="checkbox" checked={p.extend_join !== false} onChange={(e) => set({ extend_join: e.target.checked })} /> {s("extend_join")}</label></div></Pane>}
    {ref && <div className="mat-2"><Pane title={say_(t, "sound")}><div className="mat-uses">{["with", "off", "lock"].map((k) => <label key={k} className={soundOf(p, c.file) === k ? "on" : ""}><input type="radio" checked={soundOf(p, c.file) === k} onChange={() => set(setSound(p, c.file, k))} /><span>{say_(t, `sound.${k}`)}</span></label>)}</div><div className="hint">{say_(t, `sound.${soundOf(p, c.file)}.h`)}</div>{soundOf(p, c.file) === "lock" && <LockRange />}</Pane><Owner c={c} said={said} tell={tell} /></div>}
    <Describe said={said} tell={tell} kind="video" />
    {ref && <More><div className="sw-2"><Choice name="ref_tokens" options={["full", "codec", "pcrg"]} /><Field name="ref_mask" label={s("ref_mask")}><span className="sw-mask"><Slot label="" empty={s("ref_mask.e")} value={p.ref_mask ?? ""} accept={["image", "video"]} onSet={(v) => set({ ref_mask: v })} /></span></Field></div>
      <div className="hint sw-note">{s("ref_clip.h")}{many ? ` ${say_(t, "many")}` : ""}</div></More>}
  </>;
}

/** Turns an ordinary video into what a ControlNet reads, by the same means as the extraction page. */
function Make({ c, from, to, onMade }: { c: Card; from: number; to: number | null; onMade: (file: string) => void }) {
  const { core, project, p, set, motion, models, say: tell } = useForm(), { s } = useS(), t = useT(), [kind, setKind] = useState("pose"), [id, setId] = useState("");
  const jobs: Job[] = motion?.jobs ?? [], job = jobs.find((j) => j.id === id), going = !!id, ready = isControl(project.assets, c.file), nets = (models as unknown as Record<string, unknown[]> | null)?.controlnet, done = useRef(onMade);
  done.current = onMade;
  const take = (r: { file?: string; motion_video?: string } | null | undefined) => { const f = r?.file ?? r?.motion_video ?? ""; setId(""); if (f) { set({ ref_trims: Object.fromEntries(Object.entries(p.ref_trims ?? {}).filter(([k]) => k !== c.file)) }); done.current(f); } };
  useEffect(() => { if (!job || job.status === "queued" || job.status === "running") return; if (job.status === "done") take(job.meta?.result as { file?: string }); else { setId(""); if (job.status === "failed") tell?.(job.error, true); } }, [job]);      // eslint-disable-line react-hooks/exhaustive-deps
  const make = async () => {
    const span = { file: c.file, start: from, ...(to === null ? {} : { seconds: Number((to - from).toFixed(3)) }) }, P = `/api/projects/${encodeURIComponent(project.id)}`;
    setId("…");
    try {
      const r = await core.req<{ job: Job | null; asset?: Asset; result?: { motion_video: string } }>("POST", `${P}/${kind === "edges" ? "elements" : "face/motion"}`, kind === "edges" ? { ...span, what: "edges", detail: "normal" } : { ...span, kind, who: "all" });
      if (r.job) setId(r.job.id); else take(r.asset ?? r.result);
    } catch (e) { setId(""); tell?.(e instanceof Error ? e.message : String(e), true); }
  };
  return <Pane title={say_(t, "control")}>
    {ready ? <div className="hint">✓ {say_(t, "control.ready")}</div> : <><div className="hint warn">{say_(t, "control.plain")}</div>
      <div className="btnrow"><select value={kind} disabled={going} onChange={(e) => setKind(e.target.value)}>{["pose", "depth", "edges"].map((k) => <option key={k} value={k}>{say_(t, `control.${k}`)}</option>)}</select><button type="button" className="primary" disabled={going} onClick={() => void make()}>{say_(t, going ? "control.busy" : "control.make")}{job && job.progress > 0 ? ` ${Math.round(job.progress * 100)}%` : ""}</button></div>
      <div className="hint">{say_(t, "control.h")}</div></>}
    <Model name="controlnet" label={s("controlnet")} kind="controlnet" empty={s("off")} />{!!models && !nets?.length && <Lacking ids={["controlnet_union_v2_int8"]} again={models} />}
    <div className="row3">{(["controlnet_strength", "controlnet_start", "controlnet_end"] as const).map((k, i) => <Num key={k} name={k} label={s(k)} step={i ? 0.05 : 0.1} />)}</div></Pane>;
}

function Sound({ c, use, said, tell, pick, leave }: Part) {
  const { core, project, p, set, motion, keepSound, say: say2 } = useForm(), t = useT(), cut = useTrim(c), lock = c.role === "lock", [id, setId] = useState(""), heard = project.assets.find((a) => a.file === c.file)?.heard;
  const job = (motion?.jobs ?? []).find((j) => j.id === id), going = !!id && (!job || job.status === "queued" || job.status === "running");
  useEffect(() => { if (job?.status === "done") { setId(""); tell({ words: ((job.meta?.result as { lines?: { text: string }[] } | undefined)?.lines ?? []).map((x) => x.text).join("\n") }); } else if (job?.status === "failed") { setId(""); say2?.(job.error, true); } }, [job]);      // eslint-disable-line react-hooks/exhaustive-deps
  const listen = () => { if (heard) return tell({ words: heard.lines.map((x) => x.text).join("\n") }); void core.req<Job>("POST", `/api/projects/${encodeURIComponent(project.id)}/audio/listen`, { file: c.file, speech: !(said.what ?? []).includes("singing") }).then((j) => setId(j.id)).catch((e) => say2?.(e instanceof Error ? e.message : String(e), true)); };
  return <>
    <div className="mat-view sound"><audio src={fileUrl(core, project, c.file)} controls /></div>
    {lock ? <Strip key="lock" file={c.file} from={Number(p.audio_start) || 0} to={null} length={Number(p.seconds) || 5} onSet={(a) => set({ audio_start: a })} note={say_(t, "part.lock", { n: p.seconds ?? 5 })} /> : <Strip key="ref" file={c.file} from={cut.from} to={cut.to} onSet={cut.set} note={say_(t, "part.audio")} />}
    <div className="mat-2"><What kind="audio" said={said} tell={tell} /><Uses kind="audio" use={use} pick={pick} /></div>
    {lock ? <Pane title={say_(t, "lock")}><div className="row2"><LockRange />{keepSound ? <label className="field"><span className="field-l">&nbsp;</span><button type="button" title={say_(t, "follow.h")} onClick={() => leave?.(keepSound)}>{t("f.audio_follow")}</button></label> : <span />}</div><div className="hint">{say_(t, "lock.h")}</div></Pane>
      : ["ref", "voice"].includes(use) && <Owner c={c} said={said} tell={tell} voice />}
    <Pane title={say_(t, "words")} right={<button type="button" className="tiny" disabled={going} onClick={listen}>{say_(t, going ? "words.busy" : "words.get")}</button>}><textarea rows={4} value={said.words ?? ""} placeholder={say_(t, "words.e")} onChange={(e) => tell({ words: e.target.value })} /><div className="hint">{say_(t, "words.h")}</div></Pane>
    <Describe said={said} tell={tell} kind="audio" />
  </>;
}

/** Under the prompt: what is put in front of it, to be seen and switched off. */
export function Explains() {
  const { p, set, words } = useForm(), t = useT(), said = Object.values((p.material ?? {}) as Record<string, Said>).some((m) => m.what?.length || m.use || m.owner || m.desc || Object.keys(m.keep ?? {}).length), own = /^\s*(subject_definitions|retention_analysis|detailed_description)\s*:/im.test(String(p.prompt ?? ""));
  if (!words || (!said && !String(p.prompt ?? "").includes("@"))) return null;
  return <div className="mat-explain">{said && (own ? <span className="dim">{say_(t, "explain.own")}</span> : <label className="chk" title={say_(t, "explain.h")}><input type="checkbox" checked={p.explain !== false} onChange={(e) => set({ explain: e.target.checked })} /> {say_(t, "explain")}</label>)}
    <button type="button" className="ghost tiny" onClick={words}>{say_(t, "explain.see")}</button></div>;
}
