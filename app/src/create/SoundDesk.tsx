import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { fileUrl, type Asset, type Heard, type Project } from "./model";
import { Wave } from "./Timeline";
import { DropButton, type MenuItem, type MenuState } from "./ui";

const clock = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;
export interface DeskHandle { toggle: () => void; time: () => number }

/** A recording: its waveform, what is sung or said in it, and what can be made from it. */
export const SoundDesk = forwardRef<DeskHandle, {
  core: Core; project: Project; asset: Asset; openMenu: (m: MenuState) => void; menu: MenuItem[]; tools: MenuItem[]; onRetake: ((at: number) => void) | null; onLines: (h: Heard) => void; onSrt: (h: Heard) => void; cover: React.ReactNode;
}>(function SoundDesk({ core, project, asset, openMenu, menu, tools, onRetake, onLines, onSrt, cover }, ref) {
  const t = useT();
  const player = useRef<HTMLVideoElement>(null), box = useRef<HTMLDivElement>(null), head = useRef<HTMLDivElement>(null), now = useRef<HTMLSpanElement>(null);
  const [width, setWidth] = useState(800);
  const [len, setLen] = useState(asset.duration ?? 0);
  const [line, setLine] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const url = fileUrl(core, project, asset.file);
  const heard = asset.heard;
  const plan = asset.params?.made_plan as Record<string, string | number> | undefined;
  const toggle = () => { const v = player.current; if (v) void (v.paused ? v.play() : v.pause()); };
  useImperativeHandle(ref, () => ({ toggle, time: () => player.current?.currentTime ?? 0 }));
  useEffect(() => {
    if (!box.current) return;
    const o = new ResizeObserver(([e]) => setWidth(Math.max(100, Math.round(e.contentRect.width))));
    o.observe(box.current);
    return () => o.disconnect();
  }, []);
  const show = () => {
    const v = player.current;
    if (!v) return;
    const s = v.currentTime;
    if (head.current && len) head.current.style.left = `${(s / len) * 100}%`;
    if (now.current) now.current.textContent = `${clock(s)} / ${clock(len)}`;
    setLine(heard ? heard.lines.findIndex((x) => s >= x.start && s < x.end) : -1);
  };
  useEffect(() => {
    if (!playing) return;
    let id = requestAnimationFrame(function tick() { show(); id = requestAnimationFrame(tick); });
    return () => cancelAnimationFrame(id);
  });
  const seek = (s: number) => { if (player.current) { player.current.currentTime = Math.max(0, Math.min(len, s)); show(); } };
  const drag = (e: React.PointerEvent) => {
    if (e.button) return;
    const r = box.current!.getBoundingClientRect();
    const to = (x: number) => seek(((x - r.left) / r.width) * len);
    to(e.clientX);
    const mv = (ev: PointerEvent) => to(ev.clientX), up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
  };
  return (
    <div className="snd-desk" onContextMenu={(e) => { if ((e.target as HTMLElement).closest("textarea,input")) return; e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY, items: menu, title: asset.name }); }}>
      <div className="snd-head"><b className="clip1">{asset.name}</b><span className="grow" />{tools.map((x, i) => x !== "-" && <button key={i} className="tiny" title={x.help} disabled={!!x.disabled} onClick={x.on}>{x.label}</button>)}</div>
      <video ref={player} src={url} className={asset.kind === "video" ? "snd-video" : "snd-none"} onLoadedMetadata={(e) => { setLen(e.currentTarget.duration); show(); }} onDurationChange={(e) => setLen(e.currentTarget.duration || 0)}
        onPlay={() => setPlaying(true)} onPause={() => { setPlaying(false); show(); }} onSeeked={show} />
      <div className="snd-wave" ref={box} onPointerDown={drag}><Wave url={url} from={0} to={len || 1} width={width} height={120} /><div className="snd-headline" ref={head} />
        {heard?.lines.map((x, i) => <i key={i} className={i === line ? "on" : ""} style={{ left: `${(x.start / (len || 1)) * 100}%`, width: `${((x.end - x.start) / (len || 1)) * 100}%` }} />)}</div>
      <div className="snd-bar"><button onClick={toggle}>{playing ? "❚❚" : "▶"}</button><span className="tc" ref={now}>{clock(0)} / {clock(len)}</span>
        {onRetake && <button className="ghost tiny" title={t("snd.retake.h")} onClick={() => onRetake(player.current?.currentTime ?? 0)}>↻ {t("snd.retake")}</button>}
        <span className="grow" />{heard && <DropButton label={t("snd.words")} className="ghost tiny" openMenu={openMenu} items={[{ label: `${t("snd.srt")}…`, on: () => onSrt(heard) }, { label: t("snd.copyWords"), on: () => void navigator.clipboard.writeText(heard.lines.map((x) => x.text).join("\n")) }]} />}</div>
      <div className="snd-top">{cover && <div className="snd-cover">{cover}</div>}<div className="snd-body">
        {plan && <div className="dim snd-plan">{[plan.bpm && `${plan.bpm} BPM`, plan.keyscale, plan.timesignature && `${plan.timesignature}/4`].filter(Boolean).join(" · ")}<div>{plan.caption}</div></div>}
        {heard ? heard.lines.map((x, i) => <div key={i} className={`snd-line ${i === line ? "on" : ""}`}><button className="ghost tiny" onClick={() => seek(x.start)}>{clock(x.start)}</button>{x.who && <b className="snd-who">{x.who}</b>}
          <input defaultValue={x.text} key={`${asset.id}${i}${x.text}`} onBlur={(e) => e.target.value !== x.text && onLines({ ...heard, lines: heard.lines.map((y, j) => (j === i ? { ...y, text: e.target.value } : y)) })} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") e.currentTarget.blur(); }} /></div>)
          : asset.params?.lyrics ? <pre className="snd-lyrics">{asset.params.lyrics}</pre> : asset.params?.text ? <pre className="snd-lyrics">{asset.params.text}</pre> : <div className="hint">{t("snd.noWords")}</div>}
      </div></div>
    </div>
  );
});
