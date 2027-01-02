import { useEffect, useMemo, useRef, useState } from "react";
import type { Core, Job, ModelIndex } from "../lib/api";
import { useT, type Key } from "../i18n";
import { ElementsForm, type Note } from "./Elements";
import { FOLLOWS, momentOf, gives, partsOf, TAKES, type Part, type Take } from "./takeout";
import { baseName, FACE_HOW, faceLoras, fileKind, loraNames, toKind, isSwap, type Asset, type Params, type Project } from "./model";
import type { FormApi } from "./ShotForm";
import type { MenuItem } from "./ui";

export interface Element { what: string; src: string; start: number; seconds: number; as?: string; alone?: boolean; beside?: boolean }
export const elementOf = (a: Asset): Element | null => (a.params?.element as Element | undefined) ?? null;
const START: Params = { group: "motion", on: [], split: "off", split_sec: 5, from: 0, to: null, who: "main", head: true, scale: 0.8, detail: "normal", as: "thing", back: "green", tongue: "en", which: "first", which_at: 0, lang: "" };
/** What the shot is set to when the video goes to its ControlNet; the shot keeps its kind when that can have one. */
export function controlPatch(p: Params, file: string, models: string[]): Params {
  const stays = isSwap(p) ? String(p.swap_engine || "ref2va") === "ref2va" : (p.video_submode ?? "standard") === "standard" && !p.canvas_path;
  const on = !["", "off", "none", "undefined"].includes(String(p.controlnet));
  return { ...(stays ? {} : toKind(p, "gen")), control_media: file, ...(on ? {} : { controlnet: models.find((n) => /union/i.test(n)) ?? models[0] ?? "auto" }) };
}
/** What a swap goes by, out of a video made here: with the clip and the stretch it was made from. */
export function swapPatch(p: Params, a: Asset, clip: string): Params {
  const e = elementOf(a)!;
  return { ...toKind(p, "swap"), swap_engine: "ref2va", motion: e.what, motion_video: a.file, motion_clip: clip, motion_from: e.start, motion_colors: [], _mo_alone: !!e.alone, guide_video: e.src, guide_in: e.start, guide_out: Number((e.start + e.seconds).toFixed(3)), duration_mode: "full" };
}

/** The extraction page. Its choices are kept per project; what comes out are files of the project. */
export function useElements(x: {
  core: Core; pid: string; project: Project | null; jobs: Job[]; models: ModelIndex | null; shown: Asset | null; show: (a: Asset) => void; enter: () => void; clear: () => void; pick: FormApi["pick"]; drop: FormApi["drop"];
  sound: (path: string, body: Params) => Promise<Job | null>; give: (as: (p: Params) => Params) => void; /** to the mannequins of the 3D stage */ stage: (clip: string | string[]) => void; moves: { key: string; asset: Asset; name: string; person: number }[]; menuOf: (a: Asset) => MenuItem[]; openMenu: (e: React.MouseEvent, items: MenuItem[], title: string) => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, project, say, fail } = x;
  const [forWho, setFor] = useState("");                 // somebody on the 3D stage who waits for a movement
  useEffect(() => setFor(""), [x.pid]);
  const key = `fh.el.${x.pid}`, P = `/api/projects/${encodeURIComponent(x.pid)}`;
  const [own, setOwn] = useState<{ key: string; p: Params }>({ key: "", p: {} }), [busy, setBusy] = useState(false);
  useEffect(() => { try { setOwn({ key, p: JSON.parse(localStorage.getItem(key) ?? "{}") }); } catch { setOwn({ key, p: {} }); } }, [key]);
  useEffect(() => { if (own.key === key) localStorage.setItem(key, JSON.stringify(own.p)); }, [own, key]);
  const p: Params = useMemo(() => ({ ...START, ...own.p }), [own]);
  const set = (patch: Params) => setOwn((o) => ({ ...o, p: { ...o.p, ...patch } }));
  const known = useMemo(() => new Set([...Object.values(project?.shots ?? {}).flatMap((s) => s.takes.map((k) => k.file)), ...(project?.assets ?? []).map((a) => a.file)]), [project]);
  const file = known.has(String(p.file)) ? String(p.file) : "", image = fileKind(file) === "image";
  const on = (p.on as Take[]).filter((k) => TAKES.includes(k)), usable = on.filter((k) => gives(fileKind(file)).includes(k));

  const was = useRef<string | null>(null);
  useEffect(() => { if (was.current !== null && file && was.current !== file) x.clear(); was.current = file; }, [file]);          // eslint-disable-line react-hooks/exhaustive-deps

  const render = async () => {
    if (busy) return;
    if (!file || (!image && !Number(p.length))) return say(t("el.need.file"));
    if (!usable.length) return say(t("el.need.what"));
    const parts = image ? [{ from: 0, to: 0 }] : partsOf(p, Number(p.length)), follows = usable.some((k) => FOLLOWS.includes(k)), pick = p.who === "pick" ? p.pick : null;
    if (follows && p.who === "pick" && !pick) return say(t("el.pick.h"));
    if (!parts.length) return say(t("el.need.file"));
    const whole = { start: parts[0].from, seconds: parts[parts.length - 1].to - parts[0].from };
    if (follows && pick && !image && !(pick.at >= whole.start - .05 && pick.at <= whole.start + whole.seconds + .05)) return say(t("err.facePick"));
    setBusy(true);
    const told: string[] = [];
    let queued = 0, last: Asset | string = "", skipped = 0;
    const post = async (path: string, body: Params) => { const r = await core.req<{ job: Job | null; asset?: Asset; result?: Params }>("POST", `${P}/${path}`, body); if (r.job) queued++; else last = r.asset ?? String(r.result?.motion_video ?? r.result?.file ?? ""); return r; };
    const one = async (k: Take, part: Part) => {
      const span = { file, start: part.from, seconds: Number((part.to - part.from).toFixed(3)) };
      const who = { ...(parts.length > 1 ? { within: whole } : {}), ...(pick ? { pick: { at: pick.at, shapes: pick.shapes } } : { who: p.who }) };
      if (k === "grey") return post("face/motion", { ...span, ...who, kind: "grey", head: !!p.head, scale: p.scale });
      if (k === "depth1") return post("face/motion", { ...span, ...who, kind: "depth", alone: true });
      if (k === "depth") return post("face/motion", { ...span, kind: "depth", alone: false });
      if (k === "pose") return post("face/motion", { ...span, ...who, kind: "pose" });
      if (k === "cut") return post("face/motion", { ...span, ...who, kind: "cut", as: p.as, back: p.back });
      if (k === "face") {
        if (pick && (pick.at < part.from - .05 || pick.at > part.to + .05)) { skipped++; return; }
        return post("face/extract", { ...span, keep: true, ...(pick ? { who: "P", picks: pick.shapes.slice(0, 2).map((shape: unknown, who: number) => ({ who, at: pick.at, shape })) } : { who: p.who === "all" ? "LR" : "1" }) });
      }
      if (k === "edges") return post("elements", { ...span, what: "edges", detail: p.detail });
      if (k === "gray") return post("elements", { ...span, what: "gray" });
      if (k === "frame") return post("elements", { ...span, what: "frame", start: momentOf(part, String(p.which), Number(p.which_at)) });
      if (k === "camera") {
        const r = await core.req<{ text: string }>("POST", `${P}/elements/camera`, { ...span, language: p.tongue });
        return setOwn((o) => ({ ...o, p: { ...o.p, notes: [{ id: `${Date.now()}_${part.from}`, name: `${nameOf(file)} · ${part.from.toFixed(1)}–${part.to.toFixed(1)}s`, text: r.text }, ...((o.p.notes ?? []) as Note[])].slice(0, 20) } }));
      }
      // voices, words and scores: of the sound of this stretch, which is a file of its own
      const all = part.from < .05 && part.to > Number(p.length) - .1;
      const sound = k !== "sound" && all && fileKind(file) === "audio" ? file : (await post("elements", { ...span, what: "sound" })).asset!.file;
      if (k !== "sound" && await x.sound(k === "voice" ? "separate" : k === "words" ? "listen" : "transcribe", { file: sound, ...(k === "words" ? { lang: p.lang, speech: true } : {}) })) queued++;
    };
    try {
      for (const k of usable) {
        if (k === "cuts") {
          const r = await core.req<{ cuts: number[] }>("POST", `${P}/cuts`, { file });
          const shots = partsOf({ ...p, cuts: r.cuts }, Number(p.length), "cuts");
          if (shots.length < 2) told.push(t("el.noCuts")); else for (const part of shots) await post("elements", { file, start: part.from, seconds: Number((part.to - part.from).toFixed(3)), what: "clip" });
        } else for (const part of k === "frame" && p.which === "at" ? parts.slice(0, 1) : parts) await one(k, part);
      }
      say([queued ? t("el.queued", { n: queued }) : last ? t("el.there") : told.length ? "" : t("el.done"), ...told, skipped ? t("el.skipped", { n: skipped }) : ""].filter(Boolean).join(" · "));
      if (!queued && last) wanted.current = typeof last === "string" ? last : (last as Asset).file;
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const nameOf = (f: string) => project?.assets.find((a) => a.file === f)?.name ?? baseName(f);
  const made = useMemo(() => {
    const list = project?.assets ?? [], ids = new Set(list.filter(elementOf).map((a) => a.id));
    return list.filter((a) => elementOf(a) || (a.parent && ids.has(a.parent) && ["vocals", "rest"].includes(a.label ?? ""))).sort((a, b) => (b.created ?? 0) - (a.created ?? 0));
  }, [project]);
  const newest = useRef<string | null>(null), wanted = useRef("");
  useEffect(() => {                    // a finished one shows itself
    if (!project) return;
    const asked = wanted.current && project.assets.find((a) => a.file === wanted.current), id = `${project.id}/${made[0]?.id ?? ""}`;
    if (asked) { wanted.current = ""; x.show(asked); } else if (newest.current?.startsWith(`${project.id}/`) && newest.current !== id && made[0]) x.show(made[0]);
    newest.current = id;
  }, [made, project, busy]);          // eslint-disable-line react-hooks/exhaustive-deps

  /** Where a result goes from here: the places made for it first. */
  const uses = (a: Asset): MenuItem[] => {
    const e = elementOf(a), nets = ((x.models as unknown as Record<string, { name: string }[]> | null)?.controlnet ?? []).map((m) => m.name);
    if (!e) return [];
    const beside = e.alone ? project?.assets.find((b) => { const f = elementOf(b); return !!f?.beside && f.src === e.src && Math.abs(f.start - e.start) < .01 && Math.abs(f.seconds - e.seconds) < .05; })?.file ?? "" : "";
    return [
      ...(a.kind === "video" && e.what === "grey" ? ((own) => (own.length ? [...(own.length > 1 ? [{ label: t("el.to.all", { n: own.length }), help: t("el.to.all.h"), on: () => { setFor(""); x.stage(own.map((m) => m.key)); } }] : []), ...own.map((m) => ({ label: own.length > 1 ? `${t("el.to.stage")} \u00b7 ${m.name.split(" \u00b7 ").pop()}` : t("el.to.stage"), help: t("el.to.stage.h"), on: () => { setFor(""); x.stage(m.key); } }))] : [{ label: t("el.to.stage"), help: t("el.to.stage.old"), on: () => say(t("el.to.stage.old")) }]))(x.moves.filter((m) => m.asset.id === a.id)) : []),
      ...(a.kind === "video" && (e.what === "grey" || e.what === "depth") ? [{ label: t(`el.to.${e.what}` as Key), on: () => x.give((q) => swapPatch(q, a, beside)) }] : []),
      ...(["depth", "pose", "edges", "gray"].includes(e.what) ? [{ label: t("el.to.control"), help: t("el.to.control.h"), on: () => x.give((q) => controlPatch(q, a.file, nets)) }] : []),
      ...(e.what === "face" ? [{ label: t("el.to.face"), on: () => x.give((q) => ({ ...toKind(q, "gen"), _mode: "gen", face_motion: { ...FACE_HOW, ...(a.params?.face ?? {}), src: e.src, start: e.start, mesh: a.file, seconds: Number((a.duration ?? e.seconds).toFixed(3)), lora: faceLoras(loraNames(x.models?.lora ?? []))[0] ?? "", strength: 1 } })) }] : []),
    ];
  };
  const api = project && ({ core, project, models: x.models, recipes: [], p: { ...p, file }, set, missing: [], shared: [], mode: "elements", joined: { head: false, tail: false }, own: () => null, follow: () => {}, pick: x.pick, drop: x.drop } as unknown as FormApi);
  const note = (n: Note, what: "drop" | "prompt") => {
    if (what === "drop") return set({ notes: ((p.notes ?? []) as Note[]).filter((y) => y.id !== n.id) });
    x.give((q) => { const k = isSwap(q) ? "custom_prompt" : "prompt", had = String(q[k] ?? ""); return { [k]: `${had}${had.trim() ? "\n\n" : ""}Camera: ${n.text}`, _before: had }; });
  };
  const a = x.shown && made.some((y) => y.id === x.shown!.id) ? x.shown : null, direct = a ? uses(a).filter((m): m is Exclude<MenuItem, "-"> => m !== "-") : [];
  return {
    render, busy, made, uses, file,
    send: (f: string) => { set({ file: f, from: 0, to: null, length: 0, cuts: [], cuts_of: "", pick: null, pick_at: undefined, who: "main" }); x.enter(); },
    /** For the 3D stage: how somebody in a video moves. */
    forStage: (who: string) => { set({ on: ["grey"], group: "motion", head: false }); setFor(who); x.enter(); },
    /** The source of a result, to look at both. */
    before: (r: Asset | null) => (r && elementOf(r) && r.kind !== "audio" && elementOf(r)!.what !== "frame" && known.has(elementOf(r)!.src) ? { file: elementOf(r)!.src, lead: elementOf(r)!.start, caption: nameOf(elementOf(r)!.src) } : null),
    form: api && <>{forWho && <div className="floor-from"><span className="grow">{t("el.for", { n: forWho })}</span><button type="button" className="ghost tiny" onClick={() => setFor("")}>×</button></div>}<ElementsForm api={api} jobs={x.jobs} fail={fail} on={on} notes={(p.notes ?? []) as Note[]} onNote={note} /></>,
    bar: a ? <div className="subbar desk-tabs"><span className="grow clip1" title={a.name}>{t("el.to")}</span>{direct.map((m, i) => <button key={i} className={i ? "" : "primary"} title={m.help} onClick={() => m.on?.()}>{m.label}</button>)}
      <button onClick={(e) => x.openMenu(e, x.menuOf(a), a.name)}>{t(direct.length ? "el.to.more" : "el.to.any")}</button></div> : null,
  };
}
