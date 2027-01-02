// A long shot made in windows: where tela puts them, the text of each, and what does not go together with them.
import { fileKind, splitRef, type Params, type Take } from "./model";

export const FPS = 24;
/** Lengths H3 can make: 17k+5 frames. */
export const framesFor = (seconds: unknown) => 17 * Math.max(1, Math.round((Math.max(0.5, Number(seconds) || 0) * FPS - 5) / 17)) + 5;
export const roundUp = (frames: number) => 17 * Math.max(1, Math.ceil((frames - 5) / 17)) + 5;

/** `from`: its first frame; `start`: its first new one, the frames before are shared with the window before; `end`: the one after its last. */
export interface Span { from: number; start: number; end: number }
export interface Plan { total: number; size: number; overlap: number; spans: Span[] }

/** The same sums as tela's plan_windows and choose_window_stride (native/src/models/h3/pack.cpp), in groups of 17 frames. */
export function planOf(total: number, frames: unknown, overlap: unknown): Plan {
  const win = Math.max(2, Math.floor(((Number(frames) || 141) + 3) / 17)), all = Math.max(1, Math.round((total - 5) / 17)), want = Number(overlap) || 0;
  const t = 5 * win + 2;                                            // the window in tela's own time steps
  const near = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
  const step = (want > 0 ? near(Math.floor((t - near(Math.round((want * 5) / 17), 5, t - 5) + 2) / 5) * 5, 5, t - 5) : t >= 27 ? t - 12 : t === 22 ? 15 : Math.max(5, Math.floor((t - 7) / 5) * 5)) / 5;
  const size = 17 * win + 5, one = { total, size, overlap: 0, spans: [{ from: 0, start: 0, end: total }] };
  if (all <= win) return one;
  const at: number[] = [];
  for (let s = 0; s + win < all; s += step) at.push(s);
  if (at[at.length - 1] !== all - win) at.push(all - win);
  return { total, size, overlap: 17 * (win - step) + 5, spans: at.map((s, i) => ({ from: 17 * s, start: i ? 17 * (at[i - 1] + win) + 5 : 0, end: 17 * (s + win) + 5 })) };
}

const WAYS = ["standard", "multiref", "fl2va"];
export const windowsOn = (p: Params, mode: string) => p.window_mode === "manual" && WAYS.includes(mode);
/** `held`: frames taken from the shot before and landed on in the shot after. */
export const planFor = (p: Params, held: [number, number] = [0, 0]) => planOf(held[0] || held[1] ? roundUp(held[0] + framesFor(p.seconds) + held[1]) : framesFor(p.seconds), p.window_frames, p.window_overlap);
/** The windows of a swap, whose length is that of its clip. */
export const planOfClip = (p: Params, frames: number) => planOf(roundUp(Math.max(5, frames)), p.window_frames, p.window_overlap);
/** Lengths whose last window is as new as the others, up to two minutes. `frames`: what to ask for; `fresh`: what comes out new,
 *  which is less in a shot that holds frames of its neighbours. */
export function fits(p: Params, held: [number, number] = [0, 0]): { frames: number; fresh: number; windows: number }[] {
  const { size, spans } = planOf(17 * 6000 + 5, p.window_frames, p.window_overlap), step = spans[1].from, kept = held[0] + held[1];
  const out = [];
  for (let n = 2; size + step * (n - 1) <= 120 * FPS; n++) {
    const fresh = size + step * (n - 1) - kept;
    if (fresh > 0) out.push({ frames: 17 * Math.max(1, Math.floor((fresh - 5) / 17)) + 5, fresh, windows: n });
  }
  return out;
}
export const asSeconds = (frames: number) => Number((frames / FPS).toFixed(2));
export const short = (frames: number) => String(Number((frames / FPS).toFixed(1)));

// ---- the texts ----------------------------------------------------------------------------------------
export const SEP = "\n||\n";
export const beats = (prompt: unknown) => String(prompt ?? "").split(/\s\|\|(?=\s|$)\s?/);
export const tidy = (prompt: string) => beats(prompt).map((x) => x.trim()).join(SEP);
/** The prompt with the text of window `i` changed. Empty ones at the end are left out. */
export function putBeat(prompt: unknown, i: number, text: string): string {
  const all = beats(prompt);
  while (all.length <= i) all.push("");
  all[i] = text;
  while (all.length > 1 && !all[all.length - 1]) all.pop();
  return all.join(SEP);
}
export const dropBeat = (prompt: unknown, i: number) => beats(prompt).filter((_, j) => j !== i).join(SEP);
/** Whose text a window without one repeats; -1: none has any. */
export function repeats(texts: string[], i: number): number {
  for (let j = Math.min(i, texts.length - 1); j >= 0; j--) if (texts[j].trim()) return j;
  return texts.findIndex((x) => x.trim());
}

// ---- references for some windows only -------------------------------------------------------------------
/** Which of the windows a reference is for; null: all. */
export function scopeOf(item: string): Set<number> | null {
  const m = /:w([0-9,-]+)/i.exec(splitRef(item).tail);
  if (!m) return null;
  const out = new Set<number>();
  for (const part of m[1].split(",")) {
    const [a, b] = part.split("-").map(Number);
    for (let i = a; i <= (b ?? a) && i < 64; i++) out.add(i);
  }
  return out;
}
/** The reference with window `i` switched, `n` windows in all. The last one stays. */
export function switchScope(item: string, i: number, n: number): string {
  const now = scopeOf(item) ?? new Set(Array.from({ length: n }, (_, k) => k));
  if (now.has(i)) now.delete(i); else now.add(i);
  const list = [...now].filter((k) => k < n).sort((a, b) => a - b), r = splitRef(item);
  if (!list.length) return item;
  const tail = r.tail.replace(/:w[0-9,-]+/gi, "");
  return r.file + (r.size ? `:${r.size}` : "") + (list.length === n ? "" : `:w${list.join(",")}`) + tail;
}

// ---- what tela refuses together with windows ---------------------------------------------------------------
const NO_HISTORY = ["", "auto", "lcm", "euler", "piflow", "res_2s", "euler_ancestral"];
const isOn = (v: unknown) => !["", "off", "none"].includes(String(v ?? "").trim().toLowerCase());
export function clashes(p: Params, mode: string, refs: string[] = []): string[] {
  if (mode === "swap") {
    const viggle = String(p.swap_engine || "ref2va") !== "ref2va", held = /\d/.test(String(p.pins ?? "")) || (!String(p.pins ?? "").trim() && (p.extra_ref_roles ?? []).some((r: string, i: number) => p.extra_ref_images?.[i] && /^keyframe(:|$)/.test(r)));
    const rest = viggle ? [] : [...clashes({ ...p, window_blend: String(p.window_blend || "auto") === "auto" ? "average" : p.window_blend }, "multiref"), ...(["codec", "pcrg"].includes(p.ref_tokens) ? ["tokens"] : [])];
    return [...rest.filter((x) => x !== "face"), ...(viggle && held && Number(p.keyframe_until) > 0 ? ["until"] : []), ...(p.ref_mask ? ["mask"] : [])];
  }
  const blend = String(p.window_blend || "auto"), averaged = blend.startsWith("average") || blend.startsWith("warmup") || (blend === "auto" && mode === "multiref" && refs.some((x) => fileKind(splitRef(x).file) === "video"));
  return ([
    ["split", isOn(p.latent_upscaler) && p.latent_upscaler !== "same_size" && (p.latent_upscaler_mode || "split") === "split"],
    ["cn", isOn(p.controlnet) && !!String(p.control_media ?? "").trim()], ["spectral", isOn(p.spectral)], ["cfg", Number(p.cfg) > 1], ["guidance", isOn(p.guidance) || isOn(p.slg)], ["dwd", isOn(p.dwd_adapter)],
    ["face", mode === "multiref" && !!p.face_motion?.mesh], ["sampler", averaged && !NO_HISTORY.includes(String(p.sampler ?? ""))],
  ] as [string, boolean][]).filter((x) => x[1]).map((x) => x[0]);
}

/** Where a version's windows or parts meet, in its own frames. */
export function cutsOf(k: Take): number[] {
  if (k.segs?.length) return k.segs.slice(1).map((x) => x.a);
  if (k.kind === "video" && k.params?.video_submode === "swap" && k.params.window_mode === "manual" && k.duration) return planOfClip(k.params, Math.round(k.duration * FPS)).spans.slice(1).map((s) => s.start);
  if (k.kind !== "video" || !windowsOn(k.params ?? {}, String(k.params?.video_submode ?? ""))) return [];
  const held = (dir: "prev" | "next") => k.srcs?.find((x) => x.dir === dir)?.ctx ?? 0, head = held("prev");
  return planFor(k.params, [head, held("next")]).spans.slice(1).map((s) => s.start - head).filter((f) => f > 0);
}
