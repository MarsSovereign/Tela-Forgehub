import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Params } from "./model";
import { cropAndPad, frameFor, MARGIN, turned, type Rect } from "./frames";
import type { Found, Shape } from "./FaceMotion";
import { Tabs } from "./ui";

const HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"] as const;

/** Follows one pointer until it is let go; `move` gets the distance from where it started, in screen pixels. */
function follow(e: React.PointerEvent, move: (dx: number, dy: number, ev: PointerEvent) => void, end?: () => void) {
  e.preventDefault(); e.stopPropagation();
  const x = e.clientX, y = e.clientY;
  const go = (ev: PointerEvent) => move(ev.clientX - x, ev.clientY - y, ev);
  const up = () => { window.removeEventListener("pointermove", go); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up); end?.(); };
  window.addEventListener("pointermove", go); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
}

/** A box with eight handles. `k` = screen pixels per unit across and down. */
function RectEdit({ r, k, set, end, on, onPick, className, children, within }: {
  r: Rect; k: [number, number]; set: (r: Rect) => void; end?: () => void; on?: boolean; onPick?: () => void; className?: string; children?: React.ReactNode; within?: Rect;
}) {
  const min = [12 / k[0], 12 / k[1]];
  const drag = (e: React.PointerEvent, h: string) => {
    onPick?.();
    const s = { ...r };
    follow(e, (px, py) => {
      const dx = px / k[0], dy = py / k[1];
      let [x0, y0, x1, y1] = [s.x, s.y, s.x + s.w, s.y + s.h];
      if (h === "move") {
        const lim = (v: number, a: number, b: number) => (within ? Math.max(a, Math.min(b, v)) : v);
        const x = lim(s.x + dx, within?.x ?? 0, (within?.x ?? 0) + (within?.w ?? 0) - s.w), y = lim(s.y + dy, within?.y ?? 0, (within?.y ?? 0) + (within?.h ?? 0) - s.h);
        return set({ ...s, x, y });
      }
      if (h.includes("w")) x0 = Math.min(x1 - min[0], x0 + dx);
      if (h.includes("e")) x1 = Math.max(x0 + min[0], x1 + dx);
      if (h.includes("n")) y0 = Math.min(y1 - min[1], y0 + dy);
      if (h.includes("s")) y1 = Math.max(y0 + min[1], y1 + dy);
      if (within) { x0 = Math.max(within.x, x0); y0 = Math.max(within.y, y0); x1 = Math.min(within.x + within.w, x1); y1 = Math.min(within.y + within.h, y1); }
      set({ x: x0, y: y0, w: x1 - x0, h: y1 - y0 });
    }, end);
  };
  return (
    <div className={`rect ${on ? "on" : ""} ${className ?? ""}`} style={{ left: r.x * k[0], top: r.y * k[1], width: r.w * k[0], height: r.h * k[1] }} onPointerDown={(e) => e.button === 0 && drag(e, "move")}>
      {children}
      {on && HANDLES.map((h) => <i key={h} className={`h ${h}`} onPointerDown={(e) => drag(e, h)} />)}
    </div>
  );
}

/** Size of the desk, and the natural size of a picture. */
function useDesk(url: string) {
  const ref = useRef<HTMLDivElement>(null);
  const [desk, setDesk] = useState<[number, number]>([0, 0]);
  const [size, setSize] = useState<[number, number] | null>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const see = () => setDesk([el.clientWidth, el.clientHeight]);
    see();
    const o = new ResizeObserver(see);
    o.observe(el);
    return () => o.disconnect();
  }, []);
  useEffect(() => {
    setSize(null);
    if (!url) return;
    const im = new Image();
    let live = true;
    im.onload = () => { if (live) setSize([im.naturalWidth, im.naturalHeight]); };
    im.src = url;
    return () => { live = false; };
  }, [url]);
  return { ref, desk, size };
}
const fit = (desk: [number, number], w: number, h: number) => Math.max(0.001, Math.min((desk[0] - 24) / w, (desk[1] - 24) / h));

// ---- rotate and outpaint ----------------------------------------------------------------------------------
const RATIOS = ["1:1", "3:4", "4:3", "9:16", "16:9", "21:9"];

export function FrameStage({ url, spec, set }: { url: string; spec: Params; set: (s: Params) => void }) {
  const t = useT();
  const { ref, desk, size } = useDesk(url);
  const [held, setHeld] = useState<{ view: Rect } | null>(null);        // the view stands still while something is dragged
  const rot = Number(spec.rotate) || 0;
  const [tw, th] = size ? turned(size[0], size[1], rot) : [1, 1];
  const full: Rect = { x: 0, y: 0, w: tw, h: th };
  const f: Rect = spec.frame ?? full;
  const put = (frame: Rect, rotate = rot) => {
    const [w, h] = size ? turned(size[0], size[1], rotate) : [1, 1];
    set({ ...spec, rotate, frame, ...cropAndPad(frame, w, h) });
  };
  const turn = (deg: number) => {
    if (!size) return;
    const [w, h] = turned(size[0], size[1], deg);
    // a frame that was never touched goes on being the whole picture; another keeps its place around the middle
    put(spec.frame && JSON.stringify(f) !== JSON.stringify(full) ? { ...f, x: f.x + (w - tw) / 2, y: f.y + (h - th) / 2 } : { x: 0, y: 0, w, h }, deg);
  };
  const box = (() => { const x = Math.min(0, f.x), y = Math.min(0, f.y), x1 = Math.max(tw, f.x + f.w), y1 = Math.max(th, f.y + f.h), m = Math.max(x1 - x, y1 - y) * MARGIN; return { x: x - m, y: y - m, w: x1 - x + 2 * m, h: y1 - y + 2 * m }; })();
  const view = held?.view ?? box;
  const k = fit(desk, view.w, view.h);
  // blank added on each side in pixels; below zero: cut away
  const pads = { l: -f.x, t: -f.y, r: f.x + f.w - tw, b: f.y + f.h - th };
  const pad = (side: keyof typeof pads, v: number) => { const q = { ...pads, [side]: v }, w = tw + q.l + q.r, h = th + q.t + q.b; if (size && w >= 16 && h >= 16) put({ x: -q.l, y: -q.t, w, h }); };
  const x0 = Math.max(0, f.x), y0 = Math.max(0, f.y), inside: Rect = { x: x0, y: y0, w: Math.max(1, Math.min(tw, f.x + f.w) - x0), h: Math.max(1, Math.min(th, f.y + f.h) - y0) };
  const out = `${Math.round(f.w)} × ${Math.round(f.h)}`;
  const mid = useRef<HTMLDivElement>(null);
  return (
    <div className="desk-wrap">
      <div className="subbar frame-bar">
        <span className="dim">{t("img.fillTo")}</span>{RATIOS.map((r) => <button key={r} className="ghost tiny" onClick={() => put(frameFor(tw, th, r))}>{r}</button>)}
        <button className="ghost tiny" onClick={() => put(inside)}>{t("img.noBlank")}</button><button className="ghost tiny" onClick={() => size && put({ x: 0, y: 0, w: size[0], h: size[1] }, 0)}>{t("img.resetAll")}</button>
        {(["l", "t", "r", "b"] as const).map((k) => <label key={k} className="dim pad">{t(`img.pad.${k}` as Key)} <PadBox value={pads[k]} onSet={(v) => pad(k, v)} /></label>)}<span className="grow" />
        <span>{t("img.rotate")}</span><input type="range" min={-180} max={180} step={0.5} value={rot} onChange={(e) => turn(Number(e.target.value))} />
        <input style={{ width: 56 }} value={rot} onChange={(e) => Number.isFinite(Number(e.target.value)) && turn(Number(e.target.value))} />
        <button className="ghost tiny" onClick={() => turn(rot > 90 ? rot - 270 : rot + 90)}>⟳ 90°</button><button className="ghost tiny" onClick={() => turn(0)}>0°</button>
        <span className="dim">{out}</span>
      </div>
      <div className="desk" ref={ref}>
        {size && <div className="world" style={{ width: view.w * k, height: view.h * k }}>
          <div className="origin" style={{ left: -view.x * k, top: -view.y * k }}>
            <div className="newpart" style={{ left: f.x * k, top: f.y * k, width: f.w * k, height: f.h * k }} />
            <img ref={mid as never} src={url} alt="" draggable={false} style={{ position: "absolute", width: size[0] * k, height: size[1] * k, left: ((tw - size[0]) / 2) * k, top: ((th - size[1]) / 2) * k, transform: `rotate(${rot}deg)` }} />
            <RectEdit r={f} k={[k, k]} on set={(r) => { setHeld((x) => x ?? { view }); put(r); }} end={() => setHeld(null)} className="frame">
              <i className="spin" title={t("img.rotateHelp")} onPointerDown={(e) => {
                const im = (mid.current as HTMLElement).getBoundingClientRect(), cx = im.left + im.width / 2, cy = im.top + im.height / 2;
                const a0 = Math.atan2(e.clientY - cy, e.clientX - cx), from = rot;
                setHeld({ view });
                follow(e, (_x, _y, ev) => {
                  let d = from + ((Math.atan2(ev.clientY - cy, ev.clientX - cx) - a0) * 180) / Math.PI;
                  d = ev.shiftKey ? Math.round(d / 15) * 15 : Math.round(d * 2) / 2;
                  turn(((((d + 180) % 360) + 360) % 360) - 180);
                }, () => setHeld(null));
              }}>⟳</i>
            </RectEdit>
          </div>
        </div>}
      </div>
    </div>
  );
}

/** Takes the number when the box is left, so that "-" and "1" on the way to "120" change nothing. */
function PadBox({ value, onSet }: { value: number; onSet: (v: number) => void }) {
  const v = Math.round(value);
  return <input key={v} style={{ width: 52 }} inputMode="numeric" defaultValue={v} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
    onBlur={(e) => { const n = Math.round(Number(e.target.value)); if (e.target.value.trim() && Number.isFinite(n) && n !== v) onSet(n); else e.target.value = String(v); }} />;
}

// ---- boxes --------------------------------------------------------------------------------------------------
export interface LayoutBox extends Rect { text: string; desc: string }

/** Boxes in shares of the picture (0..1). `one`: drawing a new box replaces the old one. */
export function BoxStage({ url, ratio, boxes, set, sel, onSel, one }: { url: string; ratio: number; boxes: LayoutBox[]; set: (b: LayoutBox[]) => void; sel: number; onSel: (i: number) => void; one?: boolean }) {
  const { ref, desk, size } = useDesk(url);
  const r = url ? (size ? size[0] / size[1] : 0) : ratio;
  const h = r ? fit(desk, r, 1) : 0, w = h * r;
  const whole: Rect = { x: 0, y: 0, w: 1, h: 1 };
  const draw = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / w, y = (e.clientY - b.top) / h;
    const keep = one ? [] : boxes;
    onSel(keep.length);
    follow(e, (dx, dy) => {
      const x1 = Math.max(0, Math.min(1, x + dx / w)), y1 = Math.max(0, Math.min(1, y + dy / h));
      if (Math.abs(dx) < 6 && Math.abs(dy) < 6) return;
      set([...keep, { x: Math.min(x, x1), y: Math.min(y, y1), w: Math.abs(x1 - x), h: Math.abs(y1 - y), text: "", desc: "", ...(one && boxes[0] ? { text: boxes[0].text, desc: boxes[0].desc } : {}) }]);
    });
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Delete" || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement).tagName) || !boxes[sel]) return;
      set(boxes.filter((_, i) => i !== sel));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return (
    <div className="desk" ref={ref}>
      {h > 0 && <div className="world paper" style={{ width: w, height: h }} onPointerDown={draw}>
        {url && <img src={url} alt="" draggable={false} style={{ width: "100%", height: "100%" }} />}
        {boxes.map((b, i) => <RectEdit key={i} r={b} k={[w, h]} on={i === sel} onPick={() => onSel(i)} within={whole} set={(x) => set(boxes.map((y, j) => (j === i ? { ...y, ...x } : y)))}>
          {!one && <span className="boxlabel">{i + 1} {b.text ? `“${b.text}”` : b.desc}</span>}
        </RectEdit>)}
      </div>}
    </div>
  );
}

// ---- mask -----------------------------------------------------------------------------------------------------
export interface MaskHandle { blob: () => Promise<Blob | null> }          // null: nothing was painted since the last time

/** What a click or a name stands for in the picture. `missing`: what to show while it is not installed. */
export interface Finding { ask: (q: { point?: [number, number]; thing?: boolean; text?: string }) => Promise<Found>; missing: React.ReactNode; want: () => void; say: (m: string) => void; fail: (e: unknown) => void }
type MaskTool = "brush" | "erase" | "box" | "thing" | "who";

/** The mask painted right on the picture, at the picture's own resolution. Red = repaint. */
export const MaskStage = forwardRef<MaskHandle, { url: string; mask: string; onTouch: () => void; onLeave: (b: Promise<Blob | null>) => void; find: Finding }>(function MaskStage({ url, mask, onTouch, onLeave, find }, out) {
  const t = useT();
  const { ref, desk, size } = useDesk(url);
  const cv = useRef<HTMLCanvasElement>(null);
  const [tool, setTool] = useState<MaskTool>("brush");
  const clicks = tool === "thing" || tool === "who";
  const [looking, setLooking] = useState(false);
  const [name, setName] = useState("");
  const [brush, setBrush] = useState(48);
  const dirty = useRef(false);
  const loaded = useRef("");
  const touch = () => { if (!dirty.current) { dirty.current = true; onTouch(); } };
  const g = () => cv.current!.getContext("2d")!;

  useEffect(() => {
    if (!size || !cv.current || dirty.current) return;
    const key = `${url}|${mask}`;
    if (loaded.current === key) return;
    loaded.current = key;
    cv.current.width = size[0]; cv.current.height = size[1];
    if (!mask) return;
    const im = new Image();
    im.crossOrigin = "anonymous";
    im.onload = () => {
      if (loaded.current !== key || dirty.current || !cv.current) return;
      const c = g();
      c.drawImage(im, 0, 0, size[0], size[1]);
      const d = c.getImageData(0, 0, size[0], size[1]);
      for (let i = 0; i < d.data.length; i += 4) { d.data[i + 3] = d.data[i]; d.data[i] = 255; d.data[i + 1] = d.data[i + 2] = 40; }
      c.putImageData(d, 0, 0);
    };
    im.src = mask;
  }, [url, mask, size]);
  const leave = useRef(onLeave);
  leave.current = onLeave;
  const blob = async (c: HTMLCanvasElement | null): Promise<Blob | null> => {
    if (!c || !dirty.current) return null;
    dirty.current = false;
    const o = document.createElement("canvas");
    o.width = c.width; o.height = c.height;
    const x = o.getContext("2d")!;
    const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height);
    for (let i = 0; i < d.data.length; i += 4) { d.data[i] = d.data[i + 1] = d.data[i + 2] = d.data[i + 3]; d.data[i + 3] = 255; }
    x.putImageData(d, 0, 0);
    return new Promise((ok) => o.toBlob(ok, "image/png"));
  };
  useImperativeHandle(out, () => ({ blob: () => blob(cv.current) }));
  useLayoutEffect(() => () => { if (dirty.current) leave.current(blob(cv.current)); }, []);          // eslint-disable-line react-hooks/exhaustive-deps

  const k = size ? fit(desk, size[0], size[1]) : 1;
  const all = (op: GlobalCompositeOperation, box?: [number, number, number, number]) => {
    const c = g();
    c.globalCompositeOperation = op; c.fillStyle = "rgb(255,40,40)";
    c.fillRect(...(box ?? [0, 0, cv.current!.width, cv.current!.height]));
    c.globalCompositeOperation = "source-over";
    touch();
  };
  /** Outlines (0..1) become paint, or are taken away; what lies inside an outline within one stays as it is. */
  const pour = (shapes: Shape[], erase: boolean) => {
    const c = g(), { width: w, height: h } = cv.current!;
    c.globalCompositeOperation = erase ? "destination-out" : "source-over"; c.fillStyle = "rgb(255,40,40)";
    for (const s of shapes) {
      c.beginPath();
      for (const line of s) { line.forEach(([x, y], i) => (i ? c.lineTo(x * w, y * h) : c.moveTo(x * w, y * h))); c.closePath(); }
      c.fill("evenodd");
    }
    c.globalCompositeOperation = "source-over";
    touch();
  };
  const look = async (q: { point?: [number, number]; thing?: boolean; text?: string }, erase = false) => {
    if (looking) return;
    setLooking(true);
    try {
      const { people } = await find.ask(q);
      if (!cv.current) return;
      if (!people.length) return find.say(t(q.text ? "img.find.noName" : "img.find.none"));
      pour(people.map((x) => x.shape), erase);
      if (q.text && people.some((x) => x.score < .7)) find.say(t("img.find.unsure"));
    } catch (e) { if ((e as Error).message) find.fail(e); } finally { setLooking(false); }
  };
  const [band, setBand] = useState<Rect | null>(null);
  const down = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const b = e.currentTarget.getBoundingClientRect(), x = (e.clientX - b.left) / k, y = (e.clientY - b.top) / k, erase = tool === "erase" || e.button === 2 || e.altKey;
    if (clicks) { e.preventDefault(); if (!find.missing) void look({ point: [x / size![0], y / size![1]], ...(tool === "thing" ? { thing: true } : {}) }, e.button === 2 || e.altKey); return; }
    if (tool === "box") {
      let r: Rect | null = null;
      return follow(e, (dx, dy) => { r = { x: Math.min(x, x + dx / k), y: Math.min(y, y + dy / k), w: Math.abs(dx / k), h: Math.abs(dy / k) }; setBand(r); },
        () => { setBand(null); if (r) all(erase ? "destination-out" : "source-over", [r.x, r.y, r.w, r.h]); });
    }
    let last = [x, y];
    const line = (to: number[]) => {
      const c = g();
      c.globalCompositeOperation = erase ? "destination-out" : "source-over";
      c.strokeStyle = "rgb(255,40,40)"; c.lineWidth = brush / k; c.lineCap = c.lineJoin = "round";
      c.beginPath(); c.moveTo(last[0], last[1]); c.lineTo(to[0], to[1] + (to[0] === last[0] && to[1] === last[1] ? 0.01 : 0)); c.stroke();
      c.globalCompositeOperation = "source-over";
      last = to;
    };
    line([x, y]); touch();
    follow(e, (dx, dy) => line([x + dx / k, y + dy / k]));
  };
  return (
    <div className="desk-wrap">
      <div className="subbar">
        <Tabs value={tool} onChange={(x) => { setTool(x); if (x === "thing" || x === "who") find.want(); }} items={[["brush", t("mask.brush")], ["erase", t("mask.erase")], ["box", t("img.boxMask")], ["thing", t("img.find.thing")], ["who", t("img.find.who")]]} />
        {clicks && !find.missing && <input className="find-name" value={name} disabled={looking} title={t("img.find.name.h")} placeholder={t("img.find.name")} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) void look({ text: name.trim() }, e.altKey); }} />}
        {(tool === "brush" || tool === "erase") && <><input type="range" min={4} max={240} value={brush} onChange={(e) => setBrush(Number(e.target.value))} /><span className="dim">{brush}px</span></>}
        <span className="grow" /><span className="dim">{t(looking ? "img.find.looking" : clicks ? "img.find.help" : "img.maskHelp")}</span>
        <button className="ghost tiny" onClick={() => all("xor")}>{t("mask.invert")}</button><button className="ghost tiny" onClick={() => all("destination-out")}>{t("mask.clear")}</button>
      </div>
      {clicks && find.missing && <div className="find-get">{find.missing}</div>}
      <div className="desk" ref={ref}>
        {size && <div className="world" style={{ width: size[0] * k, height: size[1] * k }}>
          <img src={url} alt="" draggable={false} style={{ width: "100%", height: "100%" }} />
          <canvas ref={cv} className="maskink" style={{ cursor: looking ? "progress" : clicks ? "pointer" : "crosshair" }} onContextMenu={(e) => e.preventDefault()} onPointerDown={down} />
          {band && <div className="rect on" style={{ left: band.x * k, top: band.y * k, width: band.w * k, height: band.h * k }} />}
        </div>}
      </div>
    </div>
  );
});
