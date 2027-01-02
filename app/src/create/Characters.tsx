import { useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import { ApiError, type Core, type Job, type ModelIndex } from "../lib/api";
import { checkpointNames, fileKind, joinRef, mainOf, splitRef, type Character, type Params, type Project } from "./model";
import { Slot, SlotScope, moved, useOrder } from "./ShotForm";
import { askSet, buildingOf, PlaceGrade, PlaceMake } from "./PlaceMake";
import { coverOf, OFTEN, usedIn } from "./places";
import { Modal, NumBox, Pick, Tabs, Thumb, type MenuItem, type MenuState, sure } from "./ui";

export interface Kept { id: string; name: string; desc: string; refs: string[]; voice: string; folder: string }
type Files = { pick: (kind: "image" | "video" | "audio" | "media") => Promise<string>; drop: (files: File[]) => Promise<string> };
type Op = (name: string, args?: Record<string, unknown>) => Promise<unknown>;

export const KINDS = ["", "place", "prop"] as const;
/** The pictures that can be drawn of each kind; the first is the one the quick way makes. */
const VIEWS = { "": ["four", "face", "body", "sheet", "moods"], place: ["wide", "reverse"], prop: ["angles", "item"] } as const;
type View = (typeof VIEWS)[keyof typeof VIEWS][number];

/** The characters, places and objects of the project, and under them the shelf they are shared from. */
export function CharacterTab({ core, project, jobs, open, openMenu, menu, fail, say }: {
  core: Core; project: Project; jobs: Job[]; open: (c: Character | null) => void; openMenu: (m: MenuState) => void; menu: (c: Character) => MenuItem[]; fail: (e: unknown) => void; say: (m: string) => void;
}) {
  const t = useT();
  const [shelf, setShelf] = useState<Kept[]>([]);
  const people = project.characters ?? [];
  useEffect(() => { core.req<Kept[]>("GET", "/api/characters").then(setShelf).catch(() => {}); }, [core, project]);
  const ctx = (e: React.MouseEvent, title: string, items: MenuItem[]) => { e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY, title, items }); };
  const bring = (k: Kept) => void core.req("POST", `/api/projects/${encodeURIComponent(project.id)}/characters/take`, { id: k.id }).then(() => say(t("char.taken", { n: k.name }))).catch(fail);
  const others = shelf.filter((k) => !people.some((c) => c.shelf === k.id));
  return <>
    <div className="subbar"><span className="dim grow">{t("char.help")}</span><button className="ghost tiny" title={t("char.new")} onClick={() => open(null)}>＋</button></div>
    <div className="pbody">
      {!people.length && <div className="hint">{t("char.none")}</div>}
      {KINDS.map((k) => [k, people.filter((c) => (c.kind ?? "") === k)] as const).filter(([, l]) => l.length).map(([k, l]) => <div key={k}>{people.some((c) => c.kind) && <div className="scene-head">{t(`char.k.${k || "person"}` as Key)}</div>}{l.map((c) => <div key={c.id} className="take row" onClick={() => open(c)} onContextMenu={(e) => ctx(e, `@${c.name}`, menu(c))}>
        <Thumb core={core} project={project} file={coverOf(project, c)} name={c.name} />
        <div style={{ minWidth: 0 }}><div>@{c.name}{c.voice ? " ♪" : ""}{shelf.some((k) => k.id === c.shelf) ? " ◆" : ""}</div><div className="dim clip1">{makingOf(jobs, project.id, c.id).length ? t("char.left", { n: makingOf(jobs, project.id, c.id).length }) : buildingOf(jobs, project.id, c.set) ? t("pl.making") : c.kind === "place" && usedIn(project, c) ? `${t("pl.used", { n: usedIn(project, c) })}${!c.grade && usedIn(project, c) >= OFTEN ? ` · ${t("pl.often")}` : ""}` : c.desc || t("char.noDesc")}</div></div>
      </div>)}</div>)}
      {others.length > 0 && <div className="scene-head">{t("char.shelf")}</div>}
      {others.map((k) => <div key={k.id} className="take row" onContextMenu={(e) => ctx(e, k.name, [{ label: t("char.take"), on: () => bring(k) }, "-", { label: t("char.unshelve"), help: t("char.unshelve.h"), danger: true, on: async () => { if (await sure(t("char.unshelveAsk", { n: k.name }))) core.req<Kept[]>("DELETE", `/api/characters/${k.id}`).then(setShelf).catch(fail); } }])}>
        <div className="pic">{k.refs[0] ? <img className="thumbv" src={core.mediaUrl(`${k.folder}/${k.refs[0]}`)} alt="" /> : <div className="audio-tile">{[...k.name][0]}</div>}</div>
        <span className="grow">{k.name}</span><button className="tiny" onClick={() => bring(k)}>{t("char.take")}</button>
      </div>)}
    </div>
  </>;
}

/** Jobs that are making something for a character right now. */
export const makingOf = (jobs: Job[], pid: string, cid: string) => jobs.filter((j) => (j.status === "queued" || j.status === "running") && j.meta?.project === pid && j.meta?.character?.id === cid);

export function CharacterDialog({ core, project, models, jobs, image, setImage, look, value, files, op, reload, openSettings, onClose, onRefmod, onDelete, fail, say }: {
  core: Core; project: Project; models: ModelIndex | null; jobs: Job[]; image: Params; setImage: (p: Params) => void; look: string; value: Partial<Character>; files: Files; op: Op; reload: () => Promise<unknown>; openSettings: () => void; onClose: () => void; onRefmod: (c: Character) => void; onDelete: (c: Character) => void;
  fail: (e: unknown) => void; say: (m: string, bad?: boolean) => void;
}) {
  const t = useT();
  const P = `/api/projects/${encodeURIComponent(project.id)}`;
  const [c, setC] = useState<Character>({ id: "", name: "", desc: "", refs: [], voice: "", refmods: [], ...value });
  const [busy, setBusy] = useState("");
  const [speaks, setSpeaks] = useState(false), [lack, setLack] = useState<string[]>([]);
  const put = (x: Partial<Character>) => { setLack((l) => l.filter((k) => !(k in x))); setC((y) => ({ ...y, ...x })); };
  const kind = c.kind ?? "", views = VIEWS[kind];
  const k = (key: string) => t((kind ? `${key}.${kind}` : key) as Key);
  // what jobs add to the stored character while this window is open joins what is being edited
  const stored = project.characters?.find((x) => x.id === c.id);
  const seen = useRef<Character | undefined>(stored);
  useEffect(() => {
    const was = seen.current;
    seen.current = stored;
    if (!stored || !was || stored === was) return;
    setC((y) => {
      const swap = new Map(Object.entries(was.looks ?? {}).filter(([v, f]) => stored.looks?.[v] && stored.looks[v] !== f).map(([v, f]) => [f, stored.looks![v]]));
      const refs = y.refs.map((r) => swap.get(r) ?? r), main = y.main?.map((r) => swap.get(r) ?? r), more = stored.refs.filter((r) => !was.refs.includes(r) && !refs.includes(r));
      const first = more.filter((r) => r === stored.looks?.[VIEWS[c.kind ?? ""][0]]);
      return { ...y, name: y.name === was.name ? stored.name : y.name, desc: y.desc === was.desc ? stored.desc : y.desc, set: stored.set, ...(stored.set && stored.set !== was.set ? { grade: stored.grade } : {}), refs: [...first, ...refs, ...more.filter((r) => !first.includes(r))].slice(0, 8), main, looks: stored.looks, refmods: [...y.refmods.map((m) => { const n = stored.refmods.find((x) => x.file === m.file && x.of); return n ? { ...m, of: n.of } : m; }), ...stored.refmods.filter((n) => n.of && !y.refmods.some((m) => m.file === n.file) && !was.refmods.some((m) => m.file === n.file))], ...(stored.voice !== was.voice ? { voice: stored.voice, voice_id: stored.voice_id } : {}) };
    });
  }, [stored]);
  /** Says what is missing and marks it; nothing is greyed out beforehand. */
  const need = (...keys: string[]) => {
    const has = { name: c.name, desc: c.desc, idea: c.idea || c.desc, voice_say: c.voice_say, line: c.line, refs: c.refs[0], image: image.checkpoint } as Record<string, string | undefined>, miss = keys.filter((x) => !has[x]?.trim());
    setLack(miss);
    if (miss.length) say(t("need.title", { x: miss.map((n) => t(`char.need.${n}` as Key)).join(" / ") }), true);
    return miss.length > 0;
  };
  const describe = async () => {
    if (busy || need("refs")) return;
    setBusy("describe");
    try { put({ desc: (await core.req<{ role_desc: string }>("POST", `${P}/write/describe`, { role_image: c.refs[0], kind })).role_desc }); } catch (e) { fail(e); } finally { setBusy(""); }
  };
  /** The recording becomes a voice that can say anything. */
  const clone = async () => {
    if (busy || need("name")) return;
    setBusy("clone");
    try {
      const made = (await core.req<{ id: string; new?: boolean }[]>("POST", "/api/voices/clone", { name: c.name.trim(), project: project.id, audio: c.voice })).find((v) => v.new);
      if (made) {
        put({ voice_id: made.id });
        if (stored?.voice === c.voice) await op("update_character", { id: c.id, voice_id: made.id });      // kept even if the window is closed without saving
        say(t("char.cloned", { c: c.name }));
      }
    } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const latest = useRef(c); latest.current = c;
  /** From one line to a whole character; what is filled in already stays. */
  const invent = async (voice: boolean): Promise<Character | null> => {
    setBusy("write");
    try {
      const { people: [w] } = await core.req<{ people: { name: string; desc: string; head?: Character["head"]; style: string; voice: string; line: string }[] }>("POST", `${P}/cast/write`, { text: c.idea ?? "", kind, voice, style: c.style || look, draft: { name: c.name, desc: c.desc, ...(kind ? {} : { voice: c.voice_say, line: c.line }) } });
      const y = latest.current, taken = (n: string) => project.characters?.some((x) => x.name === n && x.id !== y.id);      // as it is by now: it can be edited meanwhile
      let name = y.name.trim() || w.name;
      for (let i = 2; !y.name.trim() && taken(name); i++) name = `${w.name}${i}`;
      const next = { ...y, name, desc: y.desc.trim() || w.desc, head: y.desc.trim() ? y.head : w.head, style: y.style || w.style, voice_say: y.voice_say || w.voice, line: y.line || w.line };
      setC(next);
      return next;
    } catch (e) { fail(e); return null; } finally { setBusy(""); }
  };
  const store = async (x: Character): Promise<Character | null> => {
    const { id, looks: _l, shelf: _s, set: _3, ...rest } = x;          // these are the program's
    const fields = { ...rest, name: x.name.trim(), desc: x.desc.trim() };
    const made = await op(id ? "update_character" : "add_character", id ? { id, ...fields } : fields);
    if (made === undefined) return null;                        // refused, for instance a name that is taken
    const kept = { ...x, id: id || String(made) };
    setC((y) => ({ ...y, id: kept.id }));
    return kept;
  };
  const save = async (then?: (c: Character) => void) => { if (need("name")) return; const k = await store(c); if (k) { onClose(); then?.(k); } };
  /** Pictures and voice made here; they come into the character by themselves. */
  const make = async (what: View[], voice: boolean, x: Character | null = c, fresh = false) => {
    const k = x && await store(x);
    if (!k) return;
    try {
      const js = await core.req<Job[]>("POST", `${P}/characters/${k.id}/make`, { views: what, voice, fresh, image });
      say(t("char.making", { n: js.length, c: k.name }));
    } catch (e) {
      const miss = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
      if (!miss) return fail(e);
      setLack(miss.map((n) => (n === "image_model" ? "image" : n)));
      say(t("need.title", { x: miss.map((n) => t(`char.need.${n === "image_model" ? "image" : n}` as Key)).join(" / ") }), true);
    }
  };
  const going = makingOf(jobs, project.id, c.id), at = (v: string) => going.find((j) => j.meta?.character?.view === v);
  const fine = kind === "place" && c.grade === "fine", built = fine && (project.sets ?? []).some((s) => s.id === c.set && s.built);
  const main = mainOf(c), first = views[0], bring = c.bring ?? "refs";
  /** The place becomes a 3D set: out of its description and its first picture, or the user's own model. */
  const build = async (x: Character = c, path = "") => {
    if (buildingOf(jobs, project.id, x.set)) return say(t("char.busy.h"));
    const k = await store({ ...x, grade: "fine" });
    if (!k) return;
    try {
      await askSet(core, project.id, path ? "/open" : "", path ? { path, place: k.id, name: k.name } : { say: [...new Set([x.idea?.trim(), x.desc.trim()])].filter(Boolean).join("\n"), picture: x.refs[0] ?? "", place: k.id, name: k.name });
      await reload(); say(t(path ? "fl.set.opening" : "fl.set.going"));
    } catch (e) { fail(e); }
  };
  /** One press: what is empty is written, the picture that shows the most is drawn, and with `speaks` a voice is made. */
  const all = async () => {
    if (busy || going.length) return say(t("char.busy.h"));
    if (need("idea", ...(fine ? [] : ["image"]))) return;
    if (fine) { if (built) return say(t("char.allThere")); const x = c.name.trim() && c.desc.trim() ? c : await invent(false); return void (x && build(x)); }
    const voice = !kind && speaks, draw = !c.refs.includes(c.looks?.[first] ?? ""), speak = voice && !c.voice;
    if (c.name.trim() && c.desc.trim() && !draw && !speak) return say(t("char.allThere"));
    const full = c.name.trim() && c.desc.trim() && (!voice || (c.voice_say?.trim() && c.line?.trim())) ? c : await invent(voice);
    if (full && (draw || speak)) await make(draw ? [first] : [], speak, full);
  };
  const draw = (v: View) => { if (at(v)) return say(t("char.busy.h")); if (!need("name", "desc", "image")) void make([v], false); };
  const speak = (fresh: boolean) => { if (at("voice")) return say(t("char.busy.h")); if (!need("name", ...(fresh ? ["voice_say"] : []), "line")) void make([], true, c, fresh); };
  const pickMain = (f: string) => {
    if (!main.includes(f)) return put({ main: [...main, f] });
    if (main.length === 1) return say(t("char.main.one"));
    put({ main: main.filter((x) => x !== f) });
  };
  const viewOf = (f: string) => Object.entries(c.looks ?? {}).find(([, x]) => x === f)?.[0];
  const mods = (models?.refmod ?? []).map((m) => m.name), old = c.refmods.some((m) => m.of && (m.of.length !== main.length || m.of.some((f) => !main.includes(f))));
  const wait = (v: string) => { const j = at(v); return j && <span className="dim"> {j.status === "queued" ? t("queue.waiting") : `${Math.round(j.progress * 100)}%`}</span>; };
  const miss = (key: string) => (lack.includes(key) ? "miss" : "");
  return (
    <Modal keep wide title={c.id ? c.name || t("char.edit") : t("char.new")} onClose={onClose} foot={<>{c.id && <button className="danger" title={t("char.delete.h")} onClick={() => { onClose(); onDelete(c); }}>{t("char.delete")}</button>}<span className="grow" /><button onClick={onClose}>{t(c.id ? "ui.close" : "act.cancel")}</button><button className="primary" onClick={() => void save()}>{t("char.save")}</button></>}>
      <Tabs value={kind} onChange={(x) => put({ kind: x })} items={KINDS.map((x) => [x, t(`char.k.${x || "person"}` as Key)])} />
      {kind === "place" && <PlaceGrade c={c} put={put} />}
      <div className={`char-quick ${miss("idea")}`}>
        <div className="char-quick-head"><b>✦ {t("char.quick")}</b><span className="dim">{fine ? t("pl.quick.h") : k("char.quick.h")}</span></div>
        <textarea autoFocus={!c.id} rows={4} value={c.idea ?? ""} placeholder={`${k("char.idea.h")}\n\n${fine ? t("pl.quick.does") : k("char.idea.does")}`} onChange={(e) => put({ idea: e.target.value })} />
        <div className="btnrow"><button className="primary" onClick={() => void all()}>{t(busy === "write" ? "char.writing" : going.length ? "char.busy" : "char.all")}</button>
          {!kind && <label className="chk"><input type="checkbox" checked={speaks} onChange={(e) => setSpeaks(e.target.checked)} /> {t("char.speaks")}</label>}
          <span className="grow" /><span className="dim">{t("char.keeps")}</span></div>
      </div>
      <div className="row2"><label className={`field ${miss("name")}`}><span className="field-l">{t("char.name")}</span><input value={c.name} placeholder={t("char.name.h")} onChange={(e) => put({ name: e.target.value })} /></label>
        <label className="field"><span className="field-l">{t("char.style")}</span><input value={c.style ?? ""} placeholder={look.slice(0, 80) || t("char.style.h")} onChange={(e) => put({ style: e.target.value })} /></label></div>
      <label className={`field ${miss("desc")}`}><span className="field-l">{t("char.desc")}</span><textarea rows={3} value={c.desc} placeholder={k("char.desc.h")} onChange={(e) => put({ desc: e.target.value })} /></label>
      <div className="btnrow char-line"><button onClick={() => void describe()}>{t(busy === "describe" ? "ai.busy" : "char.describe")}</button></div>
      <SlotScope api={{ core, project, ...files }}>
        {kind === "place" && <PlaceMake core={core} project={project} jobs={jobs} image={image} models={models} setImage={setImage} c={c} put={put} op={op} reload={reload} openSettings={openSettings} build={() => { if (!need("name", "desc")) void build(); }} open={(path) => { if (!need("name")) void build(c, path); }} say={say} fail={fail} />}
        <span className="field-l">{t("char.refs", { n: c.refs.length })}</span>
        <div className={`slots char-refs ${miss("refs")}`}>
          {c.refs.map((r, i) => <Slot key={`${r}${i}`} label={t(viewOf(r) ? `char.v.${viewOf(r)}` as Key : "char.own")} value={r} accept={["image"]} onSet={(v) => put({ refs: v ? c.refs.map((x, j) => (j === i ? v : x)) : c.refs.filter((_, j) => j !== i), ...(c.main ? { main: c.main.map((x) => (x === r ? v : x)).filter(Boolean) } : {}), looks: Object.fromEntries(Object.entries(c.looks ?? {}).filter(([, x]) => x !== r)) })}>
            <label className={`char-main ${main.includes(r) ? "on" : ""}`} title={t("char.main.h")}><input type="checkbox" checked={main.includes(r)} onChange={() => pickMain(r)} /> {t("char.main")}</label></Slot>)}
          {c.refs.length < 8 && <Slot label={`＋ ${t("f.refs")}`} value="" accept={["image"]} onSet={(v) => v && put({ refs: [...c.refs, v] })} />}
        </div>
        <div className="hint">{t(fine ? "pl.refs.h" : "char.main.h")}</div>
        <div className="btnrow char-line"><span>{t("char.draw")}</span>{views.map((v) => <button key={v} title={t(`char.v.${v}.h` as Key)} onClick={() => draw(v)}>{c.looks?.[v] ? "↻ " : ""}{t(`char.v.${v}` as Key)}{wait(v)}</button>)}
          <span className="grow" /><span className={`char-model ${miss("image")}`}><span className="dim">{t("char.model")}</span><Pick value={String(image.checkpoint ?? "")} options={checkpointNames(models?.checkpoint ?? [], "image")} empty={t("char.model.none")} onChange={(checkpoint) => { setLack((l) => l.filter((x) => x !== "image")); setImage({ checkpoint }); }} /></span></div>
        {!kind && <div className="char-voice">
          <div className="slots"><Slot label={t("char.voice")} value={c.voice} accept={["audio"]} onSet={(voice) => put({ voice, voice_id: "" })} /></div>
          <div>
            <label className={`field ${miss("voice_say")}`}><span className="field-l">{t("char.voiceSay")}</span><textarea rows={2} value={c.voice_say ?? ""} placeholder={t("char.voiceSay.h")} onChange={(e) => put({ voice_say: e.target.value })} /></label>
            <label className={`field ${miss("line")}`}><span className="field-l">{t("char.line")}</span><input value={c.line ?? ""} placeholder={t("char.line.h")} onChange={(e) => put({ line: e.target.value })} /></label>
            <div className="btnrow"><button title={t("char.voiceMake.h")} onClick={() => speak(true)}>{c.voice_id ? "↻ " : ""}{t("char.voiceMake")}{wait("voice")}</button>
              {c.voice_id && <button onClick={() => speak(false)}>{t("char.lineAgain")}</button>}
              {c.voice && !c.voice_id && <button title={t("char.voiceFile")} onClick={() => void clone()}>{t(busy === "clone" ? "char.cloning" : "char.clone")}</button>}</div>
          </div>
        </div>}
      </SlotScope>
      <div className="field"><span className="field-l">{t("char.bring")}</span>
        <div className="char-bring">{(["refs", "refmod", "both"] as const).map((b) => <label key={b} className={bring === b ? "on" : ""}><input type="radio" checked={bring === b} onChange={() => put({ bring: b })} /> {t(`char.bring.${b}` as Key)}</label>)}</div>
        {bring !== "refs" && !c.refmods.length && <div className="hint warn">{t("char.bring.none")}</div>}</div>
      <div className="field"><span className="field-l">RefMod</span>
        {c.refmods.map((r, i) => <div key={i} className="lora-row plain"><span title={r.file}>{r.file}</span>
          <NumBox step={0.1} value={r.strength} onSet={(v) => put({ refmods: c.refmods.map((x, j) => (j === i ? { ...x, strength: v } : x)) })} /><span />
          <button className="ghost tiny" onClick={() => put({ refmods: c.refmods.filter((_, j) => j !== i) })}>×</button></div>)}
        <div className="btnrow"><button title={t("char.refmod.h")} onClick={() => { if (!need("name", "refs")) void save(onRefmod); }}>{t("char.refmod.make")}</button>
          {mods.length > 0 && <Pick value="" options={mods.filter((m) => !c.refmods.some((r) => r.file === m))} empty={`＋ ${t("char.refmod.add")}`} onChange={(file) => file && put({ refmods: [...c.refmods, { file, strength: 1 }] })} />}</div>
        {old && <div className="hint warn">{t("char.refmod.old")}</div>}</div>
      <div className="hint">{t("char.usage")}</div>
    </Modal>
  );
}

export const CONCEPTS = ["character", "object", "scene", "motion", "audio"];
const RETENTION = ["fully_preserved", "strongly_retained", "partially_preserved", "attribute_transfer"];

/** References encoded once into a file, and the files made so far. */
export function RefmodDialog({ core, project, models, init, files, onModels, onClose, fail, say }: {
  core: Core; project: Project; models: ModelIndex | null; init: Params; files: Files; onModels: (m: ModelIndex) => void; onClose: () => void; fail: (e: unknown) => void; say: (m: string) => void;
}) {
  const t = useT();
  const [p, setP] = useState<Params>({ name: "", refs: [], mask: "", concept: "character", desc: "", retention: "", size: "1mp", dtype: "", text_encoder: "", ...init });
  const put = (x: Params) => setP((y) => ({ ...y, ...x }));
  const pick = (k: string, label: Key, options: [string, string][]) => <label className="field"><span className="field-l">{t(label)}</span><select value={p[k]} onChange={(e) => put({ [k]: e.target.value })}>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>;
  const go = async (replace = false): Promise<void> => {
    try {
      const j = await core.req<Job>("POST", `/api/projects/${encodeURIComponent(project.id)}/refmod`, { ...p, refs: p.refs.map((r: string) => joinRef({ ...splitRef(r), size: "", tail: "" })), replace });
      say(t("ui.queued", { n: j.title })); onClose();
    } catch (e) {
      if (!replace && e instanceof Error && e.message.startsWith("exists:")) { if (await sure(t("refmod.replace", { n: e.message.slice(7) }))) return go(true); } else fail(e);
    }
  };
  const list = models?.refmod ?? [], order = useOrder((a, b) => put({ refs: moved(p.refs, a, b) }));
  return (
    <Modal keep title={t("refmod.title")} onClose={onClose} foot={<><button onClick={onClose}>{t("ui.close")}</button><button className="primary" onClick={() => { const miss = [...(p.name.trim() ? [] : [t("refmod.name")]), ...(p.refs.length ? [] : [t("f.refs")])]; if (miss.length) say(t("need.title", { x: miss.join(" / ") })); else void go(); }}>{t("refmod.make")}</button></>}>
      <div className="hint">{t("refmod.help")}</div>
      <div className="row2"><label className="field"><span className="field-l">{t("refmod.name")}</span><input value={p.name} onChange={(e) => put({ name: e.target.value })} /></label>{pick("concept", "refmod.concept", CONCEPTS.map((c) => [c, t(`concept.${c}` as Key)]))}</div>
      <SlotScope api={{ core, project, ...files }}><div className="slots">
        {p.refs.map((r: string, i: number) => <div key={`${r}${i}`} {...order(i)}><Slot label={String(i + 1)} value={r} accept={["image", "video", "audio"]} onSet={(v) => put({ refs: v ? p.refs.map((x: string, j: number) => (j === i ? v : x)) : p.refs.filter((_: string, j: number) => j !== i) })} /></div>)}
        <Slot label={`＋ ${t("f.refs")}`} value="" accept={["image", "video", "audio"]} onSet={(v) => v && put({ refs: [...p.refs, v] })} onMany={(v) => put({ refs: [...p.refs, ...v] })} />
        {p.refs.some((r: string) => fileKind(r) !== "audio") && <Slot label={t("f.mask_path")} value={p.mask} accept={["image", "video"]} onSet={(mask) => put({ mask })} />}
      </div></SlotScope>
      <label className="field"><span className="field-l">{t("char.desc")}</span><input value={p.desc} onChange={(e) => put({ desc: e.target.value })} /></label>
      <div className="row3">{pick("retention", "refmod.retention", [["", t("opt.default")], ...RETENTION.map((r) => [r, t(`retention.${r}` as Key)] as [string, string])])}
        {pick("size", "f.ref_size", [["1mp", "1 MP"], ["match", "match"], ["max", "max"]])}{pick("dtype", "refmod.dtype", [["", t("opt.default")], ["bf16", "bf16"], ["f16", "f16"], ["f32", "f32"]])}</div>
      <div className="field"><span className="field-l">{t("f.text_encoder")}</span><Pick value={p.text_encoder} options={(models?.text_encoder ?? []).map((m) => m.name)} empty={t("opt.default")} onChange={(text_encoder) => put({ text_encoder })} /></div>
      {list.length > 0 && <details className="sec"><summary>{t("refmod.made")} {list.length}</summary><div>{list.map((m) => <div key={m.name} className="queue-row"><span title={m.path}>{m.name} <span className="dim">{(m.size / 1048576).toFixed(1)} MB</span></span>
        <button className="ghost tiny" onClick={async () => { if (await sure(t("refmod.deleteAsk", { n: m.name }))) core.req<ModelIndex>("DELETE", `/api/refmods/${m.name.split("/").map(encodeURIComponent).join("/")}`).then(onModels).catch(fail); }}>×</button></div>)}</div></details>}
    </Modal>
  );
}
