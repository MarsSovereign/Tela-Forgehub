import { useSys } from "../lib/sys";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Core, Job, ModelIndex, Settings, SettingsStatus, SystemInfo } from "../lib/api";
import { pickFolder, pickProgram } from "../lib/files";
import { LANGUAGES, useT, type Key } from "../i18n";
import { LlmPage } from "./Llm";
import { Library, Mcp, System } from "./Manage";
import "./settings.css";

const PAGES = ["perf", "paths", "library", "video", "sound", "ai", "queue", "ui", "mcp", "system", "about"] as const;
type Page = (typeof PAGES)[number];
const gb = (mib: number) => mib / 1024;
const n1 = (v: number) => String(Math.round(v * 10) / 10);

export interface PageProps { core: Core; s: Settings; set: (patch: Partial<Settings>) => Promise<void>; st: SettingsStatus | null; sys: SystemInfo | null }

/** The settings with what the core says about them; changes are stored at once. */
export function useStore({ core, settings, onChange, onModels, fail }: { core: Core; settings: Settings; onChange: (s: Settings) => void; onModels: (m: ModelIndex) => void; fail: (e: unknown) => void }) {
  const [st, setSt] = useState<SettingsStatus | null>(null);
  const [saved, setSaved] = useState(0);
  const status = useCallback(() => core.req<SettingsStatus>("GET", "/api/settings/status").then(setSt).catch(fail), [core, fail]);
  useEffect(() => { void status(); }, [status, settings.tela_exe, settings.ffmpeg]);
  const latest = useRef({ onChange, onModels, fail });
  latest.current = { onChange, onModels, fail };
  const set = useCallback(async (patch: Partial<Settings>) => {
    const { onChange, onModels, fail } = latest.current;
    try {
      onChange(await core.req<Settings>("PUT", "/api/settings", patch));
      setSaved((n) => n + 1);
      if (patch.model_roots) onModels(await core.req<ModelIndex>("GET", "/api/models"));
      await status();
    } catch (e) { fail(e); }
  }, [core, status]);
  const rescan = async () => { onModels(await core.req<ModelIndex>("GET", "/api/models?refresh=true")); await status(); };
  return { st, set, saved, rescan };
}

/** Every change is stored at once; text fields when they lose focus or on Enter. */
export function SettingsPage({ core, settings, jobs, onChange, onModels, onClose, onSetup, fail, seek }: {
  core: Core; settings: Settings; jobs: Job[]; onChange: (s: Settings) => void; onModels: (m: ModelIndex) => void; onClose: () => void; onSetup: () => void; fail: (e: unknown) => void; seek?: string;
}) {
  const t = useT();
  const sys = useSys();
  const [page, setPage] = useState<Page>(() => { const p = localStorage.getItem("fh.settings") as Page; return PAGES.includes(p) ? p : "perf"; });
  const { st, set, saved, rescan } = useStore({ core, settings, onChange, onModels, fail });
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  // Leaving a field stores it, so do that before the page goes away.
  const close = useRef(() => {});
  close.current = () => { (document.activeElement as HTMLElement | null)?.blur(); onClose(); };
  // Escape works wherever the focus is, and no shortcut reaches the workspace behind.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopImmediatePropagation(); close.current(); } else if (!box.current?.contains(e.target as Node)) e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  const props: PageProps = { core, s: settings, set, st, sys };
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && close.current()} onKeyDown={(e) => e.stopPropagation()}>
      <div className="set" ref={box} tabIndex={-1} role="dialog" aria-label={t("top.settings")}>
        <nav>
          <h3>{t("top.settings")}</h3>
          {PAGES.map((p) => <button key={p} className={p === page ? "on" : ""} onClick={() => { setPage(p); localStorage.setItem("fh.settings", p); }}>{t(`set.p.${p}` as Key)}</button>)}
          <span className="grow" />
          {saved > 0 && <span className="set-saved" key={saved}>✓ {t("set.saved")}</span>}
        </nav>
        <main key={page}>
          <header><h2>{t(`set.p.${page}` as Key)}</h2><span className="grow" /><button className="ghost" title={t("ui.close")} onClick={() => close.current()}>✕</button></header>
          <div className="set-body">
            {page === "perf" && <Perf {...props} />}
            {page === "paths" && <Paths {...props} rescan={rescan} fail={fail} />}
            {page === "library" && <Library {...props} jobs={jobs} fail={fail} seek={seek} />}
            {page === "mcp" && <Mcp {...props} fail={fail} />}
            {page === "system" && <System {...props} jobs={jobs} fail={fail} onSetup={onSetup} />}
            {page === "video" && <Video {...props} />}
            {page === "sound" && <Sound {...props} />}
            {page === "ai" && <LlmPage {...props} />}
            {page === "queue" && <Queue {...props} />}
            {page === "ui" && <Interface {...props} />}
            {page === "about" && <About {...props} />}
          </div>
        </main>
      </div>
    </div>
  );
}

// ---- parts --------------------------------------------------------------------------------------------------
export function Row({ label, help, wide, children }: { label: string; help?: string; wide?: boolean; children: React.ReactNode }) {
  return <section className={`set-row ${wide ? "wide" : ""}`}><div className="set-l"><b>{label}</b>{help && <p>{help}</p>}</div><div className="set-c">{children}</div></section>;
}

export function Seg<T extends string | number>({ value, options, onChange }: { value: T; options: [T, string, string?][]; onChange: (v: T) => void }) {
  return <div className="set-seg">{options.map(([v, l, sub]) => <button key={v} className={v === value ? "on" : ""} onClick={() => onChange(v)}>{l}{sub && <small>{sub}</small>}</button>)}</div>;
}

export function Text({ value, onSave, ...rest }: { value: string; onSave: (v: string) => void } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const save = () => { const x = v.trim().replace(/^"|"$/g, ""); if (x !== value) onSave(x); else setV(value); };
  return <input spellCheck={false} {...rest} value={v} onChange={(e) => setV(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === "Enter" && save()} />;
}

/** A slider that stores its value when let go, with the number editable beside it. */
function Slide({ value, min, max, step, unit, onSave }: { value: number; min: number; max: number; step: number; unit: string; onSave: (v: number) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  const save = () => { const x = Math.max(min, Math.min(max, v || min)); setV(x); if (x !== value) onSave(x); };
  return (
    <div className="set-slide">
      <input type="range" min={min} max={max} step={step} value={v} onChange={(e) => setV(Number(e.target.value))} onPointerUp={save} onKeyUp={save} onBlur={save} />
      <input type="number" min={min} max={max} step={step} value={v} onChange={(e) => setV(Number(e.target.value))} onBlur={save} onKeyDown={(e) => e.key === "Enter" && save()} /><span className="dim">{unit}</span>
    </div>
  );
}

export function PathField({ value, placeholder, folder, onSave, note, bad }: { value: string; placeholder?: string; folder?: boolean; onSave: (v: string) => void; note?: string; bad?: boolean }) {
  const t = useT();
  const pick = async () => { const p = await (folder ? pickFolder() : pickProgram()); if (p) onSave(p); };
  return <>
    <div className="set-path"><Text value={value} placeholder={placeholder} onSave={onSave} /><button onClick={() => void pick()}>{t("set.browse")}</button></div>
    {note && <div className={`set-note ${bad ? "bad" : ""}`}>{note}</div>}
  </>;
}

// ---- pages --------------------------------------------------------------------------------------------------
function Perf({ s, set, st, sys }: PageProps) {
  const t = useT();
  const card = sys?.gpus[s.gpu_device];
  const total = card ? Math.round(gb(card.mem_total)) : 24;
  const used = card ? gb(card.mem_used) : 0;
  const tiers = st?.vram_tiers;
  const ram = sys?.host.ram_total ? Math.floor(gb(sys.host.ram_total)) : 64;
  const pct = (v: number) => `${Math.min(100, (v / total) * 100)}%`;
  return <>
    <p className="set-lead">{t("set.perf.h")}</p>
    <Row label={t("set.gpu")}>
      {(sys?.gpus.length ?? 0) > 1
        ? <select value={s.gpu_device} onChange={(e) => set({ gpu_device: Number(e.target.value) })}>{sys!.gpus.map((g, i) => <option key={i} value={i}>{i} · {g.name} · {Math.round(gb(g.mem_total))} GB</option>)}</select>
        : <div className="set-value">{card ? `${card.name} · ${total} GB` : "—"}</div>}
    </Row>
    <Row label={t("set.vram")} help={t("set.vram.h")} wide>
      <Seg value={s.vram_budget_gb} onChange={(v) => set({ vram_budget_gb: v })} options={[[0, t("set.auto")],
        ...(tiers?.low ? ([["low", tiers.low], ["mid", tiers.mid], ["high", tiers.high], ["full", total]] as [string, number][]).map(([k, v]) => [v, t(`set.${k}` as Key), `${n1(v)} GB`] as [number, string, string]) : [])]} />
      <div className="set-bar" title={t("set.used", { n: n1(used) })}><i style={{ width: pct(used) }} />{s.vram_budget_gb > 0 && <b style={{ left: pct(s.vram_budget_gb) }} />}</div>
      <div className="set-note">{s.vram_budget_gb ? "" : `${t("set.vram.autoH")} · `}{t("set.used", { n: n1(used) })} / {total} GB</div>
      {s.vram_budget_gb > 0 && <Slide value={s.vram_budget_gb} min={3} max={total} step={0.5} unit="GB" onSave={(v) => set({ vram_budget_gb: v })} />}
    </Row>
    <Row label={t("set.ram")} help={t("set.ram.h")} wide>
      <Seg value={s.ram_budget_gb > 0 ? 1 : 0} onChange={(v) => set({ ram_budget_gb: v ? Math.max(4, Math.floor(ram * 0.75)) : 0 })} options={[[0, t("set.auto")], [1, t("set.limited")]]} />
      {s.ram_budget_gb > 0 && <Slide value={s.ram_budget_gb} min={4} max={ram} step={1} unit="GB" onSave={(v) => set({ ram_budget_gb: v })} />}
    </Row>
    <Row label={t("set.spill")} help={t("set.spill.h")} wide>
      <PathField folder value={s.spill_dir} placeholder={t("set.spill.ph")} onSave={(v) => set({ spill_dir: v })}
        note={s.spill_dir && st?.spill.path === s.spill_dir ? (st.spill.found ? t("set.free", { f: st.spill.free_gb }) : t("set.noDir")) : ""} bad={!!st && !st.spill.found} />
    </Row>
    <Row label={t("set.limit")} help={t("set.limit.h")} wide>
      <Seg value={s.gpu_limit} onChange={(v) => set({ gpu_limit: v })} options={[[0, t("set.limit.off")], ...[90, 80, 70, 60].map((v) => [v, `${v}%`] as [number, string])]} />
    </Row>
    <Row label={t("set.text")} help={t("set.text.h")}>
      <select value={s.text_quant} onChange={(e) => set({ text_quant: e.target.value })}>{["auto", "int8", "int4", "w4a8", "w4a16", "nvfp4", "nvfp4a8"].map((q) => <option key={q} value={q}>{t(`set.q.${q}` as Key)}</option>)}</select>
    </Row>
  </>;
}

/** The folders with models: the first receives, the others are read. */
export function Roots({ s, set, st, rescan, fail }: Pick<PageProps, "s" | "set" | "st"> & { rescan: () => Promise<void>; fail: (e: unknown) => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const roots = s.model_roots;
  const add = async () => { const p = await pickFolder(); if (p && !roots.includes(p)) set({ model_roots: [...roots, p] }); };
  const scan = async () => { setBusy(true); try { await rescan(); } catch (e) { fail(e); } finally { setBusy(false); } };
  return <>
      <div className="set-list">
        {roots.map((r, i) => {
          const x = st?.roots.find((y) => y.path === r);
          return (
            <div key={r} className="set-item">
              <div><span className="set-p">{r}</span>{i === 0 && <span className="badge">{t("set.main")}</span>}
                {x && <div className={`set-note ${x.found || r === st?.own.models ? "" : "bad"}`}>{x.found ? t("set.rootInfo", { n: x.files, s: x.size_gb, f: x.free_gb }) : t(r === st?.own.models ? "set.rootSoon" : "set.noDir")}</div>}</div>
              <span className="set-acts">
                <button className="ghost" title={t("set.up")} disabled={!i} onClick={() => set({ model_roots: roots.map((y, j) => (j === i - 1 ? r : j === i ? roots[i - 1] : y)) })}>↑</button>
                <button className="ghost" title={t("set.remove")} disabled={roots.length < 2} onClick={() => set({ model_roots: roots.filter((_, j) => j !== i) })}>✕</button>
              </span>
            </div>
          );
        })}
      </div>
      <div className="btnrow"><button onClick={() => void add()}>＋ {t("set.add")}</button>{st && !roots.includes(st.own.models) && <button title={st.own.models} onClick={() => set({ model_roots: [st.own.models, ...roots] })}>＋ {t("set.addOwn")}</button>}<button disabled={busy} onClick={() => void scan()}>{busy ? "…" : t("set.rescan")}</button></div>
  </>;
}

function Paths({ s, set, st, sys, rescan, fail }: PageProps & { rescan: () => Promise<void>; fail: (e: unknown) => void }) {
  const t = useT();
  return <>
    <Row label={t("set.projects")} help={t("set.projects.h")} wide>
      <PathField folder value={s.projects_dir} placeholder={st?.projects.own} onSave={(v) => set({ projects_dir: v })} note={st ? (st.projects.found ? t("set.free", { f: st.projects.free_gb }) : t("set.projects.new")) : ""} />
    </Row>
    <Row label={t("set.tela")} wide>
      <PathField value={s.tela_exe} onSave={(v) => set({ tela_exe: v })} note={sys ? (sys.tela_found ? `✓ ${sys.tela_version}` : t("set.missing")) : ""} bad={!!sys && !sys.tela_found} />
    </Row>
    <Row label={t("set.roots")} help={t("set.roots.h")} wide><Roots s={s} set={set} st={st} rescan={rescan} fail={fail} /></Row>
    <Row label={t("set.output")} help={t("set.output.h")} wide>
      <PathField folder value={s.output_dir} onSave={(v) => set({ output_dir: v })} note={st ? (st.output.found ? t("set.free", { f: st.output.free_gb }) : t("set.newDir")) : ""} />
    </Row>
    <Row label={t("set.ffmpeg")} wide>
      <PathField value={s.ffmpeg} placeholder={t("set.ffmpeg.ph")} onSave={(v) => set({ ffmpeg: v })} note={st ? (st.ffmpeg.path ? `✓ ${st.ffmpeg.version} · ${st.ffmpeg.path}` : t("set.missing")) : ""} bad={!!st && !st.ffmpeg.path} />
    </Row>
    <Row label={t("set.blender")} help={t("set.blender.h")} wide>
      <PathField value={s.blender} placeholder="blender.exe" onSave={(v) => set({ blender: v })} note={s.blender ? s.blender : t("set.missing")} />
    </Row>
  </>;
}

function Sound({ core, s, set, st }: PageProps) {
  const t = useT();
  const [state, setState] = useState<{ ace: { loaded: boolean }; voice: { loaded: boolean } } | null>(null);
  useEffect(() => { void core.req<typeof state>("GET", "/api/engines").then(setState).catch(() => {}); }, [core]);
  const loaded = !!state && (state.ace.loaded || state.voice.loaded);
  const row = (k: "ace_exe" | "voice_exe" | "audio_python" | "vocal_model" | "whisper_model", folder = false) => (
    <Row key={k} label={t(`set.${k}`)} help={t(`set.${k}.h`)} wide>
      <PathField folder={folder} value={s[k]} placeholder={st?.sound_auto[k] ?? ""} onSave={(v) => set({ [k]: v })} note={st ? (st.sound[k] ? "✓" : t("set.missing")) : ""} bad={!!st && !st.sound[k]} />
    </Row>);
  return <>
    {row("ace_exe")}{row("voice_exe")}{row("audio_python")}{row("vocal_model")}{row("whisper_model", true)}
    <Row label={t("set.engines")} help={t("set.engines.h")}><button disabled={!loaded} onClick={() => void core.req<typeof state>("POST", "/api/engines/release").then(setState)}>{t(loaded ? "set.release" : "set.released")}</button></Row>
  </>;
}

function Video({ s, set }: PageProps) {
  const t = useT();
  return <>
    <Row label={t("set.codec")} help={t("set.codec.h")} wide>
      <Seg value={s.video_codec} onChange={(v) => set({ video_codec: v })} options={[["libx264", t("set.c.libx264")], ["h264_nvenc", t("set.c.h264_nvenc")], ["auto", t("set.auto")]]} />
    </Row>
    {s.video_codec === "h264_nvenc" && <Row label={t("set.preset")} help={t("set.preset.h")} wide>
      <Seg value={s.video_preset} onChange={(v) => set({ video_preset: v })} options={["p1", "p2", "p3", "p4", "p5", "p6", "p7"].map((p) => [p, p])} />
    </Row>}
    <p className="set-lead">{t("set.crf.h")}</p>
  </>;
}

const KEYS: [string, string[]][] = [
  ["draft", ["Ctrl+↵", "Ctrl+Shift+↵"]], ["new", ["Ctrl+N"]], ["undo", ["Ctrl+Z", "Ctrl+Y"]], ["play", ["Space"]], ["step", ["← →", "Shift+← →"]], ["shot", ["↑", "↓"]], ["take", ["[", "]"]],
  ["compare", ["C"]], ["grab", ["F"]], ["mark", ["I", "O"]], ["split", ["S"]], ["note", ["N"]], ["panels", ["Ctrl+B", "Ctrl+Alt+B", "Ctrl+J"]], ["focus", ["Shift+F"]], ["hw", ["Ctrl+Shift+H"]], ["manual", ["F1"]],
];

function Queue({ core, s, set }: PageProps) {
  const t = useT();
  const [note, setNote] = useState<{ text: string; bad?: boolean } | null>(null);
  const test = () => core.req<Record<string, string>>("POST", "/api/notify/test", {})
    .then((r) => { const bad = Object.values(r).filter(Boolean).join(" · "); setNote(bad ? { text: bad, bad: true } : { text: t("set.notifyOk") }); }, (e: Error) => setNote({ text: e.message, bad: true }));
  const onOff = (v: boolean, save: (v: boolean) => void) => <Seg value={v ? 1 : 0} onChange={(x) => save(!!x)} options={[[1, t("opt.on")], [0, t("opt.off")]]} />;
  return <>
    <Row label={t("set.sound")} help={t("set.sound.h")}>{onOff(s.notify_sound, (v) => set({ notify_sound: v }))}</Row>
    <Row label={t("set.desktop")} help={t("set.desktop.h")}>{onOff(s.notify_desktop, (v) => set({ notify_desktop: v }))}</Row>
    <div className="btnrow"><button onClick={() => void test()}>{t("set.notifyTest")}</button>{note && <span className={`set-note ${note.bad ? "bad" : ""}`}>{note.text}</span>}</div>
    <p className="set-lead">{t("set.off.h")}</p>
  </>;
}

function Interface({ s, set }: PageProps) {
  const t = useT();
  return <>
    <Row label={t("set.lang")}><Seg value={s.language} onChange={(v) => set({ language: v })} options={Object.entries(LANGUAGES)} /></Row>
    <Row label={t("set.theme")}><Seg value={s.theme} onChange={(v) => set({ theme: v })} options={(["dark", "light", "auto"] as const).map((k) => [k, t(`set.theme.${k}`)])} /></Row>
    <Row label={t("set.keys")} wide>
      <div className="set-keys">{KEYS.map(([k, keys]) => <div key={k}><span>{t(`set.k.${k}` as Key)}</span><span>{keys.map((x) => <kbd key={x}>{x}</kbd>)}</span></div>)}</div>
    </Row>
  </>;
}

/** Where the projects are kept, with everything else of the user's. */
function About({ st, sys }: PageProps) {
  const t = useT();
  return <>
    <Row label={t("set.version")}><div className="set-value">{st?.version ?? "…"}</div></Row>
    <Row label="tela"><div className="set-value">{sys?.tela_version || "—"}</div></Row>
  </>;
}
