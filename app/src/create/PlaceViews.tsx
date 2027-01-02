// Under the prompt of a shot: every place it names, from which side it is seen, and the way to the stage.
import { useT, type Key } from "../i18n";
import { fileUrl, namedIn, type Character, type Set3 } from "./model";
import { FormCtx, useForm } from "./ShotForm";
import { guideOf } from "./useFloor";
import { givenSides, saidSides, setOf, sidesOf, withSides } from "./places";

type T = ReturnType<typeof useT>;
/** What a side is called. The program's own names are numbers only. */
export function sideName(t: T, s: Set3 | undefined, c: Character | undefined, key: string): string {
  const look = Object.entries(c?.looks ?? {}).find(([, f]) => f === key)?.[0], n = /^(corner|photo) (\d+)$/.exec(key);
  return s ? s.names?.[key] || (n ? t(n[1] === "photo" ? "pw.photo" : "pl.corner", { n: n[2] }) : key.replace(/_/g, " ")) : look ? t(`char.v.${look}` as Key) : t("char.own");
}

/** The prompt without what the stage wrote in front of it: that is one line, which opens. */
export function Staged({ children, bare }: { children: React.ReactNode; /** without that line: for what works on the same words from elsewhere */ bare?: boolean }) {
  const api = useForm(), { p, set } = api, t = useT(), g = guideOf(p);
  if (!g) return <>{children}</>;
  const [head, rest] = g, join = (a: string, b: string) => (a && b ? `${a}\n\n${b}` : a || b);
  return <>{!bare && <details className="stage-words"><summary>{t("pl.words")} <span className="dim">{t("pl.words.h")}</span></summary><textarea rows={9} value={head} onChange={(e) => set({ prompt: join(e.target.value, rest), _floor: { ...p._floor, words: e.target.value } })} />
      {p._floor?.picture && p._floor.file && <label className="chk" title={t("pl.brief.h")}><input type="checkbox" checked={p.brief_ref === p._floor.file} onChange={(e) => set({ brief_ref: e.target.checked ? p._floor.file : "" })} /> {t("pl.brief")}</label>}</details>}
    <FormCtx.Provider value={{ ...api, p: { ...p, prompt: rest }, set: (x) => set("prompt" in x ? { ...x, prompt: join(head, String(x.prompt ?? "")) } : x) }}>{children}</FormCtx.Provider></>;
}

export function PlaceViews() {
  const api = useForm(), { p, set, project, core, joined, places: to } = api, t = useT(), at = (f: string) => fileUrl(core, project, f);
  if (!to) return null;
  const opens = joined.head || !!p.first_frame || (p.mid_frames ?? []).some((m: { at?: number }) => !Number(m.at));
  return <>{namedIn(p.prompt, project.characters).filter((c) => c.kind === "place").map((c) => {
    const s = setOf(project, c), all = sidesOf(project, c), said = saidSides(p, c), on = givenSides(project, c, p), staged = to.staged?.place === c.id ? to.staged : null, put = (k: string[] | null) => set(withSides(p, c, k));
    const note = staged && !on.length ? "pl.staged" : staged ? "pl.look" : opens ? "pl.opens" : !all.length ? "pl.none" : said && !said.length ? "pl.off" : said && on.length === 1 ? "pl.one" : on.length > 1 && s ? "pl.auto" : "";
    return <div key={c.id} className="place-views">
      <div className="place-head"><span>{t("char.k.place")} <b>@{c.name}</b></span><button type="button" className="ghost tiny" onClick={() => to.edit(c)}>{t("char.edit")}</button><span className="grow" /><button type="button" className="tiny" title={t("pl.stage.h")} onClick={() => to.stage(c)}>{t(staged ? "fl.goto" : "pl.stage")} ›</button></div>
      {c.bring === "refmod" && c.refmods.length ? <div className="hint">{t("pl.refmod")}</div> : all.length > 0 && <div className={`place-sides ${opens ? "off" : ""}`}>
        {all.length > 1 && <button type="button" className={`auto ${said === null ? "on" : ""}`} title={t("pl.auto.h")} onClick={() => put(null)}>{t("fl.auto")}</button>}
        {all.map((x) => { const is = on.includes(x.key), mine = is && said !== null, name = sideName(t, s, c, x.key); return <div key={x.key} className={`side ${mine ? "on" : is ? "by" : ""}`}>
          <button type="button" title={name} onClick={() => put(mine && on.length === 1 ? [] : [x.key])}><img src={at(x.file)} alt={name} loading="lazy" /><span className="clip1">{name}</span></button>
          {said !== null && on.length > 0 && !is && <button type="button" className="more" title={t("pl.more.h")} onClick={() => put([...on, x.key])}>＋</button>}
          {mine && on.length > 1 && <button type="button" className="more" title={t("pl.less")} onClick={() => put(on.filter((k) => k !== x.key))}>×</button>}</div>; })}
      </div>}
      {note && <div className="hint">{t(note as Key)}{said && on.length > 1 ? ` ${t("pl.many")}` : ""}</div>}
    </div>;
  })}</>;
}
