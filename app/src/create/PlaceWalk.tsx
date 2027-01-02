// Walking about in a 3D set with the camera: take as many pictures as one likes, change things in between, and make the pictures into photographs of a real place.
import { useEffect, useRef, useState } from "react";
import { ApiError, type Core, type Job, type ModelIndex } from "../lib/api";
import { useT, type Key } from "../i18n";
import { jobStep } from "./Left";
import { checkpointNames, fileUrl, type Character, type Params, type Project, type Set3 } from "./model";
import { askSet, buildingOf } from "./PlaceMake";
import { pictureOf } from "./places";
import { PlaceWorld, type Eye } from "./placeWorld";
import { sideName } from "./PlaceViews";
import { Modal, Pick } from "./ui";

export const MOST_REAL = 9;
type View = Set3["views"][number];

export function PlaceWalk({ core, project, jobs, c, s, image, models, setImage, op, reload, say, fail, onClose }: {
  core: Core; project: Project; jobs: Job[]; c: Character; s: Set3; /** the picture page's settings */ image: Params; models: ModelIndex | null; setImage: (p: Params) => void; op: (name: string, args?: Record<string, unknown>) => Promise<unknown>; reload: () => Promise<unknown>; say: (m: string, bad?: boolean) => void; fail: (e: unknown) => void; onClose: () => void;
}) {
  const t = useT(), box = useRef<HTMLDivElement>(null), world = useRef<PlaceWorld | null>(null), [lens, setLens] = useState(28), [tall, setTall] = useState(false), [wish, setWish] = useState(""), [look, setLook] = useState(s.look ?? ""), [picked, setPicked] = useState<string[]>([]), [loading, setLoading] = useState(true), [bare, setBare] = useState<string[]>([]), [noModel, setNoModel] = useState(false);
  const at = (f: string) => fileUrl(core, project, f), glb = s.glb ? at(s.glb) : "", mine = jobs.filter((j) => (j.status === "queued" || j.status === "running") && j.meta?.project === project.id && j.meta.set === s.id && !j.meta.walk);
  const building = buildingOf(mine.filter((j) => !j.meta?.shoot && !j.meta?.real && !j.meta?.sides), project.id, s.id), making = mine.find((j) => j.meta?.real), shooting = mine.find((j) => j.meta?.shoot && j.status === "running"), waiting = (s.cams ?? []).filter((x) => !s.views.some((v) => v.name === x.name));
  const views = [...s.views.filter((v) => v.name.startsWith("photo ")).reverse(), ...s.views.filter((v) => !v.name.startsWith("photo "))];
  useEffect(() => {
    const w = new PlaceWorld(box.current!, () => setLens(w.lens)); world.current = w; const v = s.views[0]; if (v) w.go(v);
    return () => { w.free(); world.current = null; };
  }, []);          // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!glb) return; setLoading(true); world.current?.load(glb).catch(fail).finally(() => setLoading(false)); }, [glb]);          // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const w = world.current; if (w) { w.ratio = tall ? 9 / 16 : 16 / 9; w.dirty = true; } }, [tall]);
  const go = (v: Eye & { tall?: boolean }) => { setTall(!!v.tall); world.current?.go(v); world.current?.r.domElement.focus(); };
  const shoot = async () => { const e = world.current?.eye(); if (!e) return; try { await askSet(core, project.id, `/${s.id}/shoot`, { ...e, tall }); await reload(); } catch (x) { fail(x); } };
  const change = async () => {
    if (!wish.trim()) return say(t("pl.wish"), true);
    const w = world.current, e = w?.eye(), h = w?.hit();
    try { await askSet(core, project.id, `/${s.id}/change`, { say: wish, check: false, ...(e ? { at: { pos: e.pos, aim: e.aim, ...(h ? { hit: h.at, thing: h.thing } : {}) } } : {}) }); await reload(); setWish(""); say(t("pw.changing")); } catch (x) { fail(x); }
  };
  const real = async () => {
    const names = picked.filter((n) => s.views.some((v) => v.name === n)); if (!names.length) return say(t("pw.pick"), true);
    try { await core.req("POST", `/api/projects/${encodeURIComponent(project.id)}/sets/${s.id}/real`, { views: names, look, image }); await reload(); setPicked([]); say(t("pw.making")); }
    catch (x) { const miss = x instanceof ApiError ? (x.detail as { missing?: string[] } | null)?.missing : null; if (miss?.includes("image_model")) setNoModel(true), say(t("pw.noModel"), true); else fail(x); }
  };
  const pick = (n: string) => setPicked((l) => (l.includes(n) ? l.filter((x) => x !== n) : l.length < MOST_REAL ? [...l, n] : (say(t("pw.most", { n: MOST_REAL }), true), l)));
  const plain = (v: View, on: boolean) => void op("update_set", { id: s.id, plain: on ? [...(s.plain ?? []), v.name] : (s.plain ?? []).filter((x) => x !== v.name) });
  const name = (v: { name: string }, to: string) => { if (to.trim() !== sideName(t, s, c, v.name)) void op("update_set", { id: s.id, names: { ...s.names, [v.name]: to.trim() } }); };
  return <Modal keep wide title={t("pw.title", { n: c.name || s.name })} onClose={onClose} foot={<><span className="dim">{t("pw.keys")}</span><span className="grow" /><button onClick={onClose}>{t("ui.close")}</button></>}>
    <div className="pw">
      <div className="pw-main">
        <div className={`pw-view ${tall ? "tall" : ""}`} ref={box} onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); void shoot(); } }}><i className="pw-cross" />{loading && <span className="pw-wait">{t("fl.loading")}</span>}</div>
        <div className="pw-bar"><label>{t("fl.lens")}<input type="range" min={12} max={100} value={lens} onChange={(e) => { const w = world.current; if (w) { w.lens = Number(e.target.value); w.dirty = true; setLens(w.lens); } }} /><span className="mono">{lens}mm</span></label>
          <button type="button" className={`tiny ${tall ? "" : "on"}`} onClick={() => setTall(false)}>16:9</button><button type="button" className={`tiny ${tall ? "on" : ""}`} onClick={() => setTall(true)}>9:16</button><span className="grow" /><button type="button" className="primary" onClick={() => void shoot()}>{t("pw.shoot")}</button></div>
        {building ? <div className="floor-set-run"><progress value={building.progress} /><span className="dim clip1">{jobStep(t, building)}</span><button type="button" className="ghost tiny" title={t("act.cancel")} onClick={() => void core.req("DELETE", `/api/jobs/${building.id}`).catch(fail)}>×</button></div>
          : s.spec.file ? <div className="hint">{t("pw.own")}</div> : <div className="place-wish"><textarea rows={2} value={wish} placeholder={t("pw.wish")} onChange={(e) => setWish(e.target.value)} /><button type="button" onClick={() => void change()}>{t("fl.set.change")}</button></div>}
      </div>
      <div className="pw-side">
        <div className="pw-list">{waiting.map((x) => <div key={x.name} className="pw-card wait"><span>{shooting ? jobStep(t, shooting) : t("pw.taking")}</span><button type="button" className="ghost tiny pw-x" title={t("pw.drop")} onClick={() => void op("drop_set_cam", { id: s.id, name: x.name })}>×</button></div>)}
          {views.map((v) => { const own = v.name.startsWith("photo "), shown = bare.includes(v.name) ? v.file : pictureOf(s, v); return <div key={v.name} className={`pw-card ${picked.includes(v.name) ? "on" : ""}`}>
            <button type="button" className="pw-pic" title={t("pw.goto")} onClick={() => go(v)}><img className={v.tall ? "tall" : ""} src={at(shown)} alt={v.name} loading="lazy" /></button>
            <label className="pw-pick" title={t("pw.choose")}><input type="checkbox" checked={picked.includes(v.name)} onChange={() => pick(v.name)} /></label>
            {own && <button type="button" className="ghost tiny pw-x" title={t("pw.drop")} onClick={() => void op("drop_set_cam", { id: s.id, name: v.name })}>×</button>}
            <input className="pw-name" key={sideName(t, s, c, v.name)} defaultValue={sideName(t, s, c, v.name)} title={t("pl.rename")} onBlur={(e) => name(v, e.target.value)} />
            {v.real && <span className="pw-real"><button type="button" className={`tiny ${pictureOf(s, v) === v.real ? "on" : ""}`} title={t("pw.useReal.h")} onPointerEnter={() => setBare((l) => l.filter((x) => x !== v.name))} onClick={() => plain(v, false)}>{t("pw.useReal")}</button><button type="button" className={`tiny ${pictureOf(s, v) === v.file ? "on" : ""}`} title={t("pw.usePlain.h")} onPointerEnter={() => setBare((l) => [...l, v.name])} onPointerLeave={() => setBare((l) => l.filter((x) => x !== v.name))} onClick={() => plain(v, true)}>{t("pw.usePlain")}</button></span>}
          </div>; })}</div>
        <label className="field"><span className="field-l">{t("pw.look")}</span><textarea rows={2} value={look} placeholder={t("pw.look.e")} onChange={(e) => setLook(e.target.value)} /></label>
        <div className={`field ${noModel && !image.checkpoint ? "miss" : ""}`}><span className="field-l">{t("char.model")}</span><Pick value={String(image.checkpoint ?? "")} options={checkpointNames(models?.checkpoint ?? [], "image")} empty={t("char.model.none")} onChange={(checkpoint) => setImage({ checkpoint })} /></div>
        {making ? <div className="floor-set-run"><progress value={making.progress} /><span className="dim clip1">{jobStep(t, making)}</span><button type="button" className="ghost tiny" title={t("act.cancel")} onClick={() => void core.req("DELETE", `/api/jobs/${making.id}`).catch(fail)}>×</button></div>
          : <button type="button" onClick={() => void real()}>{t("pw.real")}{picked.length ? ` · ${picked.length}` : ""}</button>}
        <div className="hint">{t("pw.real.h" as Key)}</div>
      </div>
    </div>
  </Modal>;
}
