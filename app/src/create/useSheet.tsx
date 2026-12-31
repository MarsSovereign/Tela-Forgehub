import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type Core, type Job, type ModelIndex } from "../lib/api";
import { useT, type Key } from "../i18n";
import { SHEET, SheetForm, sheetOf, SheetStage, type Figures, type Made, type Sheet } from "./CharacterSheet";
import { isIdeogram } from "./ImageForm";
import type { Asset, Params, Project } from "./model";
import type { FormApi } from "./ShotForm";
import type { MenuItem } from "./ui";
import { LAST, OF_ONE } from "./usePictures";

/** Settings of the picture page that say how a picture is made, not what is in it. */
export const howOf = (p: Params): Params => Object.fromEntries(Object.entries(p).filter(([k]) => !OF_ONE.has(k) && !k.startsWith("_")));

/** The character sheet page. Its settings are kept per project; the model starts as the one last used for pictures. */
export function useSheet(x: {
  core: Core; pid: string; project: Project | null; models: ModelIndex | null; defaults: Params | undefined; pictures: Params; on: boolean; shown: Asset | null; show: (a: Asset) => void; enter: () => void;
  pick: FormApi["pick"]; drop: FormApi["drop"]; asCharacter: (file: string) => void; menuOf: (a: Asset) => MenuItem[]; openMenu: (e: React.MouseEvent, items: MenuItem[], title: string) => void;
  setText: (a: { title: string; body: string }) => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, project, say, fail } = x;
  const key = `fh.sheet.${x.pid}`, P = `/api/projects/${encodeURIComponent(x.pid)}/sheet`;
  const [own, setOwn] = useState<{ key: string; p: Params }>({ key: "", p: {} }), [missing, setMissing] = useState<string[]>([]);
  const [made, setMade] = useState<Made | null>(null), [figures, setFigures] = useState<Figures | null>(null), [plan, setPlan] = useState(true);
  useEffect(() => {
    const read = (k: string) => JSON.parse(localStorage.getItem(k) ?? "null") as Params | null;
    try { setOwn({ key, p: read(key) ?? howOf(read(LAST) ?? {}) }); } catch { setOwn({ key, p: {} }); }
    setMissing([]); setPlan(true);
  }, [key]);
  useEffect(() => { if (own.key === key) localStorage.setItem(key, JSON.stringify(own.p)); }, [own, key]);
  const p: Params = useMemo(() => ({ ...x.defaults, ...own.p, sheet: { ...SHEET, ...own.p.sheet } }), [x.defaults, own]);
  const sheet = p.sheet as Sheet;
  const set = (patch: Params) => {
    setOwn((o) => ({ ...o, p: { ...o.p, ...patch } }));
    const now = (patch.sheet as Sheet | undefined);
    setMissing((m) => m.filter((k) => !(k in patch) && !(now && (k === "sheet_person" ? now.person : k === "sheet_views" && now.views.length))));
    if (now) setPlan(true);
  };
  useEffect(() => { if (x.on && !figures) void core.req<Figures>("GET", "/api/sheet/figures").then(setFigures).catch(fail); }, [x.on, figures, core]);          // eslint-disable-line react-hooks/exhaustive-deps
  const ask = JSON.stringify({ sheet, params: { checkpoint: p.checkpoint } });
  useEffect(() => {
    if (!x.on) return;
    let live = true;
    const wait = setTimeout(() => void core.req<Made>("POST", "/api/sheet/preview", JSON.parse(ask)).then((m) => live && setMade(m)).catch(fail), 150);
    return () => { live = false; clearTimeout(wait); };
  }, [ask, x.on, core]);          // eslint-disable-line react-hooks/exhaustive-deps

  const body = (over?: Params) => { const { sheet: q, ...params } = over ?? p; return { sheet: q, person: (q as Sheet).person, params }; };
  const refused = (e: unknown) => {
    const need = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
    if (!need) return fail(e);
    setMissing(need);
    say(t("need.title", { x: need.map((k) => t(`f.${k}` as Key)).join(" / ") }));
  };
  const render = async (over?: Params) => {
    try {
      const js = await core.req<Job[]>("POST", `${P}/render`, body(over));
      say(t("ui.queued", { n: js.length > 1 ? `${js[0].title} (+${js.length - 1})` : js[0].title }));
      setPlan(false);
    } catch (e) { refused(e); }
  };
  const command = async () => {
    try {
      const r = await core.req<{ commands: string[][] }>("POST", `${P}/command`, body());
      x.setText({ title: t("cmd.title"), body: r.commands.map((c) => c.map((a) => (/[\s"]/.test(a) || !a ? `"${a.replace(/"/g, '\\"')}"` : a)).join(" ")).join("\n\n") });
    } catch (e) { refused(e); }
  };
  const results = useMemo(() => (project?.assets ?? []).filter(sheetOf).sort((a, b) => (b.created ?? 0) - (a.created ?? 0)), [project]);
  const newest = useRef<string | null>(null);
  useEffect(() => {                    // a finished one shows itself
    if (!project) return;
    const id = `${project.id}/${results[0]?.id ?? ""}`;
    if (newest.current?.startsWith(`${project.id}/`) && newest.current !== id && results[0]) { x.show(results[0]); if (x.on) setPlan(false); }
    newest.current = id;
  }, [results, project]);          // eslint-disable-line react-hooks/exhaustive-deps

  const items = (a: Asset): MenuItem[] => (!sheetOf(a) ? [] : [
    { label: t("act.again"), help: t("sheet.again.h"), on: () => { x.enter(); void render({ ...a.params, seed: -1, batch_count: 1 }); } },
    { label: t("img.load"), help: t("sheet.load.h"), on: () => { const q = sheetOf(a)!; setOwn({ key, p: { ...howOf(a.params!), sheet: { ...SHEET, ...q } } }); setMissing([]); setPlan(true); x.enter(); } },
  ]);
  const api = project && ({ core, project, models: x.models, recipes: [], p, set, missing, shared: [], mode: "image", joined: { head: false, tail: false }, own: () => null, follow: () => {}, pick: x.pick, drop: x.drop, say } as unknown as FormApi);
  const a = !plan && x.shown && sheetOf(x.shown) ? x.shown : null;
  return {
    render: () => void render(), command: () => void command(), results, items, plan, setPlan,
    send: (person: string) => { set({ sheet: { ...sheet, person } }); x.enter(); },
    stage: <SheetStage made={made} figures={figures} onWidths={(widths) => set({ sheet: { ...sheet, widths } })} />,
    form: api && <SheetForm api={api} made={made} figures={figures} ideogram={isIdeogram(p)} onTakeModel={() => { set(howOf(x.pictures)); say(t("sheet.taken")); }} />,
    bar: a ? <div className="subbar desk-tabs"><span className="grow clip1" title={a.name}>{t("sheet.then")}</span><button className="primary" onClick={() => x.asCharacter(a.file)}>{t("sheet.toChar")}</button>
      <button onClick={(e) => x.openMenu(e, x.menuOf(a), a.name)}>{t("el.to.more")}</button></div> : null,
  };
}
