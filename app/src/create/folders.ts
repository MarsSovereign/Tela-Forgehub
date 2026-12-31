// Which folder a piece of material is in, and what a folder holds.
import type { Asset } from "./model";

/** folders: all of the library, the empty ones too. made: where things are shown that the program made before they went into the library. */
export interface LibInfo { folders: string[]; made: Record<string, string> }
export const folderOf = (a: Asset, info: LibInfo) => (a.file.startsWith("media/") ? a.file.slice(6).split("/").slice(0, -1).join("/") : info.made[a.id] ?? "");
/** `deep`: in a folder of it counts as in it. */
export const inside = (folder: string, of: string, deep: boolean) => folder === of || (deep && (!of || folder.startsWith(`${of}/`)));

export function foldersOf(assets: Asset[], info: LibInfo): string[] {
  const all = new Set<string>(info.folders);
  for (const f of assets.map((a) => folderOf(a, info))) f.split("/").forEach((_, i, p) => all.add(p.slice(0, i + 1).join("/")));
  all.delete("");
  // a folder comes right after the one it is in
  const key = (x: string) => x.split("/");
  return [...all].sort((a, b) => { const x = key(a), y = key(b); for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return x[i].localeCompare(y[i], undefined, { numeric: true }); return x.length - y.length; });
}
export function countIn(assets: Asset[], folders: string[], info: LibInfo, deep: boolean): Record<string, number> {
  const at = assets.map((a) => folderOf(a, info));
  return Object.fromEntries(folders.map((f) => [f, at.filter((x) => inside(x, f, deep)).length]));
}
