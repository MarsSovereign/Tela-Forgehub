// The material of a generated shot: what each file is for. Where it lies in the shot's fields decides how it reaches the model;
// what is said about it (`material`, by file) becomes words of the prompt in the core (material.py).
import { baseName, fileKind, has, joinRef, modeOf, refTagOf, retag, splitRef, type Character, type Params } from "./model";

export type Media = "image" | "video" | "audio";
export type Role = "ref" | "first" | "last" | "key" | "extend" | "control" | "face" | "lock";
/** One file in one of the three boxes. `i`: its place in ref_items or mid_frames. */
export interface Card { kind: Media; role: Role; file: string; i: number }
export interface Said { name?: string; what?: string[]; use?: string; keep?: Record<string, string>; owner?: string; desc?: string; words?: string; sound?: string }

export const USES: Record<Media, string[]> = {
  image: ["ref", "first", "last", "key", "storyboard", "control"],
  video: ["ref", "motion", "camera", "structure", "extend", "control", "face"],
  audio: ["ref", "voice", "lock", "copy", "music", "rhythm", "sound"],
};
/** These reach the model by a way of their own and are held to; the others are references it is told about. */
export const HARD = ["first", "last", "key", "extend", "control", "face", "lock"];
export const WHAT: Record<Media, string[]> = {
  image: ["person", "face", "clothing", "pose", "scene", "style", "animal", "object", "prop"],
  video: ["motion", "camera", "scene", "rhythm", "person"],
  audio: ["voice", "speech", "singing", "music", "ambience", "effect"],
};
export const KEEP: Record<string, string[]> = { identity: ["low", "medium", "high"], clothing: ["low", "medium", "high"], pose: ["low", "medium", "high"], background: ["ignore", "keep", "high"] };
export const KEEP0: Record<string, string> = { identity: "high", clothing: "high", pose: "low", background: "ignore" };
export const BEINGS = ["person", "face", "animal"];

const items = (p: Params): string[] => ((p.ref_items ?? []) as string[]).filter(has);
export const fileOf = (x: string) => splitRef(x).file;
export const saidOf = (p: Params, file: string): Said => p.material?.[file] ?? {};
const bare = (p: Params, file: string) => { const { [file]: _x, ...rest } = p.material ?? {}; return rest; };
export const say = (p: Params, file: string, x: Said): Params => ({ material: { ...p.material, [file]: { ...saidOf(p, file), ...x } } });

export function cardsOf(p: Params): Card[] {
  const refs = items(p).map((x, i): Card => ({ kind: fileKind(fileOf(x)) as Media, role: "ref", file: fileOf(x), i })), of = (k: Media) => refs.filter((x) => x.kind === k);
  const one = (kind: Media, role: Role, v: unknown): Card[] => (has(v) ? [{ kind, role, file: fileOf(String(v)), i: 0 }] : []);
  const lock = p.audio_mode === "custom_file" && !of("video").some((x) => x.file === p.audio_file) ? one("audio", "lock", p.audio_file) : [];
  return [...one("image", "first", p.first_frame), ...((p.mid_frames ?? []) as { file: string }[]).map((m, i): Card => ({ kind: "image", role: "key", file: m.file, i })), ...one("image", "last", p.last_frame), ...of("image"),
    ...one("video", "extend", p.extend_clip), ...one(has(p.control_media) && fileKind(fileOf(p.control_media)) === "image" ? "image" : "video", "control", p.control_media), ...one("video", "face", p.face_motion?.mesh), ...of("video"), ...lock, ...of("audio")];
}
export const same = (a: Card, b: Card) => a.kind === b.kind && a.role === b.role && a.file === b.file && a.i === b.i;
export const useOf = (p: Params, c: Card): string => (c.role === "ref" ? saidOf(p, c.file).use || "ref" : c.role);

/** A name nobody and nothing in the project has yet: 图1, 图2 ... */
export function freeName(p: Params, word: string, people: Pick<Character, "name">[] = []): string {
  const taken = new Set([...Object.values((p.material ?? {}) as Record<string, Said>).map((x) => x.name), ...people.map((c) => c.name)]);
  for (let n = 1; ; n++) if (!taken.has(`${word}${n}`)) return `${word}${n}`;
}

const setRefs = (p: Params, next: string[], shared: string[]): Params => { const was = p.prompt ?? "", prompt = retag(was, items(p), next, shared); return { ref_items: next, ...(prompt === was ? {} : { prompt }) }; };
const apply = (p: Params, ...steps: ((q: Params) => Params)[]): Params => steps.reduce((out, f) => ({ ...out, ...f({ ...p, ...out }) }), {} as Params);

/** Out of its place. What was said about it is kept as long as the caller wants to put it somewhere else. */
function lift(p: Params, c: Card, shared: string[]): Params {
  switch (c.role) {
    case "first": return { first_frame: "" };
    case "last": return { last_frame: "" };
    case "key": return { mid_frames: (p.mid_frames ?? []).filter((_: unknown, j: number) => j !== c.i) };
    case "extend": return { extend_clip: "", ...(p.aspect === "auto" ? { aspect: p._aspect || "16:9" } : {}) };
    case "control": return { control_media: "", controlnet: "off", ...(p._floor?.file === p.control_media ? { controlnet_start: 0, controlnet_end: 1 } : {}) };          // the 3D stage had it steer the first half only
    case "face": return { face_motion: {} };
    case "lock": return { audio_mode: "generate", audio_file: "", audio_start: 0, audio_lock_start: null, audio_lock_end: null };
    default: return setRefs(p, items(p).filter((_, j) => j !== c.i), shared);
  }
}

export function removeCard(p: Params, c: Card, shared: string[] = []): Params {
  return apply(p, (q) => lift(q, c, shared), (q) => (c.role === "ref" && q.audio_mode === "custom_file" && q.audio_file === c.file ? lift(q, { ...c, role: "lock" }, shared) : {}), (q) => {
    if (cardsOf(q).some((x) => x.file === c.file)) return {};
    const { [c.file]: _t, ...trims } = q.ref_trims ?? {}, own = Object.fromEntries(Object.entries(bare(q, c.file) as Record<string, Said>).map(([f, m]) => [f, m.owner === c.file ? { ...m, owner: "" } : m]));
    return { material: own, ref_trims: trims };
  });
}

/** `item`: the file, for a reference with its size. A place that takes one file only hands the one it had back as a reference. */
export function addCard(p: Params, item: string, use: string, o: { shared?: string[]; nets?: string[]; at?: number; cut?: [number | null, number | null] } = {}): Params {
  const file = fileOf(item), shared = o.shared ?? [], ref = (q: Params, x: string) => setRefs(q, [...items(q), x], shared);
  const swap = (key: string, now: Params) => apply(p, (q) => (has(q[key]) && q[key] !== file ? ref(q, String(q[key])) : {}), () => now);
  const soft = HARD.includes(use) ? "" : use === "ref" ? "" : use;
  const put = use === "first" ? swap("first_frame", { first_frame: file, _opens: false }) : use === "last" ? swap("last_frame", { last_frame: file })
    : use === "key" ? { mid_frames: [...(p.mid_frames ?? []), { file, at: o.at ?? Number(((Number(p.seconds) || 5) / 2).toFixed(2)) }] }
      : use === "extend" ? swap("extend_clip", { extend_clip: file, ...(p.aspect === "auto" ? {} : { _aspect: p.aspect || "16:9", aspect: "auto" }) })
        : use === "control" ? { control_media: file, ...(["", "off", "none", "undefined"].includes(String(p.controlnet)) ? { controlnet: o.nets?.find((n) => /union/i.test(n)) ?? o.nets?.[0] ?? "auto" } : {}) }
          : use === "lock" ? apply(p, (q) => (q.audio_mode === "custom_file" && has(q.audio_file) && q.audio_file !== file && fileKind(q.audio_file) === "audio" ? ref(q, q.audio_file) : {}), () => ({ audio_mode: "custom_file", audio_file: file, audio_start: o.cut?.[0] ?? 0, audio_lock_start: null, audio_lock_end: null }))
            : ref(p, item);
  return { ...put, ...say({ ...p, ...put }, file, { use: soft }) };
}

/** The card after what `patch` did to it: the last one with its file. */
export const found = (p: Params, file: string, use?: string): Card | undefined => { const all = cardsOf(p).filter((x) => x.file === file); return (use ? all.filter((x) => useOf(p, x) === use) : all).pop() ?? all.pop(); };

export function changeUse(p: Params, c: Card, use: string, o: { shared?: string[]; nets?: string[] } = {}): Params {
  if (useOf(p, c) === use) return {};
  if (c.role === "ref" && !HARD.includes(use)) return say(p, c.file, { use: use === "ref" ? "" : use });
  const item = c.role === "ref" ? items(p)[c.i] : c.file, cut = p.ref_trims?.[c.file], kept = c.role === "lock" && Number(p.audio_start) > 0 ? { ref_trims: { ...p.ref_trims, [c.file]: [Number(p.audio_start), null] } } : {};
  const locked = c.role === "ref" && c.kind === "video" && soundOf(p, c.file) === "lock";                    // its sound goes with the picture it came with
  return apply(p, (q) => lift(q, c, o.shared ?? []), (q) => (locked ? lift(q, { ...c, role: "lock" }, []) : {}), (q) => addCard(q, item, use, { ...o, cut }), () => kept);
}

/** Another file in the same place, with all that was set for the old one. */
export function changeFile(p: Params, c: Card, file: string): Params {
  if (file === c.file) return {};
  const move = <T,>(o: Record<string, T> | undefined) => { const { [c.file]: x, ...rest } = o ?? {}; return x === undefined ? rest : { ...rest, [file]: x }; };
  const stays = cardsOf(p).filter((x) => x.file === c.file).length > 1, put = { first: { first_frame: file }, last: { last_frame: file }, extend: { extend_clip: file }, control: { control_media: file }, lock: { audio_file: file, audio_start: 0 }, face: {},
    key: { mid_frames: (p.mid_frames ?? []).map((m: Params, j: number) => (j === c.i ? { ...m, file } : m)) }, ref: { ref_items: items(p).map((x, j) => (j === c.i ? joinRef({ ...splitRef(x), file }) : x)) } }[c.role];
  const material: Record<string, Said> = stays ? { ...p.material, [file]: saidOf(p, c.file) } : move(p.material as Record<string, Said>);
  const { [c.file]: _t, ...trims } = p.ref_trims ?? {};                      // another recording has other seconds
  const sound = c.role === "ref" && !stays && soundOf(p, c.file) === "lock" ? { audio_file: file, audio_start: 0, audio_lock_start: null, audio_lock_end: null } : {};
  return { ...put, ...sound, material: Object.fromEntries(Object.entries(material).map(([f, m]) => [f, m.owner === c.file ? { ...m, owner: file } : m])), ref_trims: trims };
}

/** How a card's own sound is used, for a video. */
export const soundOf = (p: Params, file: string) => (p.audio_mode === "custom_file" && p.audio_file === file ? "lock" : saidOf(p, file).sound === "off" ? "off" : "with");
export function setSound(p: Params, file: string, how: string): Params {
  const said = say(p, file, { sound: how === "off" ? "off" : "" }), locked = soundOf(p, file) === "lock";
  return how === "lock" ? { ...said, audio_mode: "custom_file", audio_file: file, audio_start: p.ref_trims?.[file]?.[0] ?? 0, audio_lock_start: null, audio_lock_end: null }
    : { ...said, ...(locked ? { audio_mode: "generate", audio_file: "", audio_start: 0, audio_lock_start: null, audio_lock_end: null } : {}) };
}

/** A name in the prompt changed: only where that very name stands, not a longer one that begins like it. */
export function renamed(prompt: string, from: string, to: string, names: (string | undefined)[]): string {
  const all = [...new Set([from, ...names.filter((n): n is string => !!n)])].sort((a, b) => b.length - a.length).map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + (/[A-Za-z0-9_]$/.test(n) ? "(?![A-Za-z0-9_])" : ""));
  return prompt.replace(new RegExp(`([@＠])(${all.join("|")})(?=([A-Za-z0-9_])?)`, "g"), (m, at, n, next) => (n === from ? `${at}${to}${next && /[A-Za-z0-9_]$/.test(to) ? " " : ""}` : m));
}

/** Whom something can belong to: whoever else is shown in this shot, and the project's characters. */
export const ownersFor = (p: Params, file: string): Card[] => [...new Map(cardsOf(p).filter((x) => x.kind === "image" && x.role === "ref" && x.file !== file && !saidOf(p, x.file).owner && (saidOf(p, x.file).what ?? []).some((w) => BEINGS.includes(w))).map((x) => [x.file, x])).values()];

/** What tela gets, in one line: [kind of thing, how many]. */
export function counted(p: Params, shared: string[] = [], joined = { head: false, tail: false }): [string, number][] {
  const out = new Map<string, number>(), add = (k: string) => out.set(k, (out.get(k) ?? 0) + 1);
  for (const c of cardsOf(p)) {
    if (c.role === "first" && (joined.head || has(p.extend_clip)) || c.role === "last" && joined.tail) continue;
    if (c.role !== "ref") add(c.role); else add(`${c.kind}.${useOf(p, c)}`);
    if (c.kind === "video" && c.role === "ref" && soundOf(p, c.file) === "lock") add("lock");
  }
  for (const x of shared) add(`${fileKind(fileOf(x))}.ref`);
  return [...out];
}

/** What of it will not work together, as tela's own rules say. Only told; nothing is held back by it. */
export function quarrels(p: Params, o: { shared?: string[]; joined?: { head: boolean; tail: boolean }; taken?: (file: string) => boolean } = {}): string[] {
  const all = cardsOf(p), has_ = (r: Role) => all.some((c) => c.role === r), refs = [...(o.shared ?? []).map((x) => fileKind(fileOf(x))), ...all.filter((c) => c.role === "ref").map((c) => c.kind)], videos = refs.filter((k) => k === "video").length;
  const on = (v: unknown) => !["", "off", "none"].includes(String(v ?? "off")), net = on(p.controlnet), held = o.joined?.head || o.joined?.tail;
  return [
    [has_("first") && has_("extend"), "firstExtend"], [has_("first") && !!o.joined?.head, "firstJoin"], [has_("last") && !!o.joined?.tail, "lastJoin"], [has_("extend") && held, "extendJoin"], [has_("extend") && (has_("last") || has_("key")) && (!!p.extend_soft || !!Number(p.extend_at)), "extendEnds"],
    [refs.includes("audio") && (has_("lock") || has_("extend") || held || p.audio_mode === "custom_file"), "voiceLock"],
    [net && has_("control") && (has_("extend") || held), "netExtend"], [net && has_("control") && on(p.latent_upscaler), "netTwo"],
    [net && has_("control") && !!o.taken && all.some((c) => c.role === "control" && !o.taken!(c.file)), "netPlain"],
    [videos > 1 && (p.ref_tokens === "pcrg" || has(p.ref_mask)), "oneVideo"], [refs.filter((k) => k === "image").length > 9, "nine"],
    [has_("first") && all.some((c) => c.role === "key" && !Number(p.mid_frames?.[c.i]?.at)), "firstKey"],
  ].filter(([yes]) => yes).map(([, k]) => k as string);
}

const numbered = (p: Params, shared: string[]) => {                       // as writeRequest numbers them: references, then the first and the last frame
  const refs = items(p), out = refs.map((x, i) => [fileOf(x), refTagOf(refs, i, shared)] as const), pics = [...shared, ...refs].filter((x) => fileKind(fileOf(x)) === "image").length;
  const ends = modeOf(p) === "fl2va" ? [p.first_frame, p.last_frame].filter(has) : [];
  return [...out, ...ends.map((f, i) => [f as string, `<Picture ${pics + i + 1}>`] as const)];
};
/** Names for tags, the way the user reads them; and back, for a writing model. */
export function named(prompt: string, p: Params, shared: string[] = []): string {
  return numbered(p, shared).reduce((t, [f, tag]) => { const name = saidOf(p, f).name; return name ? t.replace(new RegExp(`${tag}(?=([A-Za-z0-9_])?)`, "g"), (_m, next) => `@${name}${next ? " " : ""}`) : t; }, prompt);
}
export function unnamed(prompt: string, p: Params, shared: string[] = []): string {
  const rows = numbered(p, shared).map(([f, tag]) => [saidOf(p, f).name ?? "", tag] as const).filter(([n]) => n).sort((a, b) => b[0].length - a[0].length);
  return rows.reduce((t, [n, tag]) => t.replace(new RegExp(`[@＠]${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}${/[A-Za-z0-9_]$/.test(n) ? "(?![A-Za-z0-9_])" : ""}`, "g"), tag), prompt);
}

const VERBS: Record<string, string> = { person: "the person", face: "the face", clothing: "the outfit", pose: "the pose", scene: "the place", style: "the visual style", animal: "the animal", object: "the object", prop: "the prop", motion: "movement of the people", camera: "camera movement", rhythm: "cuts and pace" };
const FOR: Record<string, string> = { storyboard: "a storyboard: follow its panels as the order and composition of the shots, never its drawing style", motion: "use it for the movement only", camera: "use it for the camera movement only", structure: "follow its scene structure, cuts and rhythm",
  voice: "the voice timbre", copy: "this sound is heard in the video as it is", music: "the style of the music only", rhythm: "the rhythm only", sound: "the texture of the sound effects" };
/** What the user said about the material, for the writing model. It cannot hear or see videos, so for those this is all it knows. */
export function noteMaterial(p: Params, shared: string[] = [], people: Pick<Character, "id" | "name">[] = []): string {
  const tags = new Map(numbered(p, shared)), who = (o?: string) => (!o ? "" : people.find((c) => c.id === o)?.name ? `@${people.find((c) => c.id === o)!.name}` : tags.get(o) ?? "");
  const rows = cardsOf(p).flatMap((c) => {
    const m = saidOf(p, c.file), tag = tags.get(c.file), use = useOf(p, c), keep = Object.entries(m.keep ?? {}).map(([k, v]) => `${k} ${v}`).join(", ");
    const told = [(m.what ?? []).map((w) => VERBS[w] ?? w).join(", "), m.desc ?? "", FOR[use] ?? "", m.owner && who(m.owner) ? `belongs to ${who(m.owner)}` : "", keep ? `how much to keep: ${keep}` : "", m.words ? `what is said or sung in it: "${m.words.slice(0, 1500)}"` : ""].filter(Boolean).join("; ");
    if (c.role === "key") return [`At ${Number(p.mid_frames?.[c.i]?.at) || 0} s the shot passes through a given picture${told ? ` (${told})` : ""}; write no tag for it.`];
    if (c.role === "extend") return [`The shot goes straight on from the end of a given clip${told ? ` (${told})` : ""}; write no tag for it and do not repeat what happens in it.`];
    if (c.role === "control") return [`A control video fixes ${told || "pose, depth or outlines"} of the picture; write no tag for it.`];
    if (c.role === "lock") return told ? [`The locked recording: ${told}.`] : [];
    return tag && told ? [`${tag}: ${told}.`] : [];
  });
  return rows.length ? ["What the material is for, said by the user:", ...rows].join("\n") : "";
}

/** Settings saved while a tab still said how a shot is generated: what that tab did not send goes (the same as `of_mode` in the core). */
export function ofMode(p: Params, mode = String(p.video_submode || modeOf(p))): Params {
  if (!["standard", "multiref", "fl2va", "extend"].includes(mode)) return p;
  const out: Params = { ...p, video_submode: "standard", _mode: "gen" };
  if (mode !== "extend") out.extend_clip = "";
  if (mode === "standard") out.ref_items = has(p.ref_image) ? [p.ref_image] : [];
  if (mode === "extend" && !("material" in p)) { out.ref_items = []; out.last_frame = ""; out.mid_frames = []; }       // made when it took no material
  out.ref_image = "";
  if (mode !== "fl2va") { out.first_frame = ""; if (mode !== "extend") out.last_frame = ""; }
  return out;
}
export const shortName = (p: Params, c: Card) => saidOf(p, c.file).name || baseName(c.file);
