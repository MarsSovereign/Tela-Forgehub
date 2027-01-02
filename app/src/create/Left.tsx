import { useRef, useState } from "react";
import { useT, type Key } from "../i18n";
import type { Core, Job, Space } from "../lib/api";
import { CharacterTab } from "./Characters";
import { isUpscaled, wasInterpolated } from "./useUpscale";
import { AssetsTab, type LibTools } from "./AssetsTab";
import { parentOf } from "./versions";
import { fileUrl, activeTake, DRAG, stepsOf, type Asset, type Character, type DragItem, type Project, type Scene, type Shot, type Take } from "./model";
import { standIn, standsAs } from "./story";
import { PanelHead, Tabs, Thumb, type MenuItem, type MenuState, useInView } from "./ui";

export const modeKey = (m: string) => `mode.${m}2` as Key;
/** What a version is, in a word: an enlarged one goes by the upscaler that made it. */
/** The steps of a version and how long it took. */
export const madeWith = (t: ReturnType<typeof useT>, k: Take) => {
  const x = stepsOf(k.command), [a, b] = x.split(/[+/]/), took = Math.round(k.seconds || 0);
  return [x && (b && k.params?.brief_ref && x.includes("+") ? t("take.steps", { n: String(+a + +b) }) : b ? t(x.includes("+") ? "take.steps2" : "take.stepsHalf", { a, b }) : t("take.steps", { n: a })), took && t("take.time", { x: `${Math.floor(took / 60)}:${String(took % 60).padStart(2, "0")}` })].filter(Boolean).join(" · ");
};
export const stageName = (t: (k: Key, v?: Record<string, string | number>) => string, k: { stage: string; label?: string; half?: { step: number; of: number }; kept?: "first" | "raw"; segs?: unknown[]; segs_of?: number }) =>
  k.segs_of ? t("parts.name", { n: k.segs?.length ?? 0, m: k.segs_of }) : k.kept ? t(`kept.${k.kept}` as Key) : k.half ? t("half.name", { n: k.half.step, m: k.half.of || "?" }) : (k.stage !== "upscaled" || !k.label ? t(stageKey(k.stage)) : k.label === "rife" ? t("stage.rife") : k.label.split(/[\\/]/).pop()!);
/** What a job is doing, in the user's language; a step without a translation stays as it is. */
export const jobStep = (t: (k: Key) => string, j: { stage: string; step: string; part?: string }) => { const k = `job.${j.stage}`, said = t(k as Key); return `${j.part ? `${(t as (k: Key, v?: Record<string, string>) => string)("job.part", { n: j.part })} · ` : ""}${!said || said === k ? j.stage : said} ${j.step}`.trim(); };
export const stageKey = (s: string) => (s === "upscaled" ? "stage.upscaled2" : `stage.${s}`) as Key;
export const setDrag = (e: React.DragEvent, d: DragItem) => {
  e.dataTransfer.setData(DRAG, JSON.stringify(d));
  e.dataTransfer.effectAllowed = "copyMove";
};

type LeftTab = "shots" | "assets" | "chars" | "log" | "trash" | "pics" | "sounds" | "films" | "ups" | "taken" | "sheets";

export function LeftPanel(p: {
  core: Core; project: Project; jobs: Job[]; shotId: string | null; viewing: string | null;
  modeOf: (s: Shot) => string; onShot: (id: string) => Promise<void>; onTake: (s: Shot, t: Take) => void; onActivate: (s: Shot, t: Take) => void; onAsset: (a: Asset) => void;
  onNewShot: (scene?: string) => void; onNewScene: () => void; onImport: (folder: string) => void; onFiles: (f: File[], folder: string) => void; lib: LibTools;
  openMenu: (m: MenuState) => void; shotMenu: (s: Shot) => MenuItem[]; takeMenu: (s: Shot, t: Take) => MenuItem[]; assetMenu: (a: Asset) => MenuItem[];
  space: Space; listenIn: React.ReactNode; film: React.ReactNode; goOn: (a: Asset) => void; taken: Asset[]; sheets: Asset[]; shown: string; onCharacter: (c: Character | null) => void; characterMenu: (c: Character) => MenuItem[]; say: (m: string) => void; fail: (e: unknown) => void;
  onRestore: (kind: string, id: string) => void; onEmptyTrash: () => void; addMenu: MenuItem[]; sceneMenu: (sc: Scene) => MenuItem[]; onCollapse: () => void;
}) {
  const t = useT();
  const { core, project } = p;
  const [tabs, setTabs] = useState<Record<string, LeftTab>>({ create: "shots", image: "pics", sound: "sounds", film: "films", up: "ups", take: "taken", sheet: "sheets" });
  const tab = tabs[p.space];
  const setTab = (x: LeftTab) => setTabs({ ...tabs, [p.space]: x });
  const [view, setView] = useState<"list" | "card">("list");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [folder, setFolder] = useState("");
  const [q, setQ] = useState("");
  const [find, setFind] = useState("");
  const [bare, setBare] = useState(false);          // only shots without a version
  const [starred, setStarred] = useState(false);
  const ctx = (e: React.MouseEvent, items: MenuItem[], title: string) => { e.preventDefault(); p.openMenu({ x: e.clientX, y: e.clientY, items, title }); };
  const now = useRef(p);
  const seen = useInView(".shot.on", p.shotId, !!p.project.shots[p.shotId ?? ""]);
  now.current = p;
  /** What the menu offers depends on the route, so it opens when that has changed. */
  const shotCtx = (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    const at = { x: e.clientX, y: e.clientY };
    void p.onShot(id).then(() => setTimeout(() => { const s = now.current.project.shots[id]; if (s) now.current.openMenu({ ...at, items: now.current.shotMenu(s), title: s.name }); }));
  };
  const shots = Object.values(project.shots);
  const order = project.routes.flatMap((r) => r.ids);
  const many = shots.length > 12, wanted = find.trim().toLowerCase();
  const among = (s: Shot) => !many || ((!bare || !s.takes.length) && (!wanted || `${s.name}\n${String(s.params.prompt ?? "")}`.toLowerCase().includes(wanted)));
  const sorted = (sc: string) => shots.filter((s) => s.scene === sc && among(s)).sort((a, b) => ((order.indexOf(a.id) + 1) || 1e9) - ((order.indexOf(b.id) + 1) || 1e9));
  const hit = (s: string) => s.toLowerCase().includes(q.trim().toLowerCase());
  const history = shots.flatMap((s) => s.takes.map((k) => ({ s, k }))).sort((a, b) => b.k.created - a.k.created)
    .filter(({ s, k }) => (!starred || project.stars.includes(k.id)) && (hit(s.name) || hit(String(k.params?.prompt ?? ""))));
  // what goes on from a version, so that a list shows as well where the lines part
  const onFrom = new Map<string, string[]>(), cur = project.routes.find((r) => r.id === project.current_route);
  for (const id of cur?.ids ?? []) { const s = project.shots[id]; for (const k of s?.takes ?? []) { const from = parentOf(project, cur!, s, k).take; if (from) onFrom.set(from.id, [...(onFrom.get(from.id) ?? []), `${s.name} #${k.no}`]);
    for (const x of k.srcs ?? []) { const to = x.dir === "next" ? project.shots[x.shot]?.takes.find((y) => y.id === x.take || y.like === x.take) : undefined; if (to) onFrom.set(k.id, [...(onFrom.get(k.id) ?? []), `${project.shots[x.shot].name} #${to.no}`]); } } }
  const takeRow = (s: Shot, k: Take, row = false) => (
    <div key={k.id} className={`take ${row ? "row" : ""} ${k.id === (p.viewing ?? activeTake(s)?.id) && s.id === p.shotId ? "on" : ""}`} draggable
      onDragStart={(e) => setDrag(e, { file: k.file, kind: k.kind, name: `${s.name} #${k.no}`, shot: s.id, take: k.id })}
      onClick={() => p.onTake(s, k)} onDoubleClick={() => p.onActivate(s, k)} onContextMenu={(e) => ctx(e, p.takeMenu(s, k), `${s.name} · ${t("take.n", { n: k.no })}`)}>
      <Thumb core={core} project={project} file={k.file} play />
      <div>
        <div>{row ? `${s.name} ` : ""}#{k.no} {stageName(t, k)}{k.id === activeTake(s)?.id ? " ●" : ""}{project.stars.includes(k.id) ? " ♥" : ""}</div>
        {!row && onFrom.get(k.id) && <div className="dim clip1" title={t("left.goesOn.h")}>→ {onFrom.get(k.id)!.join("、")}</div>}
        {row && <div className="dim">{k.size} · {k.seconds}s · {new Date(k.created * 1000).toLocaleString()}</div>}
      </div>
    </div>
  );
  const pictures = project.assets.filter((a) => a.source === "generated" && a.kind === "image").sort((a, b) => (b.created ?? 0) - (a.created ?? 0));
  const sounds = project.assets.filter((a) => a.kind === "audio" || a.label === "dub").sort((a, b) => (b.created ?? 0) - (a.created ?? 0));
  const larger = project.assets.filter(isUpscaled).sort((a, b) => (b.created ?? 0) - (a.created ?? 0));
  const trash = [
    ...(project.trashed_shots ?? []).map((x) => ({ kind: "shot", id: x.id, name: x.name })),
    ...(project.trashed_takes ?? []).map((x) => ({ kind: "take", id: x.id, name: `${project.shots[x.shot]?.name ?? "?"} #${x.no}`, off: !project.shots[x.shot] })),
    ...(project.trashed_assets ?? []).map((x) => ({ kind: "asset", id: x.id, name: x.name })),
  ].reverse() as { kind: string; id: string; name: string; off?: boolean }[];

  return (
    <div ref={seen} className="pane left" onDragOver={(e) => e.dataTransfer.types.includes("Files") && e.preventDefault()}
      onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); setTab("assets"); p.onFiles([...e.dataTransfer.files], tab === "assets" ? folder : ""); } }}>
      <PanelHead title={<Tabs value={tab} onChange={setTab} items={[...(p.space === "image" ? [["pics", t("left.pics")]] : p.space === "sound" ? [["sounds", t("space.sound")]] : p.space === "film" ? [["films", t("film.input")]] : p.space === "up" ? [["ups", t("up.results")]] : p.space === "take" ? [["taken", t("el.results")]] : p.space === "sheet" ? [["sheets", t("sheet.results")]] : [["shots", t("left.shots")]]), ["assets", t("left.assets2")], ["chars", t("left.chars")], ...(p.space !== "create" ? [] : [["log", t("left.log")]]), ["trash", t("left.trash")]] as [LeftTab, string][]} />} onCollapse={p.onCollapse} side="left" />
      {tab === "shots" && <>
        <div className="subbar">
          <Tabs value={view} onChange={setView} items={[["list", t("left.list")], ["card", t("left.card")]]} /><span className="grow" />
          <button className="ghost tiny" title={t("left.newShot")} onClick={(e) => p.openMenu({ x: e.clientX, y: e.clientY, items: [{ label: t("left.newShot"), key: "Ctrl+N", on: () => p.onNewShot() }, { label: t("left.newScene"), on: p.onNewScene }, "-", ...p.addMenu] })}>＋</button>
        </div>
        {many && <div className="subbar"><input className="search" placeholder={t("left.findShot")} value={find} onChange={(e) => setFind(e.target.value)} onKeyDown={(e) => { const s = project.scenes.flatMap((x) => sorted(x.id))[0]; if (e.key === "Enter" && s) void p.onShot(s.id); }} /><button className={`ghost tiny ${bare ? "on" : ""}`} title={t("left.bareShots")} onClick={() => setBare(!bare)}>○</button></div>}
        <div className="pbody">
          {!shots.length && <div className="hint">{t("left.noShots")}</div>}
          {many && (wanted || bare) && !shots.some(among) && <div className="hint">{t("left.noneFound")}</div>}
          {project.scenes.filter((sc) => !many || (!wanted && !bare) || shots.some((s) => s.scene === sc.id && among(s))).map((sc) => (
            <div key={sc.id}>
              <div className="scene-head has-more" onContextMenu={(e) => ctx(e, [{ label: t("left.newShot"), on: () => p.onNewShot(sc.id) }, ...p.sceneMenu(sc)], sc.name)}><span>{sc.name}</span><button className="ghost tiny" title={t("left.sceneMore")} onClick={(e) => ctx(e, [{ label: t("left.newShot"), on: () => p.onNewShot(sc.id) }, ...p.sceneMenu(sc)], sc.name)}>⋯</button></div>
              <div className={view === "card" ? "cards" : ""}>
                {sorted(sc.id).map((s) => {
                  const k = activeTake(s);
                  return (
                    <div key={s.id}>
                      <div className={`shot ${view} ${s.id === p.shotId ? "on" : ""}`} draggable={!!k} onDragStart={(e) => k && setDrag(e, { file: k.file, kind: k.kind, name: s.name, shot: s.id, take: k.id })}
                        onClick={() => void p.onShot(s.id)} onContextMenu={(e) => shotCtx(e, s.id)}>
                        <Thumb core={core} project={project} file={k?.file ?? standIn(s)} play />
                        <div className="shot-meta">
                          <div className="shot-name" title={s.name}>{s.name}</div>
                          <div className="dim">{k ? `${stageName(t, k)} · #${k.no}${s.takes.length > 1 ? ` · ${t("take.count", { n: s.takes.length })}` : ""}` : project.states?.[project.current_route]?.[s.id] === "skip" ? `${t("tree.skipped")}${s.takes.length ? ` · ${t("take.count", { n: s.takes.length })}` : ""}` : s.takes.length ? `${t("tree.todo.line")} · ${t("take.count", { n: s.takes.length })}` : t(standsAs(s))}</div>
                          <span className="badge nowrap">{t(modeKey(p.modeOf(s)))}</span>
                        </div>
                        {view === "list" && (s.takes.length > 1 || s.empty) && <button className="ghost tiny" onClick={(e) => { e.stopPropagation(); setOpen({ ...open, [s.id]: !open[s.id] }); }}>{open[s.id] ? "▴" : "▾"}</button>}
                      </div>
                      {view === "list" && open[s.id] && <div className="takes">{s.takes.map((k2) => takeRow(s, k2))}</div>}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </>}
      {tab === "assets" && <AssetsTab core={core} project={project} at={folder} setAt={setFolder} tools={p.lib} onAsset={p.onAsset} onImport={p.onImport} onFiles={p.onFiles} openMenu={p.openMenu} assetMenu={p.assetMenu} setDrag={(e, a) => setDrag(e, { file: a.file, kind: a.kind, name: a.name })} />}
      {tab === "chars" && <CharacterTab core={core} project={project} jobs={p.jobs} open={p.onCharacter} openMenu={p.openMenu} menu={p.characterMenu} say={p.say} fail={p.fail} />}
      {tab === "pics" && <>
        <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="pbody">
          {!pictures.length && <div className="hint">{t("img.noPics")}</div>}
          {pictures.filter((a) => hit(a.name) || hit(String(a.params?.prompt ?? ""))).map((a) => (
            <div key={a.id} className={`take row ${a.id === p.shown ? "on" : ""}`} draggable onDragStart={(e) => setDrag(e, { file: a.file, kind: a.kind, name: a.name })} onClick={() => p.onAsset(a)} onContextMenu={(e) => ctx(e, p.assetMenu(a), a.name)}>
              <Thumb core={core} project={project} file={a.file} />
              <div style={{ minWidth: 0 }}><div className="clip1">{a.name}</div><div className="dim clip1">{a.size} · {a.seconds}s · {new Date((a.created ?? 0) * 1000).toLocaleString()}</div></div>
            </div>))}
        </div>
      </>}
      {tab === "ups" && <>
        <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="pbody">
          {!larger.length && <div className="hint">{t("up.none")}</div>}
          {larger.filter((a) => hit(a.name)).map((a) => (
            <div key={a.id} className={`take row ${a.id === p.shown ? "on" : ""}`} draggable onDragStart={(e) => setDrag(e, { file: a.file, kind: a.kind, name: a.name })} onClick={() => p.onAsset(a)} onContextMenu={(e) => ctx(e, p.assetMenu(a), a.name)}>
              <Thumb core={core} project={project} file={a.file} play />
              <div className="grow" style={{ minWidth: 0 }}><div className="clip1" title={a.name}>{a.name}</div><div className="dim clip1">{a.size} · {a.seconds}s · {new Date((a.created ?? 0) * 1000).toLocaleString()}</div></div>
              {a.kind === "video" && !wasInterpolated(a) && <button className="tiny nowrap" onClick={(e) => { e.stopPropagation(); p.goOn(a); }}>{t("up.goOn")}</button>}
            </div>))}
        </div>
      </>}
      {(tab === "taken" || tab === "sheets") && <>
        <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="pbody">
          {!(tab === "sheets" ? p.sheets : p.taken).length && <div className="hint">{t(tab === "sheets" ? "sheet.empty" : "el.empty")}</div>}
          {(tab === "sheets" ? p.sheets : p.taken).filter((a) => hit(a.name)).map((a) => (
            <div key={a.id} className={`take row ${a.id === p.shown ? "on" : ""}`} draggable onDragStart={(e) => setDrag(e, { file: a.file, kind: a.kind, name: a.name })} onClick={() => p.onAsset(a)} onContextMenu={(e) => ctx(e, p.assetMenu(a), a.name)}>
              <Thumb core={core} project={project} file={a.file} play />
              <div className="grow" style={{ minWidth: 0 }}><div className="clip1" title={a.name}>{a.name}</div><div className="dim clip1">{[a.size, a.duration ? `${a.duration.toFixed(1)}s` : "", new Date((a.created ?? 0) * 1000).toLocaleString()].filter(Boolean).join(" · ")}</div></div>
            </div>))}
        </div>
      </>}
      {tab === "films" && p.film}
      {tab === "sounds" && <>
        <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} />{p.listenIn}<button className="ghost tiny" title={t("left.import")} onClick={() => p.onImport("")}>＋</button></div>
        <div className="pbody">
          {!sounds.length && <div className="hint">{t("snd.empty")}</div>}
          {sounds.filter((a) => hit(a.name) || hit(String(a.params?.lyrics ?? a.params?.text ?? ""))).map((a) => (
            <div key={a.id} className={`take row ${a.id === p.shown ? "on" : ""}`} draggable onDragStart={(e) => setDrag(e, { file: a.file, kind: a.kind, name: a.name })} onClick={() => p.onAsset(a)} onContextMenu={(e) => ctx(e, p.assetMenu(a), a.name)}>
              {a.cover ? <img className="snd-ico" src={`${fileUrl(core, project, a.cover)}&thumb=1`} alt="" draggable={false} /> : <span className="snd-ico">{a.label === "vocals" || a.label === "speech" ? "🎤" : "♪"}</span>}
              <div style={{ minWidth: 0 }}><div className="clip1">{a.name}</div><div className="dim clip1">{[a.label && t(`snd.l.${a.label}` as Key), a.duration && `${Math.round(a.duration)}s`, a.heard && t("snd.hasWords")].filter(Boolean).join(" · ")}</div></div>
            </div>))}
        </div>
      </>}
      {tab === "log" && <>
        <div className="subbar"><input className="search" placeholder={t("left.search")} value={q} onChange={(e) => setQ(e.target.value)} /><button className={`ghost tiny ${starred ? "on" : ""}`} title={t("left.starred")} onClick={() => setStarred(!starred)}>♥</button></div>
        <div className="pbody">{starred && !history.length && <div className="hint">{t("left.noStars")}</div>}{history.map(({ s, k }) => takeRow(s, k, true))}</div>
      </>}
      {tab === "trash" && <div className="pbody">
        {!trash.length ? <div className="hint">{t("left.trashEmpty")}</div> : <button className="wide" onClick={p.onEmptyTrash}>{t("left.emptyTrash")}</button>}
        {trash.map((x) => <div key={x.kind + x.id} className="take row"><span className="grow">{x.name}</span><button className="tiny" disabled={x.off} onClick={() => p.onRestore(x.kind, x.id)}>{t("left.restore")}</button></div>)}
      </div>}
    </div>
  );
}
