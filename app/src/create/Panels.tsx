import { useState } from "react";
import { useT, type Key } from "../i18n";
import type { CardEdit, Join, JoinSet, Route, RouteSettings, Shot } from "./model";

/** Number box that saves when it is left or Enter is pressed. */
export function N({ label, value, step = 1, onSet, unit, empty }: { label: string; value: number | null | undefined; step?: number; onSet: (v: number) => void; unit?: string; empty?: number }) {
  const [text, setText] = useState<string | null>(null);
  const save = () => { const v = Number(text); if (text !== null) { if (text.trim() && Number.isFinite(v)) { if (v !== value) onSet(v); } else if (!text.trim() && empty !== undefined) onSet(empty); } setText(null); };
  return <label className="field"><span className="field-l">{label}{unit ? ` (${unit})` : ""}</span><input inputMode="decimal" value={text ?? (value ?? "")} onFocus={(e) => { setText(String(value ?? "")); e.target.select(); }} onChange={(e) => setText(e.target.value)} onBlur={save}
    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); const v = Number((Number(text ?? value ?? 0) + (e.key === "ArrowUp" ? step : -step)).toFixed(3)); setText(String(v)); onSet(v); } }} /></label>;
}
const Toggle = ({ label, on, set, hint }: { label: string; on: boolean; set: (v: boolean) => void; hint?: string }) =>
  <div className="field"><label className="chk"><input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} /> {label}</label>{hint && <span className="field-h">{hint}</span>}</div>;

export const CARRY = [0, 5, 22, 39, 56];
export function CarrySelect({ value, onSet, label, hint }: { value: number; onSet: (v: number) => void; label: string; hint?: string }) {
  const t = useT();
  return <label className="field"><span className="field-l">{label}</span><select value={value} onChange={(e) => onSet(Number(e.target.value))}>{CARRY.map((n) => <option key={n} value={n}>{n ? t("join.frames", { n, s: (n / 24).toFixed(1) }) : t("join.cut")}</option>)}</select>{hint && <span className="field-h">{hint}</span>}</label>;
}

/** How a shot hangs on the ones beside it. Shown at the top of the shot form. */
export function JoinBox({ index, last, loop, join, set }: { index: number; last: boolean; loop: boolean; join: Join; set: (x: Partial<JoinSet>) => void }) {
  const t = useT();
  const down = !last || loop;
  if (!index && !down) return null;
  return (
    <div className="joinbox">
      <div className="row2">
        {index > 0 ? <CarrySelect label={t("join.head")} value={join.head} onSet={(head) => set({ head })} hint={t("join.head.h")} /> : <span />}
        {down ? <CarrySelect label={t(last ? "join.loop" : "join.tail")} value={join.tail} onSet={(tail) => set({ tail })} hint={t("join.tail.h")} /> : <span />}
      </div>
      {(join.head > 0 || join.tail > 0) && <div className="row2">
        {join.head > 0 ? <N label={t("join.redraw")} step={0.05} value={join.redraw} onSet={(redraw) => set({ redraw })} /> : <span />}
        {join.tail > 0 ? <N label={t("join.redraw")} step={0.05} value={join.redraw_tail} onSet={(redraw_tail) => set({ redraw_tail })} /> : <span />}</div>}
    </div>
  );
}

/** What the film does with the seams of joined shots. */
export function SeamOptions({ s, set, hints }: { s: RouteSettings; set: (x: RouteSettings) => void; hints?: boolean }) {
  const t = useT();
  const h = (k: Key) => (hints ? t(k) : undefined);
  return <>
    <Toggle label={t("route.color")} hint={h("route.color.h")} on={s.seam_color !== false} set={(seam_color) => set({ seam_color })} />
    {s.seam_color !== false && <Toggle label={t("route.local")} hint={h("route.local.h")} on={!!s.seam_local} set={(seam_local) => set({ seam_local })} />}
    <label className="field"><span className="field-l">{t("route.overlap")}</span><select value={s.seam_overlap ?? ""} onChange={(e) => set({ seam_overlap: e.target.value as "" | "smart" | "mix" })}>
      <option value="">{t("route.overlap.off")}</option><option value="smart">{t("route.overlap.smart")}</option><option value="mix">{t("route.overlap.mix")}</option></select>{hints && <span className="field-h">{t("route.overlap.h")}</span>}</label>
    <Toggle label={t("route.rife")} hint={h("route.rife.h")} on={!!s.seam_rife} set={(seam_rife) => set({ seam_rife })} />
  </>;
}

export function SeamPanel({ before, after, join, prev, set, cut, onRedo, onBoth, onPlay, onBridge, onMerge, route, setRoute }: {
  before: Shot; after: Shot; join: Join; prev: Join; set: (shot: string, x: Partial<JoinSet>) => void; cut: boolean; onRedo: () => void; onBoth: (strength: number, width: number) => void; onPlay: () => void;
  onBridge: () => void; onMerge: () => void; route: Route; setRoute: (s: RouteSettings) => void;
}) {
  const t = useT();
  const [strength, setStrength] = useState(0.6);
  const [width, setWidth] = useState(12);
  const dir = join.head ? "head" : prev.tail ? "tail" : "cut";
  const n = join.head || prev.tail;
  const s = route.settings ?? {};
  const pick = (d: string) => { if (d === "head") set(after.id, { head: n || 22 }); else if (d === "tail") set(before.id, { tail: n || 22 }); else { set(after.id, { head: 0 }); set(before.id, { tail: 0 }); } };
  return <>
    <h4>{before.name} → {after.name}</h4>
    <label className="field"><span className="field-l">{t("seam.how")}</span><select value={dir} onChange={(e) => pick(e.target.value)}><option value="cut">{t("join.cut")}</option><option value="head">{t("seam.head")}</option><option value="tail">{t("seam.tail")}</option></select></label>
    {dir !== "cut" && <div className="row2"><CarrySelect label={t("seam.count")} value={n} onSet={(v) => set(dir === "head" ? after.id : before.id, { [dir]: v })} />
      <N label={t("join.redraw")} step={0.05} value={dir === "head" ? join.redraw : prev.redraw_tail} onSet={(v) => set(dir === "head" ? after.id : before.id, dir === "head" ? { redraw: v } : { redraw_tail: v })} /></div>}
    <div className="btnrow"><button onClick={onPlay}>▶ {t("seam.play")}</button><button onClick={onRedo}>{t(dir === "tail" ? "seam.redoPrev" : "seam.redoNext")}</button><button onClick={onBridge}>{t("seam.bridge")}</button><button onClick={onMerge}>{t("seam.merge")}</button></div>
    <h4>{t("seam.both")}</h4><div className="hint">{t("seam.both.h")}</div>
    <div className="row2"><N label={t("redo.strength")} step={0.05} value={strength} onSet={setStrength} /><N label={t("seam.width")} value={width} onSet={setWidth} /></div>
    <button onClick={() => onBoth(strength, width)}>{t("seam.both")}</button>
    {!cut && <><h4>{t("seam.film")}</h4>
      <SeamOptions s={s} set={setRoute} hints /></>}
  </>;
}

const CROPS: [string, number][] = [["9:16", 9 / 16], ["16:9", 16 / 9], ["1:1", 1], ["4:3", 4 / 3], ["3:4", 3 / 4], ["21:9", 21 / 9]];
/** 剪辑: what the export does with the shot on this route. The version's file is never touched. */
export function CutPanel({ edit: e, set, joined, first, transitions, ratio, trim, onTrim, seconds }: {
  edit: CardEdit; set: (x: Partial<Record<keyof CardEdit, unknown>>) => void; joined: boolean; first: boolean; transitions: string[]; ratio: number; trim: { in: number; out: number } | null; onTrim: (v: { in: number; out: number } | null) => void; seconds: number;
}) {
  const t = useT();
  const c = e.crop ?? { x: 0, y: 0, w: 1, h: 1 };
  const crop = (x: Partial<typeof c>) => {
    const n = { ...c, ...x };
    n.w = Math.min(1, Math.max(0.05, n.w)); n.h = Math.min(1, Math.max(0.05, n.h)); n.x = Math.min(1 - n.w, Math.max(0, n.x)); n.y = Math.min(1 - n.h, Math.max(0, n.y));
    set({ crop: n.w > 0.999 && n.h > 0.999 ? null : n });
  };
  const toRatio = (r: number) => { const w = Math.min(1, r / ratio), h = Math.min(1, ratio / r); crop({ w, h, x: (1 - w) / 2, y: (1 - h) / 2 }); };
  const pct = (k: keyof typeof c) => <N label={t(`cut.${k}` as Key)} unit="%" value={Math.round(c[k] * 100)} onSet={(v) => crop({ [k]: v / 100 })} />;
  return <>
    <div className="row3"><N label={t("mon.in")} unit="s" step={0.05} value={Number((trim?.in ?? 0).toFixed(3))} onSet={(v) => onTrim({ in: Math.max(0, v), out: trim?.out ?? seconds })} />
      <N label={t("mon.out")} unit="s" step={0.05} value={Number((trim?.out ?? seconds).toFixed(3))} onSet={(v) => onTrim({ in: trim?.in ?? 0, out: Math.min(seconds, v) })} />
      <label className="field"><span className="field-l">&nbsp;</span><button disabled={!trim} onClick={() => onTrim(null)}>{t("mon.whole")}</button></label></div>
    <div className="row2"><N label={t("cut.speed")} step={0.1} value={e.speed ?? 1} onSet={(speed) => set({ speed: speed === 1 ? null : speed })} /><N label={t("cut.volume")} unit="%" step={5} value={Math.round((e.volume ?? 1) * 100)} onSet={(v) => set({ volume: v === 100 ? null : v / 100 })} />
      <N label={t("cut.fadeIn")} unit="s" step={0.1} value={e.fade_in ?? 0} onSet={(v) => set({ fade_in: v || null })} /><N label={t("cut.fadeOut")} unit="s" step={0.1} value={e.fade_out ?? 0} onSet={(v) => set({ fade_out: v || null })} /></div>
    {!first && <><h4>{t("cut.transition")}</h4>{joined ? <div className="hint">{t("cut.noTransition")}</div> : <div className="row2">
      <label className="field"><span className="field-l">{t("cut.kind")}</span><select value={e.transition?.type ?? ""} onChange={(x) => set({ transition: x.target.value ? { type: x.target.value, dur: e.transition?.dur ?? 0.5 } : null })}><option value="">{t("join.cut")}</option>{transitions.map((x) => <option key={x} value={x}>{t(`tr.${x}` as Key)}</option>)}</select></label>
      {e.transition && <N label={t("cut.length")} unit="s" step={0.1} value={e.transition.dur} onSet={(dur) => set({ transition: { ...e.transition, dur } })} />}</div>}</>}
    <h4>{t("cut.frame")}</h4>
    <div className="bins" style={{ padding: "0 0 8px" }}>{CROPS.map(([n, r]) => <button key={n} onClick={() => toRatio(r)}>{n}</button>)}<button onClick={() => set({ crop: null })}>{t("cut.full")}</button></div>
    <div className="row2">{pct("x")}{pct("y")}{pct("w")}{pct("h")}</div>
    <Toggle label={t("cut.flip")} on={!!e.flip} set={(flip) => set({ flip: flip || null })} />
    <h4>{t("cut.look")}</h4>
    <div className="row3"><N label={t("cut.brightness")} step={0.02} value={e.brightness ?? 0} onSet={(v) => set({ brightness: v || null })} /><N label={t("cut.contrast")} step={0.05} value={e.contrast ?? 1} onSet={(v) => set({ contrast: v === 1 ? null : v })} /><N label={t("cut.saturation")} step={0.05} value={e.saturation ?? 1} onSet={(v) => set({ saturation: v === 1 ? null : v })} /></div>
    <div className="hint">{t("cut.note")}</div>
  </>;
}
