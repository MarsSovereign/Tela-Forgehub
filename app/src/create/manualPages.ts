// Which page of the manual goes with what is open. After #: the chapter, counted, so that it holds in every language.
export interface Where { space: string; tab: string; lower: string; kind: string; empty: boolean }

const SPACES: Record<string, string> = { floor: "stage", image: "pictures", sound: "sound", film: "whole-film#4", up: "finishing#4", take: "edit-video#5", sheet: "characters#4" };

export function pageFor(w: Where): string {
  if (SPACES[w.space]) return SPACES[w.space];
  if (w.empty) return "first-clip";
  if (w.tab === "cut") return "finishing";
  if (w.tab === "seam" || w.tab === "takes" || w.lower === "tree") return "joining";
  if (w.tab === "project") return "projects";
  return w.kind === "swap" ? "edit-video#2" : w.kind === "edit" ? "edit-video#3" : w.kind === "dub" ? "edit-video#6" : "shot";
}
