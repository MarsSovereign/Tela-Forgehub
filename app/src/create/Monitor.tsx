import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useT } from "../i18n";
import { formatTc, frameAt } from "../components/Monitor";
import { fileKind } from "./model";
import { Tabs, type MenuItem, type MenuState } from "./ui";

export interface MonitorHandle { toggle: () => void; step: (frames: number) => void; time: () => number; seek: (seconds: number, url?: string) => void; grab: () => Promise<Blob | null>; mark: (side: "in" | "out") => void }
export interface View { url: string; file: string; caption: string; info?: string; trim?: { in: number; out: number } | null; canTrim?: boolean; film?: boolean; shot?: string; lead?: number }          // lead: as the one compared with, this many seconds ahead (a part was taken out of it)

const FRAME = 1 / 24;
const SEEN = { a: 50, b: 100 };                     // laid over each other: B below in full, A half seen through

export const Monitor = forwardRef<MonitorHandle, {
  view: View | null; b: View | null; near: View[]; mode: "single" | "compare" | "multi"; setMode: (m: "single" | "compare" | "multi") => void;
  openMenu: (m: MenuState) => void; menu: MenuItem[]; focus: boolean; onFocus: () => void;
  onTrim: (t: { in: number; out: number } | null) => void; onGrab: () => void; onExport: (layout: "side" | "stack") => void; onTime?: (seconds: number) => void; pictures?: boolean; two?: boolean; blank?: boolean; start?: React.ReactNode;
}>(function Monitor(p, ref) {
  const t = useT();
  const [layout, setLayout] = useState<"wipe" | "side" | "stack" | "over">("wipe");
  const [split, setSplit] = useState(50);
  const [seen, setSeen] = useState(SEEN);
  const [inspect, setInspect] = useState(false);
  const [zoom, setZoom] = useState({ k: 1, x: 0, y: 0 });
  const [time, setTime] = useState(0);
  const [dur, setDur] = useState(0);
  const a = useRef<HTMLVideoElement>(null);
  const b = useRef<HTMLVideoElement>(null);
  const still = useRef<HTMLImageElement>(null);
  const [failed, setFailed] = useState<Record<string, 1 | 2>>({});           // 1: shown from a copy the window can play, 2: cannot be shown at all
  const drag = useRef<{ x: number; y: number } | null>(null);
  const later = useRef<{ url: string; at: number } | null>(null);          // where to stand once that clip has loaded
  const { view } = p;
  const came = useRef({ url: "", shot: "", quiet: false });                 // going to another shot shows it and waits; a version or the film that was asked for plays
  if (view && view.url !== came.current.url) came.current = { url: view.url, shot: view.shot ?? "", quiet: !!view.shot && view.shot !== came.current.shot };
  const trim = view?.trim ?? null, lead = p.b?.lead ?? 0;
  const [loops, setLoops] = useState<{ shot: boolean; film: boolean }>(() => ({ shot: true, film: false, ...JSON.parse(localStorage.getItem("fh.loop") ?? "{}") }));
  const loop = view?.film ? loops.film || !!trim : loops.shot;                // a marked part of the film goes round until its marks are gone
  const setLoop = (on: boolean) => { const next = { ...loops, [view?.film ? "film" : "shot"]: on }; setLoops(next); localStorage.setItem("fh.loop", JSON.stringify(next)); if (!on && view?.film && trim) p.onTrim(null); };
  useEffect(() => { setZoom({ k: 1, x: 0, y: 0 }); setTime(0); }, [view?.url, inspect]);

  // A video is put on the middle of a frame: right at its start, rounding can show the one before.
  const middle = (s: number) => (frameAt(s) + 0.5) * FRAME;
  const shown = () => { const v = a.current; return v ? Math.min(frameAt(v.currentTime), Math.max(0, Math.round((v.duration || 0) / FRAME) - 1)) : 0; };
  const seek = (s: number) => {
    const v = a.current;
    if (!v) return;
    v.pause();
    v.currentTime = Math.max(0, Math.min((v.duration || 0) - 0.001, middle(s)));
    if (b.current) { b.current.pause(); b.current.currentTime = v.currentTime + lead; }
  };
  const step = (n: number) => seek((shown() + n) * FRAME);
  const toggle = () => {
    const v = a.current;
    if (!v) return;
    if (v.paused) { if (trim && v.currentTime >= trim.out - 0.05) v.currentTime = trim.in; document.querySelectorAll<HTMLVideoElement>(".monitor .stage video").forEach((x) => void x.play().catch(() => {})); } else { v.pause(); if (b.current) { b.current.pause(); b.current.currentTime = v.currentTime + lead; } }
  };
  useImperativeHandle(ref, () => ({
    toggle, step, mark: (side) => { if (view?.canTrim) mark(side); }, seek: (s, url) => { if (url && url !== view?.url) later.current = { url, at: s }; else seek(s); }, time: () => shown() * FRAME,
    grab: () => new Promise((done) => {
      const src = still.current ?? a.current;
      if (!src) return done(null);
      const c = document.createElement("canvas");
      c.width = src instanceof HTMLVideoElement ? src.videoWidth : src.naturalWidth;
      c.height = src instanceof HTMLVideoElement ? src.videoHeight : src.naturalHeight;
      c.getContext("2d")?.drawImage(src, 0, 0);
      c.toBlob(done, "image/png");
    }),
  }));

  const frame = (v: View, main: boolean) => {
    const kind = fileKind(v.file);
    const state = failed[v.url] ?? 0;
    const src = state ? `${v.url}&play=1` : v.url;
    const onError = () => setFailed((f) => ({ ...f, [v.url]: kind === "image" || f[v.url] ? 2 : 1 }));
    if (state === 2) return <div className="empty">{t("mon.unreadable", { x: v.file.split(/[\\/]/).pop() ?? "" })}</div>;
    if (kind === "image") return <img ref={main ? still : undefined} key={v.url} src={v.url} onError={onError} alt="" crossOrigin="anonymous" draggable={false} />;
    if (kind === "audio") return <audio key={src} src={src} onError={onError} controls />;
    return (
      <video key={src} ref={main ? a : v === p.b ? b : undefined} src={src} onError={onError} crossOrigin="anonymous" autoPlay={!came.current.quiet} loop={loop} muted={!main} playsInline
        onLoadedMetadata={main ? (e) => { setDur(e.currentTarget.duration); const l = later.current; if (l && l.url === v.url) { later.current = null; e.currentTarget.pause(); e.currentTarget.currentTime = middle(l.at); } else if (trim) e.currentTarget.currentTime = trim.in; else p.onTime?.(0); } : undefined}
        onTimeUpdate={main ? (e) => {
          const el = e.currentTarget;
          if (trim && !el.paused && !el.seeking && (el.currentTime >= trim.out - 0.02 || el.currentTime < trim.in - 0.05)) { if (!loop && el.currentTime >= trim.out - 0.02) { el.pause(); b.current?.pause(); } else el.currentTime = trim.in; }
          setTime(el.currentTime);
          p.onTime?.(el.currentTime);
          if (b.current && Math.abs(b.current.currentTime - el.currentTime - lead) > 0.08) b.current.currentTime = el.currentTime + lead;
        } : undefined} />
    );
  };
  function mark(side: "in" | "out") {
    const now = shown() * FRAME;
    const cur = trim ?? { in: 0, out: dur };
    const next = side === "in" ? { in: now, out: cur.out } : { in: cur.in, out: Math.min(dur, now + FRAME) };
    if (next.out - next.in >= FRAME) p.onTrim(next);
  }
  const isVideo = view && fileKind(view.file) === "video";
  const [volume, setVolume] = useState(() => Number(localStorage.getItem("fh.volume") ?? 1));
  useEffect(() => { document.querySelectorAll<HTMLMediaElement>(".monitor .stage :is(video, audio)").forEach((x) => { x.volume = volume; }); localStorage.setItem("fh.volume", String(volume)); });
  /** The picture as it is on screen, comparison and all, in a window that stays on top. */
  const float = async () => {
    if (document.pictureInPictureElement) return void document.exitPictureInPicture();
    const one = a.current, two = p.mode === "compare" ? b.current : null;
    if (!one) return;
    if (!two) return void one.requestPictureInPicture().catch(() => {});
    const across = layout === "side", down = layout === "stack", c = document.createElement("canvas"), g = c.getContext("2d")!, w = one.videoWidth, h = one.videoHeight;
    c.width = across ? w * 2 : w; c.height = down ? h * 2 : h;
    const v = document.createElement("video");
    let on = true;
    const draw = () => {
      if (!on) return;
      const now = pip.current;
      g.globalAlpha = 1;
      if (across || down) { g.drawImage(one, 0, 0, w, h); g.drawImage(two, across ? w : 0, down ? h : 0, w, h); }
      else if (layout === "over") { g.clearRect(0, 0, w, h); g.globalAlpha = now.seen.b / 100; g.drawImage(two, 0, 0, w, h); g.globalAlpha = now.seen.a / 100; g.drawImage(one, 0, 0, w, h); }
      else { const x = w * now.split / 100; g.drawImage(one, 0, 0, w, h); g.save(); g.beginPath(); g.rect(x, 0, w - x, h); g.clip(); g.drawImage(two, 0, 0, w, h); g.restore(); }
      setTimeout(draw, 1000 / 24);
    };
    draw();
    v.srcObject = c.captureStream(24); v.muted = true;
    v.addEventListener("leavepictureinpicture", () => { on = false; });
    await v.play();
    await v.requestPictureInPicture().catch(() => { on = false; });
  };
  const pip = useRef({ split, seen });
  pip.current = { split, seen };

  return (
    <div className="pane monitor">
      <div className="phead">
        <Tabs value={p.mode} onChange={p.setMode} items={[["single", t("mon.single")], ["compare", t("mon.compare")], ...(p.pictures || p.two ? [] : [["multi", t("mon.multi")]])] as ["single" | "compare" | "multi", string][]} />
        {p.mode === "compare" && <Tabs value={layout} onChange={setLayout} items={[["wipe", t("mon.wipe")], ["side", t("mon.side")], ["stack", t("mon.stack")], ["over", t("mon.over")]]} />}
        {p.mode === "compare" && view && p.b && <button className="ghost tiny" onClick={() => p.onExport(layout === "stack" ? "stack" : "side")}>⇩ {t("mon.cmpExport")}</button>}
        <span className="grow caption">{view?.caption}</span>
        <button className={`ghost tiny ${inspect ? "on" : ""}`} title={t("mon.observe")} onClick={() => setInspect(!inspect)}>⌕</button>
        <button className={`ghost tiny ${p.focus ? "on" : ""}`} title={`${t("view.focus")} (Shift+F)`} onClick={p.onFocus}>⛶</button>
      </div>
      <div className={`screen ${inspect ? "inspect" : ""}`}
        onContextMenu={(e) => { e.preventDefault(); p.openMenu({ x: e.clientX, y: e.clientY, items: p.menu }); }}
        onWheel={(e) => inspect && setZoom((z) => ({ ...z, k: Math.max(1, Math.min(8, z.k * (e.deltaY < 0 ? 1.15 : 1 / 1.15))) }))}
        onPointerDown={(e) => { if (inspect) drag.current = { x: e.clientX - zoom.x, y: e.clientY - zoom.y }; }}
        onPointerMove={(e) => { const d = drag.current; if (d) setZoom((z) => ({ ...z, x: e.clientX - d.x, y: e.clientY - d.y })); }}
        onPointerUp={() => { drag.current = null; }} onDoubleClick={() => setZoom({ k: 1, x: 0, y: 0 })}>
        <div className="stage" onClick={(e) => { if (!inspect && e.target instanceof HTMLVideoElement) toggle(); }} style={{ transform: `translate(${zoom.x}px,${zoom.y}px) scale(${zoom.k})` }}>
          {!view && (p.start && !p.pictures ? p.start : <div className="empty">{t(p.pictures ? "img.empty" : p.blank ? "take.none" : "mon.empty")}</div>)}
          {view && p.mode === "single" && <div className="one">{frame(view, true)}</div>}
          {view && p.mode === "multi" && <div className="multi">{p.near.map((v) => <div key={v.url} className={v.url === view.url ? "mid" : ""}>{frame(v, v.url === view.url)}</div>)}</div>}
          {view && p.mode === "compare" && (!p.b ? <div className="empty">{t("mon.noB")}</div> : layout === "wipe" ? (
            <div className="wipe">
              <div className="wipe-in">{frame(view, true)}
                <div className="wipe-b" style={{ clipPath: `inset(0 0 0 ${split}%)` }}>{frame(p.b, false)}</div>
                <i className="wipe-line" style={{ left: `${split}%` }} /><span className="tag l">A</span><span className="tag r">B</span></div>
              <input className="wipe-handle" type="range" min={0} max={100} value={split} onChange={(e) => setSplit(Number(e.target.value))} />
            </div>
          ) : layout === "over" ? (
            <div className="over">
              <div className="over-in"><div style={{ opacity: seen.b / 100 }}>{frame(p.b, false)}</div><div style={{ opacity: seen.a / 100 }}>{frame(view, true)}</div></div>
              <div className="over-bar" onClick={(e) => e.stopPropagation()}>{(["a", "b"] as const).map((k) => <label key={k}><b>{k.toUpperCase()}</b><input type="range" min={0} max={100} value={seen[k]} onChange={(e) => setSeen({ ...seen, [k]: Number(e.target.value) })} /><span className="mono">{seen[k]}%</span></label>)}
                <button className="ghost tiny" onClick={() => setSeen(SEEN)}>{t("mon.overReset")}</button></div>
            </div>
          ) : (
            <div className={layout === "side" ? "side2" : "stack2"}>
              <div>{frame(view, true)}<span className="tag l">A</span></div><div>{frame(p.b, false)}<span className="tag l">B</span></div>
            </div>
          ))}
        </div>
      </div>
      <div className="transport">
        {!p.pictures && <><button className="ghost tiny" title={`${t("monitor.prevFrame")} (←)`} onClick={() => step(-1)}>◀|</button>
        <button className="ghost tiny" onClick={toggle}>▶❙❙</button>
        <button className="ghost tiny" title={`${t("monitor.nextFrame")} (→)`} onClick={() => step(1)}>|▶</button>
        <span className="tc">{formatTc(time)}</span></>}
        {isVideo && <input type="range" style={{ flex: 1, minWidth: 60 }} min={0} max={dur || 1} step={FRAME} value={time} onChange={(e) => seek(Number(e.target.value))} />}
        {isVideo && view.canTrim && <>
          <button className={`ghost tiny ${trim ? "on" : ""}`} title="I" onClick={() => mark("in")}>{t("mon.in")}</button>
          <button className={`ghost tiny ${trim ? "on" : ""}`} title="O" onClick={() => mark("out")}>{t("mon.out")}</button>
          {trim && <button className="ghost tiny" title={t("mon.wholeHelp")} onClick={() => p.onTrim(null)}>{t("mon.whole")}</button>}
        </>}
        {isVideo && !p.pictures && <button className={`ghost tiny ${loop ? "on" : ""}`} title={t("mon.loop")} onClick={() => setLoop(!loop)}>↻</button>}
        {isVideo && !p.pictures && <><button className="ghost tiny" title={t("mon.mute")} onClick={() => setVolume(volume ? 0 : 1)}>{volume ? "🔊" : "🔇"}</button><input className="vol" type="range" min={0} max={1} step={.05} value={volume} title={t("mon.volume")} onChange={(e) => setVolume(Number(e.target.value))} />
          <button className="ghost tiny" disabled={!document.pictureInPictureEnabled} title={t("mon.pip.h")} onClick={() => void float()}>⧉</button></>}
        {view && !p.pictures && <button className="ghost tiny" title="F" onClick={p.onGrab}>{t("mon.grab")}</button>}
        <span className="dim">{view?.info}</span>
      </div>
    </div>
  );
});
