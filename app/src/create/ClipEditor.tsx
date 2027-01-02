// A video or a sound looked at and cut: which part of it is used and, for a clip that is swapped or edited, where it is divided.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Field, useForm } from "./ShotForm";
import { baseName, fileKind, fileUrl, splitRef, type Params } from "./model";
import { Modal, NumBox, Tabs } from "./ui";
import { useS } from "./webform";
import { carries, clock, cutList, GRID, joinedAt, landing, moveCut, segPatch, type Seg } from "./segments";
import { beats, dropBeat, putBeat, repeats } from "./windows";

export interface ClipCut { from: number; to: number | null }
const MODES = ["off", "manual", "cuts", "fixed"];

/** `length`: only where it starts is chosen, it runs for this many seconds. `parts`: the swap form's own fields, with the ways of dividing. */
export function ClipEditor({ file, cut, length, parts, auto, title, onSave, onClose }: {
  file: string; cut: ClipCut; length?: number; parts?: { url: string; fields: (cut: ClipCut) => Params; levels?: boolean }; title?: string;
  auto?: { state: "auto" | "all" | "own"; set: (how: "auto" | "all") => void };
  onSave: (cut: ClipCut, patch: Params) => void; onClose: () => void;
}) {
  const { core, project, p, mode: way } = useForm(), { s } = useS();
  const path = splitRef(file).file, video = fileKind(path) === "video", url = fileUrl(core, project, path);
  const el = useRef<HTMLVideoElement & HTMLAudioElement>(null), bar = useRef<HTMLDivElement>(null), stopAt = useRef<number | null>(null);
  const [dur, setDur] = useState(0), [now, setNow] = useState(cut.from), [playing, setPlaying] = useState(false), [bad, setBad] = useState(false);
  const [a, setA] = useState(cut.from), [b0, setB] = useState<number | null>(cut.to);
  const b = length ? Math.min(dur || a + length, a + length) : b0 ?? dur;
  const [e, setE] = useState<Params>(() => ({ seg_mode: "off", seg_cuts: [], seg_scenes: [], seg_seconds: 5, seg_carry: 22, seg_level: true, seg_review: false, ...Object.fromEntries(Object.entries(p).filter(([k]) => k.startsWith("seg_"))) }));
  const [segs, setSegs] = useState<Seg[]>([]), [looking, setLooking] = useState(false), [found, setFound] = useState(e.seg_scenes.length > 0);
  const on = !!parts && e.seg_mode !== "off", put = (x: Params) => setE((y) => ({ ...y, ...x }));

  // where the parts lie is worked out by the core, the same way as for the render
  const body = JSON.stringify({ ...Object.fromEntries(Object.entries(p).filter(([k]) => !k.startsWith("_") && !/prompt|desc|note/.test(k))), ...e, ...(parts?.fields({ from: a, to: b0 }) ?? {}), duration_mode: "full", project: project.id, ...(parts && !parts.levels ? { video_submode: way } : {}) });
  useEffect(() => {
    if (!parts) return;
    let live = true;
    const wait = setTimeout(() => void core.req<{ segs?: Seg[] }>("POST", parts.url, JSON.parse(body)).then((x) => live && setSegs(x.segs ?? [])).catch(() => {}), 120);
    return () => { live = false; clearTimeout(wait); };
  }, [body, !!parts]);

  const seek = (x: number) => { const v = el.current, y = Math.max(0, Math.min(dur, x)); if (v) v.currentTime = y; setNow(y); };
  const play = (from?: number, to?: number) => { const v = el.current; if (!v) return; if (from === undefined && !v.paused) return v.pause(); stopAt.current = to ?? null; if (from !== undefined) v.currentTime = from; void v.play(); };
  const start = (x: number) => { const y = Math.max(0, Math.min(x, (length ? dur : b) - .1)); setA(y); return y; };
  const end = (x: number) => { const y = Math.min(dur, Math.max(x, a + .1)); setB(y >= dur - .01 ? null : y); return y; };
  const cuts = on ? cutList(segs) : [];
  const own = (x: typeof cuts) => put({ seg_mode: "manual", seg_cuts: x });               // touched by hand: from now on it is the user's own list
  const cutHere = () => { const x = joinedAt(cuts, now); if (parts && x === null && now > a + .2 && now < b - .2) own([...cuts, { at: Number(now.toFixed(3)), hard: false }].sort((q, r) => q.at - r.at)); };
  const at = (x: number) => { const r = bar.current!.getBoundingClientRect(); return Math.max(0, Math.min(1, (x - r.left) / r.width)) * dur; };
  const drag = (go: (x: number) => number | void, done?: () => void) => (ev: React.PointerEvent) => {
    ev.preventDefault(); ev.stopPropagation(); el.current?.pause();
    const move = (q: PointerEvent) => { const y = go(at(q.clientX)); if (typeof y === "number") seek(y); };
    const up = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); done?.(); };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
  };
  const [held, setHeld] = useState<{ i: number; at: number } | null>(null), hold = useRef(held);
  const dragCut = (i: number) => drag((x) => { const y = moveCut(cuts, i, x, a, b); hold.current = { i, at: y }; setHeld(hold.current); return y; },
    () => { if (hold.current) own(cuts.map((c, j) => (j === hold.current!.i ? { ...c, at: Number(hold.current!.at.toFixed(3)) } : c))); hold.current = null; setHeld(null); });
  const detect = () => {
    setLooking(true);
    void core.req<{ cuts: number[] }>("POST", `/api/projects/${encodeURIComponent(project.id)}/cuts`, { file: path }).then((r) => { put({ seg_scenes: r.cuts }); setFound(true); }).catch(() => setFound(false)).finally(() => setLooking(false));
  };
  const mode = (m: string) => { put(m === "manual" && on ? { seg_mode: m, seg_cuts: cuts } : { seg_mode: m }); if (m === "cuts" && !found) detect(); };
  const key = (ev: KeyboardEvent) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.isComposing || /^(INPUT|SELECT|TEXTAREA)$/.test((ev.target as HTMLElement).tagName) && (ev.target as HTMLInputElement).type !== "checkbox") return;
    const k = ev.key.toLowerCase(), f = { " ": () => play(), arrowleft: () => seek(now - (ev.shiftKey ? 1 : 1 / 24)), arrowright: () => seek(now + (ev.shiftKey ? 1 : 1 / 24)), i: () => start(now), o: () => !length && end(now), c: cutHere }[k];
    if (f) { ev.preventDefault(); ev.stopImmediatePropagation(); f(); }
  };
  const keys = useRef(key);
  keys.current = key;
  useEffect(() => { const on = (ev: KeyboardEvent) => keys.current(ev); addEventListener("keydown", on, true); return () => removeEventListener("keydown", on, true); }, []);      // ahead of the player's own keys underneath
  const pc = (x: number) => `${dur ? (x / dur) * 100 : 0}%`, longest = Math.max(0, ...segs.map((x) => x.frames));
  const save = () => { onSave({ from: Number(a.toFixed(3)), to: b0 === null ? null : Number(b0.toFixed(3)) }, parts ? segPatch(e, segs) : {}); onClose(); };
  const known = carries.includes(Number(e.seg_carry)), [typed, setTyped] = useState(!known);

  // its own place in the page: it is opened from inside small cards, whose looks and dragging are not meant for it
  const still = (ev: React.SyntheticEvent) => ev.stopPropagation();
  return createPortal(<div onClick={still} onDragStart={still} onPointerDown={still} onMouseDown={still}><Modal wide keep title={title ?? s(parts ? "clip.title.parts" : "clip.title", { n: baseName(path) })} onClose={onClose} foot={<><button onClick={onClose}>{s("clip.cancel")}</button><button className="primary" disabled={!dur} onClick={save}>{s("clip.ok")}</button></>}>
    <div className="clip-ed">
      {video ? <video ref={el} src={url} preload="auto" playsInline onClick={() => play()} onError={() => setBad(true)} {...events()} /> : <><div className="clip-snd">♪ {baseName(path)}</div><audio ref={el} src={url} preload="auto" onError={() => setBad(true)} {...events()} /></>}
      {bad && <div className="hint warn">{s("clip.bad")}</div>}
      <div className="clip-bar" ref={bar} onPointerDown={(ev) => { seek(at(ev.clientX)); drag((x) => x)(ev); }}>
        {video && dur > 0 && <div className="clip-strip">{Array.from({ length: 14 }, (_, i) => <img key={i} src={`${url}&thumb=1&at=${((i + .5) * dur / 14).toFixed(2)}`} alt="" draggable={false} />)}</div>}
        <i className="off" style={{ left: 0, width: pc(a) }} /><i className="off" style={{ left: pc(b), right: 0 }} />
        {on && segs.map((x, i) => <span key={i} className={`part ${i % 2 ? "odd" : ""}`} style={{ left: pc(x.from), width: pc(x.to - x.from) }}>{segs.length > 1 ? i + 1 : ""}</span>)}
        {cuts.map((c, i) => <b key={i} className={`cut ${c.hard ? "hard" : ""}`} style={{ left: pc(held?.i === i ? held.at : c.at) }} title={s(c.hard ? "seg.cut.hard" : "seg.cut.soft", { t: clock(c.at) })} onPointerDown={dragCut(i)} onDoubleClick={() => own(cuts.filter((_, j) => j !== i))} />)}
        <b className="edge a" style={{ left: pc(a) }} title={s("clip.in")} onPointerDown={drag(start)} />{!length && <b className="edge b" style={{ left: pc(b) }} title={s("clip.out")} onPointerDown={drag(end)} />}
        <em style={{ left: pc(now) }} />
      </div>
      <div className="clip-row"><button onClick={() => seek(now - 1 / 24)} title={s("clip.back")}>−1</button><button className="primary" onClick={() => play()}>{playing ? "❚❚" : "▶"}</button><button onClick={() => seek(now + 1 / 24)} title={s("clip.next")}>+1</button>
        <span className="mono">{clock(now)} / {clock(dur)}</span><span className="grow" />
        {on || parts ? <button onClick={cutHere} disabled={joinedAt(cuts, now) !== null}>✂ {s("seg.here")} <kbd>C</kbd></button> : null}
        <button onClick={() => play(a, b)}>▶ {s("clip.play")}</button></div>
      <div className="clip-row"><label>{s("clip.in")} <NumBox value={Number(a.toFixed(2))} step={.1} onSet={(x) => seek(start(x))} /></label><button className="tiny" onClick={() => start(now)}>{s("clip.inHere")} <kbd>I</kbd></button>
        {!length && <><label>{s("clip.out")} <NumBox value={Number(b.toFixed(2))} step={.1} onSet={(x) => seek(end(x))} /></label><button className="tiny" onClick={() => end(now)}>{s("clip.outHere")} <kbd>O</kbd></button></>}
        <span className="dim">{s("clip.len", { s: (b - a).toFixed(1) })}</span><span className="grow" />
        {!auto && (a > 0 || (!length && b0 !== null)) && <button className="ghost tiny" onClick={() => { setA(0); setB(null); }}>{s("clip.whole")}</button>}
        {auto && <><button className={`tiny ${auto.state === "auto" ? "on" : ""}`} title={s("clip.auto.h")} onClick={() => { auto.set("auto"); onClose(); }}>{s("clip.auto")}</button><button className={`tiny ${auto.state === "all" ? "on" : ""}`} onClick={() => { auto.set("all"); onClose(); }}>{s("clip.all")}</button></>}</div>
      {auto && <div className="hint">{s(`clip.is.${auto.state}`)}</div>}
      {parts && <div className="seg-set">
        <Tabs value={String(e.seg_mode)} onChange={mode} items={MODES.map((m) => [m, s(`seg.${m}`)] as [string, string])} />
        <div className="hint">{s(`seg.${e.seg_mode}.h`)}</div>
        {on && <>
          <div className="clip-row wrap">
            {e.seg_mode !== "manual" && <label>{s(e.seg_mode === "fixed" ? "seg.seconds" : "seg.most")} <NumBox value={Number(e.seg_seconds)} step={.5} onSet={(x) => x > 0 && put({ seg_seconds: x })} /> {s("seg.sec")}</label>}
            {e.seg_mode === "cuts" && <button className="tiny" disabled={looking} onClick={detect}>{s(looking ? "seg.looking" : "seg.again")}</button>}
            <label title={s("seg.carry.h")}>{s("seg.carry")} <select value={typed ? "own" : e.seg_carry} onChange={(ev) => { setTyped(ev.target.value === "own"); if (ev.target.value !== "own") put({ seg_carry: Number(ev.target.value) }); }}>{carries.map((x) => <option key={x} value={x}>{s("seg.frames", { n: x })}</option>)}<option value="own">{s("seg.own")}</option></select></label>
            {typed && <><NumBox value={Number(e.seg_carry)} step={17} onSet={(x) => put({ seg_carry: Math.max(0, Math.round(x)) })} /><span className={GRID(Number(e.seg_carry)) ? "dim" : "warn"}>{s("seg.grid")}</span></>}
            {parts.levels && <label className="chk"><input type="checkbox" checked={!!e.seg_level} onChange={(ev) => put({ seg_level: ev.target.checked })} /> {s("seg.level")}</label>}
            <label className="chk" title={s("seg.review.h")}><input type="checkbox" checked={!!e.seg_review} onChange={(ev) => put({ seg_review: ev.target.checked })} /> {s("seg.review")}</label></div>
          {e.seg_mode === "cuts" && found && !looking && <div className="hint">{e.seg_scenes.length ? s("seg.found", { n: e.seg_scenes.length }) : s("seg.none")}</div>}
          <div className="seg-list">{segs.map((x, i) => <div key={i}><button className="ghost tiny" title={s("seg.play")} onClick={() => play(x.from, x.to)}>▶ {i + 1}</button><span className="mono">{clock(x.from)}–{clock(x.to)}</span><span className="dim">{s("clip.len", { s: (x.to - x.from).toFixed(1) })}</span>
            {i > 0 && <><select value={x.hard ? "hard" : "soft"} onChange={(ev) => own(cuts.map((c, j) => (j === i - 1 ? { ...c, hard: ev.target.value === "hard" } : c)))}><option value="soft">{s("seg.soft", { n: x.ctx || e.seg_carry })}</option><option value="hard">{s("seg.hard")}</option></select>
              <button className="ghost tiny" title={s("seg.drop")} onClick={() => own(cuts.filter((_, j) => j !== i - 1))}>×</button></>}</div>)}</div>
          <div className="hint">{s("seg.vram", { n: longest, s: (longest / 24).toFixed(1) })}</div>
        </>}
      </div>}
    </div>
  </Modal></div>, document.body);

  function events() {
    return {
      onLoadedMetadata: () => { const d = el.current?.duration ?? 0; if (Number.isFinite(d)) setDur(d); if (cut.from && el.current) el.current.currentTime = cut.from; },
      onPlay: () => setPlaying(true), onPause: () => setPlaying(false),
      onTimeUpdate: () => { const v = el.current; if (!v) return; if (stopAt.current !== null && v.currentTime >= stopAt.current - .02) { v.pause(); stopAt.current = null; } setNow(v.currentTime); },
    };
  }
}

/** A text for each part of the clip. One left empty says the same as the one before it; none at all: the form's own words for every part. */
export function SegTexts({ segs, name, label, empty }: { segs: Seg[]; name: "prompt" | "custom_prompt" | "swap_wear"; label?: React.ReactNode; empty: string }) {
  const { p, set } = useForm(), { s } = useS(), texts = beats(p[name]), n = segs.length;
  return <Field name={name} label={label ?? s("seg.texts")}><div className="win-cards">
    {Array.from({ length: Math.max(n, texts.length) }, (_, i) => { const x = segs[i], from = repeats(texts, i); return <div key={i} className={`win-card ${x ? "" : "over"}`}>
      <div className="win-head"><b>{s("seg.part", { n: i + 1 })}</b><span className="dim">{x ? `${clock(x.from)}–${clock(x.to)}` : s("seg.over", { n })}</span><span className="grow" />{!x && <button type="button" className="ghost tiny" onClick={() => set({ [name]: dropBeat(p[name], i) })}>×</button>}</div>
      <textarea rows={3} value={texts[i] ?? ""} placeholder={from >= 0 ? s("seg.same", { n: from + 1 }) : empty} onChange={(e) => set({ [name]: putBeat(p[name], i, e.target.value) })} /></div>; })}
  </div><span className="field-h">{s(name === "prompt" ? "seg.texts.p" : name === "swap_wear" ? "wear.h" : "seg.texts.h")}</span></Field>;
}

/** Cut, divide, and what came of it in a line: for the clip of a repaint or a new shape. */
export function EditCut({ file, cut, fields, segs }: { file: string; cut: ClipCut; fields: (cut: ClipCut) => Params; segs: Seg[] }) {
  const { p, set } = useForm(), { s } = useS(), [open, setOpen] = useState(false), many = segs.length > 1;
  return <><CutButton parts from={cut.from} to={cut.to} note={many ? s("seg.n", { n: segs.length }) : ""} onClick={() => setOpen(true)} />
    {many && <span className="slot-l">{s("seg.short", { s: (Math.max(...segs.map((x) => x.frames)) / 24).toFixed(1), c: p.seg_carry ?? 22 })}{p.seg_review ? ` ${s("seg.review.on")}` : ""}</span>}
    {open && <ClipEditor parts={{ url: "/api/look", fields }} file={file} cut={cut} onSave={(x, { duration_mode: _d, ...patch }) => set({ ...fields(x), ...patch })} onClose={() => setOpen(false)} />}</>;
}

/** Some parts of a version anew, the others as they are. */
/** Which parts to make again. One whose neighbour behind stays lands on that one's first frames, so nothing jumps. */
export function RedoParts({ segs, start, onGo, onClose }: { segs: { a: number; b: number; hard: boolean; ctx: number }[]; start: number; onGo: (parts: number[]) => void; onClose: () => void }) {
  const { s } = useS(), [on, setOn] = useState<boolean[]>(() => segs.map(() => false));
  const ends = segs.map((x, i) => { const y = segs[i + 1]; return on[i] && y?.ctx && !on[i + 1] ? landing(x, y) : null; });
  const rest = (i: number) => { const l = [...on]; for (let j = i; j < segs.length && (j === i || segs[j].ctx); j++) l[j] = true; setOn(l); };
  return <Modal title={s("redo.title")} onClose={onClose} foot={<><button onClick={onClose}>{s("clip.cancel")}</button><button className="primary" disabled={!on.some(Boolean)} onClick={() => { onClose(); onGo(on.flatMap((x, i) => (x ? [i] : []))); }}>{s("redo.go")}</button></>}>
    <div className="hint">{s("redo.h")}</div>
    <div className="seg-list">{segs.map((x, i) => <div key={i}><label className="chk"><input type="checkbox" checked={on[i]} onChange={(e) => setOn(on.map((y, j) => (j === i ? e.target.checked : y)))} /> {s("seg.part", { n: i + 1 })}</label>
      <span className="mono">{clock(start + x.a / 24)}–{clock(start + x.b / 24)}</span><span className="dim">{i > 0 && s(x.hard ? "seg.hard" : "seg.soft", { n: x.ctx })}</span><span className="grow" />
      {ends[i] ? <span className="dim" title={s("redo.both.h")}>{s("redo.both")}</span> : ends[i] === 0 ? <span className="warn">{s("redo.jump")}</span> : null}<button className="ghost tiny" onClick={() => rest(i)}>{s("redo.from")}</button></div>)}</div>
  </Modal>;
}

/** The little label on a piece of material that says which part of it is used, and opens the editor. */
export function CutButton({ from, to, note, parts, onClick }: { from: number; to: number | null; note?: string; parts?: boolean; onClick: () => void }) {
  const { s } = useS();
  return <button type="button" className={`tiny cut-btn ${from || to !== null ? "on" : ""}`} title={s("clip.open")} onClick={onClick}>✂ {from || to !== null ? `${from.toFixed(1)}–${to === null ? s("clip.end") : to.toFixed(1)}s` : s(parts ? "clip.cut.parts" : "clip.cut")}{note ? ` · ${note}` : ""}</button>;
}
