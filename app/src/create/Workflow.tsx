import { useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core } from "../lib/api";
import type { Params } from "./model";
import { knotsFor } from "./schedules";
import { Absent } from "./absent";
import { Modal } from "./ui";

interface Parsed { fields: Params; prompt: string; found: [string, string][]; notes: { code: string; name?: string; n?: number }[] }

/** Reads a ComfyUI workflow and shows what it found before anything goes into the shot. */
export function WorkflowImport({ core, onUse, onClose }: { core: Core; onUse: (p: Params) => void; onClose: () => void }) {
  const t = useT();
  const [text, setText] = useState("");
  const [r, setR] = useState<Parsed | null>(null);
  const [err, setErr] = useState("");
  const [withPrompt, setWithPrompt] = useState(false);
  const read = (s: string) => { setErr(""); core.req<Parsed>("POST", "/api/workflow/parse", { text: s }).then(setR).catch((e: Error) => { setR(null); setErr(e.message); }); };
  const label = (k: string) => { const x = t(`f.${k}` as Key); return x === `f.${k}` ? k : x; };
  const use = () => {
    const f = { ...r!.fields };
    if (f.scheduler_preset && f.scheduler_preset !== "custom") f.knots = knotsFor(f.scheduler_preset, Number(f.steps), String(f.shift ?? ""));
    onUse(withPrompt && r!.prompt ? { ...f, prompt: r!.prompt } : f);
  };
  return (
    <Modal title={t("wf.title")} onClose={onClose} foot={r ? <><button onClick={() => setR(null)}>{t("remind.back")}</button><button className="primary" onClick={use}>{t("wf.use")}</button></>
      : <button className="primary" disabled={!text.trim()} onClick={() => read(text)}>{t("wf.read")}</button>}>
      {!r && <>
        <div className="hint">{t("wf.h")}</div>
        <label className="btnlike">{t("wf.pick")}<input type="file" accept=".json" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void f.text().then((s) => { setText(s); read(s); }); }} /></label>
        <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { const f = e.dataTransfer.files[0]; if (f) { e.preventDefault(); void f.text().then((s) => { setText(s); read(s); }); } }} />
        {err && <div className="warnbox">{err}</div>}
      </>}
      {r && <>
        <table className="kv"><tbody>{r.found.map(([k, v]) => <tr key={k}><th>{label(k)}</th><td>{v}</td></tr>)}</tbody></table>
        {r.notes.map((n, i) => <div key={i} className="warnbox">{t(`wf.n.${n.code}` as Key, { name: n.name ?? "", n: n.n ?? 0 })}{(n.code === "noModel" || n.code === "noLora") && n.name && <Absent names={[n.name]} />}</div>)}
        {r.prompt && <><label className="chk"><input type="checkbox" checked={withPrompt} onChange={(e) => setWithPrompt(e.target.checked)} /> {t("wf.usePrompt")}</label><pre className="clip-text">{r.prompt.slice(0, 600)}</pre></>}
      </>}
    </Modal>
  );
}
