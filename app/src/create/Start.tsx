// Where to begin: what one may want to do in an empty project, and what a new shot still waits for.
import { useT, type Key } from "../i18n";

export type Way = [string, () => void];

export function Begin({ whole, single }: { whole: Way[]; single: Way[] }) {
  const t = useT();
  const row = (list: Way[]) => list.map(([k, on]) => <button key={k} onClick={on}><b>{t(`start.${k}` as Key)}</b><span>{t(`start.${k}.h` as Key)}</span></button>);
  return <div className="begin first"><h3>{t("start.title")}</h3>{row(whole)}<h4>{t("start.single")}</h4>{row(single)}</div>;
}

export interface Step { label: string; done: boolean; on: () => void }
/** The first step that is open is the one to take now; any of them can be clicked at any time. */
export function Steps({ steps, go }: { steps: Step[]; go: Way[] }) {
  const t = useT(), now = steps.findIndex((s) => !s.done);
  return <div className="steps"><h3>{t(now < 0 ? "steps.ready" : "steps.title")}</h3>
    {steps.map((s, i) => <button key={i} className={s.done ? "done" : i === now ? "now" : ""} onClick={s.on}><i>{s.done ? "✓" : i + 1}</i>{s.label}</button>)}
    {now < 0 && <div className="btnrow">{go.map(([k, on], i) => <button key={k} className={i === go.length - 1 ? "primary" : ""} onClick={on}>{t(`act.${k}` as Key)}</button>)}</div>}
  </div>;
}
