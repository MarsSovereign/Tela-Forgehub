// A model that is named but not on this computer: say so where it is named, and lead to it in the model library.
import { createContext, useContext, useEffect, useState } from "react";
import { useT } from "../i18n";
import type { Core } from "../lib/api";
import { baseName } from "./model";

export interface Listing { id: string; filename: string; also: string[]; name?: string; size_gb?: number; file?: string }
/** The library's entry for a model, by its file name: a name may carry folders, and some files go by an older name. */
export const entryOf = <T extends Listing>(name: string, list: T[]): T | undefined => {
  const n = baseName(name).toLowerCase();
  return list.find((x) => [x.filename, ...x.also].some((f) => f.toLowerCase() === n));
};
/** `list`: names the model index has. A file given by its whole path is not in it and may well be there. */
export const isAbsent = (name: unknown, list: { name: string }[] | undefined) => !!list && typeof name === "string" && !!name && !["auto", "none", "off"].includes(name) && !/^([a-z]:|[\\/])/i.test(name) && !list.some((m) => m.name === name);

export const LibraryCtx = createContext<{ core: Core | null; open: (name?: string) => void }>({ core: null, open: () => {} });

export function Absent({ names }: { names: string[] }) {
  const t = useT(), { core, open } = useContext(LibraryCtx);
  const [list, setList] = useState<Listing[]>([]);
  const any = names.length > 0;
  useEffect(() => { if (any && core) core.req<Listing[]>("GET", "/api/library").then(setList).catch(() => {}); }, [any, core]);
  if (!any) return null;
  return <div className="absent">{names.map((n) => entryOf(n, list) ? <button type="button" key={n} className="tiny" title={n} onClick={() => open(n)}>{t("absent.get", { x: baseName(n) })}</button> : <span key={n} title={n}>{t("recipe.absent", { x: baseName(n) })}</span>)}</div>;
}

/** What a function needs of the library, by the library's ids: a button for each that is not here. `again`: asked anew when it changes. */
export function Lacking({ ids, again }: { ids: string[]; again?: unknown }) {
  const t = useT(), { core, open } = useContext(LibraryCtx);
  const [list, setList] = useState<Listing[]>([]);
  useEffect(() => { if (ids.length && core) core.req<Listing[]>("GET", "/api/library").then(setList).catch(() => {}); }, [ids.join(), core, again]);          // eslint-disable-line react-hooks/exhaustive-deps
  const gone = list.filter((x) => ids.includes(x.id) && !x.file);
  return gone.length ? <div className="absent">{gone.map((x) => <button type="button" key={x.id} className="tiny" title={x.filename} onClick={() => open(x.filename)}>{t("absent.get", { x: `${x.name} · ${x.size_gb} GB` })}</button>)}</div> : null;
}
/** tela's names of the enlargers, and the files behind them. */
export const UPSCALER_FILES: Record<string, string[]> = {
  relayvsr: ["relayvsr_x2_dit", "relayvsr_x2_vae"], "relayvsr-x4": ["relayvsr_x4_dit", "relayvsr_x4_vae"], seedvr2: ["seedvr2_3b_dit", "seedvr2_ema_vae"], "seedvr2-7b": ["seedvr2_7b_sharp_dit", "seedvr2_ema_vae"], refvsr: ["refvsr_upsampler", "refvsr_adapter"],
};
export const ENLARGERS = ["relayvsr", "relayvsr-x4", "seedvr2", "seedvr2-7b"];
