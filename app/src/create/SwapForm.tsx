// The swap form. Fields, texts and their order follow Tela WebUI's swap page (sections 01 to 05).
import { useEffect, useState } from "react";
import { GuideDialog } from "./Dialogs";
import { backgroundPatch, baseName, extrasPatch, fileKind, keyframeAt, modelPatch, splitRef, putKeyframe, swapBy, swapByPatch, swapEngine, swapExtras, swapPeople, type SwapPerson } from "./model";
import { Check, Field, Model, Num, Recipe, Section, Sel, Slot, Text, TIERS, useForm } from "./ShotForm";
import { Modal, Tabs } from "./ui";
import { clipOf, Motion, motionOf } from "./Motion";
import { ClipEditor, CutButton, SegTexts } from "./ClipEditor";
import type { Seg } from "./segments";
import { WindowSettings } from "./WindowForm";
import { Caches, Checkpoint, Choice, Control, Dials, Dims, Group, Guidance, isOn, Knots, Latent, LockRange, LoraList, Negative, Pixel, Precision, RefMods, RefModField, SamplerRows, SeedRow, sizeBadges, Sparse, useLook, useS, type Look } from "./webform";

export function SwapForm() {
  const { p, set, project } = useForm();
  const { s, names } = useS();
  const look = useLook(`/api/projects/${encodeURIComponent(project.id)}/swap/look`);
  const engine = String(p.swap_engine || "ref2va"), viggle = engine !== "ref2va", editing = engine === "viggle_edit" && !p._swap_place;
  const engines = ["ref2va", "viggle_swap"], method = p._swap_place ? "viggle_swap" : engine;
  const lu = !viggle && isOn(p.latent_upscaler), up = isOn(p.upscaler), badge = sizeBadges(look, p, s, names);
  return <div className="sw">
    <Section title={s("s1")} open badge={names("engine", [method])[method]}>
      {!editing && <div className="sw-head"><Tabs value={method} onChange={(v) => { const x = swapEngine(p, v); set({ ...x, ...modelPatch(p, x) }); }} items={engines.map((e) => [e, names("engine", engines)[e]] as [string, string])} /></div>}
      <Models viggle={viggle} page={viggle ? (engine as "viggle_swap" | "viggle_edit") : "swap"} />
    </Section>
    <Section title={s(editing ? "s2.edit" : "s2")} open><Material viggle={viggle} editing={editing} look={look} /></Section>
    <Section title={s("s3")} open badge={look && `${(p.aspect ?? "auto") === "auto" ? `${s("auto")} · ` : p.aspect === "custom" ? "" : `${p.aspect} · `}${look.size}`}><Picture viggle={viggle} editing={editing} look={look} /></Section>
    {!viggle && <Section title={s("s4")} open badge={badge.lu}><Latent look={look} on={lu} /></Section>}
    <Section title={s("s5")} open badge={badge.up}><Pixel on={up} chained={up && lu} /></Section>
  </div>;
}

// ---- 01 ---------------------------------------------------------------------------------------------
function Models({ viggle, page }: { viggle: boolean; page: "swap" | "viggle_swap" | "viggle_edit" }) {
  const { s } = useS();
  return <>
    {!viggle && <Recipe />}
    <Checkpoint page={page} />
    {!viggle && <LoraList />}
    <Precision />
    <Model name="text_encoder" label={s("text_encoder")} kind="text_encoder" empty={s("auto")} />
    <Model name="plato_key" label={s("plato_key")} tip={s("plato_key.h")} kind="plato_key" empty={s("off")} />
    <div className="sw-2">{!viggle && <Choice name="ref_tokens" options={["full", "codec", "pcrg"]} />}<Choice name="ref_cache" options={["off", "auto", "dna"]} /></div>
    <Choice name="ref_vlm_drop" options={["auto", "off", "on"]} />
    <Dials />
  </>;
}

// ---- 02 ---------------------------------------------------------------------------------------------
const ROLES = ["outfit", "prop", "bg", "symbol", "face", "other"];

function Material({ viggle, editing, look }: { viggle: boolean; editing: boolean; look: Look | null }) {
  const { p, set, missing, swap, writing, project } = useForm();
  const { s } = useS();
  const [busy, setBusy] = useState("");                    // which button the writing model is working for
  useEffect(() => { if (!writing) setBusy(""); }, [writing]);
  const mods = (p.refmods ?? []).length > 0, [cutting, setCutting] = useState(false), segs = look?.segs ?? [], many = segs.length > 1;
  const about = (k: "guide_video" | "role_image") => { const f = look?.files[k]; return f?.width ? <span className="slot-l">{f.width}×{f.height}{k === "guide_video" && f.duration ? ` · ${f.duration.toFixed(1)}s` : ""}</span> : null; };
  const more = swapExtras(p).rows.filter((x) => x[1] !== "bg" && keyframeAt(x[1]) !== 0).length + (p.refmods ?? []).length;
  const cut = <CutButton parts from={Number(p.guide_in) || 0} to={p.guide_out ?? null} note={many ? s("seg.n", { n: segs.length }) : ""} onClick={() => setCutting(true)} />;
  const remake = viggle && !editing, frames = look?.frames ?? 0;
  const pins = <><Text name="pins" label={s("pins")} placeholder={s("pins.e")} />
    <div className="hint sw-note">{s("pins.h")}{frames > 0 && ` ${s("pins.n", { n: frames, m: frames - 1, r: Math.max(1, (p.role_image ? 1 : 0) + (p.extra_ref_images ?? []).filter(Boolean).length + swapPeople(p).filter((x) => x.image).length) })}`}</div>
    <Num name="keyframe_until" label={s("keyframe_until")} step={0.05} /><div className="hint sw-note">{s("keyframe_until.h")}</div></>;
  const Ai = ({ id, label, wait, go }: { id: string; label: string; wait: string; go?: () => void }) => <button type="button" className="ghost tiny" disabled={writing} onClick={() => { setBusy(id); go?.(); }}>{writing && busy === id ? wait : label}</button>;
  return <>
    <div className={`sw-drops ${editing ? "" : "bg"}`}>
      <Slot label={s(editing ? "role_image.edit" : "role_image")} empty={s(editing ? "role_image.edit.e" : remake && swapBy(p) === "frame" ? "role_image.frame" : mods ? "role_image.mod" : "role_image.e")} value={p.role_image ?? ""} accept={["image"]} miss={missing.includes("role_image")} onSet={(v) => swap?.put("role_image", v)}>
        {p.role_image && about("role_image")}</Slot>
      {!editing && <Background viggle={viggle} />}
      <Slot label={s(editing ? "guide_video.edit" : motionOf(p) === "grey" ? "guide_video.grey" : "guide_video")} empty={s("guide_video.e")} value={p.guide_video ?? ""} accept={["video"]} miss={missing.includes("guide_video")} onSet={(v) => swap?.put("guide_video", v)}>{p.guide_video && about("guide_video")}
        {p.guide_video && cut}</Slot>
    </div>
    {!viggle && <Motion clip={look?.clip} wear={<Wear segs={segs} Ai={Ai} />}>{!p.guide_video && p.motion_video && cut}</Motion>}
    {cutting && <ClipEditor parts={{ url: `/api/projects/${encodeURIComponent(project.id)}/swap/look`, fields: (x) => ({ guide_in: x.from, guide_out: x.to }), levels: true }} file={clipOf(p)} cut={{ from: Number(p.guide_in) || 0, to: p.guide_out ?? null }} onSave={(x, patch) => set({ guide_in: x.from, guide_out: x.to, ...patch })} onClose={() => setCutting(false)} />}
    {many ? <div className="hint sw-note seg-line">{s("seg.sum", { n: segs.length, s: (Math.max(...segs.map((x) => x.frames)) / 24).toFixed(1), c: p.seg_carry ?? 22 })}{p.seg_review ? ` ${s("seg.review.on")}` : ""}</div>
      : p.guide_video && p.seg_mode && p.seg_mode !== "off" && p.duration_mode === "preview_5s" && <div className="hint sw-note seg-line">{s("seg.preview")}</div>}
    {remake && p._swap_place && <div className="hint sw-note">{s("bg_image.edit")}</div>}
    {remake && <Ways />}
    {!viggle && <><Extras viggle={false} /><RefModField /><Control /></>}
    {editing && <><Extras viggle editing /><RefModField />{pins}</>}
    {!editing && <>
      <Field name="target_desc" label={<>{s("target_desc")}<span className="grow" /><Ai id="cuts" label={s("cuts")} wait={s("cuts.busy")} go={swap?.cuts} /><Ai id="target" label={s("see")} wait={s("see.busy")} go={() => swap?.describe("target")} /></>}>
        <input value={p.target_desc ?? ""} placeholder={s("target_desc.e")} onChange={(e) => set({ target_desc: e.target.value })} />
        {p._shot_note && <span className="sw-said">{p._shot_note}</span>}</Field>
      <Field name="role_desc" label={<>{s("role_desc")}<span className="grow" /><Ai id="role" label={s("see")} wait={s("see.busy")} go={() => swap?.describe("role")} /></>}>
        <textarea rows={2} value={p.role_desc ?? ""} placeholder={s(motionOf(p) === "swap" ? "role_desc.face" : "role_desc.e")} onChange={(e) => set({ role_desc: e.target.value })} /></Field>
      <People Ai={Ai} />
      <div className="sw-2"><Choice name="char_type" options={["realistic", "cartoon_3d", "anime"]} /><Choice name="prompt_style" options={["concise", "h3_6section"]} /></div>
    </>}
    {remake && <><Section title={s("more")} badge={more || undefined}><Extras viggle /><RefModField /></Section>
      <Section title={s("fine")} badge={p.pins?.trim() ? "--pins" : undefined}>{pins}</Section></>}
    <Inputs />
    <Final editing={editing} Ai={Ai} segs={segs} />
  </>;
}

/** The clothes in words: those of the picture, or those of the clip, shot by shot. */
function Wear({ segs, Ai }: { segs: Seg[]; Ai: (x: { id: string; label: string; wait: string; go?: () => void }) => React.ReactNode }) {
  const { p, set, swap } = useForm(), { s } = useS(), own = (p.swap_scope || "outfit") === "outfit", label = s(own ? "wear.new" : "wear.old");
  const see = Ai({ id: "wear", label: s("see"), wait: s("see.busy"), go: swap?.wear });
  if (!own && segs.length > 1) return <><SegTexts segs={segs} name="swap_wear" label={<>{label}<span className="grow" />{see}</>} empty={s("wear.e")} /></>;
  return <Field name="swap_wear" label={<>{label}<span className="grow" />{see}</>}><textarea rows={2} value={p.swap_wear ?? ""} placeholder={s("wear.e")} onChange={(e) => set({ swap_wear: e.target.value })} /></Field>;
}

/** The two ways to tell Viggle who the new character is: a finished first frame, or only their pictures. */
function Ways() {
  const { p, set, swap } = useForm();
  const { s } = useS();
  const by = swapBy(p), { rows } = swapExtras(p), first = rows.find((x) => keyframeAt(x[1]) === 0)?.[0] ?? "", full = !first && rows.length >= 6;
  return <Field name="_swap_by" label={s("by")}>
    <div className="sw-ways">{(["frame", "look"] as const).map((k) => <button key={k} type="button" className={by === k ? "on" : ""} aria-pressed={by === k} onClick={() => set(swapByPatch(p, k))}><b>{s(`by.${k}`)}</b><span>{s(`by.${k}.h`)}</span></button>)}</div>
    {by === "frame" && <div className="sw-first">
      <Slot label={s("first")} empty={s(full ? "first.full" : "first.e")} value={first} off={full} accept={["image"]} onSet={(v) => set(putKeyframe(p, 0, v))} />
      <div><button type="button" className={first ? "" : "primary"} disabled={full || !p.guide_video} onClick={() => swap?.paint(0)}>{s(swap?.still ? "first.busy" : first ? "first.again" : "first.paint")}</button>
        <span className="hint">{s(!p.guide_video ? "first.noClip" : first ? (p.role_image ? "first.ok" : "first.alone") : p._swap_place ? "first.place" : "first.how")}</span></div>
    </div>}
  </Field>;
}

/** More people of the clip who are replaced as well, each by a character of their own. */
function People({ Ai }: { Ai: (x: { id: string; label: string; wait: string; go?: () => void }) => React.ReactNode }) {
  const { p, set, swap } = useForm();
  const { s } = useS();
  const rows = swapPeople(p), put = (x: SwapPerson[]) => set({ swap_people: x.map(({ who, desc, image }) => ({ who, desc, image })) });
  const change = (i: number, x: Partial<SwapPerson>) => put(rows.map((y, j) => (j === i ? { ...y, ...x } : y)));
  const pictures = 1 + (p.extra_ref_images ?? []).filter(Boolean).length + rows.filter((x) => x.image).length;
  return <Field name="swap_people" label={<>{s("people")}<span className="grow" />{Ai({ id: "people", label: s("people.see"), wait: s("see.busy"), go: swap?.people })}</>}>
    <div className="sw-extras">
      {rows.map((x, i) => <div key={i} className="sw-extra two">
        <Slot label={`${i + 2} · <Picture ${x.picture}>`} empty={s(pictures >= 9 ? "people.full" : "people.same")} off={!x.image && pictures >= 9} value={x.image} accept={["image"]} onSet={(image) => change(i, { image })} />
        <div className="sw-extra-set">
          <input value={x.who} placeholder={s("people.who")} onChange={(e) => change(i, { who: e.target.value })} />
          <input value={x.desc} placeholder={s("people.desc")} onChange={(e) => change(i, { desc: e.target.value })} />
          <span className="sw-extra-size"><button type="button" className="ghost tiny" onClick={() => put(rows.filter((_, j) => j !== i))}>× {s("people.drop")}</button></span>
        </div></div>)}
    </div>
    {rows.length < 6 && <button type="button" className="tiny" onClick={() => put([...rows, { who: "", desc: "", image: "" }])}>＋ {s("people.add")}</button>}
    <span className="field-h">{s("people.h")}</span></Field>;
}

/** The new background, beside the character: with a picture the scene is swapped too, without one only the person. */
function Background({ viggle }: { viggle: boolean }) {
  const { p, set } = useForm();
  const { s } = useS();
  const { rows, bg } = swapExtras(p), file = bg < 0 ? "" : rows[bg][0], full = bg < 0 && rows.length >= 6;
  const put = (v: string) => { if (full) return; const x = backgroundPatch(p, v), e = viggle ? swapEngine({ ...p, ...x }, "viggle_swap") : {}; set({ ...x, ...e, ...modelPatch(p, e) }); };
  return <Slot label={`${s("bg_image")}${file ? ` ${viggle ? `Ref #${bg + 2}` : `<Picture ${bg + 2}>`}` : ""}`} empty={s(full ? "bg_image.full" : "bg_image.e")} value={file} accept={["image"]} off={full} onSet={put}>
    {file && !viggle && <span className="sw-extra-size"><RefMods item={file} onChange={put} /></span>}</Slot>;
}

/** More reference pictures: what each is for, in an order that can be changed by dragging. */
function Extras({ viggle, editing }: { viggle: boolean; editing?: boolean }) {
  const { p, set, drop, swap } = useForm();
  const { s } = useS();
  const [at, setAt] = useState(24);                                       // the frame of the clip to be painted
  const { rows, bg } = swapExtras(p), last = rows.length - 1;           // the background and a painted first frame have slots of their own; the numbers count them
  const away = (i: number) => (i === bg && !editing) || (viggle && !editing && keyframeAt(rows[i]?.[1] ?? "") === 0), shownRows = rows.filter((_, i) => !away(i)).length;
  const next = (i: number, d: 1 | -1) => { let j = i + d; while (j >= 0 && j <= last && away(j)) j += d; return j; };
  const [drag, setDrag] = useState<number | null>(null);
  const put = (x: [string, string][]) => set(extrasPatch(x));
  const change = (i: number, x: [string, string]) => put(rows.map((y, j) => (j === i ? x : y)));
  const move = (to: number) => { if (drag === null || drag === to) return; const l = [...rows], [x] = l.splice(drag, 1); l.splice(to, 0, x); put(l); setDrag(null); };
  const swapRows = (i: number, j: number) => { const l = [...rows]; [l[i], l[j]] = [l[j], l[i]]; put(l); };
  // several files dropped at once: a slot takes one, this takes them all
  const many = (e: React.DragEvent) => {
    const list = [...e.dataTransfer.files].filter((f) => fileKind(f.name) === "image");
    if (list.length < 2) return;
    e.preventDefault(); e.stopPropagation();
    void (async () => { const got: string[] = []; for (const f of list.slice(0, 6 - rows.length)) { const x = await drop([f]); if (x) got.push(x); } put([...rows, ...got.map((x) => [x, "outfit"] as [string, string])]); })();
  };
  return <Field name="extra_ref_images" label={s("extras")}>
    <div className="sw-extras" onDropCapture={many}>
      {rows.map(([f, role], i) => { if (away(i)) return null; const key = keyframeAt(role), own = key === null && !ROLES.includes(role), up = next(i, -1), down = next(i, 1); return <div key={`${f}${i}`} className={`sw-extra ${drag === i ? "drag" : ""}`} onDragOver={(e) => drag !== null && e.preventDefault()} onDropCapture={(e) => { if (drag !== null) { e.preventDefault(); e.stopPropagation(); move(i); } }}>
        <span className="sw-grip" title={s("extras.drag")} draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(i)); e.dataTransfer.effectAllowed = "move"; setDrag(i); }} onDragEnd={() => setDrag(null)}>⠿</span>
        <Slot label={viggle ? `Ref #${i + 2}` : `<Picture ${i + 2}>`} value={f} accept={["image"]} onSet={(v) => (v ? change(i, [v, role]) : put(rows.filter((_, j) => j !== i)))} />
        <div className="sw-extra-set">
          <select title={s("extras.role")} value={key !== null ? "keyframe" : own ? "custom" : role} onChange={(e) => change(i, [f, e.target.value])}>{[...ROLES, ...(viggle || key !== null ? ["keyframe"] : []), "custom"].filter((r) => r !== "bg" || editing || role === "bg").map((r) => <option key={r} value={r}>{s(`role.${r}`)}</option>)}</select>
          {key !== null && <input type="number" min={0} title={s("key.at")} value={key} onChange={(e) => change(i, [f, `keyframe:${Math.max(0, Math.round(Number(e.target.value) || 0))}`])} />}
          {own && <input key={role} defaultValue={role === "custom" ? "" : role} placeholder={s("extras.custom")} onBlur={(e) => { const v = e.target.value.trim() || "custom"; if (v !== role) change(i, [f, v]); }} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />}
          <span className="sw-extra-size">{!viggle && <RefMods item={f} onChange={(v) => change(i, [v, role])} />}{shownRows > 1 && <>
            <button type="button" className="ghost tiny" title={s("extras.up")} disabled={up < 0} onClick={() => swapRows(i, up)}>↑</button>
            <button type="button" className="ghost tiny" title={s("extras.down")} disabled={down > last} onClick={() => swapRows(i, down)}>↓</button></>}</span>
        </div></div>; })}
      {rows.length < 6 && <Slot label={s("extras.add")} value="" accept={["image"]} onSet={(v) => v && put([...rows, [v, "outfit"]])} />}
    </div>
    {viggle && !editing && <><div className="ai-row sw-tools"><button type="button" className="ghost tiny" onClick={() => swap?.paint(at)}>{s("key.paint")}</button>
      <label className="sw-key">{s("key.at")} <input type="number" min={0} value={at} onChange={(e) => setAt(Math.max(0, Math.round(Number(e.target.value) || 0)))} /></label></div>
      <span className="hint sw-note">{s("key.h")}</span></>}</Field>;
}

/** What goes to the writing model, and the note on the scene. */
function Inputs() {
  const { p } = useForm();
  const { s } = useS();
  const extras: string[] = (p.extra_ref_images ?? []).filter(Boolean), name = (f: string) => (f ? baseName(splitRef(f).file) : s("inputs.none"));
  const role = (i: number) => { const r = String(p.extra_ref_roles?.[i] || "outfit"); return keyframeAt(r) !== null ? s("role.keyframe") : r === "custom" ? s("role.other") : ROLES.includes(r) ? s(`role.${r}`) : r; };
  const note = String(p.swap_scene_note ?? "").trim(), people = swapPeople(p).filter((x) => x.image);
  return <Section title={s("inputs")} open badge={s("inputs.n", { n: (p.role_image ? 1 : 0) + (p.guide_video ? 1 : 0) + extras.length + people.length })}>
    <div className="sw-chips"><span><b>{"<Picture 1>"}</b> {name(p.role_image ?? "")}</span><span><b>{motionOf(p) === "swap" ? s("under") : "<Video 1>"}</b> {name((motionOf(p) === "grey" ? p.motion_video : p.guide_video) ?? "")}</span>{motionOf(p) === "depth" && <span><b>{"<Video 2>"}</b> {name(p.motion_video ?? "")}</span>}
      {extras.map((_, i) => <span key={i}><b>{`<Picture ${i + 2}>`}</b> {role(i)}</span>)}{people.map((x) => <span key={`p${x.picture}`}><b>{`<Picture ${x.picture}>`}</b> {name(x.image)}</span>)}{note && <span>{s("inputs.scene")}: {note.slice(0, 26)}</span>}</div>
    <Text name="swap_scene_note" label={s("swap_scene_note")} placeholder={s("swap_scene_note.e")} />
  </Section>;
}

function Final({ editing, Ai, segs }: { segs: Seg[]; editing: boolean; Ai: (x: { id: string; label: string; wait: string; go?: () => void }) => React.ReactNode }) {
  const { p, set, swap, library, keepPrompt } = useForm();
  const { s } = useS();
  const [guide, setGuide] = useState(false), [big, setBig] = useState(false);
  const box = (rows: number) => <Field name="custom_prompt" label={s(editing ? "custom_prompt.edit" : "custom_prompt")}><textarea rows={rows} value={p.custom_prompt ?? ""} placeholder={s(editing ? "custom_prompt.edit.e" : "custom_prompt.e")} onChange={(e) => set({ custom_prompt: e.target.value })} /></Field>;
  const tools = <span className="ai-row sw-tools">
    <button type="button" className="ghost tiny" onClick={() => setGuide(true)}>{s("guide")}</button>
    <button type="button" className="ghost tiny" onClick={swap?.template}>{s("template")}</button>
    {!editing && motionOf(p) !== "swap" && Ai({ id: "watch", label: s("watch"), wait: s("watch.busy"), go: swap?.watch })}
    {Ai({ id: "polish", label: s("polish"), wait: s("polish.busy"), go: swap?.polish })}
    {!editing && <button type="button" className="ghost tiny" onClick={() => set({ custom_prompt: "" })}>{s("reset")}</button>}
    {!big && <button type="button" className="ghost tiny" onClick={() => setBig(true)}>{s("big")}</button>}
    <button type="button" className="ghost tiny" onClick={library}>{s("reuse")}</button>
    <button type="button" className="ghost tiny" disabled={!String(p.custom_prompt ?? "").trim()} onClick={keepPrompt}>{s("keep")}</button>
  </span>;
  return <>
    {guide && <GuideDialog onClose={() => setGuide(false)} />}
    {big && <Modal wide title={s(editing ? "custom_prompt.edit" : "custom_prompt")} onClose={() => setBig(false)}>{tools}{box(24)}</Modal>}
    {segs.length > 1 ? <SegTexts segs={segs} name="custom_prompt" empty={s(editing ? "custom_prompt.edit.e" : "custom_prompt.e")} /> : box(5)}{tools}
  </>;
}

// ---- 03 ---------------------------------------------------------------------------------------------
function Picture({ viggle, editing, look }: { viggle: boolean; editing: boolean; look: Look | null }) {
  const { p, set } = useForm();
  const { s, names } = useS();
  const drafts = ["1", "0.75", "0.5", "0.35"], lock = ["auto", "forced"].includes(p.audio_mode);
  return <>
    <Group title={s("g.size")}>
      <div className="row2">
        <Choice name="aspect" options={["auto", "9:16", "16:9", "21:9", "3:4", "4:3", "1:1", "custom"]} onPick={(v) => set({ aspect: v, size: v === "custom" ? p.size || look?.size || "768x1344" : "" })} />
        {p.aspect === "custom" ? <Dims /> : <Sel name="mp" label={s("mp")} options={TIERS} names={Object.fromEntries(TIERS.map((m) => [m, s(`mp.${m}`).startsWith("sw.") ? `${m} MP` : s(`mp.${m}`)]))} />}
      </div>
      <div className="row2"><Choice name="duration_mode" options={["preview_5s", "full"]} />{p.duration_mode !== "full" && <Num name="start_sec" label={s("start_sec")} step={0.5} />}</div>
      <Sel name="_draft" label={s("draft")} options={drafts} names={{ "1": "100%", "0.75": "75%", "0.5": "50%", "0.35": "35%" }} />
    </Group>
    <Group title={s("g.guide")}>
      <div className="sw-2"><Choice name="guide_mp" tip={s("guide_mp.h")} options={["auto", "1:1", "0.28", "0.23", "0.46", "0.7"]} /><Choice name="blur_mode" options={["none", "head_only", "full_body"]} /></div>
      <div className="sw-2"><Choice name="audio_mode" options={["auto", "forced", "generate", "none"]} />
        {lock && <LockRange />}</div>
      {!editing && <div className="sw-checks"><Check name="keep_bg" label={s("keep_bg")} /><Check name="is_turnaround" label={s("is_turnaround")} /></div>}
    </Group>
    {(look?.segs?.length ?? 0) > 1 ? <div className="hint sw-note">{s("seg.noWindows")}</div> : <WindowSettings clip={look?.frames ?? 0} />}
    <Group title={s("g.sampling")}>
      {viggle ? <Knots /> : <SamplerRows />}
      <SeedRow />
      {!viggle && <Negative />}
    </Group>
    <Sparse />
    {!viggle && <Caches />}
    <Guidance />
    <div className="sw-2"><Field name="ref_mask" label={s("ref_mask")}><span className="sw-mask"><Slot label={p.ref_mask ? baseName(p.ref_mask) : ""} empty={s("ref_mask.e")} value={p.ref_mask ?? ""} accept={["image", "video"]} onSet={(v) => set({ ref_mask: v })} /></span></Field>
      <Text name="extra_args" label={s("extra_args")} placeholder={s("extra_args.e")} /></div>
    <Section title={s("enc")}>
      <div className="sw-2"><Num name="crf" label={s("crf")} /><Choice name="pix_fmt" options={["yuv420p", "yuv444p"]} /></div>
      <Sel name="vae_dec_quant" label={s("vae_dec_quant")} options={["auto", "int8", "int8:bf16", "int4", "fp16"]} names={names("vae_dec_quant", ["auto", "int8", "int8:bf16", "int4", "fp16"])} />
      <Choice name="vae_enc_quant" options={["auto", "int8", "fp16"]} />
      <div className="sw-2"><Choice name="cuda_graph" options={["auto", "on", "off"]} /><Num name="gpu_limit" label={s("gpu_limit")} step={5} empty /></div>
    </Section>
  </>;
}

