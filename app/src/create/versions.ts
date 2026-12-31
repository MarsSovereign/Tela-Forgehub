// The versions of a film as a tree: a column per shot, a card per version, a line from what it was made after. Plain functions, but for the last.
import { useMemo } from "react";
import type { Job } from "../lib/api";
import type { Project, Route, Shot, Take } from "./model";
import { besideOf, currentTake, spanOf } from "./story";

/** A version that is still to come: in the queue, what the form would make next, or a place on this line where nothing is yet. */
export interface Coming { id: string; shot: string; kind: "job" | "next" | "todo"; parent: string }
export interface Leaf { id: string; shot: string; take: Take | null; coming: Coming | null; col: number; row: number; parent: string; on: boolean; lost: boolean; kids: number; hidden: number }
export type Kind = "joined" | "cut" | "lands" | "old" | "next" | "nextCut";
export interface Twig { from: string; to: string; kind: Kind; on: boolean; at?: number }                       // at: the second it leaves the one before, if that is not its end
export interface Grown { leaves: Leaf[]; twigs: Twig[]; rows: number; line: string[] }

const named = (k: Take, id: string) => !!id && (k.id === id || k.like === id);
export const srcOf = (k: Take, dir: "prev" | "next") => k.srcs?.find((x) => x.dir === dir);

/** The version a version was made after. One that only cuts knows it since versions keep that; for older ones it is the newest there was. */
export function parentOf(project: Project, route: Route, shot: Shot, k: Take): { take: Take | null; lost: boolean } {
  const c = route.ids.indexOf(shot.id), seen = (id: string) => route.ids.indexOf(id) >= 0 && route.ids.indexOf(id) < c;
  const src = srcOf(k, "prev");
  if (src && seen(src.shot)) {
    const all = project.shots[src.shot]?.takes ?? [], now = currentTake(project.shots[src.shot]);
    const hit = now && named(now, src.take) ? now : all.find((x) => x.id === src.take) ?? all.find((x) => x.like === src.take);
    return { take: hit ?? null, lost: !hit };
  }
  if (src) return { take: null, lost: true };
  const after = k.after && seen(k.after.shot) ? project.shots[k.after.shot]?.takes.find((x) => named(x, k.after!.take)) : undefined;
  if (after) return { take: after, lost: false };
  for (let i = c - 1; i >= 0; i--) {
    const old = (project.shots[route.ids[i]]?.takes ?? []).filter((x) => x.created <= k.created);
    if (old.length) return { take: old[old.length - 1], lost: false };
  }
  return { take: null, lost: false };
}

/** Whether the version shown goes on from the one shown before it. */
export function seamOf(a: Take, aShot: string, b: Take, bShot: string): "joined" | "cut" | "old" {
  const head = b.srcs?.find((x) => x.dir === "prev" && x.shot === aShot), tail = a.srcs?.find((x) => x.dir === "next" && x.shot === bShot);
  const split = !!b.from && (b.from === a.id || b.from === a.from) && spanOf(a)[1] === spanOf(b)[0];                  // one video cut in two
  if (split || (head && named(a, head.take) && head.at === spanOf(a)[1]) || (tail && named(b, tail.take) && tail.at === spanOf(b)[0])) return "joined";
  if (b.loose?.includes(a.like || a.id)) return "cut";
  return head || tail ? "old" : "cut";
}

export function growTree(project: Project, route: Route, x: { coming?: Coming[]; folded?: Set<string>; only?: boolean } = {}): Grown {
  const shots = route.ids.map((id) => project.shots[id]).filter(Boolean), col = new Map(route.ids.map((id, i) => [id, i]));
  const line = shots.flatMap((s) => { const k = currentTake(s); return k ? [k.id] : []; }), shown = new Set(line);
  const all = new Map<string, Leaf>();
  for (const s of shots) for (const k of s.takes) {
    const p = parentOf(project, route, s, k);
    all.set(k.id, { id: k.id, shot: s.id, take: k, coming: null, col: col.get(s.id)!, row: 0, parent: p.take?.id ?? "", on: shown.has(k.id), lost: p.lost, kids: 0, hidden: 0 });
  }
  for (const c of x.coming ?? []) all.set(c.id, { id: c.id, shot: c.shot, take: null, coming: c, col: col.get(c.shot) ?? route.ids.length, row: 0, parent: "", on: c.kind !== "job", lost: false, kids: 0, hidden: 0 });
  for (const c of x.coming ?? []) if (all.has(c.parent)) all.get(c.id)!.parent = c.parent;
  if (x.only) for (const [id, l] of [...all]) if (!l.on && l.coming?.kind !== "job") all.delete(id);
  const kids = new Map<string, Leaf[]>(), roots: Leaf[] = [];
  const when = (l: Leaf) => (l.coming ? (l.coming.kind === "job" ? 1e12 : 2e12) : l.take!.created);
  for (const l of all.values()) { const p = all.get(l.parent); if (p && p !== l && p.col < l.col) kids.set(p.id, [...(kids.get(p.id) ?? []), l]); else { l.parent = ""; roots.push(l); } }
  const under = (l: Leaf): number => (kids.get(l.id) ?? []).reduce((n, k) => n + 1 + under(k), 0);
  const leaves: Leaf[] = [];
  const place = (l: Leaf, row: number): number => {
    const mine = (kids.get(l.id) ?? []).sort((a, b) => when(a) - when(b));
    l.row = row; l.kids = mine.length;
    leaves.push(l);
    if (x.folded?.has(l.id) && mine.length) {                                                          // what is on show stays in sight
      const stay = mine.filter((k) => k.on);
      l.hidden = mine.filter((k) => !k.on).reduce((n, k) => n + 1 + under(k), 0);
      return Math.max(row + 1, stay.reduce((at, k) => place(k, at), row));
    }
    return Math.max(row + 1, mine.reduce((at, k) => place(k, at), row));
  };
  const rows = roots.sort((a, b) => a.col - b.col || when(a) - when(b)).reduce((at, l) => place(l, at), 0);

  const there = new Map(leaves.map((l) => [l.id, l])), twigs: Twig[] = [];
  const next = new Set(line.slice(1).map((id, i) => `${line[i]}>${id}`));
  for (const l of leaves) {
    const p = there.get(l.parent);
    if (!p) continue;
    if (l.coming) { twigs.push({ from: p.id, to: l.id, kind: "nextCut", on: l.coming.kind !== "job" }); continue; }
    const src = srcOf(l.take!, "prev"), on = next.has(`${p.id}>${l.id}`), kind = on ? seamOf(p.take!, p.shot, l.take!, l.shot) : src ? "joined" : "cut";
    const end = p.take ? spanOf({ ...p.take, trim: null })[1] : 0;
    twigs.push({ from: p.id, to: l.id, kind, on, ...(src && p.take && src.at < end && src.at < spanOf(p.take)[1] ? { at: src.at / 24 } : {}) });
  }
  for (const l of leaves) for (const s of l.take?.srcs ?? []) if (s.dir === "next") {
    const list = project.shots[s.shot]?.takes ?? [], to = list.find((k) => shown.has(k.id) && named(k, s.take)) ?? list.find((k) => named(k, s.take));
    if (to && there.has(to.id)) twigs.push({ from: l.id, to: to.id, kind: "lands", on: next.has(`${l.id}>${to.id}`) });
  }
  // the line itself, where no link of its own shows it
  for (let i = 1; i < line.length; i++) {
    const a = there.get(line[i - 1]), b = there.get(line[i]);
    if (a && b && !twigs.some((w) => w.from === a.id && w.to === b.id)) twigs.push({ from: a.id, to: b.id, kind: seamOf(a.take!, a.shot, b.take!, b.shot), on: true });
  }
  return { leaves, twigs, rows: Math.max(1, rows), line };
}

/** What is still to come on the line on show: jobs, the next version of the selected shot, and places without one. */
export function comingOf(project: Project, route: Route, jobs: { id: string; shot: string; after: string }[], sel: string | null): Coming[] {
  const states = project.states?.[route.id] ?? {}, out: Coming[] = [];
  for (const j of jobs) if (route.ids.includes(j.shot)) out.push({ id: `job:${j.id}`, shot: j.shot, kind: "job", parent: j.after });
  let before = "";
  route.ids.forEach((id, i) => {
    const s = project.shots[id], k = currentTake(s);
    if (!s) return;
    if (id === sel && !s.clip) out.push({ id: `next:${id}`, shot: id, kind: "next", parent: before });
    else if (!k && states[id] !== "skip") out.push({ id: `todo:${id}`, shot: id, kind: "todo", parent: before });
    if (k) before = k.id;
    else if (states[id] !== "skip" && besideOf(project, route, i, 0) === i) before = id === sel ? `next:${id}` : `todo:${id}`;
  });
  return out;
}

/** The renders under way, each with the version it goes on from. */
export function useTreeJobs(jobs: Job[], project: Project | null, route?: Route): { id: string; shot: string; after: string; label: string; progress: number; running: boolean }[] {
  const mine = jobs.filter((j) => (j.status === "queued" || j.status === "running") && j.meta?.project === project?.id && route?.ids.includes(j.meta?.shot ?? ""));
  const key = mine.map((j) => `${j.id}:${j.status}:${Math.round(j.progress * 50)}`).join();
  return useMemo(() => mine.map((j) => {
    const a = j.meta?.after, s = a && project?.shots[a.shot];
    const from = a?.take ? s?.takes.find((k) => k.id === currentTake(s)?.id && named(k, a.take)) ?? s?.takes.find((k) => named(k, a.take)) : currentTake(s);
    return { id: j.id, shot: j.meta?.shot ?? "", after: from?.id ?? "", label: j.title.split(" · ").pop() ?? j.title, progress: j.progress, running: j.status === "running" };
  }), [key, project]);                                // eslint-disable-line react-hooks/exhaustive-deps -- the queue reports more often than there is anything new to draw
}
