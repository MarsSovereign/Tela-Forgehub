// The user manual beside the work: the pages of docs/manual that came with this version.
import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { LangContext, useT } from "../i18n";
import type { Core } from "../lib/api";
import { openSite } from "../lib/files";
import { parse, type Item, type Span } from "./markdown";
import { PanelHead } from "./ui";

const SITE = "https://github.com/MarsSovereign/Tela-Forgehub/blob/main/docs/";

export function ManualPanel({ core, at, onClose, fail }: { core: Core; at: { to: string; n: number }; onClose: () => void; fail: (e: unknown) => void }) {
  const t = useT(), lang = useContext(LangContext);
  const [way, setWay] = useState<string[]>([at.to]);                                     // the pages looked at, the shown one last
  const [text, setText] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const to = way[way.length - 1], [page, part] = to.split("#");
  useEffect(() => setWay((w) => (w[w.length - 1] === at.to ? w : [...w, at.to])), [at]);
  useEffect(() => { let on = true; void core.req<{ text: string }>("GET", `/api/manual/${page}?lang=${lang}`).then((x) => { if (on) setText(x.text); }).catch(fail); return () => { on = false; }; }, [core, page, lang, fail]);
  const blocks = useMemo(() => parse(text), [text]);
  useEffect(() => { const b = box.current; if (!b || !text) return; const goal = part && (/^\d+$/.test(part) ? b.querySelectorAll("h2")[Number(part) - 1] : [...b.querySelectorAll<HTMLElement>("[data-id]")].find((e) => e.dataset.id === part)); b.scrollTop = goal ? goal.offsetTop - b.offsetTop - 6 : 0; }, [text, part, to]);
  const go = (link: string) => {
    if (/^https?:/.test(link)) return void openSite(link).catch(fail);
    if (link.startsWith("../")) return void openSite(SITE + link.replace(/^(\.\.\/)+/, "")).catch(fail);
    const [file, id] = link.split("#"), next = `${file ? file.replace(/\.md$/, "") : page}${id ? `#${decodeURIComponent(id)}` : ""}`;
    setWay([...way, next]);
  };
  const line = (s: Span[]) => s.map((x, i) => x.kind === "bold" ? <b key={i}>{x.text}</b> : x.kind === "code" ? <code key={i}>{x.text}</code> : x.kind === "link" ? <a key={i} href="#" onClick={(e) => { e.preventDefault(); go(x.to); }}>{x.text}</a> : x.text);
  const list = (items: Item[], ordered: boolean) => { const rows = items.map((x, i) => <li key={i}>{line(x.spans)}{x.sub.length > 0 && list(x.sub, x.sub[0].ordered)}</li>); return ordered ? <ol>{rows}</ol> : <ul>{rows}</ul>; };
  return (
    <aside className="asst man pane">
      <PanelHead title={<b>{t("man.title")}</b>}>
        <button className="ghost tiny" disabled={way.length < 2} onClick={() => setWay(way.slice(0, -1))}>← {t("man.back")}</button>
        <button className="ghost tiny" disabled={page === "README"} onClick={() => setWay([...way, "README"])}>{t("man.index")}</button>
        <button className="ghost tiny" title={t("ui.close")} onClick={onClose}>✕</button>
      </PanelHead>
      <div className="man-text" ref={box}>
        {blocks.map((b, i) => b.kind === "head" ? (() => { const H = `h${Math.min(b.level, 4)}` as "h1"; return <H key={i} data-id={b.id}>{line(b.spans)}</H>; })()
          : b.kind === "text" ? <p key={i}>{line(b.spans)}</p>
          : b.kind === "quote" ? <blockquote key={i}>{line(b.spans)}</blockquote>
          : b.kind === "list" ? <div key={i}>{list(b.items, b.ordered)}</div>
          : b.kind === "table" ? <table key={i}><thead><tr>{b.head.map((c, k) => <th key={k}>{line(c)}</th>)}</tr></thead><tbody>{b.rows.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{line(c)}</td>)}</tr>)}</tbody></table>
          : b.kind === "code" ? <pre key={i}>{b.text}</pre>
          : b.kind === "image" ? <img key={i} alt={b.alt} src={core.manualImage(b.src.split("/").pop() ?? "")} />
          : <hr key={i} />)}
      </div>
    </aside>
  );
}
