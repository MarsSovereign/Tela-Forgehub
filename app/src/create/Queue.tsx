import { readable } from "../lib/errors";
import { useEffect, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core, Job, QueueState } from "../lib/api";
import { jobStep } from "./Left";

/** Seconds until the queue is empty, going by jobs like these that ran before; one of an unknown sort counts as the average. 0: nothing to go by. */
export function timeLeft(jobs: Pick<Job, "id" | "status" | "started">[], state: Pick<QueueState, "expect">, now: number) {
  const going = Object.entries(state.expect ?? {}).flatMap(([id, s]) => { const j = jobs.find((x) => x.id === id && (x.status === "running" || x.status === "queued")); return j ? [{ j, s }] : []; });
  const known = going.filter((x) => x.s > 0);
  const average = known.reduce((a, x) => a + x.s, 0) / (known.length || 1);
  return going.reduce((a, { j, s }) => a + Math.max(j.status === "running" ? average && 3 : 0, (s || average) - (j.status === "running" ? now - j.started : 0)), 0);
}

/** Running, waiting and finished jobs, with what to do once everything is done. */
export function QueuePanel({ core, jobs, state, onLog, fail }: {
  core: Core; jobs: Job[]; state: QueueState; onLog: (j: Job) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const post = (path: string, body: unknown) => core.req("POST", path, body).catch(fail);
  const running = jobs.filter((j) => j.status === "running");
  const waiting = state.order.flatMap((id) => { const j = jobs.find((x) => x.id === id && x.status === "queued"); return j ? [j] : []; });
  const past = jobs.filter((j) => j.status !== "running" && j.status !== "queued").reverse().slice(0, 40);
  const broken = jobs.filter((j) => j.status === "failed" && j.can_retry).length;
  const off = state.shutdown, left = timeLeft(jobs, state, Date.now() / 1000);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const i = setInterval(() => setNow(Date.now()), off.due ? 500 : 10000);
    return () => clearInterval(i);
  }, [off.due]);
  const first = (i: number) => { const ids = waiting.map((j) => j.id); void post("/api/queue", { order: [ids[i], ...ids.filter((_, n) => n !== i)] }); };
  const move = (i: number, by: number) => {
    const ids = waiting.map((j) => j.id);
    const [x] = ids.splice(i, 1);
    ids.splice(i + by, 0, x);
    void post("/api/queue", { order: ids });
  };
  const goOn = async () => {
    const again = await core.req<{ path: string; body: unknown; title: string }[]>("POST", "/api/queue/left", { go: true }).catch((e) => { fail(e); return []; });
    for (const r of again) await core.req("POST", r.path, r.body).catch((e) => fail(new Error(`${r.title}: ${e instanceof Error ? e.message : e}`)));   // one after another: their order counts
  };
  const cancel = (j: Job) => void core.req("DELETE", `/api/jobs/${j.id}`).catch(fail);
  return (
    <div className="queue-pop" onMouseDown={(e) => e.stopPropagation()}>
      <div className="queue-bar">
        <button className={state.paused ? "primary tiny" : "tiny"} title={t("queue.pausedH")} onClick={() => void post("/api/queue", { pause: !state.paused })}>{state.paused ? `▶ ${t("queue.resume")}` : `❙❙ ${t("queue.pause")}`}</button>
        <button className="ghost tiny" disabled={waiting.length < 2} title={t("queue.groupH")} onClick={() => void post("/api/queue", { group: true })}>{t("queue.group")}</button>
        {broken > 1 && <button className="tiny" onClick={() => void post("/api/queue", { retry: true })}>{t("queue.retryAll", { n: broken })}</button>}
        <button className="ghost tiny" disabled={!waiting.length} onClick={() => void post("/api/queue", { clear: "waiting" })}>{t("queue.clearWaiting")}</button>
        <button className="ghost tiny" disabled={!past.length} title={t("queue.clearDoneH")} onClick={() => void post("/api/queue", { clear: "finished" })}>{t("queue.clearDone")}</button>
      </div>
      {left > 0 && !state.paused && <div className="queue-row dim">{t("queue.until", { t: new Date(Date.now() + left * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }), n: left < 5400 ? t("queue.min", { n: Math.max(1, Math.round(left / 60)) }) : t("queue.hours", { n: (left / 3600).toFixed(1) }) })}</div>}
      {!!state.left?.length && <div className="queue-row left-over">
        <span>{t("queue.left", { n: state.left.reduce((a, x) => a + x.count, 0) })} <span className="dim">{state.left.slice(0, 4).map((x) => x.title + (x.count > 1 ? ` ×${x.count}` : "")).join(" · ")}{state.left.length > 4 ? " …" : ""}</span></span>
        <span><button className="primary tiny" onClick={() => void goOn()}>{t("queue.leftGo")}</button><button className="ghost tiny" onClick={() => void post("/api/queue/left", { go: false })}>{t("queue.leftDrop")}</button></span>
      </div>}
      {!running.length && !waiting.length && !past.length && !state.left?.length && <div className="queue-row dim">{t("queue.empty")}</div>}
      {running.map((j) => <div key={j.id} className="queue-row now">
        <span>{j.title} <span className="dim">{jobStep(t, j)}</span></span><button className="ghost tiny" onClick={() => cancel(j)}>{t("act.cancel")}</button>
        <span className="bar"><i style={{ width: `${j.progress * 100}%` }} /></span>
        <div className="log">{j.log.slice(-6).join("\n")}</div>
      </div>)}
      {waiting.map((j, i) => <div key={j.id} className="queue-row">
        <span>{i + 1}. {j.title} <span className="dim">{t("queue.waiting")}</span></span>
        <span>{i > 1 && <button className="ghost tiny" title={t("queue.first")} onClick={() => first(i)}>⤒</button>}<button className="ghost tiny" title={t("queue.up")} disabled={!i} onClick={() => move(i, -1)}>↑</button><button className="ghost tiny" title={t("queue.down")} disabled={i === waiting.length - 1} onClick={() => move(i, 1)}>↓</button><button className="ghost tiny" onClick={() => cancel(j)}>{t("act.cancel")}</button></span>
      </div>)}
      {past.map((j) => <div key={j.id} className="queue-row past">
        <span>{j.title} <span className="dim">{t(`queue.${j.status}` as Key)}</span></span>
        <span>{j.can_retry && j.status !== "done" && <button className="ghost tiny" onClick={() => void post(`/api/jobs/${j.id}/retry`, {})}>{t("queue.retry")}</button>}<button className="ghost tiny" onClick={() => onLog(j)}>{t("queue.log")}</button></span>
        {j.error && <span className="err">{readable(j.error, t)}</span>}
      </div>)}
      <div className="queue-bar foot">
        <label className="chk"><input type="checkbox" checked={off.armed} onChange={(e) => void post("/api/queue/shutdown", { on: e.target.checked })} /> {t("queue.off")}</label>
        {off.armed && !off.due && <><span className="dim">{t("queue.offIn")}</span><select value={off.delay} onChange={(e) => void post("/api/queue/shutdown", { on: true, delay: Number(e.target.value) })}>{[60, 180, 300, 600, 1800, 3600].map((s) => <option key={s} value={s}>{t("queue.min", { n: s / 60 })}</option>)}</select></>}
        {off.due > 0 && <><b className="warn">{t("queue.offSoon", { n: Math.max(0, Math.round(off.due - now / 1000)) })}</b><button className="primary tiny" onClick={() => void post("/api/queue/shutdown", { on: false })}>{t("queue.offCancel")}</button></>}
        {off.error && <span className="err">{off.error.startsWith("cancel:") ? t("queue.offStay", { e: off.error.slice(7) }) : t("queue.offErr", { e: off.error })}</span>}
      </div>
    </div>
  );
}
