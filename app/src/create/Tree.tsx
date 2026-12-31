import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core } from "../lib/api";
import { fileUrl, type CardState, type Project, type Route, type Shot, type Take } from "./model";
import { stageName } from "./Left";
import { currentTake, FPS, spanOf } from "./story";
import { VideoStill, type MenuItem, type MenuState } from "./ui";
import { comingOf, growTree, type Leaf } from "./versions";

// 故事板树谱: a column per shot, a card per version, lines from what each was really made after. How it is used follows
// ComfyUI-MiniMaxH3-PrefixStream (MIT); this is our own code.
const W = 156, H = 122, GX = 56, GY = 14, PAD = 26, TOP = 40, MID = 44;

export interface Pick { shot: string; take: string }
export type Link = "cut" | "bridge" | "redo";
export interface TreeJob { id: string; shot: string; after: string; label: string; progress: number; running: boolean }
export interface TreeApi {
  core: Core; project: Project; route: Route; routes: Route[]; sel: string | null; big: boolean; full: boolean; jobs: TreeJob[];
  setRoute: (rid: string) => void; onSelect: (shot: string) => void; onPick: (p: Pick) => void; onOpen: (p: Pick) => void; onStar: (take: string, on: boolean) => void;
  onAdd: () => void; onRegen: (s: Shot, k: Take) => void; onCut: (s: Shot, k: Take, at: number) => void; onLink: (a: Pick, b: Pick, how: Link) => void; onLoop: () => void; onRename: (s: Shot) => void;
  onRender: (s: Shot, final: boolean) => void; setJoin: (shot: string, j: { head?: number; tail?: number }) => void; onLook: (s: Shot, k: Take, at: number) => void;
  openMenu: (m: MenuState) => void; takeMenu: (s: Shot, k: Take) => MenuItem[]; shotMenu: (s: Shot) => MenuItem[]; gapMenu: (i: number) => MenuItem[]; say: (m: string) => void;
  setBig: (v: boolean) => void; setFull: (v: boolean) => void;
}

export function StoryTree(p: TreeApi) {
  const t = useT();
  const { project, route } = p;
  const [folded, setFolded] = useState<Set<string>>(new Set());
  const [only, setOnly] = useState(false);
  const [stars, setStars] = useState(false);
  const [q, setQ] = useState("");
  const [view, setView] = useState({ k: 0.9, x: 0, y: 0 });
  const [over, setOver] = useState("");                                      // the card under the pointer: the way to it lights up
  const [wire, setWire] = useState<{ from: Leaf; x: number; y: number; to: string } | null>(null);
  const [cut, setCut] = useState<{ take: string; at: number } | null>(null);      // where the next shot would leave this version
  const [still, setStill] = useState<{ take: string; at: number } | null>(null);  // the frame its card shows meanwhile
  const [size, setSize] = useState({ w: 0, h: 0 });
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);

  const coming = useMemo(() => comingOf(project, route, p.jobs, p.sel), [project, route, p.jobs, p.sel]);
  const grown = useMemo(() => growTree(project, route, { coming, folded, only }), [project, route, coming, folded, only]);
  const by = useMemo(() => new Map(grown.leaves.map((l) => [l.id, l])), [grown]);
  const states = project.states?.[route.id] ?? {};
  const pos = (l: { col: number; row: number }) => ({ x: PAD + l.col * (W + GX), y: PAD + TOP + l.row * (H + GY) });
  const lastOn = [...grown.leaves].filter((l) => l.on).sort((a, b) => b.col - a.col)[0];
  const end = { col: route.ids.length, row: lastOn?.row ?? 0 };
  const wide = PAD * 2 + (route.ids.length + 1) * (W + GX), high = PAD * 2 + TOP + grown.rows * (H + GY);

  const clampK = (k: number) => Math.max(0.2, Math.min(2.5, k));
  const target = p.sel ? currentTake(project.shots[p.sel])?.id ?? `next:${p.sel}` : "";
  const fit = (line = false, least = 0.3) => {
    const el = box.current;
    if (!el?.clientWidth) return;
    const ls = line ? grown.leaves.filter((l) => l.on) : grown.leaves, rows = ls.map((l) => l.row);
    const y0 = line && rows.length ? pos({ col: 0, row: Math.min(...rows) }).y - TOP : 0, h = line && rows.length ? (Math.max(...rows) - Math.min(...rows) + 1) * (H + GY) + TOP + PAD : high;
    const k = Math.max(least, Math.min(1.15, el.clientWidth / wide, el.clientHeight / h)), l = by.get(target) ?? lastOn;
    // too much for the window: the card in use is what has to be seen
    const see = (at: number, len: number, room: number, all: number) => (all * k <= room ? (room - all * k) / 2 : Math.min(0, Math.max(room - all * k, room / 2 - (at + len / 2) * k)));
    setView({ k, x: see(l ? pos(l).x : 0, W, el.clientWidth, wide), y: line ? Math.max(0, (el.clientHeight - h * k) / 2) - y0 * k : see(l ? pos(l).y : 0, H, el.clientHeight, high) });
  };
  const fitRef = useRef(fit);
  fitRef.current = fit;
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => { setSize({ w: el.clientWidth, h: el.clientHeight }); fitRef.current(false, 0.72); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => { fitRef.current(false, 0.72); }, [only, route.id, route.ids.length]);
  // whatever is picked comes into sight, without moving what is there already
  useEffect(() => {
    const el = box.current, l = by.get(target);
    if (!el || !l) return;
    setView((v) => {
      const a = pos(l), x = a.x * v.k + v.x, y = a.y * v.k + v.y, w = W * v.k, h = H * v.k;
      const dx = x < 8 ? 8 - x : x + w > el.clientWidth - 8 ? el.clientWidth - 8 - x - w : 0, dy = y < 8 ? 8 - y : y + h > el.clientHeight - 8 ? el.clientHeight - 8 - y - h : 0;
      return dx || dy ? { ...v, x: v.x + dx, y: v.y + dy } : v;
    });
  }, [target, grown.leaves.length]);                 // eslint-disable-line react-hooks/exhaustive-deps
  const zoom = (f: number, mx: number, my: number) => setView((v) => { const k = clampK(v.k * f); return { k, x: mx - ((mx - v.x) * k) / v.k, y: my - ((my - v.y) * k) / v.k }; });
  const mid = () => [box.current!.clientWidth / 2, box.current!.clientHeight / 2] as const;
  const world = (e: { clientX: number; clientY: number }) => { const r = box.current!.getBoundingClientRect(); return { x: (e.clientX - r.left - view.x) / view.k, y: (e.clientY - r.top - view.y) / view.k }; };

  const words = q.trim().toLowerCase();
  const match = (s: Shot, k: Take) => (!stars || project.stars.includes(k.id)) && (!words || `${s.name} ${k.snap?.params?.prompt ?? k.params?.prompt ?? ""}`.toLowerCase().includes(words));
  const way = new Set<string>();
  for (let l = by.get(over); l && !way.has(l.id); l = by.get(l.parent)) way.add(l.id);

  const choose = (l: Leaf) => {
    if (!l.take) return p.onSelect(l.shot);
    setCut(null);
    if (l.on) p.onSelect(l.shot); else p.onPick({ shot: l.shot, take: l.take.id });
  };
  const fold = (l: Leaf) => setFolded((f) => { const n = new Set(f); if (!n.delete(l.id)) n.add(l.id); return n; });

  // ---- from one card to another ----------------------------------------------------------------------------
  const under = (e: PointerEvent) => (document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-leaf]") as HTMLElement | null)?.dataset.leaf ?? "";
  const pull = (e: React.PointerEvent, from: Leaf) => {
    e.preventDefault(); e.stopPropagation();
    const at = world(e);
    setWire({ from, ...at, to: "" });
    const mv = (ev: PointerEvent) => { const id = under(ev); setWire({ from, ...world(ev), to: id !== from.id ? id : "" }); };
    const stop = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); window.removeEventListener("keydown", esc, true); setWire(null); };
    const esc = (ev: KeyboardEvent) => { if (ev.key === "Escape") { ev.stopPropagation(); stop(); } };
    const up = (ev: PointerEvent) => { stop(); const to = by.get(under(ev)); if (to && to.id !== from.id) drop(from, to, ev); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); window.addEventListener("keydown", esc, true);
  };
  const drop = (a: Leaf, b: Leaf, e: PointerEvent) => {
    const x = project.shots[a.shot], y = project.shots[b.shot], n = (s: Shot, l: Leaf) => (l.take ? `${s.name} #${l.take.no}` : s.name);
    const open = (items: MenuItem[]) => p.openMenu({ x: e.clientX, y: e.clientY, title: `${n(x, a)} → ${n(y, b)}`, items });
    if (a.col === b.col) return p.say(t("tree.sameShot"));
    if (a.coming?.kind === "next" && b.take && b.col > a.col) {                           // what is made next is to land on it
      p.setJoin(a.shot, { tail: 22 });
      return b.on ? undefined : p.onPick({ shot: b.shot, take: b.take.id });
    }
    if (a.col > b.col) return a.col === route.ids.length - 1 && b.col === 0 && !route.loop ? open([{ label: t("route.loop"), help: t("route.loop.h"), on: p.onLoop }]) : p.say(t("tree.backwards"));
    if (!a.take || !b.take) return b.coming && a.take ? (a.on ? undefined : p.onPick({ shot: a.shot, take: a.take.id }), p.onSelect(b.shot)) : p.say(t("tree.noVersion"));
    const pa = { shot: a.shot, take: a.take.id }, pb = { shot: b.shot, take: b.take.id }, left = b.col - a.col > 1 ? t("tree.link.left", { n: b.col - a.col - 1 }) : "";
    open([{ label: t("tree.link.cut"), help: `${t("tree.link.cut.h")}${left}`, on: () => p.onLink(pa, pb, "cut") },
      { label: t("tree.link.redo", { n: y.name }), help: `${t("tree.link.redo.h")}${left}`, disabled: y.clip ? t("tree.link.clip") : undefined, on: () => p.onLink(pa, pb, "redo") },
      { label: t("tree.link.bridge"), help: `${t("tree.link.bridge.h")}${left}`, on: () => p.onLink(pa, pb, "bridge") }]);
  };

  // ---- keys: the arrows walk the tree -------------------------------------------------------------------------
  const keys = (e: React.KeyboardEvent) => {
    if ((e.target as HTMLElement).closest("input, textarea")) return;
    const now = by.get(target);
    const go = (l?: Leaf) => { if (l) choose(l); };
    const kids = () => grown.leaves.filter((l) => l.parent === now?.id && l.coming?.kind !== "job");
    const col = () => grown.leaves.filter((l) => l.col === now?.col && l.take).sort((a, b) => a.row - b.row);
    const at = now ? col().findIndex((l) => l.id === now.id) : -1;
    const act: Record<string, () => void> = {
      ArrowLeft: () => go(by.get(now?.parent ?? "")), ArrowRight: () => go(kids().find((l) => l.on) ?? kids()[0]), ArrowUp: () => go(col()[at < 0 ? col().length - 1 : at - 1]), ArrowDown: () => go(col()[at + 1]),
      Enter: () => now?.take && p.onOpen({ shot: now.shot, take: now.take.id }), " ": () => now?.take && p.onOpen({ shot: now.shot, take: now.take.id }), F2: () => p.sel && p.onRename(project.shots[p.sel]), f: () => fit(true), F: () => fit(true),
    };
    if (!act[e.key] || e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault(); e.stopPropagation(); e.nativeEvent.stopImmediatePropagation();
    act[e.key]();
  };

  // ---- cards -------------------------------------------------------------------------------------------------
  const takeCard = (l: Leaf) => {
    const s = project.shots[l.shot], k = l.take!, [a, b] = spanOf(k), at = pos(l), st = (l.on ? states[s.id] : "ok") as CardState;
    const here = cut?.take === k.id && still?.take === k.id ? still.at : null, text = String(k.snap?.params?.prompt ?? k.params?.prompt ?? "").trim();
    const act = (fn: () => void) => (e: React.MouseEvent) => { e.stopPropagation(); fn(); };
    return (
      <div key={l.id} data-leaf={l.id} className={`vcard ${l.on ? "on" : ""} ${p.sel === s.id && l.on ? "sel" : ""} ${match(s, k) ? "" : "dim"} ${way.has(l.id) ? "way" : ""} ${wire?.to === l.id ? "aim" : ""}`} style={{ left: at.x, top: at.y, width: W, height: H }}
        onPointerDown={(e) => { if (e.button === 0) e.stopPropagation(); box.current?.focus({ preventScroll: true }); }} onPointerEnter={() => setOver(l.id)} onPointerLeave={() => setOver("")}
        onClick={() => choose(l)} onDoubleClick={() => p.onOpen({ shot: s.id, take: k.id })}
        onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); p.openMenu({ x: e.clientX, y: e.clientY, title: `${s.name} · #${k.no}`, items: p.takeMenu(s, k) }); }}>
        <div className="vpic">
          {here !== null && k.kind === "video" ? <img src={`${fileUrl(p.core, project, k.file)}&thumb=1&at=${here.toFixed(2)}`} alt="" draggable={false} /> : k.kind === "audio" ? <div className="tblank">♪</div> : <VideoStill url={fileUrl(p.core, project, k.file)} from={a / FPS} to={b / FPS} />}
          <span className="vno">#{k.no}</span><span className={`vlen ${st === "ok" ? "" : st}`} title={st === "ok" ? undefined : t(`state.${st}` as Key)}>{st === "ok" ? "" : "● "}{k.kind === "video" ? `${((b - a) / FPS).toFixed(1)}s` : stageName(t, k)}</span>
          {here !== null && <span className="vcut">✂ {here.toFixed(1)}s</span>}
          {here === null && k.part && <span className="vcut" title={t("tree.part.h")}>✂ {k.part.toFixed(1)}s</span>}
          {l.lost && <span className="vlost" title={t("tree.lost.h")}>{t("tree.lost")}</span>}
          <div className="vacts" onDoubleClick={(e) => e.stopPropagation()}>
            {!s.clip && <button className="tiny" title={t("tree.regen.h")} onClick={act(() => p.onRegen(s, k))}>{t("tree.regen")}</button>}
            <button className="tiny" title={t("tree.open.h")} onClick={act(() => p.onOpen({ shot: s.id, take: k.id }))}>{t("tree.open")}</button>
            <button className="tiny danger" title={t("act.deleteTake")} onClick={act(() => p.openMenu({ ...menuAt(l), title: `${s.name} · #${k.no}`, items: p.takeMenu(s, k).filter((m) => m !== "-" && m.danger) }))}>✕</button>
          </div>
        </div>
        <div className="vcap"><span className="vtext" title={text}>{text || stageName(t, k)}</span><span className="dim">{stageName(t, k)}</span>
          <button className={`ghost tiny heart ${project.stars.includes(k.id) ? "on" : ""}`} title={t(project.stars.includes(k.id) ? "act.unstar" : "act.star")} onClick={act(() => p.onStar(k.id, !project.stars.includes(k.id)))}>{project.stars.includes(k.id) ? "♥" : "♡"}</button></div>
        {(l.kids > 0) && <button className={`vfold ${l.hidden ? "shut" : ""}`} title={t(l.hidden ? "tree.unfold" : "tree.fold")} onPointerDown={(e) => e.stopPropagation()} onClick={act(() => fold(l))}>{l.hidden ? `+${l.hidden}` : "−"}</button>}
        {k.kind === "video" && <i className="vport" title={t("tree.port")} onPointerDown={(e) => pull(e, l)} onClick={(e) => e.stopPropagation()} />}
      </div>
    );
  };
  const menuAt = (l: Leaf) => { const r = box.current!.getBoundingClientRect(), a = pos(l); return { x: r.left + view.x + (a.x + W) * view.k, y: r.top + view.y + (a.y + 60) * view.k }; };
  const comingCard = (l: Leaf) => {
    const c = l.coming!, s = project.shots[l.shot], at = pos(l), i = route.ids.indexOf(l.shot), style = { left: at.x, top: at.y, width: W, height: H };
    if (c.kind === "job") {
      const j = p.jobs.find((x) => `job:${x.id}` === l.id);
      return <div key={l.id} className="vcard job" style={style}><b>{j?.label}</b><div className="vbar"><i style={{ width: `${Math.round((j?.progress ?? 0) * 100)}%` }} /></div><span className="dim">{j?.progress ? `${Math.round(j.progress * 100)}%` : t(j?.running ? "tree.starting" : "status.queued")}</span></div>;
    }
    if (c.kind === "todo") return (
      <div key={l.id} data-leaf={l.id} className={`vcard todo ${wire?.to === l.id ? "aim" : ""}`} style={style} onPointerDown={(e) => { if (e.button === 0) e.stopPropagation(); }} onClick={() => p.onSelect(l.shot)}
        onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); p.openMenu({ x: e.clientX, y: e.clientY, title: s.name, items: p.shotMenu(s) }); }}>
        <b>{t(s.takes.length ? "tree.todo.line" : "take.none")}</b><span className="dim">{t(s.takes.length ? "tree.todo.other" : "tree.todo.h", { n: s.takes.length })}</span></div>);
    const js = project.joins?.[route.id] ?? [], j = js[i], from = by.get(l.parent), prev = from && project.shots[from.shot], tail = j?.tail_of ?? null, to = tail !== null ? project.shots[route.ids[tail]] : null;
    const land = to ?? project.shots[route.ids.slice(i + 1).find((id) => currentTake(project.shots[id])) ?? ""], landTake = currentTake(land), has = !!currentTake(s);
    const label = (x: Shot, k?: Take | null) => `${x.name}${k ? ` #${k.no}` : ""}`;
    return (
      <div key={l.id} data-leaf={l.id} className="vcard next" style={style} onPointerDown={(e) => { if (e.button === 0) e.stopPropagation(); }}>
        <b>{t(j?.head && to ? "tree.next.both" : has ? "tree.next.more" : "tree.next.first")}</b>
        {prev ? <button className={`vlock ${j?.head ? "on" : ""}`} title={t("tree.next.head.h")} onClick={() => p.setJoin(s.id, { head: j?.head ? 0 : 22 })}>{t(j?.head ? "tree.next.head" : "tree.next.cut", { n: label(prev, from?.take) })}</button> : <span className="dim">{t("tree.next.start")}</span>}
        {land && landTake && <button className={`vlock ${to ? "on" : ""}`} title={t("tree.next.tail.h")} onClick={() => p.setJoin(s.id, { tail: to ? 0 : 22 })}>{t(to ? "tree.next.tail" : "tree.next.open", { n: label(land, landTake) })}</button>}
        <span className="grow" />
        <div className="vgo"><button className="tiny" onClick={() => p.onRender(s, false)}>{t("act.draft")}</button><button className="tiny primary" onClick={() => p.onRender(s, true)}>{t("act.final")}</button></div>
        <i className="vport" title={t("tree.port.next")} onPointerDown={(e) => pull(e, l)} />
      </div>
    );
  };

  // ---- lines -------------------------------------------------------------------------------------------------
  const curve = (x1: number, y1: number, x2: number, y2: number) => { const m = Math.max(18, (x2 - x1) / 2); return `M${x1},${y1} C${x1 + m},${y1} ${x2 - m},${y2} ${x2},${y2}`; };
  const lines = grown.twigs.map((w) => {
    const a = by.get(w.from)!, b = by.get(w.to)!, pa = pos(a), pb = pos(b), next = b.coming && !!project.joins?.[route.id]?.[b.col]?.head;
    const kind = b.coming ? (next ? "next" : "nextCut") : w.kind;
    return { ...w, kind, d: curve(pa.x + W, pa.y + MID, pb.x, pb.y + MID), lit: way.has(w.from) && way.has(w.to), mx: (pa.x + W + pb.x) / 2, my: (pa.y + pb.y) / 2 + MID };
  }).sort((a, b) => Number(a.on) - Number(b.on));
  const nextLeaf = grown.leaves.find((l) => l.coming?.kind === "next"), tailOf = nextLeaf ? project.joins?.[route.id]?.[nextLeaf.col]?.tail_of ?? null : null;
  const landing = tailOf !== null && tailOf > nextLeaf!.col ? by.get(currentTake(project.shots[route.ids[tailOf]])?.id ?? "") : undefined;
  const loopFrom = route.loop ? lastOn : undefined, loopTo = route.loop ? grown.leaves.find((l) => l.on && l.col === 0) : undefined;

  const selShot = p.sel && route.ids.includes(p.sel) ? project.shots[p.sel] : null, selTake = currentTake(selShot);
  const [ca, cb] = selTake?.kind === "video" ? spanOf(selTake) : [0, 0], cutAt = cut && cut.take === selTake?.id ? cut.at : cb / FPS;
  const slow = useRef<ReturnType<typeof setTimeout>>(undefined);
  const slide = (v: number) => { clearTimeout(slow.current); const at = v / FPS; slow.current = setTimeout(() => { setStill({ take: selTake!.id, at }); p.onLook(selShot!, selTake!, at); }, 90); };
  const small = size.w > 0 && (wide * view.k > size.w * 1.15 || high * view.k > size.h * 1.15), mk = small ? Math.min(150 / wide, 90 / high) : 0;
  const jump = (e: React.PointerEvent<HTMLDivElement>) => { const r = e.currentTarget.getBoundingClientRect(), x = (e.clientX - r.left) / mk, y = (e.clientY - r.top) / mk; setView((v) => ({ ...v, x: size.w / 2 - x * v.k, y: size.h / 2 - y * v.k })); };

  return (
    <div className={`tree-pane ${p.full ? "full" : ""}`}>
      <div className="tree-bar">
        {p.routes.length > 1 && p.routes.map((r) => <button key={r.id} className={`route ${r.id === route.id ? "on" : ""}`} onClick={() => p.setRoute(r.id)}>{r.name}</button>)}
        <input className="tsearch" placeholder={t("tree.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        <button className={`ghost tiny ${only ? "on" : ""}`} title={t("tree.only.h")} onClick={() => setOnly(!only)}>{t("tree.only")}</button>
        <button className={`ghost tiny ${stars ? "on" : ""}`} onClick={() => setStars(!stars)}>{stars ? "♥" : "♡"} {t("tree.stars")}</button>
        {folded.size > 0 && <button className="ghost tiny" onClick={() => setFolded(new Set())}>{t("tree.unfoldAll")}</button>}
        <span className="grow" />
        <button className="ghost tiny" title={t("tree.out")} onClick={() => zoom(1 / 1.25, ...mid())}>−</button><button className="ghost tiny" title={t("tree.in")} onClick={() => zoom(1.25, ...mid())}>＋</button>
        <button className="ghost tiny" onClick={() => fit()}>{t("tree.fitAll")}</button><button className="ghost tiny" title="F" onClick={() => fit(true)}>{t("tree.fitLine")}</button>
        <span className="vsep" />
        {!p.full && <button className={`ghost tiny ${p.big ? "on" : ""}`} title={t("tree.bigHelp")} onClick={() => p.setBig(!p.big)}>⤢ {t(p.big ? "tree.small" : "tree.big")}</button>}
        <button className={`ghost tiny ${p.full ? "on" : ""}`} title={t("tree.fullHelp")} onClick={() => p.setFull(!p.full)}>⛶ {t(p.full ? "tree.unfull" : "tree.full")}</button>
      </div>
      <div className="tree-canvas" ref={box} tabIndex={0} onKeyDown={keys} onWheel={(e) => { const b = box.current!.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - b.left, e.clientY - b.top); }}
        onPointerDown={(e) => { if ((e.target as HTMLElement).closest("button, .vmini") || e.button === 2) return; drag.current = { x: e.clientX - view.x, y: e.clientY - view.y, moved: false }; e.currentTarget.setPointerCapture(e.pointerId); }}
        onPointerMove={(e) => { const d = drag.current; if (d) setView((v) => ({ ...v, x: e.clientX - d.x, y: e.clientY - d.y })); }} onPointerUp={() => { drag.current = null; }}>
        <div className="tree-world" style={{ transform: `translate(${view.x}px,${view.y}px) scale(${view.k})`, width: wide, height: high }}>
          {route.ids.map((id, i) => { const s = project.shots[id], x = PAD + i * (W + GX); return s && (
            <div key={id}>
              <button className={`vhead ${id === p.sel ? "on" : ""} ${states[id] === "skip" ? "skip" : ""}`} style={{ left: x, width: W, top: PAD - 6 }} title={t("tree.head.h")} onClick={() => p.onSelect(id)} onDoubleClick={() => p.onRename(s)}
                onContextMenu={(e) => { e.preventDefault(); e.stopPropagation(); p.openMenu({ x: e.clientX, y: e.clientY, title: s.name, items: p.shotMenu(s) }); }}><b>{s.name}</b><span className="dim">{t(states[id] === "skip" ? "tree.skipped" : "take.count", { n: s.takes.length })}</span></button>
              {i > 0 && <button className="vgap" style={{ left: x - GX / 2 - 9, top: PAD - 1 }} title={t("tree.gap")} onClick={(e) => p.openMenu({ x: e.clientX, y: e.clientY, title: t("tree.gap"), items: p.gapMenu(i) })}>＋</button>}
            </div>); })}
          <svg className="vlines" width={wide} height={high}>
            {lines.map((l) => <g key={`${l.from}>${l.to}${l.kind}`} className={`${l.kind} ${l.on ? "on" : ""} ${l.lit ? "lit" : ""}`}><path d={l.d}><title>{t(`tree.line.${l.kind}` as Key)}</title></path>
              {(l.kind === "cut" || l.kind === "old" || l.at) && <text x={l.mx} y={l.my + 3}>{l.at ? `✂ ${l.at.toFixed(1)}s` : l.kind === "cut" ? "✂" : "!"}</text>}</g>)}
            {nextLeaf && landing && <g className="next on"><path d={curve(pos(nextLeaf).x + W, pos(nextLeaf).y + MID, pos(landing).x, pos(landing).y + MID)} /></g>}
            {loopFrom && loopTo && loopFrom !== loopTo && <g className="lands on"><path d={`M${pos(loopFrom).x + W},${pos(loopFrom).y + MID} C${pos(loopFrom).x + W + 34},${pos(loopFrom).y + MID} ${pos(loopFrom).x + W + 34},${high - 12} ${pos(loopFrom).x + W},${high - 12} L${PAD},${high - 12} C4,${high - 12} 4,${pos(loopTo).y + MID} ${PAD},${pos(loopTo).y + MID}`}><title>{t("route.loop")}</title></path></g>}
            {wire && <g className="wire"><path d={curve(pos(wire.from).x + W, pos(wire.from).y + MID, wire.x, wire.y)} /></g>}
          </svg>
          {grown.leaves.map((l) => (l.take ? takeCard(l) : comingCard(l)))}
          <button className="vend" style={{ left: pos(end).x, top: pos(end).y + 22, width: W }} onPointerDown={(e) => e.stopPropagation()} onClick={p.onAdd}>＋ {t(route.ids.length ? "tree.next" : "left.newShot")}</button>
        </div>
        {small && <div className="vmini" style={{ width: wide * mk, height: high * mk }} onPointerDown={(e) => { e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); jump(e); }} onPointerMove={(e) => { if (e.buttons) jump(e); }}>
          {grown.leaves.map((l) => { const a = pos(l); return <i key={l.id} className={l.on ? "on" : ""} style={{ left: a.x * mk, top: a.y * mk, width: W * mk, height: H * mk }} />; })}
          <b style={{ left: (-view.x / view.k) * mk, top: (-view.y / view.k) * mk, width: (size.w / view.k) * mk, height: (size.h / view.k) * mk }} /></div>}
        {!selShot && <div className="tree-hint">{t("tree.hint")}</div>}
      </div>
      {selShot && <div className="tree-strip"><b>{selShot.name}</b><span className="dim">{selTake ? `#${selTake.no} ${stageName(t, selTake)} · ${selTake.size}` : t(states[selShot.id] === "skip" ? "tree.skipped" : selShot.takes.length ? "tree.todo.line" : "take.none")}</span>
        {selTake?.kind === "video" && cb - ca > 24 && <><span className="vsep" /><span>{t("tree.from")}</span>
          <input type="range" min={ca + 22} max={cb} step={1} value={Math.round(cutAt * FPS)} onChange={(e) => { setCut({ take: selTake.id, at: Number(e.target.value) / FPS }); slide(Number(e.target.value)); }} />
          <span className="mono">{cutAt * FPS >= cb - .5 ? t("tree.from.end") : t("tree.from.at", { s: cutAt.toFixed(1), d: (cb / FPS - cutAt).toFixed(1) })}</span>
          {cutAt * FPS < cb - .5 && <><button className="tiny primary" title={t("tree.from.go.h")} onClick={() => { p.onCut(selShot, selTake, cutAt); setCut(null); }}>{t("tree.from.go")}</button><button className="tiny" onClick={() => setCut(null)}>{t("tree.from.back")}</button></>}</>}
        <span className="grow" />
        <button className="tiny" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); p.openMenu({ x: r.left, y: r.top - 8, title: selShot.name, items: selTake ? p.takeMenu(selShot, selTake) : p.shotMenu(selShot) }); }}>{t("tree.more")} ▾</button></div>}
    </div>
  );
}
