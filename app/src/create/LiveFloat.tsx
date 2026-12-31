// The live preview: a window of its own that can be moved and resized. Every sampling step keeps its whole moving clip.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core, Job } from "../lib/api";

const FPS = 12;
const KEY = "fh.live.box";
type Box = { x: number | null; y: number | null; land: number; port: number };

export function LiveFloat({ core, job, onCancel, onHide }: { core: Core; job: Job; onCancel: () => void; onHide: () => void }) {
  const t = useT();
  const [box, setBox] = useState<Box>(() => {
    try { return { x: null, y: null, land: 420, port: 260, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") }; } catch { return { x: null, y: null, land: 420, port: 260 }; }
  });
  const [ratio, setRatio] = useState(16 / 9);
  const [look, setLook] = useState<number | null>(null);          // an earlier step being looked at; null = live
  const [at, setAt] = useState(0);
  const [paused, setPaused] = useState(false);
  const [armed, setArmed] = useState(false);
  const el = useRef<HTMLDivElement>(null);
  const [rest, setRest] = useState(190);                         // height of everything but the picture
  useLayoutEffect(() => {
    const all = el.current?.offsetHeight, pic = el.current?.querySelector<HTMLElement>(".lw-stage")?.offsetHeight;
    if (all && pic && Math.abs(all - pic - rest) > 2) setRest(all - pic);
  });
  const grab = useRef<{ kind: "move" | "size"; dx: number; dy: number } | null>(null);
  const kept = useRef(new Map<string, HTMLImageElement>());
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(box)), [box]);
  useEffect(() => { setLook(null); setPaused(false); setArmed(false); kept.current.clear(); }, [job.id]);
  useEffect(() => { if (!armed) return; const h = setTimeout(() => setArmed(false), 3000); return () => clearTimeout(h); }, [armed]);

  // Finished: it makes room for the result, unless an earlier step is being looked at.
  const hide = useRef(onHide);
  hide.current = onHide;
  useEffect(() => {
    if (job.status !== "done" || look !== null || paused) return;
    const h = setTimeout(() => { if (!el.current?.matches(":hover")) hide.current(); }, 1500);
    return () => clearTimeout(h);
  }, [job.status, look, paused]);

  const steps = job.preview_steps;
  const cur = look ?? steps.length - 1;
  const count = steps[cur]?.n ?? 0;
  const running = job.status === "running";
  // Loaded pictures are kept, so a clip runs without flicker the second time round.
  const picture = (s: number, i: number) => {
    const k = `${s}/${i}`;
    let im = kept.current.get(k);
    if (!im) { im = new Image(); im.src = core.stepUrl(job.id, s, i); kept.current.set(k, im); }
    return im;
  };
  for (let i = 0; i < count; i++) picture(cur, i);
  const total = useRef(0);
  total.current = count;
  useEffect(() => setAt(0), [cur, job.id]);
  useEffect(() => {
    if (paused) return;
    const h = setInterval(() => setAt((i) => {
      const next = i + 1 < total.current ? i + 1 : 0;
      return kept.current.get(`${cur}/${next}`)?.complete ? next : i;
    }), 1000 / FPS);
    return () => clearInterval(h);
  }, [paused, cur]);

  const land = ratio >= 1;
  // The whole window stays on screen: its buttons are at the bottom.
  const w = Math.max(180, Math.min(land ? box.land : box.port, window.innerWidth - 16, (window.innerHeight - rest - 8) * ratio));
  const h = w / ratio + rest;
  const home = document.querySelector(".monitor .screen")?.getBoundingClientRect();       // until it is moved: the monitor's corner
  const x = Math.max(0, Math.min(window.innerWidth - w - 4, box.x ?? (home?.right ?? window.innerWidth) - w - 10));
  const y = Math.max(0, Math.min(window.innerHeight - h - 4, box.y ?? (home?.top ?? 80) + 10));
  const down = (kind: "move" | "size") => (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest("button")) return;
    e.stopPropagation();
    grab.current = kind === "move" ? { kind, dx: e.clientX - x, dy: e.clientY - y } : { kind, dx: e.clientX - w, dy: 0 };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const move = (e: React.PointerEvent) => {
    const g = grab.current;
    if (!g) return;
    if (g.kind === "move") setBox((b) => ({ ...b, x: e.clientX - g.dx, y: e.clientY - g.dy }));
    else { const v = Math.max(180, Math.min(window.innerWidth - x - 8, e.clientX - g.dx)); setBox((b) => ({ ...b, x, y, [land ? "land" : "port"]: v })); }
  };
  const up = () => { grab.current = null; };
  const shown = count ? core.stepUrl(job.id, cur, Math.min(at, count - 1)) : "";

  return (
    <div className="livewin" ref={el} style={{ left: x, top: y, width: w }}>
      <div className="lw-head" onPointerDown={down("move")} onPointerMove={move} onPointerUp={up}>
        <b>{t("mon.live2")}</b><span className="dim">{running ? job.step : ""}</span><span className="grow lw-name" title={job.title}>{job.title}</span>
        <button className="ghost tiny" title={t("live.hide")} onClick={onHide}>×</button>
      </div>
      <div className="lw-stage" style={{ aspectRatio: String(ratio) }} title={t(paused ? "live.play" : "live.pause")} onClick={() => count && setPaused(!paused)}>
        {shown ? <img src={shown} alt="" draggable={false} onLoad={(e) => { const i = e.currentTarget; if (i.naturalWidth) setRatio(i.naturalWidth / i.naturalHeight); }} /> : <span className="dim">{t(running ? "live.wait" : "live.over")}</span>}
        {paused && <i className="lw-paused">▶</i>}
        {look !== null && <button className="lw-back" onClick={(e) => { e.stopPropagation(); setLook(null); }}>{t(running ? "live.back" : "live.last")}</button>}
      </div>
      {steps.length > 0 && <div className="lw-strip">{steps.map((s, i) => s.n > 0 && (
        <button key={i} className={i === cur ? "on" : ""} title={`${s.step} · ${t("live.frames", { n: s.n })}`} onClick={() => setLook(look === i || i === steps.length - 1 ? null : i)}>
          <img src={core.stepUrl(job.id, i, Math.floor((s.n - 1) / 2))} alt="" draggable={false} /><span>{i + 1}</span></button>))}</div>}
      {job.preview_info && <div className="lw-info">{job.preview_info}</div>}
      <button className={`lw-cancel ${armed ? "danger" : ""}`} disabled={!running} onClick={() => { if (armed) { setArmed(false); onCancel(); } else setArmed(true); }}>
        {t(!running ? "live.over" : armed ? "live.sure" : "live.cancel")}</button>
      <i className="lw-size" onPointerDown={down("size")} onPointerMove={move} onPointerUp={up} />
    </div>
  );
}
