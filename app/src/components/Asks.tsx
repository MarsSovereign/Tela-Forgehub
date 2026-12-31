// A render that another program asked for over MCP: it starts only when the user allows it.
import { useState } from "react";
import { Modal } from "../create/ui";
import { useT, type Key } from "../i18n";
import type { AskItem, Core } from "../lib/api";

const words = (v: unknown): string => (Array.isArray(v) ? v.map(words).join(", ") : v && typeof v === "object" ? JSON.stringify(v) : String(v));

export function Asks({ core, items, fail }: { core: Core; items: AskItem[]; fail: (e: unknown) => void }) {
  const t = useT();
  const [always, setAlways] = useState(false);
  const x = items[0];
  if (!x) return null;
  const say = (k: string, or: string) => { const s = t(k as Key); return s === k ? or : s; };
  const answer = (yes: boolean) => { void core.req("POST", "/api/mcp", { ask: x.id, yes, always: yes && always }).catch(fail); };
  return <Modal keep title={t("mcp.asks", { x: say(`asst.t.${x.tool}`, x.tool) })} onClose={() => answer(false)}
    foot={<><button onClick={() => answer(false)}>{t("mcp.asks.no")}</button><button className="primary" onClick={() => answer(true)}>{t("mcp.asks.yes")}</button></>}>
    <div className="asks">{Object.entries(x.args).map(([k, v]) => <div key={k} className="asst-arg"><span className="dim">{say(`asst.a.${k}`, k)}</span> {words(v).slice(0, 600)}</div>)}</div>
    <label className="chk"><input type="checkbox" checked={always} onChange={(e) => setAlways(e.target.checked)} /> {t("mcp.asks.always")}</label>
  </Modal>;
}
