// What can be taken out of a video, and which stretches of it: no React here.
import type { Params } from "./model";

export const GROUPS = {
  motion: ["grey", "depth1", "pose"], face: ["face"], space: ["depth", "edges", "gray"], thing: ["cut"], shots: ["cuts", "camera"], still: ["frame"], sound: ["sound", "voice", "words", "score"],
} as const;
export type Group = keyof typeof GROUPS;
export type Take = (typeof GROUPS)[Group][number];
export const TAKES = Object.values(GROUPS).flat() as Take[];
/** The models each one asks for, as /api/face calls them; "face": the reading of faces. */
export const NEEDS: Partial<Record<Take, string[]>> = { grey: ["people", "body"], depth1: ["people", "depth"], pose: ["people", "pose"], face: ["face"], depth: ["depth"], cut: ["people"] };
/** These go by somebody or something in the picture. */
export const FOLLOWS: Take[] = ["grey", "depth1", "pose", "face", "cut"];
/** What a single picture can give. */
export const STILLS: Take[] = ["grey", "depth1", "pose", "depth", "edges", "gray", "cut"];
export const gives = (kind: string): Take[] => (kind === "image" ? STILLS : kind === "audio" ? SOUNDS : TAKES);
export const SOUNDS: Take[] = ["sound", "voice", "words", "score"];

export interface Part { from: number; to: number }
/** The stretches: all that is chosen, or it divided at its cuts or by the clock. A rest of under a second goes with the one before. */
export function partsOf(p: Params, length: number, by: string = String(p.split || "off")): Part[] {
  const a = Math.max(0, Number(p.from) || 0), b = Math.min(length, p.to == null ? length : Number(p.to));
  if (!(b > a)) return [];
  const step = Math.max(1, Number(p.split_sec) || 5), at: number[] = [];
  if (by === "fixed") for (let x = a + step; x < b - 1; x += step) at.push(x);
  if (by === "cuts") at.push(...((p.cuts ?? []) as number[]).filter((x) => x > a + .2 && x < b - .2));
  const edges = [a, ...at, b].map((x) => Number(x.toFixed(3)));
  return edges.slice(1).map((to, i) => ({ from: edges[i], to }));
}
/** The moments of a stretch that are kept as pictures. */
export const momentOf = (part: Part, which: string, at: number): number => (which === "last" ? Math.max(part.from, part.to - 1 / 24) : which === "at" ? at : part.from);
