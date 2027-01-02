// The 3D stage page: what can be put there on the left, the stage with its timeline in the middle, whatever is selected on the right.
import { useEffect, useMemo, useRef } from "react";
import { useT, type Key } from "../i18n";
import { ACTS, addWay, camAt, colorName, GROUPS, legsOf, lengthOf, framesOfFloor, MOVES, notesOf, PALETTE, PLACES, SIZES, THINGS, type Actor, type Cam, type Floor, type Hold, type Item, type Light, type Mark, type V3 } from "./floor";
import { World, type Look, type Pick } from "./floorWorld";
import type { Character } from "./model";
import { NumBox, Tabs } from "./ui";

export interface FloorApi {
  /** the 3D view is there, new and empty */ made: () => void;
  floor: Floor; sel: Pick; select: (p: Pick) => void; cam: Cam | undefined; t: number; seek: (t: number) => void; playing: boolean; play: () => void; look: Look; setLook: (l: Look) => void;
  change: (patch: Partial<Floor>) => void; done: () => void; people: Character[]; world: React.RefObject<World | null>; menu: (p: Pick, x: number, y: number) => void;
  addThing: (kind: string) => void; addActor: () => void; addCam: () => void; addMarkAt: (x: number, z: number) => void; copy: () => void; remove: () => void;
  /** the performances out of videos there are; read: grows when one was read */ moves: { key: string; name: string }[]; read: number; take: (actor: string, n: number, clip: string) => void; extract: (actor: string, n: number) => void;
}
const round = (v: number, n = 100) => Math.round(v * n) / n;

/** A thing from the front, drawn from its parts. */
function ThingPic({ kind }: { kind: string }) {
  const [, [w, h], , parts] = THINGS[kind], k = Math.min(44 / w, 30 / h), W = w * k, H = h * k;
  return <svg viewBox="0 0 52 36" aria-hidden>{[...parts].sort((a, b) => a[1][2] - b[1][2]).map(([s, at, sz, v], i) => { const x = 26 + (at[0] - sz[0] / 2) * W, y = 33 - (at[1] + sz[1] / 2) * H, a = Math.max(.8, sz[0] * W), b = Math.max(.8, sz[1] * H), c = `hsl(215 9% ${Math.round(v * 78 + 8)}%)`;
    return s === "ball" || (s === "wheel" && a > b * .6) ? <ellipse key={i} cx={x + a / 2} cy={y + b / 2} rx={a / 2} ry={b / 2} fill={c} /> : s === "dish" ? <path key={i} d={`M${x} ${y}h${a}l${-a * .22} ${b}h${-a * .56}z`} fill={c} /> : s === "hood" ? <path key={i} d={`M${x + a * .42} ${y}h${a * .16}l${a * .42} ${b}h${-a}z`} fill={c} /> : <rect key={i} x={x} y={y} width={a} height={b} fill={c} />; })}</svg>;
}
/** A place from above. */
function PlacePic({ place }: { place: string }) {
  const p = PLACES[place];
  return <svg viewBox="-6 -6.2 12 9.4" aria-hidden>{p.items.map((i, n) => <rect key={n} x={-i.size[0] / 2} y={-i.size[2] / 2} width={i.size[0]} height={Math.max(.16, i.size[2])} rx=".08" transform={`translate(${i.x} ${i.z}) rotate(${-i.turn})`} fill={`hsl(215 9% ${i.kind === "house" ? 32 : i.kind === "rug" ? 26 : 56}%)`} />)}
    <path d={`M${p.walk[0]} ${p.walk[1]}L${p.walk[2]} ${p.walk[3]}`} stroke="#4a78e0" strokeWidth=".14" /><circle cx={p.walk[2]} cy={p.walk[3]} r=".3" fill="#4a78e0" /></svg>;
}
export function Places({ onPick, on }: { onPick: (place: string) => void; on?: string }) {
  const t = useT();
  return <div className="floor-cards">{Object.keys(PLACES).map((k) => <button type="button" key={k} className={k === on ? "on" : ""} onClick={() => onPick(k)}><PlacePic place={k} /><span>{t(`fl.place.${k}` as Key)}</span></button>)}</div>;
}
export function Things({ onPick }: { onPick: (kind: string) => void }) {
  const t = useT();
  return <>{GROUPS.map((g) => <div key={g}><div className="fsec">{t(`fl.group.${g}`)}</div><div className="floor-cards three">{Object.keys(THINGS).filter((k) => THINGS[k][0] === g).map((k) => <button key={k} onClick={() => onPick(k)}><ThingPic kind={k} /><span>{t(`fl.thing.${k}` as Key)}</span></button>)}</div></div>)}</>;
}
export const thingName = (t: ReturnType<typeof useT>, i: Item) => i.name || t(`fl.thing.${i.kind}` as Key);
export function Inside({ api }: { api: FloorApi }) {
  const t = useT(), { floor: f, sel, select } = api, on = (id: string) => (sel?.id === id ? "on" : "");
  return <div className="floor-list">
    <div className="fsec">{t("fl.people")}</div>{f.actors.map((a) => <button key={a.id} className={on(a.id)} onClick={() => select({ kind: "actor", id: a.id })}><i className="dot" style={{ background: a.color }} />{a.name}</button>)}{!f.actors.length && <div className="hint">{t("fl.none")}</div>}
    <div className="fsec">{t("fl.cams")}</div>{f.cams.map((c) => <button key={c.id} className={on(c.id)} onClick={() => select({ kind: "cam", id: c.id })}>{c.name}<span className="dim"> {t(`fl.move.${c.move}` as Key)}</span></button>)}
    <div className="fsec">{t("fl.things")}</div>{f.items.map((i) => <button key={i.id} className={on(i.id)} onClick={() => select({ kind: "item", id: i.id })}>{thingName(t, i)}</button>)}{!f.items.length && <div className="hint">{t("fl.none")}</div>}
  </div>;
}

/** The stage itself. */
export function FloorView({ api }: { api: FloorApi }) {
  const t = useT(), box = useRef<HTMLDivElement>(null), live = useRef(api); live.current = api;
  useEffect(() => {
    const w = new World(box.current!, {
      onSelect: (p) => live.current.select(p), onDrop: () => live.current.done(), onFloor: (x, z) => live.current.addMarkAt(x, z), onMenu: (p, x, y) => live.current.menu(p, x, y),
      onMove: (p, x, z) => {
        const { floor: f, change } = live.current;
        if (p.kind === "item") change({ items: f.items.map((i) => (i.id === p.id ? { ...i, x, z, home: undefined, ...(i.way ? { way: i.way.map((w) => ({ ...w, x: round(w.x + x - i.x), z: round(w.z + z - i.z) })) } : {}) } : i)) });          // its way goes along
        else if (p.kind === "way") change({ items: f.items.map((i) => (i.id === p.id ? { ...i, way: i.way!.map((w, n) => (n === p.n ? { ...w, x, z } : w)) } : i)) });
        else if (p.kind === "cam") change({ cams: f.cams.map((c) => (c.id === p.id ? { ...c, pos: [x, c.pos[1], z] as V3 } : c)) });
        else if (p.kind === "aim") change({ cams: f.cams.map((c) => (c.id === p.id ? { ...c, aim: [x, c.aim[1], z] as V3 } : c)) });
        else if (p.kind === "mark") change({ actors: f.actors.map((a) => (a.id === p.id ? { ...a, marks: a.marks.map((m, n) => (n === p.n ? { ...m, x, z } : m)) } : a)) });
        else change({ actors: f.actors.map((a) => (a.id === p.id ? { ...a, marks: a.marks.map((m) => ({ ...m, x: round(m.x + x - a.marks[0].x), z: round(m.z + z - a.marks[0].z) })) } : a)) });      // the whole way goes along
      },
      onView: (pos, aim, done) => { const { floor: f, change, cam, done: end } = live.current; if (!cam) return; change({ cams: f.cams.map((c) => (c.id === cam.id ? { ...c, pos: pos.map((v) => round(v, 1000)) as V3, aim: aim.map((v) => round(v, 1000)) as V3 } : c)) }); if (done) end(); },
    });
    api.world.current = w; api.made();
    return () => { w.free(); api.world.current = null; };
  }, []);          // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.world.current?.show(api.floor, api.sel, api.cam?.id ?? "", api.t, api.look); }, [api.floor, api.sel, api.cam?.id, api.t, api.look, api.read]);          // eslint-disable-line react-hooks/exhaustive-deps
  return <div className="floor-view"><div className="floor-3d" ref={box} />
    <div className="floor-tools"><Tabs value={api.look} onChange={api.setLook} items={[["free", t("fl.look.free")], ["top", t("fl.look.top")], ["cam", t("fl.look.cam")]]} /></div>
    <div className="floor-tip">{t(api.look === "cam" ? "fl.tip.cam" : api.sel?.kind === "actor" || api.sel?.kind === "mark" ? "fl.tip.actor" : api.floor.items.find((i) => i.id === api.sel?.id)?.way ? "fl.tip.way" : "fl.tip")}</div>
  </div>;
}

/** In words: who does what, and what the camera does. */
export function DirectBar({ wish, set, go, busy, stop, again, prompt }: { wish: string; set: (v: string) => void; go: () => void; busy: boolean; stop: () => void; /** something was staged this way before */ again: boolean; /** the shot has words of its own */ prompt: boolean }) {
  const t = useT();
  return <div className="floor-direct"><span aria-hidden>✦</span><input value={wish} placeholder={t(again ? "dr.again" : prompt ? "dr.prompt" : "dr.ph")} onChange={(e) => set(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter" && !e.nativeEvent.isComposing && !busy) go(); }} />
    {busy ? <button onClick={stop} title={t("act.cancel")}>{t("dr.busy")} ×</button> : <button className="primary" onClick={go}>{t(!wish.trim() && prompt && !again ? "dr.goPrompt" : "dr.go")}</button>}</div>;
}

/** One performance, and the cameras that film it. */
export function FloorTime({ api }: { api: FloorApi }) {
  const t = useT(), { floor: f, sel, select, seek } = api, T = lengthOf(f), rows = useRef<HTMLDivElement>(null), pct = (s: number) => `${(Math.min(s, T) / T) * 100}%`;
  const at = (x: number) => { const b = rows.current!.getBoundingClientRect(); return Math.min(T, Math.max(0, ((x - b.left) / b.width) * T)); };
  const slide = (e: React.PointerEvent, move: (s: number) => void, end?: () => void) => {
    if (e.button !== 0) return;
    e.stopPropagation(); e.preventDefault();
    const go = (x: PointerEvent) => move(at(x.clientX)), up = () => { window.removeEventListener("pointermove", go); window.removeEventListener("pointerup", up); end?.(); };
    window.addEventListener("pointermove", go); window.addEventListener("pointerup", up);
  };
  const mark = (a: Actor, n: number, patch: Partial<Mark>) => api.change({ actors: f.actors.map((x) => (x.id === a.id ? { ...x, marks: x.marks.map((m, i) => (i === n ? { ...m, ...patch } : m)) } : x)) });
  const thing = (i: Item, patch: Partial<Item>) => api.change({ items: f.items.map((x) => (x.id === i.id ? { ...x, ...patch } : x)) }), movers = f.items.flatMap((i) => (["way", "lift", "spin", "held"] as const).filter((k) => (k === "way" || k === "held" ? i[k]?.length : i[k])).map((k) => ({ i, k })));
  const cam = (c: Cam, patch: Partial<Cam>) => api.change({ cams: f.cams.map((x) => (x.id === c.id ? { ...x, ...patch } : x)) });
  const tenth = (s: number) => Math.round(s * 20) / 20, cutOf = (a: number, b: number): [number, number] | undefined => (a < .06 && b > T - .06 ? undefined : [a < .06 ? 0 : tenth(a), b > T - .06 ? T : tenth(b)]);
  return <div className="pane bottom floor-time">
    <div className="phead"><button className="ghost tiny" title="Space" onClick={api.play}>{api.playing ? "❙❙" : "▶"}</button><span className="mono">{api.t.toFixed(1)} / {T.toFixed(1)}s</span><span className="grow" /><span className="dim">{t("fl.time.h")}</span></div>
    <div className="floor-rows"><div className="floor-names"><span />{f.actors.map((a) => <span key={a.id} className={sel?.id === a.id ? "on" : ""} onClick={() => select({ kind: "actor", id: a.id })}>{a.name}</span>)}{movers.map(({ i, k }) => <span key={i.id + k} className={sel?.id === i.id ? "on" : ""} onClick={() => select({ kind: "item", id: i.id })}>{thingName(t, i)}</span>)}{f.cams.map((c) => <span key={c.id} className={sel?.id === c.id ? "on" : ""} onClick={() => select({ kind: "cam", id: c.id })}>{c.name}</span>)}</div>
      <div className="floor-tracks" ref={rows}>
        <div className="floor-ruler" onPointerDown={(e) => { seek(at(e.clientX)); slide(e, seek); }}>{Array.from({ length: Math.floor(T) + 1 }, (_, i) => <i key={i} style={{ left: pct(i) }}>{i}</i>)}</div>
        {f.actors.map((a) => <div key={a.id} className="floor-row" onPointerDown={() => select({ kind: "actor", id: a.id })}>
          {legsOf(a).map((w, i) => <b key={i} className="walk" style={{ left: pct(w.from), width: pct(w.to - w.from), background: `${a.color}55`, borderColor: a.color }}>{t(w.speed > 2.6 ? "fl.runs" : "fl.walks")} {w.speed.toFixed(1)} m/s</b>)}
          {a.marks.map((m, n) => m.act !== "stand" && <em key={`a${n}`} style={{ left: pct(m.t) }}>{m.act === "taken" ? api.moves.find((x) => x.key === m.clip)?.name ?? t("fl.act.taken") : t(`fl.act.${m.act}`)}</em>)}
          {a.marks.map((m, n) => <i key={`m${n}`} title={t("fl.mark", { n: n + 1 })} className={`stop ${sel?.kind === "mark" && sel.id === a.id && sel.n === n ? "on" : ""}`} style={{ left: pct(m.t), background: a.color }}
            onPointerDown={(e) => { select({ kind: "mark", id: a.id, n }); seek(m.t); if (n) slide(e, (s) => mark(a, n, { t: tenth(Math.max((a.marks[n - 1]?.t ?? 0) + .2, Math.min((a.marks[n + 1]?.t ?? T + .2) - .2, s))) }), api.done); else e.stopPropagation(); }} />)}</div>)}
        {movers.map(({ i, k }) => <div key={i.id + k} className="floor-row thing" onPointerDown={() => select({ kind: "item", id: i.id })}>
          {k === "held" ? i.held!.map((h, n) => <b key={n} style={{ left: pct(h.from), width: pct(Math.min(T, h.until ?? i.held![n + 1]?.from ?? T) - h.from), borderColor: f.actors.find((a) => a.id === h.by)?.color }}>{t("fl.held.by", { n: f.actors.find((a) => a.id === h.by)?.name ?? "?" })}
            <i className="end l" onPointerDown={(e) => slide(e, (s) => thing(i, { held: i.held!.map((x, m) => (m === n ? { ...x, plan: undefined, from: tenth(Math.min(s, (x.until ?? T) - .3)) } : x)) }), api.done)} /><i className="end r" onPointerDown={(e) => slide(e, (s) => thing(i, { held: i.held!.map((x, m) => (m === n ? { ...x, plan: undefined, until: s > T - .06 ? undefined : tenth(Math.max(s, x.from + .3)) } : x)) }), api.done)} /></b>)
            : k !== "way" ? ((x) => <b style={{ left: pct(x.from), width: pct(x.until - x.from) }}>{t(`fl.${k}`)}
            <i className="end l" onPointerDown={(e) => slide(e, (s) => thing(i, { [k]: { ...x, from: tenth(Math.min(s, x.until - .2)) } }), api.done)} /><i className="end r" onPointerDown={(e) => slide(e, (s) => thing(i, { [k]: { ...x, until: tenth(Math.max(s, x.from + .2)) } }), api.done)} /></b>)(i[k]!)
            : <><b style={{ left: pct(i.go ?? 0), width: pct(Math.max(...i.way!.map((w) => w.t)) - (i.go ?? 0)) }}>{t("fl.goes")}</b>
              <i className="stop" style={{ left: pct(i.go ?? 0) }} onPointerDown={(e) => slide(e, (s) => thing(i, { go: tenth(Math.min(s, Math.min(...i.way!.map((w) => w.t)) - .2)) }), api.done)} />
              {i.way!.map((w, n) => <i key={n} className={`stop ${sel?.kind === "way" && sel.id === i.id && sel.n === n ? "on" : ""}`} style={{ left: pct(w.t) }} onPointerDown={(e) => { select({ kind: "way", id: i.id, n }); seek(w.t); slide(e, (s) => thing(i, { way: i.way!.map((x, m) => (m === n ? { ...x, t: tenth(Math.max((i.way![n - 1]?.t ?? i.go ?? 0) + .2, Math.min((i.way![n + 1]?.t ?? T + .2) - .2, s))) } : x)) }), api.done); }} />)}</>}</div>)}
        {f.cams.map((c) => <div key={c.id} className="floor-row" onPointerDown={() => select({ kind: "cam", id: c.id })}>{[c.cut ?? [0, T]].map(([a, b]) => <b key="cut" className={`shot ${api.cam?.id === c.id ? "on" : ""}`} title={t("fl.cut.h")} style={{ left: pct(a), width: pct(b - a) }}>{t(`fl.move.${c.move}` as Key)}
          <i className="end l" onPointerDown={(e) => slide(e, (s) => cam(c, { cut: cutOf(Math.min(s, b - .7), b) }), api.done)} /><i className="end r" onPointerDown={(e) => slide(e, (s) => cam(c, { cut: cutOf(a, Math.max(s, a + .7)) }), api.done)} /></b>)}
          {((c.move !== "still" && c.move !== "track") || c.also) && <u title={t("fl.moving.h")} style={{ left: pct(c.from), width: pct(c.to - c.from) }}><i onPointerDown={(e) => slide(e, (s) => cam(c, { from: tenth(Math.min(s, c.to - .3)) }), api.done)} /><i className="r" onPointerDown={(e) => slide(e, (s) => cam(c, { to: tenth(Math.max(s, c.from + .3)) }), api.done)} /></u>}</div>)}
        <div className="floor-head" style={{ left: pct(api.t) }} />
      </div></div>
  </div>;
}

function Row({ label, children, tip }: { label: string; children: React.ReactNode; tip?: string }) { return <label className="floor-field" title={tip}><span>{label}</span>{children}</label>; }
function Slide({ v, min, max, step, unit, set, done }: { v: number; min: number; max: number; step: number; unit: string; set: (v: number) => void; done: () => void }) {
  return <span className="floor-slide"><input type="range" min={min} max={max} step={step} value={v} onChange={(e) => set(Number(e.target.value))} onPointerUp={done} /><NumBox value={v} step={step} onSet={set} /><span className="dim">{unit}</span></span>;
}
/** What is worth a word about this camera's picture; nothing here stops anybody. */
function Notes({ floor, cam, read }: { floor: Floor; cam: Cam | undefined; read: number }) {
  const t = useT(), list = useMemo(() => notesOf(floor, cam), [floor, cam, read]);          // eslint-disable-line react-hooks/exhaustive-deps
  return <><div className="fsec">{t("fl.check")}</div>{list.length ? list.map((n, i) => <div key={i} className="warnbox">{t(`fl.note.${n.what}` as Key, { who: n.who ?? "", s: (n.at ?? 0).toFixed(1), n: (n.n ?? 0).toFixed(1) })}</div>) : <div className="hint">✓ {t("fl.check.ok")}</div>}</>;
}
/** What a thing does by itself: it goes somewhere, up or down, or round. All three can be at once. */
function Moving({ item: i, api, set }: { item: Item; api: FloorApi; set: (p: Partial<Item>) => void }) {
  const t = useT(), f = api.floor, T = lengthOf(f), end = round(Math.min(T, 3)), a = (i.turn * Math.PI) / 180;
  const span = (x: { from: number; until: number }, put: (p: { from?: number; until?: number }) => void) => <span className="floor-cut"><NumBox value={x.from} step={.1} onSet={(from) => put({ from: Math.max(0, from) })} />–<NumBox value={x.until} step={.1} onSet={(until) => put({ until: Math.max(0, until) })} /><span className="dim">s</span></span>;
  return <><div className="fsec">{t("fl.moving")}</div>
    {(i.held ?? []).map((h, n) => { const put = (p: Partial<Hold>) => set({ held: i.held!.map((x, m) => (m === n ? { ...x, plan: undefined, ...p } : x)) }); return <div key={n} className="floor-mark"><b>✋</b><select value={h.by} onChange={(e) => put({ by: e.target.value })}>{!f.actors.some((a) => a.id === h.by) && <option value={h.by}>?</option>}{f.actors.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
      <select value={h.hand} onChange={(e) => put({ hand: e.target.value as Hold["hand"] })}>{(["R", "L", "both"] as const).map((x) => <option key={x} value={x}>{t(`fl.hand.${x}`)}</option>)}</select><button className="ghost tiny" title={t("fl.remove")} onClick={() => { const held = i.held!.filter((_, m) => m !== n); set({ held: held.length ? held : undefined }); }}>×</button>
      <div className="more"><label>{t("fl.held.from")}<NumBox value={h.from} step={.1} onSet={(v) => put({ from: Math.max(0, v) })} />s</label><label title={t("fl.held.until.h")}>{t("fl.held.until")}<input inputMode="decimal" placeholder={t("fl.held.end")} value={h.until ?? ""} onChange={(e) => { const v = e.target.value.trim(); if (!v) put({ until: undefined }); else if (Number.isFinite(Number(v))) put({ until: Number(v) }); }} />s</label></div></div>; })}
    {!!f.actors.length && <button className="tiny" title={t("fl.held.h")} onClick={() => { const was = i.held?.[i.held.length - 1], a = f.actors.find((x) => x.id !== was?.by) ?? f.actors[0], from = was ? round(Math.min(T - .5, was.until ?? Math.max(api.t, was.from + 1))) : 0; set({ held: [...(i.held ?? []).map((x, m) => (m === i.held!.length - 1 && x.until === undefined ? { ...x, until: from } : x)), { by: a.id, hand: i.size[0] > .4 || i.kind === "book" ? "both" : "R", from }] }); }}>✋ {t(i.held?.length ? "fl.held.next" : "fl.held")}</button>}
    <label className="chk" title={t("fl.goes.h")}><input type="checkbox" checked={!!i.way} onChange={(e) => set(e.target.checked ? { way: addWay(i, round(i.x + Math.sin(a) * 3), round(i.z + Math.cos(a) * 3), T) } : { way: undefined, go: undefined })} /> {t("fl.goes")}</label>
    {i.way && <><Row label={t("fl.go")}><NumBox value={i.go ?? 0} step={.1} onSet={(go) => set({ go: Math.max(0, go) })} /><span className="dim">s</span></Row>
      {i.way.map((w, n) => <Row key={n} label={`${n + 1} · ${t("fl.at")}`}><NumBox value={w.t} step={.1} onSet={(v) => set({ way: i.way!.map((x, m) => (m === n ? { ...x, t: Math.max(0, v) } : x)) })} /><span className="dim">s</span><button className="ghost tiny" title={t("fl.remove")} onClick={() => { const way = i.way!.filter((_, m) => m !== n); api.select({ kind: "item", id: i.id }); set(way.length ? { way } : { way: undefined, go: undefined }); }}>×</button></Row>)}<div className="hint">{t("fl.goes.more")}</div></>}
    <label className="chk"><input type="checkbox" checked={!!i.lift} onChange={(e) => set({ lift: e.target.checked ? { to: round((i.y ?? 0) + 1), from: 0, until: end } : undefined })} /> {t("fl.lift")}</label>
    {i.lift && <><Row label={t("fl.lift.to")}><NumBox value={i.lift.to} step={.1} onSet={(to) => set({ lift: { ...i.lift!, to } })} /><span className="dim">m</span></Row><Row label={t("fl.when")}>{span(i.lift, (p) => set({ lift: { ...i.lift!, ...p } }))}</Row></>}
    <label className="chk"><input type="checkbox" checked={!!i.spin} onChange={(e) => set({ spin: e.target.checked ? { by: 360, from: 0, until: round(T) } : undefined })} /> {t("fl.spin")}</label>
    {i.spin && <><Row label={t("fl.spin.by")} tip={t("fl.spin.h")}><Slide v={i.spin.by} min={-720} max={720} step={15} unit="°" set={(by) => set({ spin: { ...i.spin!, by } })} done={api.done} /></Row><Row label={t("fl.when")}>{span(i.spin, (p) => set({ spin: { ...i.spin!, ...p } }))}</Row></>}</>;
}
/** Where the light comes from, seen from above: round the middle is the direction, and the nearer to it, the higher. */
function Sun({ api }: { api: FloorApi }) {
  const t = useT(), f = api.floor, l = f.light, on = l?.from !== undefined, v = api.cam && camAt(api.cam, 0, f), box = useRef<SVGSVGElement>(null);
  if (f.set) return <><div className="fsec">{t("fl.light")}</div><div className="hint">{t("fl.light.set")}</div></>;
  const set = (p: Partial<Light>) => api.change({ light: { from: 0, high: 45, tone: "neutral", soft: false, ...l, ...p } }), a = ((l?.from ?? 0) * Math.PI) / 180, r = 42 * (1 - (l?.high ?? 45) / 90), look = v ? Math.atan2(v.pos[0] - v.aim[0], v.pos[2] - v.aim[2]) : 0;
  const at = (e: { clientX: number; clientY: number }) => { const b = box.current!.getBoundingClientRect(), x = ((e.clientX - b.left) / b.width) * 100 - 50, y = ((e.clientY - b.top) / b.height) * 100 - 50; set({ from: Math.round((Math.atan2(x, y) * 180) / Math.PI), high: Math.round(Math.max(8, Math.min(85, 90 * (1 - Math.hypot(x, y) / 42)))) }); };
  return <><div className="fsec">{t("fl.light")}</div>
    <div className="floor-grades two">{([false, true] as const).map((x) => <button key={String(x)} className={on === x ? "on" : ""} onClick={() => { if (x === on) return; if (x) set({ from: Math.round((look * 180) / Math.PI - 60) }); else api.change({ light: {} }); api.done(); }}><b>{t(x ? "fl.light.on" : "fl.light.off")}</b><span className="dim">{t(x ? "fl.light.on.h" : "fl.light.off.h")}</span></button>)}</div>
    {on && <div className="floor-sun"><svg ref={box} viewBox="-50 -50 100 100" role="img" aria-label={t("fl.light.dial")} onPointerDown={(e) => { const el = e.currentTarget; el.setPointerCapture(e.pointerId); at(e); }} onPointerMove={(e) => { if (e.buttons & 1) at(e); }} onPointerUp={api.done}>
      <title>{t("fl.light.dial")}</title><circle r="42" /><circle r="21" /><path d="M-42 0H42M0-42V42" /><path className="eye" d="M0 0L-5 -9H5Z" transform={`translate(${Math.sin(look) * 46} ${Math.cos(look) * 46}) rotate(${(-look * 180) / Math.PI})`} /><path className="ray" d={`M${Math.sin(a) * r} ${Math.cos(a) * r}L0 0`} /><circle className="sun" r="5" cx={Math.sin(a) * r} cy={Math.cos(a) * r} /></svg>
      <div><div className="seg">{([false, true] as const).map((x) => <button key={String(x)} className={!!l!.soft === x ? "on" : ""} onClick={() => { set({ soft: x }); api.done(); }}>{t(x ? "fl.light.soft" : "fl.light.hard")}</button>)}</div>
        <div className="seg">{(["warm", "neutral", "cool"] as const).map((x) => <button key={x} className={(l!.tone ?? "neutral") === x ? "on" : ""} onClick={() => { set({ tone: x }); api.done(); }}>{t(`fl.light.${x}`)}</button>)}</div>
        <div className="hint">{t("fl.light.h")}</div></div></div>}</>;
}
export function FloorForm({ api }: { api: FloorApi }) {
  const t = useT(), { floor: f, sel, change, done } = api;
  const item = (sel?.kind === "item" || sel?.kind === "way") && f.items.find((i) => i.id === sel.id), actor = (sel?.kind === "actor" || sel?.kind === "mark") && f.actors.find((a) => a.id === sel.id), cam = (sel?.kind === "cam" || sel?.kind === "aim") && f.cams.find((c) => c.id === sel.id);
  const foot = <div className="btnrow"><button className="tiny" onClick={api.copy}>{t("fl.copy")}</button><button className="tiny" title="Delete" onClick={api.remove}>{t("fl.remove")}</button></div>;
  if (item) {
    const set = (p: Partial<Item>) => change({ items: f.items.map((i) => (i.id === item.id ? { ...i, ...p } : i)) }), size = (n: number, v: number) => set({ size: item.size.map((x, i) => (i === n ? Math.max(.02, v) : x)) as V3 });
    return <><h3>{thingName(t, item)}</h3>
      <Row label={t("fl.name")} tip={t("fl.name.h")}><input value={item.name ?? ""} placeholder={THINGS[item.kind]?.[2]} onChange={(e) => set({ name: e.target.value })} /></Row><div className="hint">{t("fl.name.h")}</div>
      <Row label={t("fl.turn")}><Slide v={item.turn} min={-180} max={180} step={5} unit="°" set={(turn) => set({ turn })} done={done} /></Row>
      {(["w", "h", "d"] as const).map((k, n) => <Row key={k} label={t(`fl.${k}`)}><NumBox value={item.size[n]} step={.1} onSet={(v) => size(n, v)} /><span className="dim">m</span></Row>)}
      <Row label={t("fl.y")} tip={t("fl.y.h")}><NumBox value={item.y ?? 0} step={.1} onSet={(y) => set({ y })} /><span className="dim">m</span></Row>
      <Moving item={item} api={api} set={set} />{foot}</>;
  }
  if (actor) {
    const set = (p: Partial<Actor>) => change({ actors: f.actors.map((a) => (a.id === actor.id ? { ...a, ...p } : a)) }), mark = (n: number, p: Partial<Mark>) => set({ marks: actor.marks.map((m, i) => (i === n ? { ...m, ...p } : m)) });
    const who = api.people.filter((c) => !c.kind);
    return <><h3><i className="dot" style={{ background: actor.color }} />{actor.name}</h3>
      <Row label={t("fl.who")}><select value={actor.character ?? ""} onChange={(e) => { const c = who.find((x) => x.id === e.target.value); set({ character: c?.id ?? "", ...(c ? { name: c.name } : {}) }); }}><option value="">{t("fl.who.none")}</option>{who.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Row><div className="hint">{t(who.length ? "fl.who.h" : "fl.who.empty")}</div>
      <Row label={t("fl.name")}><input value={actor.name} onChange={(e) => set({ name: e.target.value })} /></Row>
      <Row label={t("fl.color")}><span className="floor-colors">{PALETTE.map(([c]) => <button key={c} title={colorName(c)} className={c === actor.color ? "on" : ""} style={{ background: c }} onClick={() => set({ color: c })} />)}</span></Row>
      <Row label={t("fl.height")}><Slide v={actor.height} min={.8} max={2.1} step={.05} unit="m" set={(height) => set({ height })} done={done} /></Row>
      <div className="fsec">{t("fl.marks")}</div><div className="hint">{t("fl.marks.h")}</div>
      {actor.marks.map((m, n) => <div key={n} className={`floor-mark ${sel?.kind === "mark" && sel.n === n ? "on" : ""}`} onPointerDown={() => api.select({ kind: "mark", id: actor.id, n })}>
        <b>{n + 1}</b><label>{t("fl.at")}<NumBox value={m.t} step={.1} disabled={!n} onSet={(v) => mark(n, { t: Math.max(0, v) })} />s</label>
        <select value={m.act === "taken" ? `:${m.clip}` : m.act} onChange={(e) => { const v = e.target.value; if (v === "+") api.extract(actor.id, n); else if (v[0] === ":") api.take(actor.id, n, v.slice(1)); else mark(n, { act: v as Mark["act"], clip: undefined, said: undefined }); }}>{ACTS.map((a) => <option key={a} value={a}>{t(`fl.act.${a}`)}</option>)}
          <optgroup label={t("fl.take")}>{api.moves.map((x) => <option key={x.key} value={`:${x.key}`}>{x.name}</option>)}{m.act === "taken" && !api.moves.some((x) => x.key === m.clip) && <option value={`:${m.clip}`}>{t("fl.take.gone")}</option>}<option value="+">{t("fl.take.new")}</option></optgroup></select>
        <div className="more">{n < actor.marks.length - 1 ? <label title={t("fl.stay.h")}>{t("fl.stay")}<NumBox value={m.stay} step={.1} onSet={(v) => mark(n, { stay: Math.max(0, v) })} />s</label> : null}<label title={t("fl.face.h")}>{t("fl.face")}<input inputMode="numeric" placeholder={t("fl.auto")} value={m.face ?? ""} onChange={(e) => { const v = e.target.value.trim(); if (!v) mark(n, { face: undefined }); else if (Number.isFinite(Number(v))) mark(n, { face: Number(v) }); }} />°</label>{m.act !== "sit" && <label title={t("fl.seat.h")}><input type="checkbox" checked={!!m.seat} onChange={(e) => mark(n, { seat: e.target.checked || undefined })} />{t("fl.seat")}</label>}</div>
        {m.act === "taken" && <input className="said" value={m.said ?? ""} placeholder={t("fl.said")} title={t("fl.said.h")} onChange={(e) => mark(n, { said: e.target.value || undefined })} />}
        {actor.marks.length > 1 && <button className="ghost tiny" title={t("fl.remove")} onClick={(e) => { e.stopPropagation(); api.select({ kind: "actor", id: actor.id }); set({ marks: actor.marks.filter((_, i) => i !== n).map((x, i) => (i ? x : { ...x, t: 0 })) }); }}>×</button>}
      </div>)}{foot}</>;
  }
  if (cam) {
    const set = (p: Partial<Cam>) => change({ cams: f.cams.map((c) => (c.id === cam.id ? { ...c, ...p } : c)) }), move = MOVES.find(([k]) => k === cam.move)!, second = MOVES.find(([k]) => k === cam.also?.move);
    return <><h3>{cam.name}</h3>
      <div className="fsec">{t("fl.moves")}</div><div className="floor-moves">{MOVES.map(([k, n]) => <button key={k} className={k === cam.move ? "on" : ""} onClick={() => set({ move: k, amount: n, ...(k === "still" || k === cam.also?.move ? { also: undefined } : {}), ...(k === "track" && !cam.follow && f.actors[0] ? { follow: f.actors[0].id } : {}) })}>{t(`fl.move.${k}` as Key)}</button>)}</div>
      {move[2] && <Row label={t("fl.amount")}><Slide v={cam.amount} min={0} max={move[2] === "m" ? 6 : 180} step={move[2] === "m" ? .1 : 5} unit={move[2]} set={(amount) => set({ amount })} done={done} /></Row>}
      {cam.move !== "still" && <Row label={t("fl.also")} tip={t("fl.also.h")}><select value={cam.also?.move ?? ""} onChange={(e) => { const m = MOVES.find(([k]) => k === e.target.value); set({ also: m ? { move: m[0], amount: m[1] } : undefined, ...(m?.[0] === "track" && !cam.follow && f.actors[0] ? { follow: f.actors[0].id } : {}) }); }}><option value="">{t("fl.also.none")}</option>{MOVES.filter(([k]) => k !== "still" && k !== cam.move).map(([k]) => <option key={k} value={k}>{t(`fl.move.${k}` as Key)}</option>)}</select></Row>}
      {cam.also && second?.[2] && <Row label={t("fl.amount")}><Slide v={cam.also.amount} min={0} max={second[2] === "m" ? 6 : 180} step={second[2] === "m" ? .1 : 5} unit={second[2]} set={(amount) => set({ also: { ...cam.also!, amount } })} done={done} /></Row>}
      <Row label={t("fl.lens")} tip={t("fl.lens.h")}><Slide v={cam.lens} min={14} max={100} step={1} unit="mm" set={(lens) => set({ lens })} done={done} /></Row>
      <Row label={t("fl.camY")}><Slide v={round(cam.pos[1])} min={.15} max={6} step={.05} unit="m" set={(y) => set({ pos: [cam.pos[0], y, cam.pos[2]] })} done={done} /></Row>
      <Row label={t("fl.aimY")}><Slide v={round(cam.aim[1])} min={0} max={4} step={.05} unit="m" set={(y) => set({ aim: [cam.aim[0], y, cam.aim[2]] })} done={done} /></Row>
      <Row label={t("fl.cut")} tip={t("fl.cut.h")}><span className="floor-cut"><NumBox value={cam.cut?.[0] ?? 0} step={.1} onSet={(a) => set({ cut: [Math.max(0, a), cam.cut?.[1] ?? round(lengthOf(f))] })} />–<NumBox value={round(cam.cut?.[1] ?? lengthOf(f))} step={.1} onSet={(b) => set({ cut: [cam.cut?.[0] ?? 0, b] })} /><span className="dim">s</span>{cam.cut && <button className="ghost tiny" onClick={() => set({ cut: undefined })}>{t("fl.cut.all")}</button>}</span></Row>
      <Row label={t("fl.follow")}><select value={cam.follow ?? ""} onChange={(e) => set({ follow: e.target.value })}><option value="">{t("fl.follow.none")}</option>{f.actors.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></Row>
      {f.set && <><div className="fsec">{t("fl.guide")}</div><div className="floor-grades">{(["", "clay", "whole"] as const).map((g) => <button key={g} className={(cam.guide === "clay" || cam.guide === "whole" ? cam.guide : "") === g ? "on" : ""} onClick={() => set({ guide: g || undefined })}><b>{t(`fl.guide.${g || "half"}` as Key)}</b><span className="dim">{t(`fl.guide.${g || "half"}.h` as Key)}</span></button>)}</div></>}
      {!f.set && <><div className="fsec">{t("fl.guide")}</div><div className="floor-grades two">{(["grey", "depth"] as const).map((g) => <button key={g} className={(cam.guide ?? "grey") === g ? "on" : ""} onClick={() => set({ guide: g })}><b>{t(`fl.guide.${g}`)}</b><span className="dim">{t(`fl.guide.${g}.h`)}</span></button>)}</div>{cam.guide === "depth" && f.actors.length > 1 && <div className="hint">{t("fl.depth.many")}</div>}</>}
      <Row label={t("fl.name")}><input value={cam.name} onChange={(e) => set({ name: e.target.value })} /></Row>
      <div className="btnrow"><button className="tiny" onClick={() => api.setLook(api.look === "cam" ? "free" : "cam")}>{t(api.look === "cam" ? "fl.back" : "fl.through")}</button></div>
      <Notes floor={f} cam={cam} read={api.read} />{foot}</>;
  }
  return <><h3>{f.name}</h3><Row label={t("fl.name")}><input value={f.name} onChange={(e) => change({ name: e.target.value })} /></Row>
    <Row label={t("fl.long")}><select value={f.seconds} onChange={(e) => change({ seconds: Number(e.target.value) })}>{[...new Set([2, 3, 4, 5, 6, 7, 8, 10, 12, 15, f.seconds])].sort((a, b) => a - b).map((s) => <option key={s} value={s}>{s}s ({framesOfFloor({ ...f, seconds: s })}f)</option>)}</select></Row>
    <Row label={t("fl.ratio")}><select value={f.size} onChange={(e) => change({ size: e.target.value })}>{SIZES.map(([n, s]) => <option key={s} value={s}>{n}</option>)}{!SIZES.some(([, s]) => s === f.size) && <option value={f.size}>{f.size}</option>}</select></Row>
    <Sun api={api} />
    <div className="hint">{t("fl.start.h")}</div><Notes floor={f} cam={api.cam} read={api.read} /></>;
}
