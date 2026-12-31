import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import type { Job, ModelIndex } from "../lib/api";
import { reveal } from "../lib/files";
import { useT, type Key } from "../i18n";
import { entryOf } from "../create/absent";
import { size, type Parts as Has } from "../create/FaceMotion";
import { JobBar } from "../create/finder";
import { Row, Seg, Text, type PageProps } from "./Settings";

type Fail = (e: unknown) => void;
const USES = ["video", "swap", "remake", "image"] as const;
interface Item { id: string; name: string; category: string; filename: string; size_gb: number; section: string; must: boolean; desc: string; also: string[]; file: string; job: string; sources: string[] }

/** tela itself: which one is used, and the newest into the program's own folder. */
export function Tela({ core, s, st, sys, jobs, fail }: Omit<PageProps, "set"> & { jobs: Job[]; fail: Fail }) {
  const t = useT();
  const [up, setUp] = useState<Updates | null>(null);
  useEffect(() => { if (s.update_check) void core.req<Updates>("GET", "/api/updates").then(setUp).catch(() => {}); }, [core, s.update_check, sys?.tela_version]);
  const making = jobs.find((j) => j.meta?.part === "tela" && (j.status === "running" || j.status === "queued"));
  const ours = !!st && s.tela_exe.toLowerCase().startsWith(st.own.tela.toLowerCase() + "\\");
  const offer = !sys || !st ? "" : !sys.tela_found ? t("lib2.get") : up?.newer ? t("lib2.tela.new", { v: up.latest }) : !ours ? t("lib2.tela.here") : "";
  return (
      <div className="set-list"><div className="set-item">
        <div><span className={sys?.tela_found ? "ok" : "bad"}>{sys?.tela_found ? "✓" : "✕"}</span> <b>{sys?.tela_found ? sys.tela_version : t("lib2.tela.none")}</b>
          {sys?.tela_found && <div className="set-note">{s.tela_exe}</div>}
          {making && <><div className="set-note">{making.step || t("queue.waiting")}</div><span className="bar"><i style={{ width: `${making.progress * 100}%` }} /></span></>}</div>
        <span className="set-acts">{making ? <button className="ghost tiny" onClick={() => void core.req("DELETE", `/api/jobs/${making.id}`).catch(fail)}>{t("act.cancel")}</button>
          : offer && <button className="tiny" title={st?.own.tela} onClick={() => void core.req("POST", "/api/repair", { what: "tela" }).catch(fail)}>⇩ {offer}</button>}</span>
      </div></div>
  );
}

/** Models to download, and smaller copies made here. */
export function Library({ core, s, set, st, sys, jobs, fail, seek }: PageProps & { jobs: Job[]; fail: Fail; seek?: string }) {
  const t = useT();
  const [items, setItems] = useState<Item[] | null>(null);
  const [ticked, setTicked] = useState<string[]>([]);
  const [precision, setPrecision] = useState("int8");
  const [uses, setUses] = useState<string[]>([]);
  const [index, setIndex] = useState<ModelIndex | null>(null);
  const [q, setQ] = useState({ kind: "checkpoint", model: "", format: "int4", name: "" });
  // A finished download changes what is here.
  const over = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length;
  const load = useCallback(() => Promise.all([core.req<Item[]>("GET", "/api/library").then(setItems), core.req<ModelIndex>("GET", "/api/models").then(setIndex)]).catch(fail), [core, fail]);
  useEffect(() => { void load(); }, [load, over]);
  // The page was opened for one model: bring it into view and mark it for a moment.
  const want = seek && items ? entryOf(seek, items)?.id ?? "" : "", wanted = useRef<HTMLDivElement>(null);
  useEffect(() => { if (want) wanted.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [want]);
  const bundle = async () => { try { const ids = await core.req<string[]>("POST", "/api/library/bundle", { precision, uses }); setTicked(ids.filter((id) => !items?.find((x) => x.id === id)?.file)); } catch (e) { fail(e); } };
  const get = async (ids: string[]) => { try { await core.req("POST", "/api/library/download", { ids }); setTicked([]); await load(); } catch (e) { fail(e); } };
  const squeeze = async () => { try { await core.req("POST", "/api/library/quantize", q); setQ({ ...q, name: "" }); } catch (e) { fail(e); } };
  const total = (items ?? []).filter((x) => ticked.includes(x.id)).reduce((n, x) => n + x.size_gb, 0);
  const files = ((index as unknown as Record<string, { name: string }[]> | null)?.[q.kind] ?? []).map((m) => m.name);
  return <>
    <Row label={t("lib2.tela")} help={t("lib2.tela.h")} wide><Tela core={core} s={s} st={st} sys={sys} jobs={jobs} fail={fail} /></Row>
    <Row label={t("lib2.to")} help={t("lib2.to.h")} wide><div className="set-value">{s.model_roots[0]}</div></Row>
    <Row label={t("lib2.source")} help={t("lib2.source.h")} wide>
      <Seg value={s.download_source} onChange={(v) => set({ download_source: v })} options={[["auto", t("set.auto")], ["modelscope", "ModelScope"], ["hf_mirror", "hf-mirror"], ["huggingface", "Hugging Face"]]} />
    </Row>
    <Row label={t("lib2.bundle")} help={t("lib2.bundle.h")} wide>
      <div className="btnrow">
        <select style={{ width: "auto" }} value={precision} onChange={(e) => setPrecision(e.target.value)}>{["int8", "int4", "nvfp4"].map((p) => <option key={p} value={p}>{p.toUpperCase()}</option>)}</select>
        {USES.map((u) => <label key={u} className="chk"><input type="checkbox" checked={uses.includes(u)} onChange={(e) => setUses(e.target.checked ? [...uses, u] : uses.filter((x) => x !== u))} /> {t(`lib2.u.${u}`)}</label>)}
        <button onClick={() => void bundle()}>{t("lib2.tick")}</button>
      </div>
    </Row>
    {items && [...new Set(items.map((x) => x.section))].map((g) => { const rows = items.filter((x) => x.section === g); return (
      <Fragment key={g}>{g === "other" && <Parts core={core} jobs={jobs} fail={fail} />}<section className="lib-group"><h4>{t(`lib2.s.${g}` as Key)} <span className={`badge ${rows[0].must ? "must" : ""}`}>{t(rows[0].must ? "lib2.must" : "lib2.free")}</span></h4>
        <div className="set-note">{t(`lib2.s.${g}.h` as Key)}</div>
        <div className="set-list">{rows.map((x) => { const job = jobs.find((j) => j.id === x.job); return (
          <div key={x.id} ref={x.id === want ? wanted : undefined} className={`set-item ${x.id === want ? "seek" : ""}`}>
            <label className="lib-item"><input type="checkbox" disabled={!!x.file || !!x.job} checked={ticked.includes(x.id)} onChange={(e) => setTicked(e.target.checked ? [...ticked, x.id] : ticked.filter((i) => i !== x.id))} />
              <span><b>{x.name}</b><span className="dim"> {x.size_gb} GB</span><div className="set-note">{x.desc}</div>
                {job && <><div className="set-note">{job.step || t("queue.waiting")}</div><span className="bar"><i style={{ width: `${job.progress * 100}%` }} /></span></>}</span></label>
            <span className="set-acts">{x.file ? <button className="ghost tiny ok" title={x.file} onClick={() => void reveal(x.file)}>✓ {t("lib2.here")}</button>
              : job ? <button className="ghost tiny" onClick={() => void core.req("DELETE", `/api/jobs/${job.id}`).catch(fail)}>{t("act.cancel")}</button>
                : <button className="tiny" title={x.sources.join(" · ")} onClick={() => void get([x.id])}>⇩ {t("lib2.get")}</button>}</span>
          </div>); })}</div>
      </section></Fragment>); })}
    {ticked.length > 0 && <div className="lib-bar"><span>{t("lib2.total", { n: ticked.length, s: total.toFixed(1) })}</span><button className="primary" onClick={() => void get(ticked)}>⇩ {t("lib2.getAll")}</button></div>}
    <Row label={t("lib2.quant")} help={t("lib2.quant.h")} wide>
      <div className="form-grid">
        <select value={q.kind} onChange={(e) => setQ({ ...q, kind: e.target.value, model: "" })}><option value="checkpoint">{t("lib2.q.checkpoint")}</option><option value="text_encoder">{t("lib2.q.text_encoder")}</option></select>
        <select value={q.format} onChange={(e) => setQ({ ...q, format: e.target.value })}><option value="int4">INT4</option><option value="nvfp4">NVFP4</option></select>
        <select className="full" value={q.model} onChange={(e) => setQ({ ...q, model: e.target.value })}><option value="">{t("lib2.q.pick")}</option>{files.map((f) => <option key={f}>{f}</option>)}</select>
        <input className="full" placeholder={t("lib2.q.name")} value={q.name} onChange={(e) => setQ({ ...q, name: e.target.value })} />
      </div>
      <div className="btnrow" style={{ marginTop: 8 }}><button disabled={!q.model} onClick={() => void squeeze()}>{t("lib2.q.go")}</button></div>
    </Row>
  </>;
}

interface Doctor { ok: boolean; raw: string; checks: { name: string; ok: boolean; note: string }[] }
interface Updates { version: string; tela: string; latest: string; url: string; newer: boolean; error: string; own: { latest: string; url: string; newer: boolean } }

/** What finding, tracking and measuring in pictures runs on: not files of tela's, but fetched and kept the same way. */
function Parts({ core, jobs, fail }: { core: PageProps["core"]; jobs: Job[]; fail: Fail }) {
  const t = useT();
  const [parts, setParts] = useState<Has | null>(null), over = jobs.filter((j) => j.status !== "queued" && j.status !== "running").length;
  useEffect(() => { void core.req<Has>("GET", "/api/face").then(setParts).catch(fail); }, [core, fail, over]);
  if (!parts) return null;
  const job = jobs.find((j) => j.id === parts.job && (j.status === "queued" || j.status === "running"));
  const get = (body: object) => void core.req<Job>("POST", "/api/face/install", body).then((j) => setParts({ ...parts, job: j.id })).catch(fail);
  const row = (id: string, bytes: number, here: boolean, does: React.ReactNode) => <div key={id} className="set-item"><div><b>{t(`lib2.p.${id}` as Key)}</b><span className="dim"> {size(bytes)}</span><div className="set-note">{t(`lib2.p.${id}.h` as Key)}</div></div>
    <span className="set-acts">{here ? <span className="ok set-note">✓ {t("lib2.here")}</span> : !job && does}</span></div>;
  return <section className="lib-group"><h4>{t("lib2.s.parts")} <span className="badge">{t("lib2.free")}</span></h4><div className="set-note">{t("lib2.s.parts.h")}</div>
    <div className="set-list">
      {row("libs", parts.libraries === "cpu" ? 0.3e9 : 2e9, !!parts.libraries, <><button className="tiny" onClick={() => get({ gpu: true, libraries: true, parts: ["people"] })}>⇩ {t("lib2.p.gpu")}</button><button className="tiny" onClick={() => get({ gpu: false, libraries: true, parts: ["people"] })}>⇩ {t("lib2.p.cpu")}</button></>)}
      {row("tracks", 1.96e9, parts.models, <button className="tiny" onClick={() => get({ gpu: parts.libraries !== "cpu" })}>⇩ {t("lib2.get")}</button>)}
      {Object.entries(parts.parts).map(([k, x]) => row(k, x.bytes, x.here, <button className="tiny" onClick={() => get({ gpu: true, libraries: true, parts: [k] })}>⇩ {t("lib2.get")}</button>))}
    </div>
    {job && <JobBar j={job} />}</section>;
}

/** What the computer has, repairs, equal files, newer versions. */
export function System({ core, s, set, jobs, fail, onSetup }: PageProps & { jobs: Job[]; fail: Fail; onSetup: () => void }) {
  const t = useT();
  const [d, setD] = useState<Doctor | null>(null);
  const [raw, setRaw] = useState(false);
  const [up, setUp] = useState<Updates | null>(null);
  const [same, setSame] = useState<{ files: number; bytes: number; done?: boolean } | null>(null);
  const [busy, setBusy] = useState("");
  const fixing = jobs.filter((j) => j.kind === "download" && !j.meta?.model && (j.status === "running" || j.status === "queued"));
  const doIt = async (what: string, f: () => Promise<void>) => { setBusy(what); try { await f(); } catch (e) { fail(e); } finally { setBusy(""); } };
  const check = useCallback(() => { setD(null); return core.req<Doctor>("GET", "/api/doctor").then(setD); }, [core]);
  useEffect(() => { void check().catch(fail); }, [check, fail, fixing.length]);
  const count = (share: boolean) => doIt("same", async () => { const r = await core.req<{ files: number; bytes: number }>("POST", "/api/storage/duplicates", { share }); setSame({ ...r, done: share }); });
  return <>
    <Row label={t("sys.doctor")} help={t("sys.doctor.h")} wide>
      <div className="set-list">{!d ? <div className="set-item"><span className="dim">{t("sys.checking")}</span></div> : d.checks.map((c) => (
        <div key={c.name} className="set-item"><div><span className={c.ok ? "ok" : "bad"}>{c.ok ? "✓" : "✕"}</span> <b>{t(`sys.c.${c.name}` as Key)}</b><div className="set-note">{c.note}</div></div>
          {!c.ok && (c.name === "tela" || c.name === "ffmpeg" || c.name === "cuda") && <button disabled={fixing.length > 0} onClick={() => void core.req("POST", "/api/repair", { what: c.name }).catch(fail)}>⇩ {t("sys.fix")}</button>}</div>))}</div>
      {fixing.map((j) => <div key={j.id} className="set-note">{j.title} · {j.step || t("queue.waiting")}</div>)}
      <div className="btnrow" style={{ marginTop: 8 }}><button disabled={!d} onClick={() => void check().catch(fail)}>{t("sys.again")}</button><button disabled={!d?.raw} onClick={() => setRaw(!raw)}>{t("sys.raw")}</button><button onClick={onSetup}>{t("setup.again")}</button></div>
      {raw && d && <pre className="set-raw">{d.raw}</pre>}
    </Row>
    <Row label={t("sys.same")} help={t("sys.same.h")} wide>
      <div className="btnrow"><button disabled={!!busy} onClick={() => void count(false)}>{busy === "same" ? "…" : t("sys.count")}</button>
        {same && !same.done && same.files > 0 && <button disabled={!!busy} onClick={() => void count(true)}>{t("sys.share")}</button>}
        {same && <span className="set-note">{t(same.done ? "sys.shared" : "sys.found", { n: same.files, s: (same.bytes / 2 ** 30).toFixed(2) })}</span>}</div>
    </Row>
    <Row label={t("sys.update")} help={t("sys.update.h")}><Seg value={s.update_check ? 1 : 0} onChange={(v) => set({ update_check: !!v })} options={[[1, t("opt.on")], [0, t("opt.off")]]} /></Row>
    <div className="btnrow"><button disabled={!!busy} onClick={() => void doIt("up", async () => setUp(await core.req<Updates>("GET", "/api/updates?force=true")))}>{busy === "up" ? "…" : t("sys.look")}</button>
      {up && <span className={`set-note ${up.error ? "bad" : ""}`}>{up.error || (up.newer ? t("sys.newer", { a: up.latest, b: up.tela }) : t("sys.newest", { a: up.tela }))}</span>}
      {up && <span className="set-note">{up.own.newer ? t("sys.ownNewer", { a: up.own.latest, b: up.version }) : t("sys.own", { a: up.version })}</span>}
      {up?.own.newer && <input readOnly className="grow" value={up.own.url} onFocus={(e) => e.target.select()} />}
      {up?.newer && up.url && <input readOnly className="grow" value={up.url} onFocus={(e) => e.target.select()} />}</div>
  </>;
}

interface McpState { running: boolean; error: string; urls: string[]; token: string; tools: { name: string; about: string }[] }

/** The interface for other programs. */
export function Mcp({ core, s, set, fail }: PageProps & { fail: Fail }) {
  const t = useT();
  const [m, setM] = useState<McpState | null>(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const act = async (body?: object) => { setBusy(true); try { setM(await core.req<McpState>(body ? "POST" : "GET", "/api/mcp", body)); } catch (e) { fail(e); } finally { setBusy(false); } };
  useEffect(() => { void core.req<McpState>("GET", "/api/mcp").then(setM).catch(fail); }, [core, fail, s.mcp_enabled, s.mcp_port, s.mcp_lan]);
  const onOff = (v: boolean, save: (v: boolean) => void) => <Seg value={v ? 1 : 0} onChange={(x) => save(!!x)} options={[[1, t("opt.on")], [0, t("opt.off")]]} />;
  const token = m ? (show ? m.token : "••••••••") : "";
  const config = (key: string) => JSON.stringify({ mcpServers: { "tela-forgehub": { type: "http", url: m?.urls[0], headers: { Authorization: `Bearer ${key}` } } } }, null, 2);
  return <>
    <p className="set-lead">{t("mcp.h")}</p>
    <Row label={t("mcp.on")}>{onOff(s.mcp_enabled, (v) => set({ mcp_enabled: v }))}</Row>
    <Row label={t("mcp.port")}><Text value={String(s.mcp_port)} onSave={(v) => { const n = Number(v); if (n >= 1024 && n <= 65535) set({ mcp_port: n }); }} /></Row>
    {m && <Row label={t("mcp.state")} wide><div className={`set-note ${m.error ? "bad" : ""}`}>{m.error || (m.running ? m.urls.map((u) => <div key={u}>✓ {u}</div>) : t("opt.off"))}</div></Row>}
    <Row label={t("mcp.token")} help={t("mcp.token.h")} wide>
      <div className="set-path"><input readOnly value={token} /><button onClick={() => setShow(!show)}>{t(show ? "set.hide" : "set.show")}</button><button onClick={() => m && void navigator.clipboard.writeText(m.token)}>{t("cmd.copy")}</button><button disabled={busy} onClick={() => void act({ new_token: true })}>{t("mcp.new")}</button></div>
    </Row>
    <Row label={t("mcp.ask")} help={t("mcp.ask.h")}>{onOff(s.mcp_ask, (v) => set({ mcp_ask: v }))}</Row>
    <Row label={t("mcp.lan")} help={t("mcp.lan.h")}>{onOff(s.mcp_lan, (v) => set({ mcp_lan: v }))}</Row>
    <Row label={t("mcp.fw")} help={t("mcp.fw.h")}><div className="btnrow"><button disabled={busy || !s.mcp_lan} onClick={() => void act({ firewall: true })}>{t("mcp.fw.on")}</button><button disabled={busy} onClick={() => void act({ firewall: false })}>{t("mcp.fw.off")}</button></div></Row>
    <Row label={t("mcp.config")} help={t("mcp.config.h")} wide><pre className="set-raw">{config(token)}</pre><div className="btnrow"><button onClick={() => m && void navigator.clipboard.writeText(config(m.token))}>{t("cmd.copy")}</button></div></Row>
    <Row label={t("mcp.tools", { n: m?.tools.length ?? 0 })} wide><div className="mcp-tools">{m?.tools.map((x) => <div key={x.name}><code>{x.name}</code><span className="dim">{x.about}</span></div>)}</div></Row>
  </>;
}
