import { useEffect, useMemo, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core } from "../lib/api";
import { DRAG, fileUrl, type CardState, type DragItem, type Project, type Route, type Shot, type SoundClip } from "./model";
import { setDrag, stageName } from "./Left";
import { FPS, lay, spanOf, standIn, standsAs, totalFrames, TRACKS, type Card } from "./story";
import { cutsOf } from "./windows";
import { Thumb, type MenuItem, type MenuState, useInView } from "./ui";

export interface TimelineApi {
  film: boolean;
  core: Core; project: Project; route?: Route; shotId: string | null; seam: string | null; head: React.RefObject<{ at: number; set: (frame: number) => void }>;
  onShot: (id: string) => void; onSeam: (shot: string) => void; onOrder: (ids: string[]) => void; onSeek: (frame: number) => void;
  onTrim: (card: Card, a: number, b: number) => void; onSounds: (list: SoundClip[]) => void; onDropFile: (file: string, kind: string, at: { track: string; frame: number; index: number }) => void;
  onDropFiles: (files: File[], at: { track: string; frame: number; index: number }) => void;
  openMenu: (m: MenuState) => void; shotMenu: (s: Shot) => MenuItem[]; gapMenu: (index: number) => MenuItem[]; soundMenu: (s: SoundClip) => MenuItem[];
  marks: { at: number; note?: boolean; done?: boolean; title: string; onOpen: () => void; menu?: MenuItem[] }[];
}
const SNAP = 8;                       // pixels

export function Timeline(p: TimelineApi) {
  const t = useT();
  const { project, route } = p;
  const [px, setPx] = useState(() => Number(localStorage.getItem("fh.tl.px")) || 60);      // pixels per second
  const [over, setOver] = useState(-1);
  const [pull, setPull] = useState<{ id: string; a: number; b: number } | null>(null);      // a picture clip while its edge is dragged
  const [slide, setSlide] = useState<SoundClip | null>(null);
  const [playhead, setPlayhead] = useState(p.head.current.at);                             // in frames; kept here so that playing redraws only the timeline
  const [spec, setSpec] = useState(() => localStorage.getItem("fh.tl.spec") === "1");
  useEffect(() => localStorage.setItem("fh.tl.spec", spec ? "1" : "0"), [spec]);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { const h = p.head.current; h.set = setPlayhead; return () => { h.set = () => {}; }; }, [p.head]);
  useEffect(() => localStorage.setItem("fh.tl.px", String(px)), [px]);
  const cards = useMemo(() => lay(project, route), [project, route]);
  const total = totalFrames(cards);
  const sounds = (route?.sounds ?? []).map((s) => (slide && s.id === slide.id ? slide : s));
  const w = (frames: number) => (frames / FPS) * px;
  const states = project.states?.[route?.id ?? ""] ?? {};
  const length = Math.max(total / FPS, ...sounds.map((s) => s.start + s.out - s.in), 0);
  const frameAt = (clientX: number) => Math.max(0, Math.round(((clientX - box.current!.getBoundingClientRect().left) / px) * FPS));

  const dropOn = (e: React.DragEvent, track: string, index: number) => {
    setOver(-1);
    const at = { track, frame: frameAt(e.clientX), index };
    if (e.dataTransfer.files.length) { e.preventDefault(); return p.onDropFiles([...e.dataTransfer.files], at); }
    const raw = e.dataTransfer.getData(DRAG);
    if (!raw) return;
    e.preventDefault();
    const d = JSON.parse(raw) as DragItem;
    const ids = route?.ids ?? [];
    if (track !== "pic" || !d.shot) return p.onDropFile(d.file, d.kind, at);
    const rest = ids.filter((x) => x !== d.shot);
    const target = index < 0 ? rest.length : rest.indexOf(ids[index]);
    if (target < 0) return;
    const next = [...rest.slice(0, target), d.shot, ...rest.slice(target)];
    if (next.join() !== ids.join()) p.onOrder(next);
  };
  const allow = (e: React.DragEvent) => { if (e.dataTransfer.types.includes(DRAG) || e.dataTransfer.types.includes("Files")) e.preventDefault(); };

  /** Follows the pointer until it is let go. */
  const track = (e: React.PointerEvent, move: (dx: number) => void, done: () => void) => {
    e.preventDefault(); e.stopPropagation();
    const x0 = e.clientX;
    const mv = (ev: PointerEvent) => move(ev.clientX - x0);
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); done(); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
  };
  const pullEdge = (e: React.PointerEvent, c: Card, side: "a" | "b") => {
    if (!c.take) return;
    const [a, b] = spanOf(c.take);
    const n = c.take.frames || Math.round((c.take.duration ?? 0) * FPS);
    let now = { id: c.shot.id, a, b };
    track(e, (dx) => {
      const d = Math.round((dx / px) * FPS * c.speed);
      now = side === "a" ? { ...now, a: Math.max(0, Math.min(b - 5, a + d)) } : { ...now, b: Math.max(a + 5, Math.min(n, b + d)) };
      setPull(now);
    }, () => { setPull(null); if (now.a !== a || now.b !== b) p.onTrim(c, now.a, now.b); });
  };
  const edges = [0, playhead / FPS, ...cards.map((c) => c.start / FPS), total / FPS];
  const moveSound = (e: React.PointerEvent, s: SoundClip, part: "all" | "in" | "out") => {
    if (e.button) return;
    let now = s;
    track(e, (dx) => {
      const d = dx / px;
      const near = (x: number) => edges.find((y) => Math.abs(y - x) * px < SNAP) ?? x;
      if (part === "all") now = { ...s, start: Math.max(0, near(s.start + d)) };
      else if (part === "in") { const v = Math.max(-Math.min(s.in, s.start), Math.min(s.out - s.in - 0.1, near(s.start + d) - s.start)); now = { ...s, start: s.start + v, in: s.in + v }; }
      else now = { ...s, out: Math.max(s.in + 0.1, Math.min(s.len || 1e9, s.in + near(s.start + s.out - s.in + d) - s.start)) };
      setSlide(now);
    }, () => { setSlide(null); if (now !== s) p.onSounds((route?.sounds ?? []).map((x) => (x.id === s.id ? now : x))); });
  };
  const seen = useInView(".clip.on", p.shotId, cards.some((c) => c.shot.id === p.shotId));
  useEffect(() => {                                            // while the whole film plays, the page turns with the playhead
    const el = seen.current, x = (playhead / FPS) * px;
    if (p.film && el && (x > el.scrollLeft + el.clientWidth - 20 || x < el.scrollLeft)) el.scrollLeft = Math.max(0, x - 40);
  }, [playhead, p.film]); // eslint-disable-line react-hooks/exhaustive-deps
  const zoomTo = (next: number) => setPx(Math.max(8, Math.min(400, next)));

  return (
    <div className="tl-body">
      <div className="tl-heads"><div className="ruler-h" /><div className="trk-h">{t("tl.pic")}</div>{TRACKS.map((k) => <div key={k} className="trk-h">{t(`tl.${k}` as Key)}</div>)}</div>
      <div ref={seen} className="tl-scroll" onWheel={(e) => { if (e.ctrlKey) { e.preventDefault(); zoomTo(px * (e.deltaY < 0 ? 1.15 : 1 / 1.15)); } else if (!e.shiftKey && e.currentTarget.scrollWidth > e.currentTarget.clientWidth) e.currentTarget.scrollLeft += e.deltaY; }}>
        <div className="tl-inner" ref={box} style={{ width: Math.max(length * px + 260, 300) }}>
          <div className="ruler" onPointerDown={(e) => { const f = (x: number) => p.onSeek(Math.min(Math.max(0, total - 1), frameAt(x))); f(e.clientX); const mv = (ev: PointerEvent) => f(ev.clientX); const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); }; window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); }}>
            {Array.from({ length: Math.ceil(length) + 1 }, (_, i) => i).filter((i) => i % (px >= 40 ? 1 : px >= 15 ? 5 : 10) === 0).map((i) => <span key={i} style={{ left: i * px }}>{Math.floor(i / 60)}:{String(i % 60).padStart(2, "0")}</span>)}
            {p.marks.map((m, i) => <button key={i} className={`chk ${m.note ? "note" : ""} ${m.done ? "done" : ""}`} style={{ left: w(m.at) }} title={m.title} onPointerDown={(e) => e.stopPropagation()} onClick={m.onOpen}
              onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); if (m.menu) p.openMenu({ x: e.clientX, y: e.clientY, title: m.title, items: m.menu }); }} />)}
          </div>
          <div className="trk pic" onDragOver={allow} onDrop={(e) => dropOn(e, "pic", -1)}>
            {!cards.length && <div className="hint pad" style={{ paddingTop: 20 }}>{t("tl.empty")}</div>}
            {cards.map((c, i) => {
              const s = c.shot, k = c.take;
              const pl = pull?.id === s.id ? pull : null;
              const span = k ? spanOf(k) : [0, 0];
              const left = w(c.start + (pl ? (pl.a - span[0]) / c.speed : 0)), width = Math.max(10, w(pl ? (pl.b - pl.a) / c.speed : c.frames) - 2);
              const st = (states[s.id] ?? "ok") as CardState;
              return (
                <div key={s.id} className={`clip ${s.id === p.shotId ? "on" : ""} ${k ? "" : "blank"}`} style={{ left, width, ...(over === i ? { borderLeft: "3px solid var(--ac)" } : {}) }}
                  draggable onDragStart={(e) => setDrag(e, { file: k?.file ?? "", kind: "video", name: s.name, shot: s.id, take: k?.id })}
                  onDragOver={(e) => { allow(e); setOver(i); }} onDragLeave={() => setOver(-1)} onDrop={(e) => { e.stopPropagation(); dropOn(e, "pic", c.index); }}
                  onClick={() => p.onShot(s.id)} onContextMenu={(e) => { e.preventDefault(); p.onShot(s.id); p.openMenu({ x: e.clientX, y: e.clientY, title: s.name, items: p.shotMenu(s) }); }}>
                  {(k || standIn(s)) && <Thumb core={p.core} project={project} file={k?.file ?? standIn(s)} />}
                  <span className="clip-name">{s.name}</span>
                  <span className={`clip-stage ${st}`}>{k ? stageName(t, k) : t(standIn(s) ? standsAs(s) : s.empty ? "tree.todo.line" : "take.none")}{st === "chain" || st === "changed" || st === "cast" ? ` · ${t(`state.${st}` as Key)}` : ""}{c.speed !== 1 ? ` · ${c.speed}×` : ""}</span>
                  {k && !pl && cutsOf(k).filter((f) => f > span[0] && f < span[1]).map((f) => <i key={f} className="win-cut" style={{ left: w((f - span[0]) / c.speed) }} title={t("sw.win.cut")} onClick={(e) => { e.stopPropagation(); p.onSeek(c.start + Math.round((f - span[0]) / c.speed)); }} />)}
                  {k && <><i className="edge l" draggable onDragStart={(e) => { e.preventDefault(); e.stopPropagation(); }} onPointerDown={(e) => pullEdge(e, c, "a")} /><i className="edge r" draggable onDragStart={(e) => { e.preventDefault(); e.stopPropagation(); }} onPointerDown={(e) => pullEdge(e, c, "b")} /></>}
                </div>
              );
            })}
            {cards.slice(1).map((c) => <span key={c.shot.id} className="seam-at" style={{ left: w(c.start + c.fade / 2) }}>
              <button className={`seam ${c.joined ? "joined" : c.fade ? "mix" : ""} ${p.seam === c.shot.id ? "on" : ""}`} title={t(c.joined ? "seam.joined" : c.fade ? "seam.mixed" : "seam.hard")} onClick={() => p.onSeam(c.shot.id)}
                onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); p.onSeam(c.shot.id); p.openMenu({ x: e.clientX, y: e.clientY, title: t("seam.title"), items: p.gapMenu(c.index) }); }}>{c.joined ? "◆" : c.fade ? "◈" : "◇"}</button>
              <button className="gap-plus" title={t("tl.gap")} onClick={(e) => p.openMenu({ x: e.clientX, y: e.clientY, items: p.gapMenu(c.index) })}>＋</button></span>)}
            {cards.length > 0 && <button className="gap-plus end" style={{ left: w(total) + 8 }} title={t("tl.gap")} onClick={(e) => p.openMenu({ x: e.clientX, y: e.clientY, items: p.gapMenu(route?.ids.length ?? 0) })}>＋</button>}
          </div>
          {TRACKS.map((name) => (
            <div key={name} className="trk snd" onDragOver={allow} onDrop={(e) => dropOn(e, name, -1)}>
              {sounds.filter((s) => (s.track || "music") === name).map((s) => (
                <div key={s.id} className={`sclip ${name} ${s.mute ? "mute" : ""}`} style={{ left: s.start * px, width: Math.max(8, (s.out - s.in) * px) }} title={s.name} onPointerDown={(e) => moveSound(e, s, "all")}
                  onContextMenu={(e) => { e.preventDefault(); p.openMenu({ x: e.clientX, y: e.clientY, title: s.name, items: p.soundMenu(s) }); }}>
                  <Wave url={fileUrl(p.core, project, s.file)} from={s.in} to={s.out} width={(s.out - s.in) * px} spectrum={spec} />
                  <span className="sclip-name">{s.mute ? "✕ " : ""}{s.name}{s.volume !== 1 ? ` ${Math.round(s.volume * 100)}%` : ""}</span>
                  {s.fade_in > 0 && <i className="fade in" style={{ width: s.fade_in * px }} />}{s.fade_out > 0 && <i className="fade out" style={{ width: s.fade_out * px }} />}
                  {s.curve && <Curve s={s} px={px} onChange={(curve, last) => { setSlide(last ? null : { ...s, curve }); if (last) p.onSounds((route?.sounds ?? []).map((x) => (x.id === s.id ? { ...x, curve } : x))); }} />}
                  <i className="edge l" onPointerDown={(e) => moveSound(e, s, "in")} /><i className="edge r" onPointerDown={(e) => moveSound(e, s, "out")} />
                </div>
              ))}
            </div>
          ))}
          <div className="playhead" style={{ left: w(playhead) }} />
        </div>
      </div>
      <div className="tl-zoom">{sounds.length > 0 && <button className={`ghost tiny ${spec ? "on" : ""}`} title={t("tl.spec")} onClick={() => setSpec(!spec)}>▤</button>}<button className="ghost tiny" title={t("tree.in")} onClick={() => zoomTo(px * 1.3)}>＋</button><button className="ghost tiny" title={t("tree.out")} onClick={() => zoomTo(px / 1.3)}>−</button>
        <button className="ghost tiny" title={t("tl.fit")} onClick={() => zoomTo((box.current!.parentElement!.clientWidth - 40) / Math.max(1, length))}>⇔</button></div>
    </div>
  );
}

const TOP = 1.5;                      // loudness at the upper edge of a clip
/** Volume over time: points to drag; a double click adds one, a right click takes it away. Seconds are the file's. */
function Curve({ s, px, onChange }: { s: SoundClip; px: number; onChange: (c: [number, number][], last: boolean) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const pts = [...(s.curve ?? [])].sort((a, b) => a[0] - b[0]);
  const x = (t: number) => (t - s.in) * px, y = (g: number) => (1 - Math.min(TOP, g) / TOP) * 100;
  const at = (e: { clientX: number; clientY: number }): [number, number] => {
    const r = ref.current!.getBoundingClientRect();
    return [Number(Math.max(s.in, Math.min(s.out, s.in + (e.clientX - r.left) / px)).toFixed(3)), Number(Math.max(0, Math.min(TOP, (1 - (e.clientY - r.top) / r.height) * TOP)).toFixed(2))];
  };
  const pull = (e: React.PointerEvent, i: number) => {
    e.stopPropagation();
    if (e.button) return;
    e.preventDefault();
    let now = pts;
    const mv = (ev: PointerEvent) => { const [a, g] = at(ev); now = pts.map((q, j) => (j === i ? [Math.max((pts[j - 1]?.[0] ?? -1e9) + 0.01, Math.min((pts[j + 1]?.[0] ?? 1e9) - 0.01, a)), Math.abs(g - 1) < 0.05 ? 1 : g] as [number, number] : q)); onChange(now, false); };
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); onChange(now, true); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
  };
  const w = Math.max(1, (s.out - s.in) * px);
  const line = pts.length ? [[-1e4, pts[0][1]], ...pts.map(([a, g]) => [x(a), g]), [w + 1e4, pts[pts.length - 1][1]]].map(([a, g]) => `${a},${y(g)}`).join(" ") : "";
  return <div className="curve" ref={ref} onDoubleClick={(e) => onChange([...pts, at(e)].sort((a, b) => a[0] - b[0]), true)}>
    <svg viewBox={`0 0 ${w} 100`} preserveAspectRatio="none"><polyline points={line} /></svg>
    {pts.map(([a, g], i) => a >= s.in - 0.001 && a <= s.out + 0.001 && <b key={i} style={{ left: x(a), top: `${y(g)}%` }} title={`${Math.round(g * 100)}%`} onPointerDown={(e) => pull(e, i)} onDoubleClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); if (pts.length > 1) onChange(pts.filter((_, j) => j !== i), true); }} />)}
  </div>;
}

// ---- waveforms -------------------------------------------------------------------------------------
const peaks = new Map<string, Promise<{ data: Float32Array; seconds: number } | null>>();
const PER_SECOND = 50;
async function readPeaks(url: string) {
  try {
    const raw = await (await fetch(url)).arrayBuffer();
    const audio = await new OfflineAudioContext(1, 1, 8000).decodeAudioData(raw);
    const ch = audio.getChannelData(0);
    const step = Math.max(1, Math.floor(audio.sampleRate / PER_SECOND));
    const data = new Float32Array(Math.ceil(ch.length / step));
    for (let i = 0; i < data.length; i++) { let m = 0; for (let j = i * step; j < Math.min(ch.length, (i + 1) * step); j++) m = Math.max(m, Math.abs(ch[j])); data[i] = m; }
    return { data, seconds: audio.duration };
  } catch { return null; }
}

const RATE = 16000, BINS = 512;
const sounds = new Map<string, Promise<Float32Array | null>>();
async function readSound(url: string) {
  try { return (await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await (await fetch(url)).arrayBuffer())).getChannelData(0); } catch { return null; }
}
/** Strength of BINS / 2 frequencies around sample `mid`, 0..1 on a decibel scale. */
export function spectrumAt(ch: Float32Array, mid: number): Float32Array {
  const re = new Float32Array(BINS), im = new Float32Array(BINS);
  for (let i = 0, j = 0; i < BINS; i++) {
    re[j] = (ch[mid - BINS / 2 + i] ?? 0) * (0.5 - 0.5 * Math.cos((2 * Math.PI * i) / BINS));
    let bit = BINS >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
  }
  for (let n = 2; n <= BINS; n *= 2) for (let k = 0; k < n / 2; k++) {
    const c = Math.cos((-2 * Math.PI * k) / n), s = Math.sin((-2 * Math.PI * k) / n);
    for (let i = k; i < BINS; i += n) {
      const o = i + n / 2, a = re[o] * c - im[o] * s, b = re[o] * s + im[o] * c;
      re[o] = re[i] - a; im[o] = im[i] - b; re[i] += a; im[i] += b;
    }
  }
  return Float32Array.from({ length: BINS / 2 }, (_, i) => Math.max(0, Math.min(1, 1 + Math.log10((4 * Math.hypot(re[i], im[i])) / BINS + 1e-9) / 3.5)));
}
function paintSpectrum(c: HTMLCanvasElement, ch: Float32Array, from: number, to: number) {
  const g = c.getContext("2d")!, w = c.width, h = c.height, img = g.createImageData(w, h);
  for (let x = 0; x < w; x++) {
    const s = spectrumAt(ch, Math.round((from + ((to - from) * (x + 0.5)) / w) * RATE));
    for (let y = 0; y < h; y++) {                      // 60 Hz to 8 kHz, evenly spaced to the ear
      const v = s[Math.min(BINS / 2 - 1, Math.round((60 * (8000 / 60) ** (1 - y / (h - 1)) * BINS) / RATE))], i = (y * w + x) * 4;
      img.data[i] = 255 * Math.min(1, v * 1.7); img.data[i + 1] = 255 * v * v * 1.1; img.data[i + 2] = 255 * (0.18 + 0.5 * Math.max(0, v - 0.6)); img.data[i + 3] = 235;
    }
  }
  g.putImageData(img, 0, 0);
}

export function Wave({ url, from, to, width, height = 28, spectrum }: { url: string; from: number; to: number; width: number; height?: number; spectrum?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let gone = false;
    if (spectrum) {
      if (!sounds.has(url)) sounds.set(url, readSound(url));
      void sounds.get(url)!.then((ch) => { const c = ref.current; if (gone || !c || !ch) return; c.width = Math.max(1, Math.min(1400, Math.round(width))); c.height = Math.max(48, height); paintSpectrum(c, ch, from, to); });
      return () => { gone = true; };
    }
    if (!peaks.has(url)) peaks.set(url, readPeaks(url));
    void peaks.get(url)!.then((p) => {
      const c = ref.current;
      if (gone || !c || !p) return;
      c.width = Math.max(1, Math.min(4000, Math.round(width))); c.height = height;
      const g = c.getContext("2d")!;
      g.fillStyle = "#ffffff55";
      for (let x = 0; x < c.width; x++) {
        const v = p.data[Math.floor((from + ((to - from) * x) / c.width) * PER_SECOND)] ?? 0;
        const h = Math.max(1, v * height);
        g.fillRect(x, (height - h) / 2, 1, h);
      }
    });
    return () => { gone = true; };
  }, [url, from, to, width, height, spectrum]);
  return <canvas ref={ref} className="wave-c" />;
}
