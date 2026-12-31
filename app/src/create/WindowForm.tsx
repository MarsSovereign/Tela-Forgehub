// Long shots in windows: the settings, a text for each window, and what it all means.
import { useState } from "react";
import { refTagOf, splitRef, fileKind, type Params } from "./model";
import { Field, FormCtx, Num, PromptBox, SayButton, useForm } from "./ShotForm";
import { Modal, Thumb } from "./ui";
import { Choice, Group, useS } from "./webform";
import { asSeconds, beats, clashes, dropBeat, fits, framesFor, planFor, planOfClip, putBeat, repeats, scopeOf, short, switchScope, windowsOn } from "./windows";

const SIZES = [141, 175, 209, 243, 294, 362];

export function usePlan() {
  const { p, mode, joined } = useForm();
  const on = windowsOn(p, mode);
  return { on, plan: planFor(p, joined.held) };
}

/** The length of a long shot: those that come out even, or typed. */
export function WindowLength() {
  const { p, set, joined } = useForm(), { s } = useS(), { plan } = usePlan();
  const [typed, setTyped] = useState(false);
  const list = fits(p, joined.held), now = framesFor(p.seconds), own = typed || !list.some((x) => x.frames === now);
  return <div className="row2">
    <Field name="seconds" label={s("seconds")}><select value={own ? "custom" : now} onChange={(e) => { setTyped(e.target.value === "custom"); if (e.target.value !== "custom") set({ seconds: asSeconds(Number(e.target.value)) }); }}>
      {list.map((x) => <option key={x.frames} value={x.frames}>{s("win.len", { s: short(x.fresh), n: x.windows })}</option>)}<option value="custom">{s("seconds.custom")}</option></select></Field>
    {own ? <Num name="seconds" label={s("seconds.own")} step={0.5} hint={`${s("seconds.n", { n: now, s: (now / 24).toFixed(2) })} · ${s("win.count", { n: plan.spans.length })}`} /> : <span />}
  </div>;
}

/** `clip`: frames of the clip that sets the length (0: none yet); without it the shot's own length counts. */
export function WindowSettings({ clip }: { clip?: number }) {
  const { p, set, mode, shared } = useForm(), { s } = useS(), own_ = usePlan(), film = clip !== undefined;
  const on = film ? p.window_mode === "manual" : own_.on, plan = film ? planOfClip(p, clip) : own_.plan;
  const [help, setHelp] = useState(false), [typed, setTyped] = useState(false);
  const own = typed || !SIZES.includes(Number(p.window_frames)), blend = String(p.window_blend || "auto").split(":")[0];
  const many = plan.spans.length > 1, last = plan.spans[plan.spans.length - 1], bad = on && many ? clashes(p, mode, [...shared, ...(p.ref_items ?? [])]) : [];
  return <Group title={s("g.window")}>
    {help && <WindowHelp onClose={() => setHelp(false)} />}
    <Field name="window_mode" label={<>{s("window_mode")}<span className="grow" /><button type="button" className="ghost tiny" onClick={() => setHelp(true)}>{s("win.help")}</button></>}>
      <select value={on ? "manual" : "off"} onChange={(e) => set({ window_mode: e.target.value })}>{["off", "manual"].map((o) => <option key={o} value={o}>{s(`window_mode.${o}`)}</option>)}</select></Field>
    {on && <>
      <div className="row2">
        <Field name="window_frames" label={s("window_frames")}><select value={own ? "custom" : p.window_frames} onChange={(e) => { setTyped(e.target.value === "custom"); if (e.target.value !== "custom") set({ window_frames: Number(e.target.value) }); }}>
          {SIZES.map((x) => <option key={x} value={x}>{s("win.size", { s: short(x), n: x })}</option>)}<option value="custom">{s("win.own")}</option></select></Field>
        {own ? <Num name="window_frames" label={s("win.own")} step={17} hint={s("seconds.n", { n: plan.size, s: (plan.size / 24).toFixed(2) })} /> : <Num name="window_overlap" label={s("window_overlap")} step={17} empty placeholder={s("auto")} />}
      </div>
      {own && <Num name="window_overlap" label={s("window_overlap")} step={17} empty placeholder={s("auto")} />}
      <div className="hint sw-note">{film && !clip ? s("win.noClip") : many ? s("win.sum", { n: plan.spans.length, s: short(plan.size), o: short(plan.overlap) }) : s("win.single")} {many && !film && last.end - last.start < (plan.size - plan.overlap) * 0.6 && s("win.waste", { s: short(last.end - last.start) })} {s("win.vram")}</div>
      <div className="row2"><Choice name="window_blend" options={["auto", "warmup", "warmup:4:5", "pin", "pin:full", "average"]} /><Choice name="window_rope" options={["local", "global"]} /></div>
      <div className="hint sw-note">{s(`win.blend.${["warmup", "pin", "average"].includes(blend) ? blend : "auto"}`)}</div>
      {bad.length > 0 && <div className="hint warn sw-note">{s("win.clash", { x: bad.map((x) => s(`win.no.${x}`)).join(" / ") })}{bad.includes("until") && <> <button type="button" className="ghost tiny" onClick={() => set({ keyframe_until: 0 })}>{s("win.until0")}</button></>}</div>}
    </>}
  </Group>;
}

/** One text box per window; together they are the shot's prompt. */
export function WindowCards() {
  const api = useForm(), { p, set, shared, mode, joined, core, project } = api, { s } = useS(), { plan } = usePlan();
  const texts = beats(p.prompt), n = plan.spans.length, own: string[] = (p.ref_items ?? []).filter(Boolean), head = joined.held?.[0] ?? 0;
  const refs = mode === "multiref" ? own.map((item, i) => ({ item, i, tag: refTagOf(own, i, shared) })).filter((x) => fileKind(splitRef(x.item).file) !== "audio") : [];
  const clock = (f: number) => short(Math.max(0, f - head));
  return <div className="win-cards">
    {Array.from({ length: Math.max(n, texts.length) }, (_, i) => {
      const w = plan.spans[i], text = texts[i] ?? "", put = (x: string) => set({ prompt: putBeat(p.prompt, i, x) }), from = repeats(texts, i);
      return <div key={i} className={`win-card ${w ? "" : "over"}`}>
        <div className="win-head"><b>{s("win.n", { n: i + 1 })}</b><span className="dim">{w ? s("win.at", { a: clock(w.start), b: clock(w.end) }) : s("win.over", { n })}</span><span className="grow" />
          {!w && <button type="button" className="ghost tiny" onClick={() => set({ prompt: dropBeat(p.prompt, i) })}>×</button>}
          <FormCtx.Provider value={{ ...api, p: { ...p, prompt: text }, set: (x: Params) => ("prompt" in x ? put(x.prompt) : set(x)) }}><SayButton /></FormCtx.Provider></div>
        <FormCtx.Provider value={{ ...api, p: { ...p, prompt: text }, set: (x: Params) => ("prompt" in x ? put(x.prompt) : set(x)), missing: i ? [] : api.missing }}>
          <PromptBox area={4} label="" placeholder={w && !text && from >= 0 ? s("win.empty", { n: from + 1 }) : s(i ? "win.next" : "win.first")} /></FormCtx.Provider>
        {w && refs.length > 0 && <div className="win-refs">{refs.map((r) => {
          const scope = scopeOf(r.item), used = !scope || scope.has(i);
          return <span key={r.i} className={used ? "" : "off"}><label title={s("win.ref")}><input type="checkbox" checked={used} onChange={() => set({ ref_items: own.map((x, j) => (j === r.i ? switchScope(x, i, n) : x)) })} />
            <Thumb core={core} project={project} file={splitRef(r.item).file} /></label><button type="button" className="ghost tiny" onClick={() => put(`${text}${/\s$|^$/.test(text) ? "" : " "}${r.tag}`)}>{r.tag}</button></span>;
        })}</div>}
      </div>;
    })}
  </div>;
}

function WindowHelp({ onClose }: { onClose: () => void }) {
  const { s } = useS();
  const list = (k: string, n: number) => <ul>{Array.from({ length: n }, (_, i) => <li key={i}>{s(`winh.${k}.${i + 1}`)}</li>)}</ul>;
  const W = 46, step = 32;
  return <Modal wide title={s("winh.title")} onClose={onClose}>
    <div className="guide win-help">
      <p>{s("winh.what")}</p>
      <svg viewBox="0 0 150 34" role="img" aria-label={s("winh.pic")}>{[0, 1, 2, 3].map((i) => <g key={i}><rect x={3 + i * step} y={i % 2 ? 17 : 3} width={W} height={11} rx={1.5} className="w" />{i > 0 && <rect x={3 + i * step} y={i % 2 ? 17 : 3} width={W - step} height={11} rx={1.5} className="o" />}
        <text x={3 + i * step + W / 2 + (i ? 6 : 0)} y={(i % 2 ? 17 : 3) + 7.3}>{s("win.n", { n: i + 1 })}</text></g>)}</svg>
      <div className="dim">{s("winh.pic")}</div>
      <table><thead><tr><th />{["win", "join", "one"].map((c) => <th key={c}>{s(`winh.${c}`)}</th>)}</tr></thead>
        <tbody>{["how", "seam", "bad", "own", "for"].map((r) => <tr key={r}><th>{s(`winh.${r}`)}</th>{["win", "join", "one"].map((c) => <td key={c}>{s(`winh.${r}.${c}`)}</td>)}</tr>)}</tbody></table>
      <h4>{s("winh.good")}</h4>{list("good", 3)}
      <h4>{s("winh.weak")}</h4>{list("weak", 4)}
      <h4>{s("winh.tips")}</h4>{list("tips", 5)}
      <h4>{s("winh.seen")}</h4>{list("seen", 5)}
      <h4>{s("winh.not")}</h4>{list("not", 2)}
    </div>
  </Modal>;
}
