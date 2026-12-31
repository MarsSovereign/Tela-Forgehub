// The material of the project: its folders above, what lies in the chosen one below.
import { useEffect, useMemo, useRef, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { countIn, folderOf, foldersOf, inside, type LibInfo } from "./folders";
import type { Asset, Project } from "./model";
import { Look } from "./preview";
import type { MenuItem, MenuState } from "./ui";

const IDS = "application/x-forgehub-assets", FOLDER = "application/x-forgehub-folder";
const KINDS = ["", "image", "video", "audio"] as const;
export interface LibTools { info: LibInfo; make: (path: string) => void; moveFolder: (path: string, to: string) => void; removeFolder: (path: string) => void; move: (ids: string[], folder: string) => void; reveal: (folder: string) => void; scan: () => void; ask: (title: string, initial: string, on: (v: string) => void) => void; trash: (ids: string[]) => void }

export function AssetsTab({ core, project, at, setAt, tools, onAsset, onImport, onFiles, openMenu, assetMenu, setDrag }: {
  core: Core; project: Project; at: string; setAt: (folder: string) => void; tools: LibTools; onAsset: (a: Asset) => void; onImport: (folder: string) => void; onFiles: (f: File[], folder: string) => void;
  openMenu: (m: MenuState) => void; assetMenu: (a: Asset) => MenuItem[]; setDrag: (e: React.DragEvent, a: Asset) => void;
}) {
  const t = useT();
  const [q, setQ] = useState(""), [kind, setKind] = useState<(typeof KINDS)[number]>(""), [deep, setDeep] = useState(() => localStorage.getItem("fh.lib.deep") === "1");
  const [shut, setShut] = useState<Record<string, boolean>>({}), [folded, setFolded] = useState(() => localStorage.getItem("fh.lib.folded") === "1"), [high, setHigh] = useState(() => Number(localStorage.getItem("fh.lib.high")) || 0);
  const [picked, setPicked] = useState<string[]>([]), [over, setOver] = useState<string | null>(null), last = useRef("");
  useEffect(() => { localStorage.setItem("fh.lib.deep", deep ? "1" : ""); localStorage.setItem("fh.lib.folded", folded ? "1" : ""); localStorage.setItem("fh.lib.high", String(high)); }, [deep, folded, high]);
  const { info } = tools, list = useMemo(() => foldersOf(project.assets, info), [project.assets, info]);
  useEffect(() => { if (at && !list.includes(at)) setAt(""); }, [at, list, setAt]);
  useEffect(() => { setPicked([]); last.current = ""; }, [at, project.id]);
  const words = q.trim().toLowerCase();
  // Somebody who searches wants it found, so what lies deeper counts too.
  const shown = project.assets.filter((a) => (!kind || a.kind === kind) && inside(folderOf(a, info), at, deep || !!words) && a.name.toLowerCase().includes(words));
  const counts = useMemo(() => countIn(project.assets.filter((a) => !kind || a.kind === kind), ["", ...list], info, deep), [project.assets, list, info, deep, kind]);
  const click = (e: React.MouseEvent, a: Asset) => {
    if (e.shiftKey && last.current) { const ids = shown.map((x) => x.id), [i, j] = [ids.indexOf(last.current), ids.indexOf(a.id)].sort((x, y) => x - y); return setPicked(ids.slice(Math.max(0, i), j + 1)); }
    last.current = a.id;
    if (e.ctrlKey) return setPicked(picked.includes(a.id) ? picked.filter((x) => x !== a.id) : [...picked, a.id]);
    setPicked([]);
    onAsset(a);
  };
  const many = (a: Asset) => (picked.includes(a.id) ? picked : [a.id]);
  const menuOf = (a: Asset): MenuItem[] => (many(a).length > 1 ? [{ label: `${t("lib3.moveTo")}…`, on: () => pickFolder(many(a)) }, "-", { label: t("lib3.trash", { n: many(a).length }), help: t("act.toTrash"), danger: true, on: () => { tools.trash(many(a)); setPicked([]); } }]
    : [...assetMenu(a).slice(0, -2), { label: `${t("lib3.moveTo")}…`, on: () => pickFolder([a.id]) }, ...assetMenu(a).slice(-2)]);
  const pickFolder = (ids: string[]) => setTimeout(() => openMenu({ x: innerWidth / 2 - 130, y: innerHeight / 4, title: t("lib3.moveTo"), items: [{ label: t("ps.lib"), on: () => tools.move(ids, "") }, ...list.map((f) => ({ label: f, on: () => tools.move(ids, f) })), "-", { label: `＋ ${t("lib3.new")}…`, on: () => tools.ask(t("lib3.new"), "", (v) => tools.move(ids, at ? `${at}/${v}` : v)) }] }));
  const name = (f: string) => f.slice(f.lastIndexOf("/") + 1);
  const folderMenu = (f: string): MenuItem[] => [
    { label: `${t("lib3.new")}…`, on: () => tools.ask(t("lib3.new"), "", (v) => tools.make(f ? `${f}/${v}` : v)) },
    ...(f ? [{ label: `${t("proj.rename")}…`, on: () => tools.ask(t("proj.rename"), name(f), (v) => tools.moveFolder(f, [...f.split("/").slice(0, -1), v].join("/"))) }] : []),
    { label: t("lib3.reveal"), on: () => tools.reveal(f) }, { label: t("set.rescan"), on: tools.scan },
    ...(f ? ["-" as const, { label: t("lib3.remove"), help: t("lib3.remove.h"), danger: true, on: () => tools.removeFolder(f) }] : [])];
  const drop = (e: React.DragEvent, f: string) => {
    e.preventDefault(); e.stopPropagation(); setOver(null);
    const from = e.dataTransfer.getData(FOLDER), ids = e.dataTransfer.getData(IDS);
    if (from) { const to = f ? `${f}/${name(from)}` : name(from); if (to !== from && !inside(f, from, true)) tools.moveFolder(from, to); }
    else if (ids) { tools.move(JSON.parse(ids), f); setPicked([]); }
    else if (e.dataTransfer.files.length) onFiles([...e.dataTransfer.files], f);
  };
  const row = (f: string) => {
    const depth = f ? f.split("/").length : 0, kids = f && list.some((x) => x.startsWith(`${f}/`));
    return <div key={f || "/"} className={`libdir ${f === at ? "on" : ""} ${over === f ? "over" : ""}`} style={{ paddingLeft: 6 + depth * 13 }} title={f || undefined} draggable={!!f}
      onClick={() => setAt(f)} onDoubleClick={() => kids && setShut({ ...shut, [f]: !shut[f] })} onContextMenu={(e) => { e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY, items: folderMenu(f), title: f ? name(f) : t("ps.lib") }); }}
      onDragStart={(e) => { e.dataTransfer.setData(FOLDER, f); e.dataTransfer.effectAllowed = "copyMove"; }} onDragOver={(e) => { if ([IDS, FOLDER, "Files"].some((x) => e.dataTransfer.types.includes(x))) { e.preventDefault(); e.stopPropagation(); if (over !== f) setOver(f); } }} onDragLeave={() => setOver((x) => (x === f ? null : x))} onDrop={(e) => drop(e, f)}>
      <i onClick={(e) => { if (kids) { e.stopPropagation(); setShut({ ...shut, [f]: !shut[f] }); } }}>{kids ? (shut[f] ? "▸" : "▾") : ""}</i><span>{f ? name(f) : t("ps.lib")}</span><small>{counts[f] || ""}</small></div>;
  };
  const open = list.filter((f) => !f.split("/").slice(0, -1).some((_, i, a) => shut[a.slice(0, i + 1).join("/")]));
  const pull = (e: React.PointerEvent) => {
    const el = e.currentTarget, y = e.clientY - (el.previousElementSibling as HTMLElement).offsetHeight;          // until it is pulled once it is as high as it needs to be
    el.setPointerCapture(e.pointerId);
    const go = (m: Event) => setHigh(Math.max(52, Math.min(innerHeight * .6, (m as PointerEvent).clientY - y))), end = () => { el.removeEventListener("pointermove", go); el.removeEventListener("pointerup", end); };
    el.addEventListener("pointermove", go); el.addEventListener("pointerup", end);
  };
  return <>
    <div className="fold-head"><button className="ghost tiny" onClick={() => setFolded(!folded)}>{folded ? "▸" : "▾"} {folded && at ? at : t("lib3.folders")}</button><span className="grow" /><button className="ghost tiny" title={t("lib3.new")} onClick={() => tools.ask(t("lib3.new"), "", (v) => tools.make(at ? `${at}/${v}` : v))}>＋ {t("lib3.new")}</button></div>
    {!folded && <><div className="folds" style={high ? { height: high } : { maxHeight: 190 }}>{["", ...open].map(row)}</div><div className="fold-split" onPointerDown={pull} /></>}
    <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} /><button className="ghost tiny" title={t("left.import")} onClick={() => onImport(at)}>＋</button></div>
    <div className="bins">{KINDS.map((k) => <button key={k} className={k === kind ? "on" : ""} onClick={() => setKind(k)}>{t(k ? `lib3.k.${k}` : "left.all")}</button>)}</div>
    <label className="chk fold-deep"><input type="checkbox" checked={deep} onChange={(e) => setDeep(e.target.checked)} /> {t("lib3.deep")}</label>
    <div className="pbody grid">
      {!shown.length && <div className="hint" style={{ gridColumn: "1 / -1" }}>{t(words || kind ? "lib3.noneFound" : "lib3.none")}</div>}
      {shown.map((a) => <div key={a.id} className={`tile ${picked.includes(a.id) ? "picked" : ""}`} title={a.name} draggable onDragStart={(e) => { setDrag(e, a); e.dataTransfer.setData(IDS, JSON.stringify(many(a))); }} onClick={(e) => click(e, a)}
        onContextMenu={(e) => { e.preventDefault(); openMenu({ x: e.clientX, y: e.clientY, items: menuOf(a), title: many(a).length > 1 ? t("lib3.picked", { n: many(a).length }) : a.name }); }}>
        <Look core={core} project={project} file={a.file} corner /><span>{a.name}</span></div>)}
    </div>
    <div className="hint pad">{t("left.dropHint")}</div>
  </>;
}
