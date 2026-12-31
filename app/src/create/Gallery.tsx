import { useCallback, useEffect, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { DRAG_MIME, reveal } from "../lib/files";
import type { MenuState } from "./ui";
import { sure, VideoStill } from "./ui";

export interface Result { project: string; project_name: string; shot?: string; take?: string; asset?: string; name: string; path: string; kind: string; created: number; size: string; seconds: number; stage: string; star: boolean; prompt: string; cover?: string }
const keyOf = (r: Result) => r.take ?? r.asset ?? "";
const PAGE = 120;

/** Everything made in any project, newest first. */
export function Gallery({ core, projects, onOpen, onUse, onClose, openMenu, stamp, fail }: {
  core: Core; projects: { id: string; name: string }[]; onOpen: (r: Result) => void; onUse: (path: string) => void; onClose: () => void; openMenu: (m: MenuState) => void; stamp: number; fail: (e: unknown) => void;
}) {
  const t = useT();
  const [f, setF] = useState({ q: "", kind: "", project: "", star: false });
  const [got, setGot] = useState<{ total: number; items: Result[] }>({ total: 0, items: [] });
  const [count, setCount] = useState(PAGE);
  const [picked, setPicked] = useState<string[]>([]);
  const [big, setBig] = useState("");
  const last = useRef("");
  const asked = useRef(0);                                      // an answer that comes late never covers a newer one
  const load = useCallback(() => { const mine = ++asked.current; return core.req<typeof got>("GET", `/api/results?${new URLSearchParams({ q: f.q, kind: f.kind, project: f.project, star: String(f.star), limit: String(count) })}`).then((r) => { if (mine === asked.current) setGot(r); }).catch((e) => { if (mine === asked.current) fail(e); }); }, [core, f, count, fail]);
  useEffect(() => { const i = setTimeout(() => void load(), 200); return () => clearTimeout(i); }, [load, stamp]);
  const at = got.items.findIndex((x) => keyOf(x) === big);
  const shown = at >= 0 ? got.items[at] : null;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopImmediatePropagation(); if (big) setBig(""); else onClose(); }
      if (big && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.stopImmediatePropagation(); const x = got.items[at + (e.key === "ArrowRight" ? 1 : -1)]; if (x) setBig(keyOf(x)); }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [big, at, got, onClose]);
  const pick = (r: Result, e: React.MouseEvent) => {
    const k = keyOf(r);
    if (e.shiftKey && last.current) {
      const ids = got.items.map(keyOf), [a, z] = [ids.indexOf(last.current), ids.indexOf(k)].sort((x, y) => x - y);
      setPicked([...new Set([...picked, ...ids.slice(Math.max(0, a), z + 1)])]);
    } else setPicked(picked.includes(k) ? picked.filter((x) => x !== k) : [...picked, k]);
    last.current = k;
  };
  const star = (r: Result) => void core.req("POST", `/api/projects/${encodeURIComponent(r.project)}/ops`, { op: "star", args: { take: keyOf(r), on: !r.star } }).then(load).catch(fail);
  const drop = async (rs: Result[]) => { if (await sure(t("gal.delAsk", { n: rs.length }))) void core.req("POST", "/api/results/delete", { items: rs.map(({ project, shot, take, asset }) => ({ project, shot, take, asset })) }).then(() => { setPicked([]); setBig(""); return load(); }).catch(fail); };
  const menu = (r: Result, e: React.MouseEvent) => { e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY, title: r.name, items: [
    { label: t("gal.open"), on: () => onOpen(r) }, { label: t("gal.use"), help: t("gal.use.h"), on: () => onUse(r.path) }, { label: t(r.star ? "act.unstar" : "act.star"), on: () => star(r) },
    { label: t("act.reveal2"), on: () => void reveal(r.path).catch(fail) }, "-", { label: t("gal.del"), help: t("gal.del.h"), danger: true, on: () => drop([r]) }] }); };
  const media = (r: Result, full = false) => r.kind === "audio" ? (full ? <>{r.cover && <img className="gal-cover" src={core.mediaUrl(r.cover)} alt="" />}<audio controls autoPlay src={core.mediaUrl(r.path)} /></> : r.cover ? <img src={core.thumbUrl(r.cover)} loading="lazy" draggable={false} alt="" /> : <div className="audio-tile">♪</div>) : r.kind === "image" ? <img src={full ? core.mediaUrl(r.path) : core.thumbUrl(r.path)} loading="lazy" draggable={false} alt="" />
    : full ? <video src={core.mediaUrl(r.path)} controls autoPlay loop /> : <VideoStill url={core.mediaUrl(r.path)} />;
  return (
    <div className="gal">
      <header><h3>{t("gal.title")}</h3><input autoFocus placeholder={t("gal.search")} value={f.q} onKeyDown={(e) => e.key !== "Escape" && e.stopPropagation()} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="">{t("gal.all")}</option>{(["video", "image", "audio"] as const).map((k) => <option key={k} value={k}>{t(`gal.k.${k}`)}</option>)}</select>
        <select value={f.project} onChange={(e) => setF({ ...f, project: e.target.value })}><option value="">{t("gal.projects")}</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <button className={f.star ? "on" : ""} onClick={() => setF({ ...f, star: !f.star })}>♥ {t("gal.stars")}</button><span className="dim">{t("gal.n", { n: got.total })}</span><span className="grow" />
        {picked.length > 0 && <><button onClick={() => setPicked([])}>{t("gal.none")}</button><button onClick={() => drop(got.items.filter((x) => picked.includes(keyOf(x))))}>{t("gal.delN", { n: picked.length })}</button></>}
        <button className="ghost" title={t("ui.close")} onClick={onClose}>✕</button></header>
      <div className="gal-grid">
        {got.items.map((r) => <div key={keyOf(r)} className={`gal-item ${r.star ? "star" : ""} ${picked.includes(keyOf(r)) ? "on" : ""}`} draggable onDragStart={(e) => e.dataTransfer.setData(DRAG_MIME, r.path)} onClick={(e) => (e.ctrlKey || e.shiftKey ? pick(r, e) : setBig(keyOf(r)))} onContextMenu={(e) => menu(r, e)}>
          <div className="gal-pic">{media(r)}<input type="checkbox" checked={picked.includes(keyOf(r))} onClick={(e) => { e.stopPropagation(); pick(r, e); }} readOnly />{r.star && <span className="gal-star">♥</span>}</div>
          <div className="gal-name" title={r.prompt}>{r.name}</div><div className="dim">{r.project_name}{r.size ? ` · ${r.size}` : ""}</div>
        </div>)}
        {!got.items.length && <div className="hint">{t("gal.empty")}</div>}
      </div>
      {got.total > got.items.length && <div className="gal-more"><button onClick={() => setCount(count + PAGE)}>{t("gal.more")}</button></div>}
      {shown && <div className="gal-big" onClick={(e) => e.target === e.currentTarget && setBig("")}><div className="gal-stage">{media(shown, true)}</div>
        <aside><b>{shown.name}</b><div className="dim">{shown.project_name} · {new Date(shown.created * 1000).toLocaleString()}</div><p>{shown.prompt}</p>
          <button className="primary" onClick={() => onOpen(shown)}>{t("gal.open")}</button><button onClick={() => star(shown)}>{shown.star ? "♥ " : ""}{t(shown.star ? "act.unstar" : "act.star")}</button><button onClick={() => void reveal(shown.path).catch(fail)}>{t("act.reveal2")}</button><button onClick={() => drop([shown])}>{t("gal.del")}</button><button onClick={() => setBig("")}>{t("ui.close")}</button></aside></div>}
    </div>
  );
}
