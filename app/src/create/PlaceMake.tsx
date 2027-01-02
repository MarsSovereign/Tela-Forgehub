// How closely a place is made: pictures or words, plain shapes for the stage, or a 3D set that looks the same from every side.
import { lazy, Suspense, useEffect, useState } from "react";
import type { Core, Job, ModelIndex } from "../lib/api";
import { pickFiles } from "../lib/files";
import { useT, type Key } from "../i18n";
import { jobStep } from "./Left";
import { fileUrl, type Character, type Layout, type Params, type Project, type Set3 } from "./model";
import { pictureOf } from "./places";
import { sideName } from "./PlaceViews";
import { PLACES, newId } from "./floor";
import { NumBox, sure } from "./ui";

const PlaceWalk = lazy(() => import("./PlaceWalk").then((m) => ({ default: m.PlaceWalk })));
const Places = lazy(() => import("./FloorPage").then((m) => ({ default: m.Places })));
type Able = { blender: string; version: string; old: boolean };
export const layoutOf = (k: string): Layout => ({ from: k, items: PLACES[k].items.map((i) => ({ id: newId("i"), ...i })), cam: PLACES[k].cam, walk: PLACES[k].walk });

/** The job that builds or photographs a set right now. */
export const buildingOf = (jobs: Job[], pid: string, set?: string) => jobs.find((j) => (j.status === "queued" || j.status === "running") && j.meta?.project === pid && !!set && j.meta.set === set && !j.meta.walk && !j.meta.shoot && !j.meta.real);

/** Asks for a set: a new one for the place, or a change of the one it has. */
export async function askSet(core: Core, pid: string, path: string, body: Record<string, unknown>) { return core.req<{ set: string; job: Job } | Job>("POST", `/api/projects/${encodeURIComponent(pid)}/sets${path}`, body); }

export function PlaceGrade({ c, put }: { c: Character; put: (x: Partial<Character>) => void }) {
  const t = useT(), grade = c.grade ?? "";
  return <div className="place-make"><span className="field-l">{t("pl.grade")}</span>
    <div className="floor-grades">{(["", "grey", "fine"] as const).map((g) => <button type="button" key={g} className={grade === g ? "on" : ""} onClick={() => put({ grade: g, ...(g === "grey" && !c.layout ? { layout: layoutOf("room") } : {}) })}><b>{t(`pl.g.${g || "simple"}`)}</b><span className="dim">{t(`pl.g.${g || "simple"}.h`)}</span></button>)}</div></div>;
}

export function PlaceMake({ core, project, jobs, c, put, build, open, op, reload, openSettings, image, models, setImage, say, fail }: {
  core: Core; project: Project; jobs: Job[]; c: Character; /** the picture page's settings */ image: Params; models: ModelIndex | null; setImage: (p: Params) => void; put: (x: Partial<Character>) => void; /** keeps the place and has its 3D set made, by the AI or from the user's own model */ build: () => void; open: (path: string) => void;
  op: (name: string, args?: Record<string, unknown>) => Promise<unknown>; reload: () => Promise<unknown>; openSettings: () => void; say: (m: string, bad?: boolean) => void; fail: (e: unknown) => void;
}) {
  const t = useT(), grade = c.grade ?? "", [able, setAble] = useState<Able | null>(null), [wish, setWish] = useState(""), [inside, setInside] = useState(false), s = (project.sets ?? []).find((x) => x.id === c.set), j = buildingOf(jobs, project.id, c.set), at = (f: string) => fileUrl(core, project, f);
  useEffect(() => { if (grade === "fine") void core.req<Able>("GET", "/api/sets/ready").then(setAble).catch(() => {}); }, [core, grade]);
  const ask = async (path: string, body: Record<string, unknown>, done: Key) => { try { await askSet(core, project.id, path, body); await reload(); say(t(done)); return true; } catch (e) { fail(e); return false; } };
  const own = async () => { try { const [path] = await pickFiles("model"); if (path) open(path); } catch (e) { fail(e); } };
  const names = (key: string, name: string) => { if (s && name.trim() !== (s.names?.[key] ?? "")) void op("update_set", { id: s.id, names: { ...s.names, [key]: name.trim() } }); };
  return grade && <div className="place-make">
    {grade === "grey" && <div className="floor-start"><div className="hint">{t("pl.layout.h")}</div><Suspense fallback={null}><Places on={c.layout?.from} onPick={(k) => put({ layout: layoutOf(k) })} /></Suspense></div>}
    {grade === "fine" && <>
      {able && !able.blender && <div className="warnbox">{t("fl.set.none")} <button type="button" className="tiny" onClick={openSettings}>{t("fl.set.where")}</button></div>}
      {j ? <div className="floor-set-run"><progress value={j.progress} /><span className="dim clip1">{jobStep(t, j)}</span><button type="button" className="ghost tiny" title={t("act.cancel")} onClick={() => void core.req("DELETE", `/api/jobs/${j.id}`).catch(fail)}>×</button></div>
        : !s?.built && <><div className="btnrow"><button type="button" className="primary" onClick={build}>✦ {t("pl.build")}</button><button type="button" title={t("fl.set.own.h")} onClick={() => void own()}>{t("fl.set.own")}</button></div><div className="hint">{t("pl.build.h")}</div></>}
      {s && s.views.length > 0 && <>
        <div className="place-gallery">{[...s.views.map((v) => ({ key: v.name, file: pictureOf(s, v) })), ...(s.plan ? [{ key: "", file: s.plan }] : [])].map((v) => <div key={v.file}><a href={at(v.file)} target="_blank" rel="noreferrer"><img src={at(v.file)} alt={v.key} loading="lazy" /></a>
          {v.key ? <input key={sideName(t, s, c, v.key)} defaultValue={sideName(t, s, c, v.key)} title={t("pl.rename")} onBlur={(e) => { if (e.target.value !== sideName(t, s, c, v.key)) names(v.key, e.target.value); }} /> : <span className="dim">{t("pl.plan")}</span>}</div>)}</div>
        {s.notes.length > 0 && <div className="hint">{s.notes.map((n) => t(`fl.sn.${n.what}` as Key, { a: n.a, b: n.b ?? "" })).join(" · ")}</div>}
        {!j && (s.spec.file ? <Fit key={s.built} s={s} refit={(change) => void ask(`/${s.id}/change`, { change }, "pl.changing")} /> : <div className="place-wish"><textarea rows={2} value={wish} placeholder={t("fl.set.change.ph")} onChange={(e) => setWish(e.target.value)} /><button type="button" onClick={() => { if (!wish.trim()) return say(t("pl.wish"), true); void ask(`/${s.id}/change`, { say: wish }, "pl.changing").then((ok) => ok && setWish("")); }}>{t("fl.set.change")}</button></div>)}
        {s.glb && <div className="btnrow"><button type="button" className="primary" title={t("pw.open.h")} onClick={() => setInside(true)}>{t("pw.open")}</button></div>}
        {inside && <Suspense fallback={null}><PlaceWalk core={core} project={project} jobs={jobs} c={c} s={s} image={image} models={models} setImage={setImage} op={op} reload={reload} say={say} fail={fail} onClose={() => setInside(false)} /></Suspense>}
        {!j && <div className="btnrow"><button type="button" className="tiny" title={t("fl.set.photos.h")} onClick={() => void ask(`/${s.id}/photos`, {}, "fl.set.photosGoing")}>{t("fl.set.photos")}</button><span className="grow" /><button type="button" className="ghost tiny" title={t("pl.drop.h")} onClick={async () => { if (await sure(t("pl.dropAsk", { n: c.name }))) { await op("delete_set", { id: s.id }); put({ grade: "", set: "" }); } }}>{t("pl.drop")}</button></div>}
      </>}
      <div className="dim">{t("fl.set.from")}</div>
    </>}
  </div>;
}

/** How large the user's own model is and which way it looks: files seldom agree on either. */
function Fit({ s, refit }: { s: Set3; refit: (change: { scale?: number; turn?: number }) => void }) {
  const t = useT(), [scale, setScale] = useState(s.spec.scale ?? 1), [turn, setTurn] = useState(s.spec.turn ?? 0), [w, h, d] = s.box ?? [], k = scale / (s.spec.scale || 1);
  return <>{w !== undefined && <div className="hint">{t("fl.set.size", { w: (w * k).toFixed(1), h: (h * k).toFixed(1), d: (d * k).toFixed(1) })}</div>}
    <div className="floor-fit"><label>{t("fl.set.scale")}<NumBox value={scale} step={.1} onSet={(v) => v > 0 && setScale(v)} /></label><label>{t("fl.turn")}<NumBox value={turn} step={15} onSet={setTurn} />°</label><button type="button" className="tiny" onClick={() => { if (k !== 1 || turn !== (s.spec.turn ?? 0)) refit({ scale, turn }); }}>{t("fl.set.refit")}</button></div></>;
}
