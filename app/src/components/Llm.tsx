import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { Core, LlmScene, LlmService, Settings, SkillInfo, SkillRef } from "../lib/api";
import { pickFiles, pickFolder } from "../lib/files";
import { useT, type Key } from "../i18n";
import { PLACES } from "../i18n/llm";
import { Seg, Text, type PageProps } from "./Settings";

const CLAUDE = "http://claude-code.local";
const PROGRAM = /^http:\/\/(claude-code|codex|gemini-cli|qwen-code)\.local$/;            // an AI program of this computer: no address, no key
const ON_THIS_PC = /^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(:|\/|$)/i;
const GROUPS: [string, string[]][] = [["prompt", ["video", "image", "swap"]], ["see", ["describe"]], ["story", ["split", "cast", "boards", "film", "lyrics", "translate", "publish", "set3d", "stage"]], ["help", ["assistant"]]];
const SCENE: LlmScene = { on: true, service: "", model: "", mode: "add", skills: [] };
const nameOf = (s: LlmService) => s.name || s.base.replace(/^https?:\/\/|\/.*$/g, "") || "?";
const last = (p: string) => p.split(/[\\/]/).filter(Boolean).pop() ?? p;
type Note = { text: string; bad?: boolean } | null;
type Llm = Pick<Settings, "llm_services" | "llm_default" | "llm_scenes">;

/** Letters that go to the model: of the ticked files only. */
export const charsOf = (r: SkillRef, x?: SkillInfo) => (!x ? 0 : x.kind === "file" ? x.chars ?? 0 : (x.files ?? []).filter((f) => r.files.includes(f.file)).reduce((n, f) => n + f.chars, 0));
export const refOf = (x: SkillInfo): SkillRef => ({ path: x.path, on: true, files: x.kind === "skill" ? (x.files ?? []).filter((f) => f.first).map((f) => f.file) : [] });

export function LlmPage({ core, s, set }: PageProps) {
  const t = useT();
  // Edits follow each other faster than the core answers: build each on the last one, and send them in order.
  const [v, setV] = useState<Llm>(s), now = useRef<Llm>(s), line = useRef<Promise<void>>(Promise.resolve()), open = useRef(0);
  useEffect(() => { if (!open.current) { now.current = s; setV(s); } }, [s]);
  const save = useCallback((f: (x: Llm) => Partial<Llm>) => {
    const patch = f(now.current);
    now.current = { ...now.current, ...patch };
    setV(now.current);
    open.current++;
    line.current = line.current.then(() => { open.current--; return set(patch); });
  }, [set]);
  const service = (id: string, patch: Partial<LlmService>) => save((x) => ({ llm_services: x.llm_services.map((y) => (y.id === id ? { ...y, ...patch } : y)) }));
  const scene = (id: string, f: (x: LlmScene) => Partial<LlmScene>) => save((x) => { const old = { ...SCENE, ...x.llm_scenes[id] }; return { llm_scenes: { ...x.llm_scenes, [id]: { ...old, ...f(old) } } }; });

  const [edit, setEdit] = useState(""), [shown, setShown] = useState("");
  const [programs, setPrograms] = useState<Pick<LlmService, "base" | "name" | "model">[]>([]);
  useEffect(() => { void core.req<typeof programs>("GET", "/api/llm/programs").then((x) => setPrograms(x.filter((y) => y.base !== CLAUDE))).catch(() => {}); }, [core]);
  const [freed, setFreed] = useState<Note>(null);
  const free = () => core.req<{ freed: string[]; failed: string[] }>("POST", "/api/llm/release").then((r) => setFreed(r.failed.length ? { text: t("llm.freeFailed", { x: r.failed.join(", ") }), bad: true } : { text: r.freed.length ? t("llm.freed", { x: r.freed.join(", ") }) : t("llm.freeNone") }), (e: Error) => setFreed({ text: e.message, bad: true }));
  const add = (what: Pick<LlmService, "base" | "name" | "model">) => {
    const id = Math.random().toString(36).slice(2, 8);
    save((x) => ({ llm_services: [...x.llm_services, { id, key: "", ...what }], ...(x.llm_services.length ? {} : { llm_default: id }) }));
    setEdit(id);
  };
  const drop = (id: string) => save((x) => {
    const left = x.llm_services.filter((y) => y.id !== id);
    return { llm_services: left, llm_default: x.llm_default === id ? left[0]?.id ?? "" : x.llm_default,
      llm_scenes: Object.fromEntries(Object.entries(x.llm_scenes).map(([k, y]) => [k, y.service === id ? { ...y, service: "", model: "" } : y])) };
  });

  const [infos, setInfos] = useState<Record<string, SkillInfo>>({});
  const look = useCallback(async (paths: string[]) => {
    const r = await core.req<Record<string, SkillInfo>>("POST", "/api/llm/skills", { paths });
    setInfos((x) => ({ ...x, ...r }));
    return r;
  }, [core]);
  const paths = useMemo(() => [...new Set(Object.values(v.llm_scenes).flatMap((x) => x.skills.map((y) => y.path)))].sort().join("\n"), [v.llm_scenes]);
  useEffect(() => { if (paths) void look(paths.split("\n")).catch(() => {}); }, [paths, look]);

  const fallback = v.llm_services.find((x) => x.id === v.llm_default) ?? v.llm_services[0];
  return <>
    <p className="set-lead">{t("llm.h")}</p>
    <h3 className="llm-h">{t("llm.services")}</h3>
    <div className="set-list">
      {v.llm_services.map((x) => <Service key={x.id} core={core} x={x} main={x.id === fallback?.id} open={edit === x.id} toggle={() => setEdit(edit === x.id ? "" : x.id)}
        change={(p) => service(x.id, p)} choose={() => save(() => ({ llm_default: x.id }))} drop={() => drop(x.id)} settled={() => line.current} />)}
    </div>
    <div className="btnrow"><button onClick={() => add({ name: "", base: "", model: "" })}>＋ {t("llm.addApi")}</button>{!v.llm_services.some((x) => x.base === CLAUDE) && <button onClick={() => add({ name: "Claude Code", base: CLAUDE, model: "sonnet" })}>＋ {t("set.claude")}</button>}
      {programs.filter((y) => !v.llm_services.some((x) => x.base === y.base)).map((y) => <button key={y.base} onClick={() => add(y)}>＋ {t("llm.program", { x: y.name })}</button>)}</div>
    {v.llm_services.some((x) => ON_THIS_PC.test(x.base)) && <div className="btnrow"><label className="chk" title={t("llm.free.h")}><input type="checkbox" checked={s.llm_free_gpu} onChange={(e) => void set({ llm_free_gpu: e.target.checked })} /> {t("llm.free")}</label>
      <button onClick={() => void free()}>{t("llm.freeNow")}</button>{freed && <span className={`set-note ${freed.bad ? "bad" : ""}`}>{freed.text}</span>}</div>}

    <h3 className="llm-h">{t("llm.manner")}</h3>
    <p className="set-lead">{t("llm.manner.h")}</p>
    {(["plan", "ask", "free"] as const).map((k) => <label key={k} className="chk"><input type="radio" name="manner" checked={s.assistant_manner === k} onChange={() => void set({ assistant_manner: k })} /> {t(`llm.manner.${k}`)} <span className="dim">{t(`llm.manner.${k}.h`)}</span></label>)}

    <h3 className="llm-h">{t("llm.scenes")}</h3>
    <p className="set-lead">{t("llm.scenes.h")}</p>
    <label className="chk"><input type="checkbox" checked={s.llm_auto_analyze} onChange={(e) => void set({ llm_auto_analyze: e.target.checked })} /> {t("set.autoSee")}</label>
    {GROUPS.map(([g, ids]) => <div key={g} className="llm-group">
      <h4>{t(`llm.g.${g}` as Key)}</h4>
      <div className="set-list">
        {ids.map((id) => {
          const c = { ...SCENE, ...v.llm_scenes[id] };
          const used = v.llm_services.find((y) => y.id === c.service) ?? fallback, skills = c.skills.filter((y) => y.on);
          const gone = skills.some((y) => infos[y.path]?.kind === "none");
          return <section key={id} className={`llm-scene ${c.on ? "" : "off"}`}>
            <div className="llm-head">
              <button className="llm-name" aria-expanded={shown === id} onClick={() => setShown(shown === id ? "" : id)}>
                <i>{shown === id ? "▾" : "▸"}</i><span><b>{t(`llm.s.${id}` as Key)}</b><small>{t(`llm.s.${id}.h` as Key)}</small></span>
              </button>
              <span className="llm-sum">
                <span className={c.service || c.model ? "own" : ""}>{used ? `${nameOf(used)} · ${c.model || used.model || "—"}` : "—"}</span>
                {skills.length > 0 && <span className={gone ? "bad" : "own"}>{gone ? "⚠ " : ""}{t("llm.nSkills", { n: skills.length })}{c.mode === "replace" ? ` · ${t("llm.replace")}` : ""}</span>}
              </span>
              <input type="checkbox" role="switch" className="llm-switch" checked={c.on} aria-label={t(`llm.s.${id}` as Key)} onChange={(e) => scene(id, () => ({ on: e.target.checked }))} />
            </div>
            {shown === id && <SceneBody core={core} c={c} services={v.llm_services} fallback={fallback} infos={infos} look={look} change={(f) => scene(id, f)} />}
          </section>;
        })}
      </div>
    </div>)}
  </>;
}

function Models({ core, service, value, placeholder, onSave }: { core: Core; service?: LlmService; value: string; placeholder?: string; onSave: (v: string) => void }) {
  const t = useT(), id = useId();
  const [models, setModels] = useState<string[]>([]), [note, setNote] = useState<Note>(null);
  const claude = PROGRAM.test(service?.base ?? ""), sid = service?.id;
  const list = useCallback(() => core.req<{ models: string[] }>("POST", "/api/llm/models", { service: sid }).then((r) => { setModels(r.models); return r.models.length; }), [core, sid]);
  useEffect(() => { setModels([]); setNote(null); if (claude) void list().catch(() => {}); }, [claude, list]);
  const fetch_ = () => list().then((n) => setNote({ text: t("set.modelsN", { n }) }), (e: Error) => setNote({ text: e.message, bad: true }));
  if (claude && models.length) return <select value={value} onChange={(e) => onSave(e.target.value)}>
    {placeholder !== undefined && <option value="">{placeholder}</option>}
    {[...new Set([...models, ...(value ? [value] : [])])].map((m) => <option key={m}>{m}</option>)}
  </select>;
  return <>
    <div className="set-path"><Text list={id} value={value} placeholder={placeholder} onSave={onSave} /><datalist id={id}>{models.map((m) => <option key={m} value={m} />)}</datalist>
      <button disabled={!service?.base} onClick={() => void fetch_()}>{t("set.models")}</button></div>
    {note && <div className={`set-note ${note.bad ? "bad" : ""}`}>{note.text}</div>}
  </>;
}

function Service({ core, x, main, open, toggle, change, choose, drop, settled }: {
  core: Core; x: LlmService; main: boolean; open: boolean; toggle: () => void; change: (p: Partial<LlmService>) => void; choose: () => void; drop?: () => void; settled: () => Promise<void>;
}) {
  const t = useT();
  const [note, setNote] = useState<Note>(null), [busy, setBusy] = useState(false), [show, setShow] = useState(false);
  const program = PROGRAM.test(x.base);
  const test = async () => {
    setBusy(true); setNote({ text: t("set.testing") });
    try {
      await settled();                 // what was just typed counts
      const r = await core.req<{ model: string; latency_ms: number }>("POST", "/api/llm/test", { service: x.id });
      setNote({ text: `✓ ${t("set.testOk", { m: r.model, t: (r.latency_ms / 1000).toFixed(1) })}` });
    } catch (e) { setNote({ text: e instanceof Error ? e.message : String(e), bad: true }); } finally { setBusy(false); }
  };
  return <section className="llm-scene">
    <div className="llm-head">
      <button className="llm-name" aria-expanded={open} onClick={toggle}><i>{open ? "▾" : "▸"}</i><span><b>{nameOf(x)}</b><small>{[x.model, program ? t(x.base === CLAUDE ? "set.claude.h" : "llm.program.h") : x.base].filter(Boolean).join(" · ")}</small></span></button>
      {main ? <span className="badge">{t("llm.default")}</span> : <button className="ghost" onClick={choose}>{t("llm.makeDefault")}</button>}
      <button disabled={busy || !x.base} onClick={() => void test()}>{t("set.test")}</button>
    </div>
    {note && <div className={`set-note llm-note ${note.bad ? "bad" : ""}`}>{note.text}</div>}
    {open && <div className="llm-body">
      <label>{t("llm.name")}</label><div><Text value={x.name} placeholder={nameOf(x)} onSave={(name) => change({ name })} /></div>
      {!program && <>
        <label>{t("set.base")}</label><div><div className="btnrow llm-places">{PLACES.map(([name, base]) => <button key={base} className={`tiny ${x.base === base ? "on" : "ghost"}`} title={base} onClick={() => change({ base, ...(!x.name || PLACES.some(([n]) => n === x.name) ? { name } : {}) })}>{name}</button>)}</div><Text value={x.base} placeholder="https://…/v1   http://localhost:11434/v1" onSave={(base) => change({ base })} /><div className="set-note">{t("set.other.h")}</div></div>
        <label>{t("set.key")}</label><div><div className="set-path"><Text type={show ? "text" : "password"} autoComplete="off" value={x.key} onSave={(key) => change({ key })} /><button onClick={() => setShow(!show)}>{t(show ? "set.hide" : "set.show")}</button></div><div className="set-note">{t("set.key.h")}</div></div>
      </>}
      <label>{t("set.model")}</label><div><Models core={core} service={x} value={x.model} onSave={(model) => change({ model })} /></div>
      {drop && <><span /><div><button className="ghost" onClick={drop}>{t("llm.drop")}</button></div></>}
    </div>}
  </section>;
}

function SceneBody({ core, c, services, fallback, infos, look, change }: {
  core: Core; c: LlmScene; services: LlmService[]; fallback?: LlmService; infos: Record<string, SkillInfo>; look: (p: string[]) => Promise<Record<string, SkillInfo>>; change: (f: (x: LlmScene) => Partial<LlmScene>) => void;
}) {
  const t = useT();
  const [shelf, setShelf] = useState<SkillInfo | null>(null), [note, setNote] = useState(""), [files, setFiles] = useState("");
  const used = services.find((x) => x.id === c.service) ?? fallback;
  const put = (refs: SkillRef[]) => change((x) => ({ skills: [...x.skills, ...refs.filter((r) => !x.skills.some((y) => y.path === r.path))] }));
  const skill = (path: string, f: (x: SkillRef) => Partial<SkillRef>) => change((x) => ({ skills: x.skills.map((y) => (y.path === path ? { ...y, ...f(y) } : y)) }));
  const take = async (paths: string[]) => {
    setNote(""); setShelf(null);
    if (!paths.length) return;
    try {
      const got = Object.values(await look(paths));
      const rack = got.find((x) => x.kind === "shelf"), good = got.filter((x) => x.kind === "file" || x.kind === "skill");
      if (rack) setShelf(rack);
      if (good.length) put(good.map(refOf));
      if (!rack && !good.length) setNote(t("llm.noSkill"));
    } catch (e) { setNote(e instanceof Error ? e.message : String(e)); }
  };
  const total = c.skills.filter((x) => x.on).reduce((n, x) => n + charsOf(x, infos[x.path]), 0);
  return <div className="llm-body">
    <label>{t("llm.service")}</label>
    <div><select value={services.some((x) => x.id === c.service) ? c.service : ""} onChange={(e) => { const service = e.target.value; change(() => ({ service, model: "" })); }}>
      <option value="">{t("llm.follow", { x: fallback ? nameOf(fallback) : "—" })}</option>
      {services.map((x) => <option key={x.id} value={x.id}>{nameOf(x)}</option>)}
    </select></div>
    <label>{t("set.model")}</label>
    <div><Models core={core} service={used} value={c.model} placeholder={t("llm.follow", { x: used?.model || "—" })} onSave={(model) => change(() => ({ model }))} /></div>
    <label>Skill</label>
    <div>
      {c.skills.length > 0 && <div className="set-list">
        {c.skills.map((r, i) => {
          const x = infos[r.path], n = charsOf(r, x);
          return <div key={r.path} className={`llm-skill ${r.on ? "" : "off"}`}>
            <input type="checkbox" checked={r.on} aria-label={x?.name ?? last(r.path)} onChange={(e) => { const on = e.target.checked; skill(r.path, () => ({ on })); }} />
            <div title={x?.about || r.path}>
              <b>{x?.name ?? last(r.path)}</b>{x && x.kind !== "none" && <small> {t("llm.chars", { n: n.toLocaleString() })}</small>}
              <div className="set-note">{r.path}</div>
              {x?.kind === "none" && <div className="set-note bad">{t("llm.gone")}</div>}
              {x?.kind === "skill" && (x.files?.length ?? 0) > 1 && <button className="llm-link" onClick={() => setFiles(files === r.path ? "" : r.path)}>{files === r.path ? "▾" : "▸"} {t("llm.files", { n: r.files.length, all: x.files!.length })}</button>}
              {files === r.path && x?.files?.map((f) => <label key={f.file} className="llm-file">
                <input type="checkbox" checked={r.files.includes(f.file)} onChange={(e) => { const on = e.target.checked; skill(r.path, (y) => ({ files: x.files!.map((z) => z.file).filter((z) => (z === f.file ? on : y.files.includes(z))) })); }} />
                <span>{f.file}</span><small>{f.chars.toLocaleString()}</small></label>)}
            </div>
            <span className="set-acts">
              <button className="ghost" title={t("set.up")} disabled={!i} onClick={() => change((y) => { const l = [...y.skills]; [l[i - 1], l[i]] = [l[i], l[i - 1]]; return { skills: l }; })}>↑</button>
              <button className="ghost" title={t("set.remove")} onClick={() => change((y) => ({ skills: y.skills.filter((z) => z.path !== r.path) }))}>✕</button>
            </span>
          </div>;
        })}
      </div>}
      <div className="btnrow">
        <button onClick={() => void pickFiles("text", true).then(take)}>＋ {t("llm.addFile")}</button>
        <button onClick={() => void pickFolder().then((p) => take(p ? [p] : []))}>＋ {t("llm.addFolder")}</button>
        {total > 0 && <span className="set-note">{t("llm.total", { n: total.toLocaleString() })}</span>}
      </div>
      {note && <div className="set-note bad">{note}</div>}
      {shelf && <Shelf x={shelf} have={c.skills.map((y) => y.path)} close={() => setShelf(null)} add={(p) => void take(p)} />}
      {!c.skills.length && !shelf && <div className="set-note">{t("llm.skill.h")}</div>}
    </div>
    {c.skills.length > 0 && <>
      <label>{t("llm.mode")}</label>
      <div><Seg value={c.mode} onChange={(mode) => change(() => ({ mode }))} options={[["add", t("llm.add")], ["replace", t("llm.replace")]]} /><div className="set-note">{t(`llm.${c.mode}.h`)}</div></div>
    </>}
  </div>;
}

/** A folder that holds many skills: choose some of them. */
function Shelf({ x, have, close, add }: { x: SkillInfo; have: string[]; close: () => void; add: (paths: string[]) => void }) {
  const t = useT();
  const [q, setQ] = useState(""), [on, setOn] = useState<string[]>([]);
  const rows = (x.skills ?? []).filter((y) => `${y.name} ${y.about}`.toLowerCase().includes(q.trim().toLowerCase()));
  return <div className="llm-shelf">
    <div className="set-path"><input autoFocus value={q} placeholder={t("llm.find", { n: x.skills?.length ?? 0 })} onChange={(e) => setQ(e.target.value)} /><button className="ghost" title={t("ui.close")} onClick={close}>✕</button></div>
    <div className="llm-rows">{rows.map((y) => <label key={y.path} title={y.path}>
      <input type="checkbox" disabled={have.includes(y.path)} checked={have.includes(y.path) || on.includes(y.path)} onChange={(e) => { const v = e.target.checked; setOn((l) => (v ? [...l, y.path] : l.filter((z) => z !== y.path))); }} />
      <span><b>{y.name}</b><small>{y.about}</small></span></label>)}</div>
    <div className="btnrow"><button disabled={!on.length} onClick={() => add(on)}>{t("llm.addN", { n: on.length })}</button></div>
  </div>;
}
