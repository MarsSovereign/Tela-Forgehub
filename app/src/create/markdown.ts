// The part of Markdown the manual uses, as plain data: no React, no HTML from the text.

export type Span = { text: string; kind?: "bold" | "code" } | { text: string; kind: "link"; to: string };
export interface Item { spans: Span[]; sub: Item[]; ordered: boolean }
export type Block =
  | { kind: "head"; level: number; id: string; spans: Span[] }
  | { kind: "text"; spans: Span[] }
  | { kind: "quote"; spans: Span[] }
  | { kind: "list"; ordered: boolean; items: Item[] }
  | { kind: "table"; head: Span[][]; rows: Span[][][] }
  | { kind: "code"; text: string }
  | { kind: "image"; alt: string; src: string }
  | { kind: "line" };

/** The name GitHub gives to a heading, so that links work here as they do there. */
export const headingId = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}_\- ]/gu, "").trim().replace(/ /g, "-");

export function spans(s: string): Span[] {
  const out: Span[] = [];
  let at = 0;
  for (const m of s.matchAll(/\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g)) {
    if (m.index > at) out.push({ text: s.slice(at, m.index) });
    out.push(m[1] !== undefined ? { text: m[1], kind: "bold" } : m[2] !== undefined ? { text: m[2], kind: "code" } : { text: m[3], kind: "link", to: m[4] });
    at = m.index + m[0].length;
  }
  if (at < s.length) out.push({ text: s.slice(at) });
  return out;
}

const cells = (row: string) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => spans(c.trim()));
const ITEM = /^(\s*)(-|\d+\.)\s+(.*)$/;
const plain = (l: string) => l.trim() && !/^(#{1,6} |```|\||>|---\s*$|!\[)/.test(l) && !ITEM.test(l);

export function parse(text: string): Block[] {
  const lines = text.replace(/\r/g, "").split("\n"), out: Block[] = [];
  for (let i = 0; i < lines.length;) {
    const l = lines[i], head = /^(#{1,6}) (.+)$/.exec(l), image = /^!\[([^\]]*)\]\(([^)]+)\)\s*$/.exec(l);
    if (!l.trim()) i++;
    else if (head) { out.push({ kind: "head", level: head[1].length, id: headingId(head[2]), spans: spans(head[2]) }); i++; }
    else if (image) { out.push({ kind: "image", alt: image[1], src: image[2] }); i++; }
    else if (/^---\s*$/.test(l)) { out.push({ kind: "line" }); i++; }
    else if (l.startsWith("```")) { const from = ++i; while (i < lines.length && !lines[i].startsWith("```")) i++; out.push({ kind: "code", text: lines.slice(from, i++).join("\n") }); }
    else if (l.startsWith(">")) { const from = i; while (i < lines.length && lines[i].startsWith(">")) i++; out.push({ kind: "quote", spans: spans(lines.slice(from, i).map((x) => x.replace(/^> ?/, "")).filter(Boolean).join("\n")) }); }
    else if (l.startsWith("|")) { const from = i; while (i < lines.length && lines[i].startsWith("|")) i++; const [h, , ...rows] = lines.slice(from, i); out.push({ kind: "table", head: cells(h), rows: rows.map(cells) }); }
    else if (ITEM.test(l)) {
      const items: Item[] = [], ordered = /\d/.test(ITEM.exec(l)![2]);
      for (let m = ITEM.exec(lines[i] ?? ""); m; m = ITEM.exec(lines[++i] ?? "")) {
        const one: Item = { spans: spans(m[3]), sub: [], ordered: /\d/.test(m[2]) };
        if (m[1] && items.length) items[items.length - 1].sub.push(one); else if (one.ordered !== ordered) break; else items.push(one);
      }
      out.push({ kind: "list", ordered, items });
    } else { const from = i; while (i < lines.length && plain(lines[i])) i++; if (i === from) i++; out.push({ kind: "text", spans: spans(lines.slice(from, i).map((x) => x.trim()).join("\n")) }); }
  }
  return out;
}
