// Small helpers for writing prompts by hand: a line of dialogue, a frame to fill in (from the WebUI).
import type { Asset, Params } from "./model";

/** What the prompt writer is told about a song whose cover is wanted; `wish` is what the user wrote. */
export function songBrief(a: Asset, wish: string): string {
  const p = a.params ?? {}, words = String(p.lyrics ?? "").trim() || (a.heard?.lines ?? []).map((x) => x.text).join("\n");
  return [`Cover art for a song: one striking picture that carries its mood and its story, with a clear subject and calm edges. No lettering unless the wish below asks for it.`,
    `Song: ${a.name}`, p.prompt && `Style of the music: ${p.prompt}`, p.made_plan?.caption && `How it sounds: ${p.made_plan.caption}`, words && `Lyrics:\n${words.slice(0, 3000)}`,
    wish.trim() && `The wish for the picture, it comes first: ${wish.trim()}`].filter(Boolean).join("\n\n");
}

/** Who speaks next at this place: the other one of two, the next one of more. */
export function nextSpeaker(text: string, caret: number): number {
  const all = [...text.matchAll(/\(S(\d+)\)/g)];
  if (!all.length) return 1;
  const ids = [...new Set(all.map((m) => Number(m[1])))].sort((a, b) => a - b);
  const before = all.filter((m) => m.index < caret);
  const last = before.length ? Number(before[before.length - 1][1]) : ids[ids.length - 1];
  return ids.length < 2 ? (last === 1 ? 2 : 1) : ids[(ids.indexOf(last) + 1) % ids.length];
}

/** The text with a line of dialogue at the caret (around what is selected), and where to go on typing. */
export function withDialogue(text: string, from: number, to: number, language: string): { text: string; caret: number } {
  const start = `${from > 0 && text[from - 1] !== "\n" ? "\n" : ""}(S${nextSpeaker(text, from)}) says: <d>[${language}] ${text.slice(from, to)}`;
  return { text: `${text.slice(0, from)}${start}</d>${/^[^\n]/.test(text.slice(to)) ? "\n" : ""}${text.slice(to)}`, caret: from + start.length };
}

/** Puts the change into the box the way typing does, so Ctrl+Z in it takes it back. */
export function typeInto(box: HTMLTextAreaElement, from: number, to: number, piece: string, caret: number): boolean {
  box.focus();
  box.setSelectionRange(from, to);
  const ok = document.execCommand("insertText", false, piece);
  requestAnimationFrame(() => box.setSelectionRange(caret, caret));
  return ok;
}

/** The spoken lines, each with its speaker, to be coloured behind the text. */
export function spoken(text: string): { text: string; who: number }[] {
  const out: { text: string; who: number }[] = [];
  let at = 0;
  for (const m of text.matchAll(/\(S(\d+)\)[^\n]*?(?:<\/d>|(?=\n)|$)/g)) {
    out.push({ text: text.slice(at, m.index), who: 0 }, { text: m[0], who: ((Number(m[1]) - 1) % 4) + 1 });
    at = m.index + m[0].length;
  }
  return [...out, { text: text.slice(at), who: 0 }];
}

const BODY = "integrated_multimodal_description:\n[Shot 1] Medium cinematic tracking shot, ...\n\noverall_soundscape:\nNatural ambient environment sounds and crisp physical foley.\n\nnon_diegetic_music:\nN/A";

/** A prompt to fill in, fitting what the shot has. kinds: the references in order; frames: the shot's length. */
export function videoFrame(mode: string, p: Params, kinds: string[], frames: number): string {
  if (mode === "dub") return "Ambient soundscape and crisp synchronized foley matching the on-screen motion.";
  if (mode === "inpaint") return "Restore clean, seamless details inside the masked region while matching the surrounding motion, lighting, camera grain, and background of the source video.";
  if (kinds.length) {
    const n = (k: string) => kinds.filter((x) => x === k).length, each = (c: number, f: (i: number) => string) => Array.from({ length: c }, (_, i) => f(i + 1));
    const pics = Math.max(1, n("image")), lead = each(pics, (i) => `<Subject ${i}>`).join(" and ");
    return ["subject_definitions:", ...each(pics, (i) => `<Subject ${i}> is the character or visual element from <Picture ${i}>, wearing consistent garments and keeping exact details.`),
      ...each(n("video"), (i) => `<Video ${i}> supplies camera motion and choreography reference.`), ...each(n("audio"), (i) => `<Audio ${i}> supplies synchronized audio guidance.`), "",
      "summary:", `[reference generation] A multi-reference scene featuring ${lead} in cohesive lighting and cinematic framing.`, "",
      "retention_analysis:", ...each(pics, (i) => `<Subject ${i}> (appears in [Shot 1]): fully_preserved - appearance, proportions, and clothing from <Picture ${i}>.`), "",
      "detailed_description:", `[Shot 1] Medium cinematic tracking shot framing ${lead} performing continuous natural action with consistent spatial layout and authentic textures.`, "",
      "overall_soundscape:", "Natural ambient environment sounds and crisp physical foley matching the action.", "", "non_diegetic_music:", "N/A"].join("\n");
  }
  const end = (frames / 24).toFixed(2);
  if (p.first_frame && p.last_frame) return `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the ${end}-second mark of the target video.\n\n${BODY}`;
  if (p.last_frame) return `How the reference pictures align with the target video — <Picture 1> (from [Shot 1]) aligns with the ${end}-second mark of the target video.\n\n${BODY}`;
  if (p.first_frame) return `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n${BODY}`;
  return BODY;
}

export function imageFrame(p: Params): string {
  const n = Math.min(9, (p.ref_images ?? []).filter(Boolean).length);
  if (p.image_submode === "inpaint") {
    if (p.facefix) return "Restore sharp natural facial features, clear eyes, and authentic skin pores inside the masked area, seamlessly matching the surrounding skin tone, directional lighting, and subtle film grain.";
    return n ? "Seamlessly blend the clothing and surface details from <Picture 1> into the masked area, matching the surrounding perspective, ambient lighting, shadows, and natural film grain."
      : "Restore crisp, seamless visual details inside the masked area so the new surface matches surrounding perspective, directional lighting, color grading, and natural texture.";
  }
  if (n >= 2) return `Front three-quarter medium shot combining ${Array.from({ length: n }, (_, i) => `<Picture ${i + 1}>`).join(" and ")} in one unified still photograph, preserving each subject's exact identity, garment fabrics, and proportions, lit by soft directional window light with shallow depth of field and crisp natural skin texture.`;
  if (n === 1) return "Front three-quarter medium close-up editorial portrait of the character from <Picture 1>, keeping exact facial structure, hairstyle, and outfit fabric weave, illuminated by soft natural side window light against an uncluttered neutral backdrop, captured on a 50mm lens f/1.8 with subtle fine film grain.";
  return "Front three-quarter medium close-up studio editorial portrait, shot on 50mm lens f/1.8, soft natural window side lighting illuminating crisp woven wool fabric and authentic skin texture, calm uncluttered warm gray backdrop, subtle fine film grain.";
}

/** Shots from a list written elsewhere: [{prompt, seconds, ...}] or {shots: [...]}. null: this is not such a list. */
/** Who speaks in a dialogue written line by line, in the order they appear. The core reads it the same way (audio/voice.py). */
export const speakers = (text: string): string[] => [...new Set(text.split("\n").map((l) => /^\s*@?([^:：()（）]{1,30}?)\s*(?:[(（][^)）]*[)）])?\s*[:：]\s*.+$/.exec(l)?.[1]?.trim()).filter((x): x is string => !!x))];

export function shotsFrom(text: string): { look: string; shots: { title: string; seconds: number; join: string; prompt: string }[] } | null {
  try {
    const d = JSON.parse(text);
    const rows = Array.isArray(d) ? d : Array.isArray(d?.shots) ? d.shots : null;
    if (!rows?.length || !rows.every((x: unknown) => x && typeof x === "object" && "prompt" in x)) return null;
    return { look: String(d.look ?? ""), shots: rows.map((x: Params) => ({ title: String(x.title ?? x.name ?? ""), seconds: Number(x.seconds ?? x.duration) || 5, join: x.join ?? (x.chain || x.continues ? "continue" : "cut"), prompt: String(x.prompt ?? "") })) };
  } catch { return null; }
}
const PER_SECOND = 3.8;                       // characters of Chinese, Japanese or Korean at an easy pace; other languages: words
const WORDS = 2.5;

/** What stands between the dialogue tags. open: a tag without its other half. seconds: how long speaking it takes, about. */
export function talk(text: string): { lines: number; seconds: number; open: boolean } {
  const said = [...text.matchAll(/<d>([\s\S]*?)<\/d>/g)].map((m) => m[1].replace(/^\s*\[[^\]\n]*\]/, ""));
  const seconds = said.reduce((n, x) => {
    const cjk = x.match(/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/g)?.length ?? 0;
    return n + cjk / PER_SECOND + (x.replace(/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/g, " ").match(/[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu)?.length ?? 0) / WORDS;
  }, 0);
  const rest = text.replace(/<d>(?:(?!<d>)[\s\S])*?<\/d>/g, "");
  return { lines: said.length, seconds: Math.round(seconds * 10) / 10, open: /<\/?d>/.test(rest) };
}
