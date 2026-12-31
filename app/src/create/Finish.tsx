// What is looked at and put right on finished shots: marks on frames, places worth a second look, small faces.
import { useEffect, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core } from "../lib/api";
import { fileUrl, type Project, type Route, type Shot, type Take } from "./model";
import { N } from "./Panels";
import { Slot, SlotScope } from "./ShotForm";
import { FPS, framesOf, spanOf, type Card } from "./story";
import { Modal } from "./ui";

export type Box = [number, number, number, number];
export interface Note { id?: string; shot: string; take: string; frame: number; box: Box | null; text: string; done?: boolean }
export interface Finding { key: string; what: string; shot: string; take: string; a: number; b: number }

/** Where a frame of a version sits on the timeline; null while the card shows another version or has cut it away. */
export function placeOf(cards: Card[], shot: string, take: string, frame: number): number | null {
  const c = cards.find((x) => x.shot.id === shot);
  if (!c?.take || c.take.id !== take) return null;
  const [a, b] = spanOf(c.take);
  return frame < a || frame >= b ? null : c.start + (frame - a) / c.speed;
}

/** One frame of a version, on which a box can be drawn. */
export function FrameBox({ url, frame, frames, box, onBox, onFrame }: { url: string; frame: number; frames: number; box: Box | null; onBox: (b: Box | null) => void; onFrame: (f: number) => void }) {
  const v = useRef<HTMLVideoElement>(null);
  const area = useRef<HTMLDivElement>(null);
  const show = () => { if (v.current && v.current.readyState > 0) v.current.currentTime = (frame + 0.5) / FPS; };
  useEffect(show, [frame]);
  const draw = (e: React.PointerEvent) => {
    if (e.button) return;
    e.preventDefault();
    const r = area.current!.getBoundingClientRect();
    const at = (ev: { clientX: number; clientY: number }) => [Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (ev.clientY - r.top) / r.height))];
    const [x0, y0] = at(e);
    const mv = (ev: PointerEvent) => { const [x, y] = at(ev); onBox([Math.min(x, x0), Math.min(y, y0), Math.abs(x - x0), Math.abs(y - y0)]); };
    const up = (ev: PointerEvent) => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); const [x, y] = at(ev); if (Math.abs(x - x0) < 0.01 && Math.abs(y - y0) < 0.01) onBox(null); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
  };
  return <>
    <div className="framebox"><div ref={area} onPointerDown={draw}>
      <video ref={v} src={url} muted preload="auto" crossOrigin="anonymous" onLoadedMetadata={show} />
      {box && <i style={{ left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${box[2] * 100}%`, height: `${box[3] * 100}%` }} />}
    </div></div>
    <div className="framebar"><button className="ghost tiny" onClick={() => onFrame(Math.max(0, frame - 1))}>◀|</button><input type="range" min={0} max={frames - 1} value={frame} onChange={(e) => onFrame(Number(e.target.value))} />
      <button className="ghost tiny" onClick={() => onFrame(Math.min(frames - 1, frame + 1))}>|▶</button><span className="tc">{frame + 1} / {frames}</span></div>
  </>;
}

export function NoteDialog({ core, project, note, onSave, onDelete, onClose }: { core: Core; project: Project; note: Note; onSave: (n: Note) => void; onDelete?: () => void; onClose: () => void }) {
  const t = useT();
  const [n, setN] = useState(note);
  const shot = project.shots[n.shot], take = shot?.takes.find((k) => k.id === n.take);
  const save = () => onSave({ ...n, text: n.text.trim() });
  return <Modal keep title={`${t("note.title")} · ${shot?.name ?? ""} #${take?.no ?? ""}`} onClose={onClose} foot={<>{onDelete && <button className="danger" onClick={onDelete}>{t("note.delete")}</button>}<button onClick={onClose}>{t("act.cancel")}</button><button className="primary" onClick={save}>{t("ui.ok")}</button></>}>
    {take && <FrameBox url={fileUrl(core, project, take.file)} frame={n.frame} frames={framesOf(take)} box={n.box} onBox={(box) => setN((x) => ({ ...x, box }))} onFrame={(frame) => setN((x) => ({ ...x, frame }))} />}
    <div className="hint">{t("note.box")}</div>
    <textarea autoFocus rows={3} value={n.text} placeholder={t("note.ph")} onChange={(e) => setN({ ...n, text: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter" && e.ctrlKey) save(); }} />
    <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={!!n.done} onChange={(e) => setN({ ...n, done: e.target.checked })} /> {t("note.done")}</label>
  </Modal>;
}

export function FaceDialog({ core, project, shot, take, at, prompt: first, refs: given, pick, drop, onGo, onClose }: {
  core: Core; project: Project; shot: Shot; take: Take; at: number; prompt: string; refs: string[]; pick: (kind: "image" | "video" | "audio" | "media") => Promise<string>; drop: (files: File[]) => Promise<string>;
  onGo: (b: Record<string, unknown>) => void; onClose: () => void;
}) {
  const t = useT();
  const [frame, setFrame] = useState(at);
  const [box, setBox] = useState<Box | null>(null);
  const [strength, setStrength] = useState(0.8);
  const [side, setSide] = useState(512);
  const [prompt, setPrompt] = useState(first);
  const [refs, setRefs] = useState(given);
  return <Modal keep title={`${t("face.title")} · ${shot.name} #${take.no}`} onClose={onClose} foot={<><button onClick={onClose}>{t("act.cancel")}</button><button className="primary" disabled={!box} onClick={() => onGo({ take: take.id, at: frame, box, strength, side, prompt, refs })}>{t("face.go")}</button></>}>
    <FrameBox url={fileUrl(core, project, take.file)} frame={frame} frames={framesOf(take)} box={box} onBox={setBox} onFrame={(f) => { setFrame(f); setBox(null); }} />
    <div className="hint">{t("face.help")}</div>
    <SlotScope api={{ core, project, pick, drop }}><div className="slots">
      {refs.map((x, i) => <Slot key={`${x}${i}`} label={`${t("face.ref")} ${i + 1}`} value={x} accept={["image"]} onSet={(v) => setRefs(v ? refs.map((y, j) => (j === i ? v : y)) : refs.filter((_, j) => j !== i))} />)}
      <Slot label={`＋ ${t("face.ref")}`} value="" accept={["image"]} onSet={(v) => v && setRefs([...refs, v])} /></div></SlotScope>
    <div className="row2"><N label={t("redo.strength")} step={0.05} value={strength} onSet={(x) => setStrength(Math.max(0.05, Math.min(1, x)))} />
      <label className="field"><span className="field-l">{t("face.side")}</span><select value={side} onChange={(e) => setSide(Number(e.target.value))}>{[384, 512, 640, 768, 1024].map((x) => <option key={x} value={x}>{x}×{x}</option>)}</select></label></div>
    <label className="field"><span className="field-l">{t("f.prompt")}</span><textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
  </Modal>;
}

/** Places on the route worth a second look; asked for again when a card shows something else. */
export function useFindings(core: Core, pid: string, route: Route | undefined, cards: Card[]): Finding[] {
  const [found, setFound] = useState<Finding[]>([]);
  const s = route?.settings;
  const sign = `${pid}|${route?.id}|${s?.seam_color !== false}|${cards.map((c) => `${c.take?.id}${c.take ? spanOf(c.take) : ""}${c.joined}`).join()}`;
  useEffect(() => {
    let gone = false;
    if (!route || !cards.some((c) => c.take)) { setFound([]); return; }
    const h = setTimeout(() => void core.req<Finding[]>("GET", `/api/projects/${encodeURIComponent(pid)}/routes/${route.id}/checks`).then((r) => !gone && setFound(r)).catch(() => !gone && setFound([])), 700);
    return () => { gone = true; clearTimeout(h); };
  }, [sign]);                                                           // eslint-disable-line react-hooks/exhaustive-deps
  return found;
}
export const findingName = (what: string) => `chk.${what}` as Key;
