import { useSys } from "../lib/sys";
import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { fileKind, fileUrl, type Project } from "./model";

export type MenuItem =
  | "-"
  | { label: string; help?: string; key?: string; disabled?: string; danger?: boolean; on?: () => void };
export interface MenuState { x: number; y: number; title?: string; items: MenuItem[] }

/** Title line plus one line of help; an item that cannot be used stays visible and says why. */
export function Menu({ state, onClose }: { state: MenuState; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ x: state.x, y: state.y });
  useEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos({ x: Math.max(4, Math.min(state.x, window.innerWidth - r.width - 8)), y: Math.max(4, Math.min(state.y, window.innerHeight - r.height - 8)) });
  }, [state]);
  useEffect(() => {
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent && e.key !== "Escape") return;
      if (e.type === "mousedown" && ref.current?.contains(e.target as Node)) return;
      onClose();
    };
    const events = ["mousedown", "keydown", "blur"];
    events.forEach((n) => window.addEventListener(n, close));
    return () => events.forEach((n) => window.removeEventListener(n, close));
  }, [onClose]);
  const items = state.items.filter((x, i, all) => x !== "-" || (i > 0 && i < all.length - 1 && all[i - 1] !== "-"));      // parts of a menu may be empty
  return (
    <div className="ctx" ref={ref} style={{ left: pos.x, top: pos.y }} onContextMenu={(e) => e.preventDefault()}>
      {state.title && <div className="ctx-title">{state.title}</div>}
      {items.map((it, i) =>
        it === "-" ? <div key={i} className="ctx-sep" /> : (
          <button key={i} className={`ctx-item ${it.danger ? "danger" : ""}`} disabled={!!it.disabled} onClick={() => { onClose(); it.on?.(); }}>
            <span className="ctx-label">{it.label}</span>
            {it.key && <kbd>{it.key}</kbd>}
            {(it.disabled || it.help) && <span className="ctx-help">{it.disabled ?? it.help}</span>}
          </button>
        ))}
    </div>
  );
}

export function DropButton({ label, items, openMenu, className }: { label: React.ReactNode; items: MenuItem[]; openMenu: (m: MenuState) => void; className?: string }) {
  return (
    <button className={className ?? "ghost"} onClick={(e) => {
      const r = e.currentTarget.getBoundingClientRect();
      openMenu({ x: r.left, y: r.bottom + 4, items });
    }}>{label} ▾</button>
  );
}

export function Tabs<T extends string>({ value, items, onChange }: { value: T; items: [T, string][]; onChange: (v: T) => void }) {
  return <div className="ptabs">{items.map(([k, l]) => <button key={k} className={k === value ? "on" : ""} onClick={() => onChange(k)}>{l}</button>)}</div>;
}

export function PanelHead({ title, children, onCollapse, side }: { title: React.ReactNode; children?: React.ReactNode; onCollapse?: () => void; side?: "left" | "right" | "bottom" }) {
  const t = useT();
  return (
    <div className="phead">
      <span className="phead-title">{title}</span><span className="grow" />{children}
      {onCollapse && <button className="ghost tiny" title={t("view.collapse")} onClick={onCollapse}>{side === "left" ? "⟨" : side === "right" ? "⟩" : "⌄"}</button>}
    </div>
  );
}

/** keep: something is being filled in, so a click beside it does not close it. */
export function Modal({ title, children, foot, onClose, wide, keep }: { wide?: boolean; keep?: boolean; title: string; children: React.ReactNode; foot?: React.ReactNode; onClose: () => void }) {
  const t = useT();
  const back = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {              // the topmost one only; a menu or a word being typed takes the key first
      if (e.key !== "Escape" || e.isComposing || document.querySelector(".ctx") || [...document.querySelectorAll(".modal-back")].pop() !== back.current) return;
      e.stopImmediatePropagation();
      close.current();
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  return (
    <div className="modal-back" ref={back} onMouseDown={(e) => !keep && e.target === e.currentTarget && onClose()}>
      <div className={`modal-box ${wide ? "wide" : ""}`}><h3>{title}</h3>{children}<div className="modal-foot">{foot ?? <button onClick={onClose}>{t("ui.close")}</button>}</div></div>
    </div>
  );
}

let put: (q: { text: string; done: (yes: boolean) => void } | null) => void = () => {};

/** Asks before something that cannot be brought back. Not window.confirm: in the desktop program that one answers later, and `if (…)` takes it for yes. */
export const sure = (text: string) => new Promise<boolean>((done) => put({ text, done }));

/** Where `sure` shows its question; once, last in the program. */
export function Sure() {
  const t = useT();
  const [q, setQ] = useState<{ text: string; done: (yes: boolean) => void } | null>(null);
  useEffect(() => { put = (next) => setQ((old) => { old?.done(false); return next; }); return () => { put = () => {}; }; }, []);
  if (!q) return null;
  const end = (yes: boolean) => { q.done(yes); setQ(null); };
  return <Modal title={t("ui.sure")} onClose={() => end(false)} foot={<><button onClick={() => end(false)}>{t("ui.no")}</button><button className="primary danger" autoFocus onClick={() => end(true)}>{t("ui.ok")}</button></>}><p>{q.text}</p></Modal>;
}

/** A number that is saved while it is typed. "-", "0." and an empty box are left alone until they are a number. */
export function NumBox({ value, step = 1, disabled, onSet }: { value: number; step?: number; disabled?: boolean; onSet: (v: number) => void }) {
  const [text, setText] = useState<string | null>(null);
  const put = (x: string) => { setText(x); if (x.trim() && Number.isFinite(Number(x))) onSet(Number(x)); };
  return <input inputMode="decimal" disabled={disabled} value={text ?? value ?? ""} onFocus={() => setText(String(value ?? ""))} onBlur={() => setText(null)} onChange={(e) => put(e.target.value)}
    onKeyDown={(e) => { if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return; e.preventDefault(); put(String(Number((Number(value ?? 0) + (e.key === "ArrowUp" ? step : -step)).toFixed(4)))); }} />;
}

/** One text question; resolves on OK. */
/** One line of text; with `place` also a folder, which starts as the usual one. */
export function Ask({ title, initial, onDone, onClose }: { title: string; initial: string; onDone: (v: string) => void; onClose: () => void }) {
  const t = useT();
  const [v, setV] = useState(initial);
  const ok = () => { if (v.trim()) { onClose(); onDone(v.trim()); } };
  return (
    <Modal title={title} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" onClick={ok}>{t("ui.ok")}</button></>}>
      <input autoFocus style={{ width: "100%" }} value={v} onChange={(e) => setV(e.target.value)} onFocus={(e) => e.target.select()}
        onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter" && !e.nativeEvent.isComposing) ok(); if (e.key === "Escape") onClose(); }} />
    </Modal>
  );
}

/** A frame of a video as a picture. The video itself is only there while the pointer rests on it, and plays from..to. */
export function VideoStill({ url, className, play = true, from = 0, to }: { url: string; className?: string; play?: boolean; from?: number; to?: number }) {
  const [on, setOn] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const off = () => { clearTimeout(timer.current); setOn(false); };
  const still = `${url}&thumb=1&at=${(from + 0.4).toFixed(2)}`;
  if (on) return <video className={className} src={`${url}#t=${from.toFixed(2)}`} poster={still} muted autoPlay loop={to === undefined} onMouseLeave={off}
    onTimeUpdate={(e) => { if (to !== undefined && e.currentTarget.currentTime >= to - 0.03) e.currentTarget.currentTime = from; }} />;
  return <img className={className} src={still} alt="" loading="lazy" draggable={false} onMouseEnter={play ? () => { timer.current = setTimeout(() => setOn(true), 200); } : undefined} onMouseLeave={off} />;
}

/** Still picture of a project file; a video plays while the pointer is on it. */
export function Thumb({ core, project, file, play, name = "" }: { core: Core; project: Project; file: string; play?: boolean; name?: string }) {
  const kind = fileKind(file);
  if (!file) return <div className="pic">{name && <div className="audio-tile">{[...name][0]}</div>}</div>;
  if (kind === "audio") {
    const cover = project.assets.find((a) => a.file === file)?.cover;
    return <div className="pic">{cover ? <img className="thumbv" src={`${fileUrl(core, project, cover)}&thumb=1`} alt="" draggable={false} /> : <div className="audio-tile">♪</div>}</div>;
  }
  const url = fileUrl(core, project, file);
  return (
    <div className="pic">
      {kind === "image" ? <img className="thumbv" src={`${url}&thumb=1`} alt="" draggable={false} /> : (
        <VideoStill className="thumbv" url={url} play={!!play} />
      )}
    </div>
  );
}

/** Dropdown with a search box, for long model and LoRA lists. */
export function Pick({ value, options, onChange, empty }: { value: string; options: string[]; onChange: (v: string) => void; empty?: string }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const choose = (v: string) => { onChange(v); setOpen(false); setQ(""); };
  const rows = [...(empty !== undefined && !words.length ? [""] : []), ...options.filter((o) => words.every((w) => o.toLowerCase().includes(w)))];
  const [at, setAt] = useState(-1);                              // the row the keyboard is on
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => { if (open) { setAt(-1); list.current?.scrollIntoView({ block: "nearest" }); } }, [open]);
  useEffect(() => list.current?.querySelector(".at")?.scrollIntoView({ block: "nearest" }), [at]);
  const key = (e: React.KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === "Escape") setOpen(false);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(0, Math.min(rows.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))); }
    else if (e.key === "Enter" && !e.nativeEvent.isComposing && rows.length && (at >= 0 || words.length)) { e.preventDefault(); choose(rows[Math.max(0, at)]); }
  };
  return (
    <div className="pick" ref={ref}>
      <button type="button" title={value} onClick={() => setOpen(!open)}>{value ? value.split("/").pop() : empty ?? "—"}</button>
      {open && (
        <div className="pick-list" ref={list}>
          <input autoFocus placeholder={t("left.search")} value={q} onChange={(e) => { setQ(e.target.value); setAt(-1); }} onKeyDown={key} />
          <div className="pick-rows">
            {rows.map((o, i) => <button type="button" key={o} title={o} className={`${o && o === value ? "on" : ""} ${i === at ? "at" : ""}`} onClick={() => choose(o)}>{o || empty}</button>)}
          </div>
        </div>
      )}
    </div>
  );
}

// ---- floating hardware window ----------------------------------------------------------------
const ENGINE: Record<string, string> = { ace: "ACE Music", voice: "VoiceStudio" };
export function HwFloat({ engine, busy, onHide }: { engine: string; busy: string; onHide: () => void }) {
  const t = useT();
  const sys = useSys();
  const [pos, setPos] = useState<{ x: number; y: number }>(() => {
    try { return JSON.parse(localStorage.getItem("fh.hw.pos") ?? ""); } catch { return { x: 12, y: window.innerHeight - 180 }; }
  });
  const [mini, setMini] = useState(() => localStorage.getItem("fh.hw.mini") === "1");
  const drag = useRef<{ dx: number; dy: number } | null>(null);
  const moved = useRef(false);
  useEffect(() => localStorage.setItem("fh.hw.pos", JSON.stringify(pos)), [pos]);
  useEffect(() => localStorage.setItem("fh.hw.mini", mini ? "1" : "0"), [mini]);

  const g = sys?.gpus[0];
  const gb = (m: number) => (m / 1024).toFixed(1);
  const vram = g ? (g.mem_used / Math.max(1, g.mem_total)) * 100 : 0;
  const x = Math.max(0, Math.min(window.innerWidth - (mini ? 120 : 300), pos.x));
  const y = Math.max(0, Math.min(window.innerHeight - (mini ? 34 : 165), pos.y));
  const move = {
    onPointerDown: (e: React.PointerEvent) => {
      if ((e.target as HTMLElement).closest("button")) return;
      drag.current = { dx: e.clientX - x, dy: e.clientY - y };
      moved.current = false;
      e.currentTarget.setPointerCapture(e.pointerId);
    },
    onPointerMove: (e: React.PointerEvent) => {
      if (!drag.current) return;
      moved.current = true;
      setPos({ x: e.clientX - drag.current.dx, y: e.clientY - drag.current.dy });
    },
    onPointerUp: () => { drag.current = null; },
  };
  if (mini) return (
    <div className={`hw pill ${vram > 90 ? "hot" : ""}`} style={{ left: x, top: y }} {...move} onClick={() => !moved.current && setMini(false)}>
      <i className={`dot ${busy ? "run" : ""}`} /> {t("hw.vram")} {g ? `${gb(g.mem_used)}/${gb(g.mem_total)}` : "–"}
    </div>
  );
  const bar = (label: string, pct: number, text: string) => (
    <div className="hw-row"><span className="hw-l">{label}</span>
      <span className="hw-bar"><i className={pct >= 90 ? "hot" : pct >= 75 ? "warn" : "ok"} style={{ width: `${Math.min(100, pct)}%` }} /></span>
      <span className="hw-t">{text}</span></div>
  );
  const h = sys?.host;
  return (
    <div className="hw" style={{ left: x, top: y }} {...move}>
      <div className="hw-head"><span>{t("hw.title")}</span><span className="grow" />
        <button className="ghost tiny" title={t("hw.mini")} onClick={() => setMini(true)}>–</button>
        <button className="ghost tiny" title={t("hw.hide")} onClick={onHide}>×</button></div>
      {g && bar("GPU", g.util, `${g.util}% ${g.temp}°C ${g.power}W`)}
      {g && bar(t("hw.vram"), vram, `${gb(g.mem_used)}/${gb(g.mem_total)} GB`)}
      {h && bar("CPU", h.cpu, `${h.cpu}%`)}
      {h && bar(t("hw.ram"), (h.ram_used / Math.max(1, h.ram_total)) * 100, `${gb(h.ram_used)}/${gb(h.ram_total)} GB`)}
      <div className="hw-engines"><span><i className={`dot ${busy ? "run" : sys?.tela_found ? "ok" : "warn"}`} />{ENGINE[engine] ?? (engine === "tela" ? sys?.tela_version || "tela" : "Forgehub")} · {busy || t("hw.idle")}</span></div>
    </div>
  );
}

/** The picked one comes into view when it is picked elsewhere; one that shows already, even in part, stays where it is. */
export function useInView(selector: string, id: string | null | undefined, there: boolean) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = id && there ? box.current?.querySelector(selector) : null, port = box.current?.getBoundingClientRect();
    if (!el || !port) return;
    const r = el.getBoundingClientRect();
    if (r.bottom <= port.top + 8 || r.top >= port.bottom - 8 || r.right <= port.left + 8 || r.left >= port.right - 8) el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [id, there]); // eslint-disable-line react-hooks/exhaustive-deps
  return box;
}
