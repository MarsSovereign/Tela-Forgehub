import { useCallback, useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core, Job } from "../lib/api";
import { DRAG_MIME } from "../lib/files";
import { baseName } from "./model";
import { PanelHead, sure } from "./ui";

interface Item { id: string; role: "user" | "assistant" | "result" | "card" | "error"; text?: string; tool?: string; args?: Record<string, unknown>; state?: string; result?: string; files?: string[]; jobs?: string[] }
interface Talk { items: Item[]; busy: boolean }

const words = (v: unknown): string => (Array.isArray(v) ? v.map(words).join("、") : v && typeof v === "object" ? Object.entries(v).map(([k, x]) => `${k}: ${words(x)}`).join(" · ") : String(v));

/** Talk about the project: it edits by itself, and asks with a card before anything renders. */
export function AssistantPanel({ core, pid, stamp, jobs, shot, onClose, fail }: { core: Core; pid: string; stamp: number; jobs: Job[]; shot: { id: string; name: string } | null; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT();
  const [talk, setTalk] = useState<Talk>({ items: [], busy: false });
  const [text, setText] = useState("");
  const [files, setFiles] = useState<string[]>([]);
  const end = useRef<HTMLDivElement>(null);
  const url = `/api/projects/${encodeURIComponent(pid)}/assistant`;
  const load = useCallback(() => core.req<Talk>("GET", url).then(setTalk).catch(fail), [core, url, fail]);
  useEffect(() => { void load(); }, [load, stamp]);
  useEffect(() => { void end.current?.scrollIntoView({ block: "end" }); }, [talk.items.length, talk.busy]);
  const post = (body: object) => core.req<Talk>("POST", url, body).then(setTalk).catch(fail);
  const send = () => { if (!text.trim()) return; void post({ text: shot ? `${text.trim()}\n(${t("asst.at", { n: shot.name })} ${shot.id})` : text.trim(), files }); setText(""); setFiles([]); };
  const say = (k: string, or: string) => { const s = t(k as Key); return s === k ? or : s; };
  const name = (x: Item) => say(`asst.t.${x.tool}`, x.tool ?? "");
  return (
    <aside className="asst pane">
      <PanelHead title={<b>{t("asst.title")}</b>}><button className="ghost tiny" disabled={!talk.items.length || talk.busy} onClick={async () => await sure(t("asst.clearAsk")) && void post({ clear: true })}>{t("asst.clear")}</button><button className="ghost tiny" title={t("ui.close")} onClick={onClose}>✕</button></PanelHead>
      <div className="asst-list">
        {!talk.items.length && <div className="hint">{t("asst.empty")}</div>}
        {talk.items.map((x) => x.role === "user" ? <div key={x.id} className="asst-me">{x.text?.replace(/\n\([^\n]*\)$/, "")}{x.files?.map((f) => <div key={f} className="dim">📎 {baseName(f)}</div>)}</div>
          : x.role === "assistant" ? x.text && <div key={x.id} className="asst-it">{x.text.split(/\*\*(.+?)\*\*/g).map((v, i) => (i % 2 ? <b key={i}>{v}</b> : v))}</div>
          : x.role === "error" ? <div key={x.id} className="warnbox">{x.text}</div>
          : x.role === "result" ? <details key={x.id} className="asst-did"><summary className={x.text?.startsWith("error") ? "bad" : ""}>{x.text?.startsWith("error") ? "✕" : "✓"} {name(x)}</summary><pre>{x.text}</pre></details>
          : <div key={x.id} className={`asst-card ${x.state}`}><b>{name(x)}</b>
            {Object.entries(x.args ?? {}).map(([k, v]) => <div key={k} className="asst-arg"><span className="dim">{say(`asst.a.${k}`, k)}</span> {typeof v === "string" ? say(`asst.v.${v}`, v) : words(v)}</div>)}
            {x.state === "waiting" ? <div className="btnrow"><button className="primary" onClick={() => void post({ card: x.id, yes: true })}>{t("asst.go")}</button><button onClick={() => void post({ card: x.id, yes: false })}>{t("asst.no")}</button></div>
              : <div className="dim">{t(`asst.s.${(x.state ?? "").replace(" ", "_")}` as Key)}{x.state === "started" && ` · ${Math.round((jobs.filter((j) => x.jobs?.includes(j.id)).reduce((n, j) => n + (j.status === "done" ? 1 : j.progress), 0) / Math.max(1, x.jobs?.length ?? 1)) * 100)}%`}</div>}
            {x.state === "failed" && <div className="err">{x.result}</div>}</div>)}
        {talk.busy && <div className="dim asst-busy"><span className="dot run" /> {t("asst.busy")}</div>}
        <div ref={end} />
      </div>
      <div className="asst-in" onDragOver={(e) => e.dataTransfer.types.includes(DRAG_MIME) && e.preventDefault()} onDrop={(e) => { const f = e.dataTransfer.getData(DRAG_MIME); if (f) { e.preventDefault(); setFiles([...files, f]); } }}>
        {(shot || files.length > 0) && <div className="dim">{shot && t("asst.at", { n: shot.name })}{files.map((f) => <span key={f} className="chip">{baseName(f)} <button className="ghost tiny" onClick={() => setFiles(files.filter((x) => x !== f))}>✕</button></span>)}</div>}
        <textarea autoFocus rows={3} placeholder={t("asst.ph")} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
        <div className="btnrow">{talk.busy ? <button onClick={() => void post({ stop: true })}>■ {t("asst.stop")}</button> : <button className="primary" disabled={!text.trim()} onClick={send}>{t("asst.send")} <kbd>↵</kbd></button>}</div>
      </div>
    </aside>
  );
}
