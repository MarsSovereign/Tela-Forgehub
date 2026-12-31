// Where a LoRA works: at which steps, how strongly in each stretch of them, and on which blocks of the model.
import { useState } from "react";
import { useT } from "../i18n";
import type { LoraRow, LoraSpan } from "./model";
import { spanOf, stepsIn } from "./schedules";
import { NumBox } from "./ui";

const BLOCKS = /^\s*\d+(\s*(\.{2,}|-|–|~)\s*\d+)?([\s,，、;；]+\d+(\s*(\.{2,}|-|–|~)\s*\d+)?)*\s*$/;
const num = (v: number) => String(Math.round(v * 1000) / 1000);

export function LoraReach({ r, put, steps }: { r: LoraRow; put: (x: Partial<LoraRow>) => void; steps: number[] }) {
  const t = useT(), [open, setOpen] = useState(false);
  const spans = r.when ?? [], n = steps.length - 1, known = n > 0;
  const said = (s: LoraSpan) => {
    if (!known) return t("reach.noise", { a: num(s.hi), b: num(s.lo), s: num(s.strength) });
    const on = stepsIn(steps, s);
    return on.length ? t(on.length > 1 ? "reach.steps" : "reach.step", { a: on[0], b: on[on.length - 1], s: num(s.strength) }) : t("reach.nowhere");
  };
  const text = [spans.length ? spans.map(said).join(t("reach.and")) : t("reach.all"), r.blocks ? t("reach.blocksOn", { b: r.blocks }) : ""].filter(Boolean).join(" · ");
  const set = (i: number, x: Partial<LoraSpan>) => put({ when: spans.map((s, j) => (j === i ? { ...s, ...x } : s)) });
  const half = Math.max(1, Math.round(n / 2)), first = known && n > 1 ? spanOf(steps, 1, half) : { lo: 0.75, hi: 1 }, last = known && n > 1 ? spanOf(steps, half + 1, n) : { lo: 0, hi: 0.7499 };
  const more = () => {                    // the next stretch goes on where the last one ends
    if (!spans.length) return put({ when: [{ ...first, strength: r.strength }] });
    const end = spans[spans.length - 1], on = known ? stepsIn(steps, end) : [], next = (on[on.length - 1] ?? 0) + 1;
    put({ when: [...spans, { ...(known ? spanOf(steps, Math.min(next, n), n) : { lo: 0, hi: Math.max(0, Math.round((end.lo - 0.0001) * 1e4) / 1e4) }), strength: r.strength }] });
  };
  const bad = !!r.blocks && !BLOCKS.test(r.blocks);
  return <div className={`reach ${open ? "open" : ""}`}>
    <button type="button" className={`ghost tiny reach-t ${spans.length || r.blocks ? "limited" : ""}`} aria-expanded={open} title={t("reach.h")} onClick={() => setOpen(!open)}>{open ? "▾" : "▸"} {t("reach.title")}：{text}</button>
    {open && <div className="reach-b">
      <div className="hint">{t("reach.help")}</div>
      {known && spans.length > 0 && <div className="reach-strip" style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>{steps.slice(0, -1).map((x, i) => {
        const sum = spans.filter((s) => x >= s.lo && x <= s.hi).reduce((a, s) => a + s.strength, 0);
        return <span key={i} className={sum ? "on" : ""} title={t("reach.cell", { n: i + 1, s: num(sum) })}>{n <= 16 && <i>{i + 1}</i>}{n <= 12 && <b>{num(sum)}</b>}</span>;
      })}</div>}
      {spans.map((s, i) => { const on = known ? stepsIn(steps, s) : [], a = on[0] ?? 1, b = on[on.length - 1] ?? a, pick = (v: number, f: (v: number) => void) => <select value={v} onChange={(e) => f(Number(e.target.value))}>{Array.from({ length: n }, (_, j) => <option key={j} value={j + 1}>{j + 1}</option>)}</select>;
        return <div key={i} className="reach-row">
          {known ? <>{t("reach.from")}{pick(a, (v) => set(i, spanOf(steps, v, Math.max(v, b))))}{t("reach.to")}{pick(b, (v) => set(i, spanOf(steps, Math.min(a, v), v)))}{t("reach.stepWord")}</>
            : <>{t("reach.noiseFrom")}<NumBox step={0.05} value={s.hi} onSet={(v) => set(i, { hi: Math.min(1, Math.max(0, v)) })} />{t("reach.to")}<NumBox step={0.05} value={s.lo} onSet={(v) => set(i, { lo: Math.min(1, Math.max(0, v)) })} /></>}
          <span className="grow" />{t("reach.strength")}<NumBox step={0.05} value={s.strength} onSet={(strength) => set(i, { strength })} />
          <button type="button" className="ghost tiny" title={t("reach.drop")} onClick={() => put({ when: spans.filter((_, j) => j !== i) })}>×</button></div>; })}
      <div className="reach-row">
        {!spans.length && <><button type="button" className="tiny" onClick={() => put({ when: [{ ...first, strength: r.strength }] })}>{t("reach.first")}</button><button type="button" className="tiny" onClick={() => put({ when: [{ ...last, strength: r.strength }] })}>{t("reach.last")}</button></>}
        <button type="button" className="tiny" onClick={more}>{t(spans.length ? "reach.more" : "reach.own")}</button>
        {spans.length > 0 && <button type="button" className="ghost tiny" onClick={() => put({ when: [] })}>{t("reach.clear")}</button>}</div>
      {spans.length > 0 && <div className="hint">{t(known ? "reach.branch" : "reach.branchNoise")}</div>}
      <label className={`reach-row ${bad ? "miss" : ""}`} title={t("reach.blocks.h")}>{t("reach.blocks")}<input value={r.blocks ?? ""} placeholder={t("reach.blocks.e")} onChange={(e) => put({ blocks: e.target.value })} /></label>
      <div className="hint">{t("reach.blocks.h")}</div>
    </div>}
  </div>;
}
