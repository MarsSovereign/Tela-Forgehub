// Finding people and things in a picture (SAM 3.1): asked for by a click or a name, and fetched on the user's word.
import { useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core, Job } from "../lib/api";
import { size, type Found, type Parts } from "./FaceMotion";

const over = (j?: Job) => !!j && j.status !== "queued" && j.status !== "running";

/** `on`: it is wanted now, so what is installed is looked up. */
export function useFinder({ core, pid, jobs, fail, on = true }: { core: Core; pid: string; jobs: Job[]; fail: (e: unknown) => void; on?: boolean }) {
  const [parts, setParts] = useState<Parts | null>(null);
  const ended = jobs.filter(over).length;
  useEffect(() => { if (on) core.req<Parts>("GET", "/api/face").then(setParts).catch(fail); }, [core, ended, on]);          // eslint-disable-line react-hooks/exhaustive-deps
  // finding is a short job; its answer is meta.result
  const waits = useRef(new Map<string, { ok: (x: Found) => void; no: (e: Error) => void }>());
  useEffect(() => {
    for (const [id, w] of waits.current) {
      const j = jobs.find((x) => x.id === id);
      if (!j || !over(j)) continue;
      waits.current.delete(id);
      if (j.status === "done") w.ok(j.meta?.result as Found); else w.no(new Error(j.status === "failed" ? j.error : ""));
    }
  });
  const ask = async (q: { file: string; at?: number; point?: [number, number]; thing?: boolean; text?: string }): Promise<Found> => {
    const r = await core.req<{ result: Found | null; job: Job | null }>("POST", `/api/projects/${encodeURIComponent(pid)}/face/people`, { at: 0, ...q });
    return r.result ?? new Promise((ok, no) => waits.current.set(r.job!.id, { ok, no }));
  };
  const get = (gpu: boolean) => core.req<Job>("POST", "/api/face/install", { gpu, libraries: true, parts: ["people"] }).then((j) => setParts((x) => x && { ...x, job: j.id })).catch(fail);
  return { parts, ready: !!parts?.libraries && !!parts.parts.people?.here, ask, get, install: jobs.find((j) => j.id === parts?.job) };
}

export function JobBar({ j, busy }: { j?: Job; busy?: Key }) {
  const t = useT(), at = t(`fm.at.${j?.stage}` as Key);
  return <><div className="hint">{busy && j?.status === "running" ? t(busy) : at.startsWith("fm.at.") ? t("queue.waiting") : at} {j?.step}</div><span className="fm-bar"><i style={{ width: `${(j?.progress ?? 0) * 100}%` }} /></span></>;
}

/** The buttons that fetch what is missing. */
export function GetFinder({ finder: { parts, get, install }, say }: { finder: ReturnType<typeof useFinder>; say: Key }) {
  const t = useT();
  if (!parts) return null;
  const sam = parts.parts.people?.here ? 0 : parts.parts.people?.bytes ?? 0;
  return <><div className="hint">{t(say)}</div>{parts.job ? <JobBar j={install} /> : <div className="btnrow">{parts.libraries ? <button onClick={() => void get(true)}>{t("ss.getSam", { n: size(sam) })}</button>
    : <><button onClick={() => void get(true)}>{t("ss.getGpu", { n: size(2e9 + sam) })}</button><button onClick={() => void get(false)}>{t("ss.getCpu", { n: size(.3e9 + sam) })}</button></>}</div>}</>;
}
