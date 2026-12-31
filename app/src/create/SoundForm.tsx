import { useEffect } from "react";
import { useT, type Key } from "../i18n";
import type { Voice, VoiceEngine } from "../lib/api";
import { Check, Field, FormCtx, Num, Section, Sel, Slot, Text, useForm, type FormApi } from "./ShotForm";
import type { Character } from "./model";
import type { DubLine } from "./useSounds";
import { speakers } from "./prompts";

export const SOUND_TABS = ["music", "speech", "dub"] as const;
export type SoundTab = (typeof SOUND_TABS)[number];
const LANGS = ["zh", "en", "ja", "ko", "yue", "fr", "de", "es", "it", "pt", "ru", "ar", "hi", "th", "vi", "id", "tr"];
const MODELS = ["", "flash", "ace-step-1.5", "yue2", "ace-step-1.0"];

export function useLangs() {
  const t = useT();
  return { LANGS, names: Object.fromEntries([["", t("snd.auto")], ...LANGS.map((x) => [x, t(`lang.${x}` as Key)])]) as Record<string, string> };
}

function Music({ busy, onWrite, onPlan, onCancelRetake }: { busy: string; onWrite: () => void; onPlan: () => void; onCancelRetake: () => void }) {
  const t = useT();
  const { p, set } = useForm();
  const plan: Record<string, string> = p.plan ?? {};
  const Plan = ({ k, area }: { k: string; area?: number }) => {
    const props = { value: plan[k] ?? "", placeholder: t("snd.auto"), onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => set({ plan: { ...plan, [k]: e.target.value } }) };
    return <Field name={`plan_${k}`} label={t(`snd.plan.${k}` as Key)}>{area ? <textarea rows={area} {...props} /> : <input {...props} />}</Field>;
  };
  if (p.song) return <>
    <div className="hint">{t("snd.retakeOf", { n: p.songName ?? p.song })}</div>
    <div className="row2"><Num name="at" label={t("snd.at")} step={0.5} /><Num name="seed" hint={t("f.seed.h")} /></div>
    <button className="ghost tiny" onClick={onCancelRetake}>× {t("snd.notRetake")}</button>
  </>;
  return <>
    <Text name="prompt" area={3} label={t("snd.style")} hint={t("snd.style.h")} />
    <span className="ai-row" style={{ margin: "-6px 0 10px" }}><button className="ghost tiny" disabled={!!busy} title={t("snd.write.h")} onClick={onWrite}>✦ {t(busy === "write" ? "ai.busy" : "snd.write")}</button>
      {p._before && <button className="ghost tiny" onClick={() => set({ ...p._before, _before: null })}>↶ {t("ai.restore")}</button>}</span>
    <Text name="lyrics" area={12} label={t("snd.lyrics")} hint={t("snd.lyrics.h")} />
    <div className="row3"><Num name="duration" label={t("snd.seconds")} hint={t("snd.seconds.h")} step={5} /><Num name="seed" hint={t("f.seed.h")} /><Num name="batch_count" /></div>
    <Section title={t("snd.plan")} open>
      <button className="wide" disabled={!!busy} title={t("snd.makePlan.h")} onClick={onPlan}>{t(busy === "plan" ? "snd.planning" : "snd.makePlan")}</button>
      <div style={{ height: 8 }} />{Plan({ k: "caption", area: 3 })}
      <div className="row2">{Plan({ k: "bpm" })}{Plan({ k: "keyscale" })}{Plan({ k: "timesignature" })}{Plan({ k: "language" })}</div>
    </Section>
    <Section title={t("snd.guide")}>
      <div className="slots"><Slot label={t("snd.cover")} value={p.cover ?? ""} accept={["audio"]} onSet={(cover) => set({ cover })} /></div>
      <Check name="abc" />
      <Text name="score" area={5} label={t("snd.score")} hint={t("snd.score.h")} />
    </Section>
    <Section title={t("snd.engine")}>
      <div className="row2"><Sel name="model" label={t("snd.model")} options={MODELS} names={{ "": t("opt.default") }} /><Sel name="precision" label={t("snd.precision")} options={["", "bf16", "int8", "int4", "fp8", "mxfp8"]} names={{ "": t("snd.auto") }} /></div>
      <Text name="lora" label={t("snd.lora")} placeholder="D:\…\.safetensors" /><Num name="lora_scale" label={t("snd.loraScale")} step={0.05} />
      <Text name="dit_lora" label={t("snd.ditLora")} hint={t("snd.ditLora.h")} placeholder="D:\…\.safetensors" /><Num name="dit_lora_scale" label={t("snd.loraScale")} step={0.05} />
      <Check name="staged" />
      <div className="hint">{t("snd.engine.h")}</div>
    </Section>
  </>;
}

/** The voices to pick from: the project's characters first, then the rest with what tells two of the same name apart. */
export function VoiceOptions({ value, voices, people }: { value: string; voices: Voice[] | null; people: Character[] }) {
  const t = useT();
  const own = people.filter((c) => c.voice_id), rest = (voices ?? []).filter((v) => !own.some((c) => c.voice_id === v.id));
  return <>
    {value && !voices?.some((v) => v.id === value) && !own.some((c) => c.voice_id === value) && <option value={value}>{value}</option>}
    {own.length > 0 && <optgroup label={t("char.title")}>{own.map((c) => <option key={c.id} value={c.voice_id}>@{c.name}</option>)}</optgroup>}
    {rest.map((v) => <option key={v.id} value={v.id}>{[v.name, v.language, v.desc].filter(Boolean).join(" · ")}</option>)}
  </>;
}

function Voices({ voices, engines, busy, load, clone, design, remove }: { voices: Voice[] | null; engines: VoiceEngine[]; busy: string; load: () => void; clone: () => void; design: () => void; remove: (id: string) => void }) {
  const t = useT();
  const { p, set, project } = useForm();
  useEffect(() => { if (p.voice && !voices && !busy) load(); }, []);      // the chosen one is only an id until the list is here
  return <>
    <Field name="voice" label={t("snd.voice")}>
      <select value={p.voice ?? ""} onFocus={() => !voices && load()} onChange={(e) => set({ voice: e.target.value })}>
        <option value="">{t(busy === "voices" ? "snd.loading" : "snd.pickVoice")}</option>
        <VoiceOptions value={p.voice ?? ""} voices={voices} people={project.characters ?? []} />
      </select>
    </Field>
    <span className="ai-row" style={{ margin: "-6px 0 10px" }}><button className="ghost tiny" disabled={!!busy} onClick={load}>⟳ {t(busy === "voices" ? "snd.loading" : "snd.reload")}</button><button className="ghost tiny" onClick={clone}>＋ {t("snd.clone")}</button><button className="ghost tiny" onClick={design}>＋ {t("snd.design")}</button>
      <span className="grow" />{p.voice && voices?.some((v) => v.id === p.voice) && <button className="ghost tiny" onClick={() => remove(p.voice)}>{t("snd.removeVoice")}</button>}</span>
    {engines.length > 0 && <Sel name="engine" label={t("snd.ttsEngine")} options={["", ...engines.map((e) => e.id)]} names={{ "": t("opt.default"), ...Object.fromEntries(engines.map((e) => [e.id, e.name])) }} />}
  </>;
}

function Speech({ voices, list, load }: { voices: React.ReactNode; list: Voice[] | null; load: () => void }) {
  const t = useT();
  const { p, set, project } = useForm();
  const { names } = useLangs();
  return <>
    <Text name="text" area={9} label={t("snd.text")} hint={p.dialogue ? t("snd.dialogue.h") : undefined} />
    <span className="ai-row" style={{ margin: "-4px 0 10px" }}><label className="chk" title={t("snd.dialogue.h")}><input type="checkbox" checked={!!p.dialogue} onChange={(e) => set({ dialogue: e.target.checked })} /> {t("snd.dialogue")}</label></span>
    {!!p.dialogue && speakers(p.text ?? "").map((w) => { const own = project.characters?.find((c) => c.name === w)?.voice_id; return <div key={w} className="row2 cast-row"><span>{w}</span>
      <select value={p.cast?.[w] ?? ""} onFocus={() => !list && load()} onChange={(e) => set({ cast: { ...p.cast, [w]: e.target.value } })}><option value="">{own ? t("snd.ownVoice") : t("snd.belowVoice")}</option>
        {p.cast?.[w] && !list?.some((v) => v.id === p.cast[w]) && <option value={p.cast[w]}>{p.cast[w]}</option>}{(list ?? []).map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></div>; })}
    {voices}
    <Text name="instruct" label={t("snd.instruct")} hint={t("snd.instruct.h")} />
    <div className="row2"><Sel name="language" label={t("snd.language")} options={["", ...LANGS]} names={names} /><Num name="speed" label={t("snd.speed")} step={0.05} /><Num name="seed" hint={t("f.seed.h")} /><Num name="batch_count" /></div>
  </>;
}

function Dub({ voices, busy, onWords }: { voices: React.ReactNode; busy: string; onWords: () => void }) {
  const t = useT();
  const { p, set, missing } = useForm();
  const { names } = useLangs();
  const lines: DubLine[] = p.segments ?? [];
  return <>
    <div className="slots"><Slot label={t("snd.dubSrc")} value={p.src ?? ""} accept={["video", "audio"]} miss={missing.includes("src")} onSet={(src) => set({ src, segments: [], job: "" })} /></div>
    <div className="row2"><Sel name="source" label={t("snd.from")} options={["", ...LANGS]} names={names} /><Sel name="target" label={t("snd.to")} options={["", ...LANGS]} names={{ ...names, "": t("snd.pickLang") }} onPick={(target) => set({ target, segments: [], job: "" })} /></div>
    <Sel name="provider" label={t("snd.translator")} options={["", "llm"]} names={{ "": t("snd.tr.studio"), llm: t("snd.tr.llm") }} />
    <Sel name="quality" label={t("snd.quality")} options={["fast", "cinematic", "autofit"]} names={{ fast: t("snd.q.fast"), cinematic: t("snd.q.cinematic"), autofit: t("snd.q.autofit") }} />
    <Check name="background" />
    <Section title={t("snd.voice")}>{voices}<div className="hint">{t("snd.dubVoice.h")}</div></Section>
    <button className="wide" disabled={!!busy} title={t("snd.words2.h")} onClick={onWords}>{t(busy === "words" ? "snd.translating" : "snd.words2")}</button>
    {lines.map((x, i) => <div key={i} className="snd-dub"><div className="dim">{x.start.toFixed(1)}–{x.end.toFixed(1)}s · {x.original}</div><textarea rows={2} value={x.text} onChange={(e) => set({ segments: lines.map((y, j) => (j === i ? { ...y, text: e.target.value } : y)) })} /></div>)}
  </>;
}

export function SoundForm({ api, tab, busy, voices, on }: {
  api: FormApi; tab: SoundTab; busy: string; voices: { list: Voice[] | null; engines: VoiceEngine[] };
  on: { write: () => void; plan: () => void; notRetake: () => void; voices: () => void; clone: () => void; design: () => void; removeVoice: (id: string) => void; words: () => void };
}) {
  const box = <Voices voices={voices.list} engines={voices.engines} busy={busy} load={on.voices} clone={on.clone} design={on.design} remove={on.removeVoice} />;
  return <FormCtx.Provider value={api}>
    {tab === "music" ? <Music busy={busy} onWrite={on.write} onPlan={on.plan} onCancelRetake={on.notRetake} /> : tab === "speech" ? <Speech voices={box} list={voices.list} load={on.voices} /> : <Dub voices={box} busy={busy} onWords={on.words} />}
  </FormCtx.Provider>;
}
