import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type Core, type Job, type ModelIndex } from "../lib/api";
import { useT, type Key } from "../i18n";
import { imageFrame, songBrief } from "./prompts";
import { ImageForm, isIdeogram, paperRatio, toolOf } from "./ImageForm";
import { fileKind, fileUrl, namedIn, routeLabel, splitRef, type Asset, type Params, type Project, type RecipeRow, type Route } from "./model";
import type { FormApi } from "./ShotForm";
import { GetFinder, useFinder } from "./finder";
import { BoxStage, FrameStage, MaskStage, type Finding, type LayoutBox, type MaskHandle } from "./Stage";
import { briefOf } from "./story";
import type { MenuItem } from "./ui";
import { sure } from "./ui";


/** What a new project's form starts from: the model and settings used last, without what belongs to one picture. */
export const LAST = "fh.image.last";
export const OF_ONE = new Set(["prompt", "prompt_neg", "image_submode", "canvas_path", "mask_path", "ref_image", "ref_images", "outpaint", "box_edit", "layout_boxes", "facefix", "seed", "aspect", "size"]);

/** The picture workspace: its form, the editors on the picture, and what a picture's menu offers. The form is kept per project. */
export function usePictures(x: {
  core: Core; pid: string; jobs: Job[]; project: Project | null; models: ModelIndex | null; recipes: RecipeRow[]; setRecipes: (r: RecipeRow[]) => void; defaults: Params | undefined; sizes: Record<string, Record<string, string>>; shown: Asset | null;
  show: (a: Asset | null) => void; enter: () => void; upload: (files: { name: string; blob: Blob }[], source?: string) => Promise<Asset[]>; pick: FormApi["pick"]; drop: FormApi["drop"]; library: () => void;
  setAsk: (a: { title: string; initial: string; onDone: (v: string) => void } | null) => void; setText: (a: { title: string; body: string }) => void; setCover: (song: Asset, file: string) => void; setFilmCover: (route: Route, file: string) => void; say: (m: string) => void; fail: (e: unknown) => void;
}) {
  const t = useT();
  const { core, project, say, fail } = x;
  const key = `fh.image.${x.pid}`;
  const [own, setOwn] = useState<{ key: string; p: Params }>({ key: "", p: {} });
  const [missing, setMissing] = useState<string[]>([]);
  const [writing, setWriting] = useState(false);
  const [sel, setSel] = useState(0);
  const [edit, setEdit] = useState(true);                       // the editor, or the result
  const mask = useRef<MaskHandle>(null);
  useEffect(() => { try { setOwn({ key, p: JSON.parse(localStorage.getItem(key) ?? localStorage.getItem(LAST) ?? "{}") }); } catch { setOwn({ key, p: {} }); } setMissing([]); }, [key]);
  useEffect(() => {
    if (own.key !== key) return;
    localStorage.setItem(key, JSON.stringify(own.p));
    if (own.p.checkpoint) localStorage.setItem(LAST, JSON.stringify(Object.fromEntries(Object.entries(own.p).filter(([k]) => !OF_ONE.has(k) && (!k.startsWith("_") || k === "_recipe")))));
  }, [own, key]);
  const p: Params = useMemo(() => ({ ...x.defaults, ...own.p }), [x.defaults, own]);
  const now = useRef(p);
  now.current = p;
  const set = useCallback((patch: Params) => { setOwn((o) => ({ ...o, p: { ...o.p, ...patch } })); setMissing((m) => m.filter((k) => !(k in patch))); if (["image_submode", "canvas_path", "outpaint", "box_edit", "layout_boxes"].some((k) => k in patch)) setEdit(true); }, []);
  const P = `/api/projects/${encodeURIComponent(x.pid)}`;
  const tool = toolOf(p), ideo = isIdeogram(p);
  const song = project?.assets.find((a) => a.id === p._song) ?? null;            // the picture is to be its cover
  const film = project?.routes.find((r) => r.id === p._film) ?? null;              // … or this film's
  const target = song ? { name: song.name, cover: song.cover ?? "", use: (f: string) => x.setCover(song, f) } : film ? { name: routeLabel(project!, film), cover: film.publish?.picture ?? "", use: (f: string) => x.setFilmCover(film, f) } : null;

  /** Paint not saved yet becomes a file of the project: of the inpaint tab, or (`part`) of the edit of one part. */
  const commit = async (from: Promise<Blob | null>, canvas: string, part: boolean): Promise<Params> => {
    const blob = await from;
    if (!blob) return {};
    const [a] = await x.upload([{ name: "mask.png", blob }], "mask");
    if (!a || (part ? now.current.box_edit?.src : now.current.canvas_path) !== canvas) return {};
    const patch: Params = part ? { box_edit: { ...now.current.box_edit, mask: a.file } } : { mask_path: a.file };
    setOwn((o) => ({ ...o, p: { ...o.p, ...patch } }));
    return patch;
  };
  // The other tabs keep their pictures for later; only the inpaint tab sends its canvas.
  const ready = async () => ({ ...now.current, ...(mask.current ? await commit(mask.current.blob(), src, tool === "box") : {}), ...(toolOf(now.current) === "inpaint" ? {} : { canvas_path: "", mask_path: "" }) });
  const refused = (e: unknown) => {
    const need = e instanceof ApiError ? (e.detail as { missing?: string[] } | null)?.missing : null;
    if (need) { setMissing(need); say(t("need.title", { x: need.map((k) => t((k === "outpaint" || k === "box_edit" ? "img.need." + k : `f.${k}`) as Key)).join(" / ") })); }
    else fail(e);
  };
  const render = async (over: Params = {}, parent = "") => {
    try {
      const params = Object.keys(over).length ? over : await ready();
      const js = await core.req<Job[]>("POST", `${P}/images/render`, { params, parent: parent || (params === over ? "" : song?.id ?? ""), ...(params !== over && target ? { name: `${target.name} · ${t("cover.name")}` } : {}) });
      say(t("ui.queued", { n: js.length > 1 ? `${js[0].title} (+${js.length - 1})` : js[0].title }));
      setEdit(false);
    } catch (e) { refused(e); }
  };
  const command = async () => {
    try {
      const r = await core.req<{ commands: string[][] }>("POST", `${P}/images/command`, { params: await ready() });
      x.setText({ title: t("cmd.title"), body: r.commands.map((c) => c.map((a) => (/[\s"]/.test(a) || !a ? `"${a.replace(/"/g, '\\"')}"` : a)).join(" ")).join("\n\n") });
    } catch (e) { refused(e); }
  };
  // a finished picture shows itself when results are being looked at
  const made = useMemo(() => (project?.assets ?? []).filter((a) => a.source === "generated" && a.kind === "image").sort((a, b) => (b.created ?? 0) - (a.created ?? 0)), [project]);
  const newest = useRef<string | null>(null);
  useEffect(() => {
    if (!project) return;
    const id = `${project.id}/${made[0]?.id ?? ""}`;
    if (newest.current?.startsWith(`${project.id}/`) && newest.current !== id && made[0] && (!edit || tool === "standard")) x.show(made[0]);
    newest.current = id;
  }, [made, project]);          // eslint-disable-line react-hooks/exhaustive-deps

  const write = async () => {
    const refs: string[] = (p.ref_images ?? []).filter(Boolean);
    const named = namedIn(p.prompt, project?.characters);
    const user = [song ? songBrief(song, String(p.prompt ?? "")) : p.prompt, named.length ? `Keep these names exactly as they are written, they are replaced later: ${named.map((c) => `@${c.name}${c.desc ? ` (${c.desc})` : ""}`).join(", ")}` : "", song ? "" : briefOf(project)].filter(Boolean).join("\n");
    const part = tool === "outpaint" || tool === "box", bare = !song && !String(p.prompt ?? "").trim();
    const boxed = ideo && tool === "layout" && ((p.layout_boxes ?? []) as LayoutBox[]).some((b) => b.text || b.desc);
    // an edit needs a wish; past the edges and around the boxes the picture goes on by itself
    if (bare && (tool === "box" || (!refs.length && tool !== "outpaint" && !boxed))) return say(t(tool === "box" ? "ai.needWish" : "ai.needDraft"));
    setWriting(true);
    try {
      const q = await ready(), canvas = tool === "inpaint" ? String(q.canvas_path ?? "") : "";
      const more = { image_submode: tool === "inpaint" ? "inpaint" : "standard", facefix: !!p.facefix, aspect: p.aspect, canvas, mask: canvas ? q.mask_path ?? "" : "", layout_boxes: tool === "layout" ? p.layout_boxes ?? [] : [] };
      const r = ideo || part ? await core.req<Params>("POST", `${P}/images/magic-prompt`, { params: { ...q, prompt: user } })
        : refs.length || canvas ? await core.req<Params>("POST", `${P}/write/write`, { mode: "image", images: refs.map((f) => splitRef(f).file), user_text: user, ...more })
          : await core.req<Params>("POST", `${P}/write/polish`, { mode: "image", raw_text: user, ...more });
      set({ prompt: r.prompt, _before: p.prompt ?? "" });
      say(t("ai.done"));
    } catch (e) { refused(e); } finally { setWriting(false); }
  };

  const recipe = (path: string, method: "POST" | "PUT" | "DELETE", body: unknown, then: string) => void core.req<RecipeRow[]>(method, path, body).then((r) => { x.setRecipes(r); set({ _recipe: then }); }).catch(fail);
  const refs = (p.ref_images ?? []).filter(Boolean).length;
  const api: FormApi | null = project && {
    core, project, models: x.models, recipes: x.recipes.filter((r) => r.kind === "image"), p, set, missing, pick: x.pick, drop: x.drop, shared: [], mode: "image", joined: { head: false, tail: false }, own: () => null, follow: () => {},
    still: { size: ideo ? "" : x.models?.checkpoint?.find((m) => m.name === p.checkpoint)?.role === "image" ? t("img.refOwn") : refs > 2 ? "0.5 MP" : "0.92 MP", tag: (n) => (ideo ? `image ${tool === "box" ? n + 1 : n}` : `<Picture ${n}>`) },
    writing, write: () => void write(), library: x.library, paintMask: () => {}, importWorkflow: null,
    frame: () => imageFrame(p),
    keepPrompt: () => void core.req("POST", "/api/prompts", { text: p.prompt, kind: "image" }).then(() => say(t("lib.saved"))).catch(fail),
    setRecipes: x.setRecipes, say,
    saveRecipe: () => x.setAsk({ title: t("recipe.saveName"), initial: p._recipe ?? "", onDone: (name) => recipe("/api/recipes/fields", "POST", { name, params: { ...p, image_submode: p.image_submode ?? "standard" } }, name) }),
    renameRecipe: (name) => x.setAsk({ title: t("recipe.rename"), initial: name, onDone: (to) => recipe(`/api/recipes/${encodeURIComponent(name)}`, "PUT", { name: to }, to) }),
    deleteRecipe: async (name) => await sure(t("ui.deleteAsk", { n: name })) && void recipe(`/api/recipes/${encodeURIComponent(name)}`, "DELETE", undefined, ""),
  };

  // ---- on the picture ------------------------------------------------------------------------------------------
  const url = (f: string) => fileUrl(core, project!, f);
  const [natural, setNatural] = useState<{ file: string; w: number; h: number } | null>(null);
  const src = tool === "inpaint" ? p.canvas_path : tool === "outpaint" ? p.outpaint?.src : tool === "box" ? p.box_edit?.src : "";
  useEffect(() => {
    if (tool !== "box" || !src || !project) return;
    const im = new Image();
    im.onload = () => setNatural({ file: src, w: im.naturalWidth, h: im.naturalHeight });
    im.src = url(src);
  }, [tool, src, project?.id]);          // eslint-disable-line react-hooks/exhaustive-deps
  const outline = tool === "box" && p.box_edit?.way === "outline";
  const [wanted, setWanted] = useState(false);
  const finder = useFinder({ core, pid: x.pid, jobs: x.jobs, fail, on: wanted });
  const find: Finding = { ask: (q) => finder.ask({ file: src, ...q }), want: () => setWanted(true), say, fail, missing: finder.ready ? null : <GetFinder finder={finder} say="img.find.need" /> };
  const n = natural?.file === src ? natural : null, b = p.box_edit?.box;
  const hint = (k: Key) => <div className="desk"><div className="empty">{t(k)}</div></div>;
  const stage = !project || tool === "standard" ? null
    : tool === "layout" ? <BoxStage url="" ratio={paperRatio(p)} boxes={(p.layout_boxes ?? []) as LayoutBox[]} set={(layout_boxes) => set({ layout_boxes })} sel={sel} onSel={setSel} />
      : !src ? hint("img.pickPicture")
        : tool === "inpaint" ? <MaskStage key={src} ref={mask} url={url(src)} mask={p.mask_path ? url(p.mask_path) : ""} onTouch={() => setMissing((m) => m.filter((k) => k !== "mask_path"))} onLeave={(blob) => void commit(blob, src, false)} find={find} />
        : outline ? <MaskStage key={`part ${src}`} ref={mask} url={url(src)} mask={p.box_edit.mask ? url(p.box_edit.mask) : ""} onTouch={() => setMissing((m) => m.filter((k) => k !== "box_edit"))} onLeave={(blob) => void commit(blob, src, true)} find={find} />
          : tool === "outpaint" ? <FrameStage key={src} url={url(src)} spec={p.outpaint} set={(outpaint) => set({ outpaint })} />
            : <BoxStage key={src} url={url(src)} ratio={1} one sel={0} onSel={() => {}} boxes={b && n ? [{ x: b.x / n.w, y: b.y / n.h, w: b.w / n.w, h: b.h / n.h, text: "", desc: "" }] : []}
              set={([r]) => n && set({ box_edit: { ...p.box_edit, box: r ? { x: Math.round(r.x * n.w), y: Math.round(r.y * n.h), w: Math.round(r.w * n.w), h: Math.round(r.h * n.h) } : undefined } })} />;

  const send = (patch: Params) => { set(patch); x.enter(); };
  /** What can be done with a picture in this workspace. */
  const items = (file: string): MenuItem[] => (fileKind(file) !== "image" ? [] : [
    { label: t("img.to.ref"), on: () => send({ image_submode: tool === "outpaint" ? "standard" : p.image_submode, ref_images: [...(now.current.ref_images ?? []).filter(Boolean), file] }) },
    { label: t("img.to.inpaint"), on: () => send({ image_submode: "inpaint", canvas_path: file, mask_path: "" }) },
    { label: t("img.to.outpaint"), on: () => send({ image_submode: "outpaint", outpaint: { src: file, megapixels: 1.4, strength: 0.5 } }) },
    { label: t("img.to.box"), on: () => send({ image_submode: "box", box_edit: { ...(p.box_edit?.way ? { way: p.box_edit.way } : {}), src: file } }) },
  ]);
  const sourceItems = (a: Asset): MenuItem[] => (!a.params || a.source !== "generated" || a.kind !== "image" ? [] : [
    { label: t("act.again"), help: t("img.again.h"), on: () => { x.enter(); void render({ ...a.params, seed: -1, batch_count: 1 }, a.parent); } },
    { label: t("img.load"), help: t("img.load.h"), on: () => { const { upscale: _u, ...rest } = a.params!; setOwn({ key, p: { ...rest, _before: "" } }); setMissing([]); setEdit(false); x.enter(); } },
  ]);
  /** The form gets ready to draw this song's cover. */
  const forSong = (a: Asset) => { send({ image_submode: "standard", aspect: "1:1", ...(now.current._song === a.id ? {} : { _song: a.id, _film: "", prompt: "", _before: now.current.prompt ?? "" }) }); setEdit(false); };
  const looking = x.shown && x.shown.kind === "image" ? x.shown.file : "";
  return {
    forSong, p, set, render: () => render(), command, items, sourceItems, made, edit: edit && !!stage, setEdit, hasEditor: !!stage, stage,
    form: api && <ImageForm api={api} sizes={x.sizes} looking={x.shown?.file ?? ""} song={target && { film: !song, name: target.name, cover: target.cover, use: looking ? () => target.use(looking) : null, drop: () => set({ _song: "", _film: "" }) }} sel={sel} onSel={setSel} />,
  };
}
