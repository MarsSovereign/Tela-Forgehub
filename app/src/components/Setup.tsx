// The first steps: is the computer up to it, tela, the models that are here already, the ones still missing. Every step can be left out.
import { useEffect, useMemo, useState } from "react";
import type { Core, Job, ModelIndex, Need, Settings } from "../lib/api";
import { useT, type Key } from "../i18n";
import { useSys } from "../lib/sys";
import { Tela } from "./Manage";
import { PathField, Roots, Row, Seg, useStore } from "./Settings";
import "./settings.css";

const STEPS = ["pc", "tela", "have", "get"] as const;
const USES = ["video", "swap", "remake", "image"] as const;
type Fail = (e: unknown) => void;
interface Item { id: string; name: string; size_gb: number; job: string; file: string }
interface Pc { gpu: { ok: boolean; name: string; gb: number }; driver: { ok: boolean; cuda: string; least: string }; ram: { ok: null; gb: number }; disk: { ok: null; gb: number; at: string }; net: { ok: boolean; hosts: Record<string, boolean> } }

/** One line above the workspace, as long as something a render needs is missing. */
export function NeedStrip({ need, onOpen }: { need: Need; onOpen: () => void }) {
  const t = useT(), [gone, setGone] = useState(false);
  if (gone) return null;
  return <div className="need-strip"><span>{t("setup.lacks", { x: need.items.filter((x) => !x.ok).map((x) => t(`need.i.${x.id}` as Key)).join(t("setup.and")) })}</span>
    <button className="tiny" onClick={onOpen}>{t("setup.fill")}</button><button className="ghost tiny" title={t("setup.hide")} onClick={() => setGone(true)}>✕</button></div>;
}

export function Setup({ core, settings, jobs, need, onChange, onModels, onClose, fail }: {
  core: Core; settings: Settings; jobs: Job[]; need: Need | null; onChange: (s: Settings) => void; onModels: (m: ModelIndex) => void; onClose: () => void; fail: Fail;
}) {
  const t = useT(), sys = useSys();
  // Opened again: at the step where something is missing.
  const [at, setAt] = useState(() => (!settings.setup_done || !need || need.ok ? 0 : need.items.some((x) => !x.ok && (x.id === "tela" || x.id === "ffmpeg")) ? 1 : 3)), step = STEPS[at];
  const { st, set, rescan } = useStore({ core, settings, onChange, onModels, fail });
  const close = () => { if (!settings.setup_done) void set({ setup_done: true }); onClose(); };
  const ok = (id: string) => need?.items.find((x) => x.id === id)?.ok ?? false;
  const models = (need?.items ?? []).filter((x) => x.id !== "tela" && x.id !== "ffmpeg");
  const good: Record<(typeof STEPS)[number], boolean> = { pc: false, tela: ok("tela") && ok("ffmpeg"), have: false, get: models.length > 0 && models.every((x) => x.ok) };
  return <div className="modal-back" onKeyDown={(e) => e.stopPropagation()}>
    <div className="set setup" role="dialog" aria-label={t("setup.title")}>
      <nav><h3>{t("setup.title")}</h3>{STEPS.map((k, i) => <button key={k} className={i === at ? "on" : ""} onClick={() => setAt(i)}>{i + 1}. {t(`setup.${k}`)}{good[k] && <span className="ok"> ✓</span>}</button>)}</nav>
      <main key={step}>
        <header><h2>{t(`setup.${step}`)}</h2><span className="grow" /><button className="ghost" title={t("ui.close")} onClick={close}>✕</button></header>
        <div className="set-body"><p className="set-lead">{t(`setup.${step}.h`)}</p>
          {step === "pc" && <Computer core={core} fail={fail} />}
          {step === "tela" && <>
            <Row label={t("lib2.tela")} help={t("lib2.tela.h")} wide><Tela core={core} s={settings} st={st} sys={sys} jobs={jobs} fail={fail} /></Row>
            <Row label={t("setup.own")} help={t("setup.own.h")} wide><PathField value={settings.tela_exe} onSave={(v) => set({ tela_exe: v })} note={settings.tela_exe && sys && !sys.tela_found ? t("set.missing") : ""} bad /></Row>
            <Row label="FFmpeg" help={t("setup.ffmpeg.h")} wide><Ffmpeg core={core} here={ok("ffmpeg")} path={st?.ffmpeg.path ?? ""} jobs={jobs} fail={fail} /></Row></>}
          {step === "have" && <>
            <Row label={t("set.roots")} help={t("set.roots.h")} wide><Roots s={settings} set={set} st={st} rescan={rescan} fail={fail} /></Row>
            <Row label={t("setup.found")} wide><Kinds list={models} /></Row></>}
          {step === "get" && <><Row label={t("setup.found")} wide><Kinds list={models} /></Row><Fill core={core} need={need} jobs={jobs} fail={fail} /></>}
        </div>
        <footer className="setup-foot">{at < STEPS.length - 1 && <button className="ghost" onClick={close}>{t("setup.later")}</button>}<span className="grow" />
          {at > 0 && <button onClick={() => setAt(at - 1)}>{t("setup.back")}</button>}
          {at < STEPS.length - 1 ? <button className="primary" onClick={() => setAt(at + 1)}>{t("setup.next")}</button> : <button className="primary" onClick={close}>{t("setup.done")}</button>}</footer>
      </main>
    </div>
  </div>;
}

function Line({ ok, name, note }: { ok: boolean | null; name: string; note: string }) {
  return <div className="set-item"><div><span className={ok === null ? "dim" : ok ? "ok" : "bad"}>{ok === null ? "·" : ok ? "✓" : "✕"}</span> <b>{name}</b><div className="set-note">{note}</div></div></div>;
}

function Computer({ core, fail }: { core: Core; fail: Fail }) {
  const t = useT(), [pc, setPc] = useState<Pc | null>(null), [n, setN] = useState(0);
  useEffect(() => { setPc(null); void core.req<Pc>("GET", "/api/setup/pc").then(setPc).catch(fail); }, [core, fail, n]);
  return <><div className="set-list">{!pc ? <div className="set-item"><span className="dim">{t("sys.checking")}</span></div> : <>
    <Line ok={pc.gpu.ok} name={t("sys.c.gpu")} note={pc.gpu.ok ? `${pc.gpu.name} · ${pc.gpu.gb} GB` : t("setup.pc.noGpu")} />
    <Line ok={pc.driver.ok} name={t("setup.pc.driver")} note={t(pc.driver.ok ? "setup.pc.driverOk" : "setup.pc.driverOld", { a: pc.driver.cuda || "—", b: pc.driver.least })} />
    <Line ok={null} name={t("sys.c.ram")} note={t("setup.pc.ram", { n: pc.ram.gb })} />
    <Line ok={null} name={t("setup.pc.disk")} note={t("setup.pc.diskFree", { n: pc.disk.gb, p: pc.disk.at })} />
    <Line ok={pc.net.ok} name={t("setup.pc.net")} note={Object.entries(pc.net.hosts).map(([k, v]) => `${k} ${v ? "✓" : "✕"}`).join("　")} /></>}</div>
    <div className="btnrow" style={{ marginTop: 8 }}><button disabled={!pc} onClick={() => setN(n + 1)}>{t("sys.again")}</button></div></>;
}

function Ffmpeg({ core, here, path, jobs, fail }: { core: Core; here: boolean; path: string; jobs: Job[]; fail: Fail }) {
  const t = useT(), job = jobs.find((j) => j.meta?.part === "ffmpeg" && (j.status === "running" || j.status === "queued"));
  return <div className="set-list"><div className="set-item"><div><span className={here ? "ok" : "bad"}>{here ? "✓" : "✕"}</span> <b>{here ? "FFmpeg" : t("lib2.tela.none")}</b>
    {here && <div className="set-note">{path}</div>}{job && <><div className="set-note">{job.step || t("queue.waiting")}</div><span className="bar"><i style={{ width: `${job.progress * 100}%` }} /></span></>}</div>
    {!here && !job && <span className="set-acts"><button className="tiny" onClick={() => void core.req("POST", "/api/repair", { what: "ffmpeg" }).catch(fail)}>⇩ {t("lib2.get")}</button></span>}</div></div>;
}

function Kinds({ list }: { list: Need["items"] }) {
  const t = useT();
  return <div className="set-list">{list.map((x) => <div key={x.id} className="set-item"><div><span className={x.ok ? "ok" : "bad"}>{x.ok ? "✓" : "✕"}</span> <b>{t(`need.i.${x.id}` as Key)}</b> <span className="set-note">{t(`need.i.${x.id}.h` as Key)}</span></div></div>)}</div>;
}

/** Uses and a precision are chosen; only what is not here in any precision is listed. */
function Fill({ core, need, jobs, fail }: { core: Core; need: Need | null; jobs: Job[]; fail: Fail }) {
  const t = useT(), [uses, setUses] = useState<string[]>([]), [precision, setPrecision] = useState(""), [ids, setIds] = useState<string[] | null>(null), [items, setItems] = useState<Item[]>([]);
  const over = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length, load = useMemo(() => () => core.req<Item[]>("GET", "/api/library").then(setItems).catch(fail), [core, fail]);
  useEffect(() => { void load(); }, [load, over]);
  useEffect(() => { if (uses.length && precision) void core.req<string[]>("POST", "/api/need/fill", { precision, uses }).then(setIds).catch(fail); else setIds(null); }, [core, fail, uses, precision, need]);
  const rows = (ids ?? []).flatMap((id) => items.find((x) => x.id === id) ?? []), open = rows.filter((x) => !x.job && !x.file);
  const get = async () => { try { await core.req("POST", "/api/library/download", { ids: open.map((x) => x.id) }); await load(); } catch (e) { fail(e); } };
  return <>
    <Row label={t("setup.uses")} help={t("setup.uses.h")} wide><div className="btnrow">{USES.map((u) => <label key={u} className="chk"><input type="checkbox" checked={uses.includes(u)} onChange={(e) => setUses(e.target.checked ? [...uses, u] : uses.filter((x) => x !== u))} /> {t(`lib2.u.${u}`)}</label>)}</div></Row>
    <Row label={t("setup.precision")} wide><Seg value={precision} onChange={setPrecision} options={[["int4", "INT4", t("setup.p.int4")], ["nvfp4", "NVFP4", t("setup.p.nvfp4")], ["int8", "INT8", t("setup.p.int8")]]} /></Row>
    {ids && <Row label={t("setup.list")} wide>{!rows.length ? <div className="set-note ok">✓ {t("setup.nothing")}</div> : <>
      <div className="set-list">{rows.map((x) => { const j = jobs.find((y) => y.id === x.job); return <div key={x.id} className="set-item"><div><b>{x.name}</b><span className="dim"> {x.size_gb} GB</span>{j && <><div className="set-note">{j.step || t("queue.waiting")}</div><span className="bar"><i style={{ width: `${j.progress * 100}%` }} /></span></>}</div></div>; })}</div>
      {open.length > 0 && <div className="btnrow" style={{ marginTop: 8 }}><button className="primary" onClick={() => void get()}>⇩ {t("setup.getN", { n: open.length, s: open.reduce((a, x) => a + x.size_gb, 0).toFixed(1) })}</button></div>}
      <div className="set-note">{t("setup.goesOn")}</div></>}</Row>}
  </>;
}
