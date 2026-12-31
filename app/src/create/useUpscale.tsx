import { useEffect, useMemo, useRef, useState } from "react";
import type { Core, Job, ModelIndex } from "../lib/api";
import { useT } from "../i18n";
import { absPath, baseName, fileKind, fileUrl, type Asset, type Params, type Project } from "./model";
import type { FormApi } from "./ShotForm";
import { Thumb } from "./ui";
import type { View } from "./Monitor";
import { FpsSelect, UpscaleForm } from "./Upscale";

export const wasInterpolated = (a: Asset) => a.label === "rife" || a.params?.upscale?.upscaler === "rife";
export const isUpscaled = (a: Asset) => a.label === "rife" || a.label === "upscale";

/** The upscale page: clips and pictures brought in once, enlarged, interpolated, or both; a finished one can go on to interpolation. Kept per project. */
export function useUpscale(x: {
  core: Core; pid: string; project: Project | null; models: ModelIndex | null; defaults: Params | undefined; shown: Asset | null; show: (a: Asset) => void; enter: () => void;
  importFiles: () => Promise<Asset[]>; uploadFiles: (f: File[]) => Promise<Asset[]>; pick: FormApi["pick"]; drop: FormApi["drop"]; setText: (a: { title: string; body: string }) => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, project, say, fail } = x;
  const key = `fh.up.${x.pid}`, P = `/api/projects/${encodeURIComponent(x.pid)}/upscale`;
  const [own, setOwn] = useState<{ key: string; p: Params }>({ key: "", p: {} });
  useEffect(() => { try { setOwn({ key, p: JSON.parse(localStorage.getItem(key) ?? "{}") }); } catch { setOwn({ key, p: {} }); } }, [key]);
  useEffect(() => { if (own.key === key) localStorage.setItem(key, JSON.stringify(own.p)); }, [own, key]);
  const p: Params = useMemo(() => ({ ...x.defaults, ...own.p }), [x.defaults, own]);
  const set = (patch: Params) => setOwn((o) => ({ ...o, p: { ...o.p, ...patch } }));

  /** The project's files and what they are called. */
  const known = useMemo(() => new Map([...Object.values(project?.shots ?? {}).flatMap((s) => s.takes.map((k) => [k.file, `${s.name} · #${k.no}`] as const)), ...(project?.assets ?? []).map((a) => [a.file, a.name] as const)]), [project]);
  const items: string[] = (p._items ?? []).filter((f: string) => known.has(f));
  const add = (files: string[]) => setOwn((o) => ({ ...o, p: { ...o.p, _items: [...new Set([...(o.p._items ?? []), ...files.filter((f) => fileKind(f) !== "audio")])] } }));
  const nameOf = (f: string) => known.get(f) || baseName(f);

  const send = async (file: string, params: Params) => core.req<Job[]>("POST", P, { file, params: Object.fromEntries(Object.entries(params).filter(([k]) => !k.startsWith("_"))) });
  const render = async () => {
    if (!items.length) return say(t("up.need"));
    try {
      const js: Job[] = [];
      for (const f of items) js.push(...await send(f, p));
      say(t("ui.queued", { n: js.length > 1 ? `${js[0].title} (+${js.length - 1})` : js[0].title }));
    } catch (e) { fail(e); }
  };
  /** A finished upscale goes on to interpolation; nothing has to be chosen again. */
  const goOn = (a: Asset) => void send(a.file, { upscaler: "rife", interp_fps: p.interp_fps, crf: p.crf }).then((js) => say(t("ui.queued", { n: js[0].title }))).catch(fail);
  const command = async () => {
    if (!items.length) return say(t("up.need"));
    try {
      const r = await core.req<{ commands: string[][] }>("POST", `${P}/command`, { file: items[0], params: p });
      x.setText({ title: t("cmd.title"), body: r.commands.map((c) => c.map((a) => (/[\s"]/.test(a) || !a ? `"${a.replace(/"/g, '\\"')}"` : a)).join(" ")).join("\n\n") });
    } catch (e) { fail(e); }
  };

  const made = useMemo(() => (project?.assets ?? []).filter(isUpscaled).sort((a, b) => (b.created ?? 0) - (a.created ?? 0)), [project]);
  const newest = useRef<string | null>(null);
  useEffect(() => {                    // a finished one shows itself
    if (!project) return;
    const id = `${project.id}/${made[0]?.id ?? ""}`;
    if (newest.current?.startsWith(`${project.id}/`) && newest.current !== id && made[0]) x.show(made[0]);
    newest.current = id;
  }, [made, project]);          // eslint-disable-line react-hooks/exhaustive-deps

  /** What a result was made from: the clip that was brought in, also when it was enlarged and then interpolated. */
  const before = (a: Asset | null): View | null => {
    if (!a || !project || !isUpscaled(a)) return null;
    const same = (f: string) => f.replace(/\\/g, "/").toLowerCase();
    let file = "";
    for (let now: Asset | undefined = a, n = 0; now && isUpscaled(now) && n < 9; n++) {
      const src = same(String(now.params?.upscale?.input_path ?? ""));
      const from = [...known.keys()].find((f) => same(absPath(project, f)) === src);
      if (!from) break;
      file = from;
      now = project.assets.find((y) => y.file === from);
    }
    return file ? { url: fileUrl(core, project, file), file, caption: nameOf(file) } : null;
  };

  const api = project && ({
    core, project, models: x.models, recipes: [], p, set, missing: [], shared: [], joined: { head: false, tail: false }, own: () => null, follow: () => {},
    pick: x.pick, drop: x.drop,
  } as unknown as FormApi);
  const input = api && {
    ...api, pick: async () => { try { add((await x.importFiles()).map((a) => a.file)); } catch (e) { fail(e); } return ""; }, drop: async (f: File[]) => { add((await x.uploadFiles(f)).map((a) => a.file)); return ""; },
  } as FormApi;
  const rows = project && items.map((f) => { const a = project.assets.find((y) => y.file === f); return <div key={f} className={`take row ${a && a.id === x.shown?.id ? "on" : ""}`} onClick={() => a && x.show(a)}>
    <Thumb core={core} project={project} file={f} play /><div className="grow clip1" title={f}>{nameOf(f)}</div><button type="button" className="ghost tiny" title={t("slot.clear")} onClick={(e) => { e.stopPropagation(); set({ _items: items.filter((y) => y !== f) }); }}>×</button></div>; });
  const a = x.shown;
  return {
    render, command, made, before, goOn, send: (files: string[]) => { add(files); x.enter(); },
    form: api && input && <UpscaleForm api={api} input={input} onAdd={(f) => add([f])} rows={rows} />,
    bar: a && a.kind === "video" && isUpscaled(a) && !wasInterpolated(a) ? <div className="subbar desk-tabs"><span className="grow clip1">{t("up.goOn.h")}</span><FpsSelect value={p.interp_fps} set={(interp_fps) => set({ interp_fps })} /><button className="primary" onClick={() => goOn(a)}>{t("up.goOn")}</button></div> : null,
  };
}
