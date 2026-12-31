// Looking at a file where it lies: a click opens a picture or a video large, or plays a sound on the spot.
import { useEffect, useState, useSyncExternalStore } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { reveal } from "../lib/files";
import { absPath, baseName, fileKind, fileUrl, type Project } from "./model";
import { Menu, Thumb, type MenuItem, type MenuState } from "./ui";

interface Seen { url: string; kind: string; name: string }
let open: (x: Seen | null) => void = () => {}, menu: (x: MenuState | null) => void = () => {};
/** Opens a menu from anywhere, also over a dialog. */
export const popMenu = (x: MenuState) => menu(x);

// ---- one sound at a time ----------------------------------------------------------------------------------
const player = (typeof Audio === "undefined" ? null : new Audio())!, told = new Set<() => void>();
let now = { url: "", on: false, at: 0 };
const tell = () => { now = { url: now.url, on: !player.paused && !player.ended, at: player.duration ? player.currentTime / player.duration : 0 }; told.forEach((f) => f()); };
["play", "pause", "ended", "timeupdate", "error"].forEach((n) => player?.addEventListener(n, tell));
const listen = (f: () => void) => { told.add(f); return () => void told.delete(f); };
export const hush = () => player.pause();
function toggle(url: string) {
  if (now.url !== url) { player.src = url; now = { ...now, url, at: 0 }; } else if (!player.paused) return player.pause();
  else if (player.ended) player.currentTime = 0;
  void player.play().catch(tell);
}

const show = (core: Core, project: Project, file: string) => {
  const url = fileUrl(core, project, file), kind = fileKind(file);
  if (kind === "audio") return toggle(url);
  hush();
  open({ url, kind, name: baseName(file) });
};

/** A file in a box: a magnifier or a play sign says what a click does. `corner`: only the sign takes the click, the rest is for others. */
export function Look({ core, project, file, corner }: { core: Core; project: Project; file: string; corner?: boolean }) {
  const t = useT(), kind = fileKind(file), url = fileUrl(core, project, file), sound = useSyncExternalStore(listen, () => now), mine = kind === "audio" && sound.url === url;
  // A sound does not go on when what it belongs to is gone.
  useEffect(() => () => { if (now.url === url) hush(); }, [url]);
  const go = (e: React.MouseEvent) => { e.stopPropagation(); show(core, project, file); };
  const sign = <span className={`look-sign ${mine && sound.on ? "on" : ""}`} title={corner ? t(kind === "image" ? "look2.large" : "look2.play") : undefined} onClick={corner ? go : undefined}>
    {kind === "image" ? <svg viewBox="0 0 16 16"><circle cx="7" cy="7" r="4.5" /><path d="M10.5 10.5 14 14M5 7h4M7 5v4" /></svg> : mine && sound.on ? <svg viewBox="0 0 16 16"><path className="fill" d="M4 3h3v10H4zM9 3h3v10H9z" /></svg> : <svg viewBox="0 0 16 16"><path className="fill" d="M5 3l8 5-8 5z" /></svg>}</span>;
  return <div className={`look ${corner ? "corner" : ""}`} onClick={corner ? undefined : go}><Thumb core={core} project={project} file={file} />{!(corner && kind === "image") && sign}{mine && (sound.on || sound.at > 0) && <i className="look-at" style={{ width: `${sound.at * 100}%` }} />}</div>;
}

/** What a right click on a file in a box offers. change, clear: where the box lets one. */
export function useFileMenu(core: Core, project: Project) {
  const t = useT();
  return (e: React.MouseEvent, file: string, more: { change?: () => void; clear?: () => void; also?: MenuItem[] }) => {
    e.preventDefault(); e.stopPropagation();
    const kind = file ? fileKind(file) : "";
    popMenu({ x: e.clientX, y: e.clientY, title: file ? baseName(file) : undefined, items: [
      ...(file ? [{ label: t(kind === "image" ? "look2.large" : "look2.play"), on: () => show(core, project, file) }] : []),
      ...(more.change ? [{ label: t(file ? "look2.change" : "look2.choose"), on: more.change }] : []), ...(more.also ?? []),
      ...(file ? [{ label: t("act.reveal2"), on: () => void reveal(absPath(project, file).replace(/\//g, "\\")).catch(() => {}) }] : []),
      ...(file && more.clear ? ["-" as const, { label: t("look2.clear"), help: t("look2.clear.h"), danger: true, on: more.clear }] : [])] });
  };
}

/** Where `show` and `popMenu` appear; once, last in the program. */
export function Previews() {
  const t = useT(), [seen, setSeen] = useState<Seen | null>(null), [state, setState] = useState<MenuState | null>(null);
  useEffect(() => { open = setSeen; menu = setState; return () => { open = menu = () => {}; }; }, []);
  useEffect(() => {
    if (!seen) return;
    // Its own while it is open: Escape closes this and not the dialog below, and no shortcut reaches the workspace.
    const key = (e: KeyboardEvent) => { e.stopImmediatePropagation(); if (e.key === "Escape") setSeen(null); };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [seen]);
  return <>
    {seen && <div className="modal-back peek" onMouseDown={(e) => e.target === e.currentTarget && setSeen(null)}>
      <figure>{seen.kind === "image" ? <img src={seen.url} alt="" title={t("look2.close")} onClick={() => setSeen(null)} /> : <video src={seen.url} controls autoPlay />}<figcaption><span>{seen.name}</span><button className="ghost tiny" onClick={() => setSeen(null)}>✕</button></figcaption></figure></div>}
    {state && <Menu state={state} onClose={() => setState(null)} />}</>;
}

/** The window is a program, not a web page: no browser menu but where text is typed or marked, and none of its keys. */
export function likeAProgram(): () => void {
  const menuOff = (e: MouseEvent) => { if (!(e.target as Element | null)?.closest?.("input, textarea, [contenteditable]") && !getSelection()?.toString()) e.preventDefault(); };
  const keyOff = (e: KeyboardEvent) => { const k = e.key.toLowerCase(); if (["f3", "f5", "f7"].includes(k) || ((e.ctrlKey || e.metaKey) && !e.altKey && ["r", "p", "f", "g", "j", "u", "s"].includes(k))) e.preventDefault(); };
  document.addEventListener("contextmenu", menuOff);
  if (!import.meta.env.DEV) window.addEventListener("keydown", keyOff);
  return () => { document.removeEventListener("contextmenu", menuOff); window.removeEventListener("keydown", keyOff); };
}
