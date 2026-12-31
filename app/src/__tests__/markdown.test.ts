import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { headingId, parse, spans } from "../create/markdown";
import { pageFor } from "../create/manualPages";

const DIR = join(__dirname, "../../../docs/manual"), pages = readdirSync(DIR).filter((f) => f.endsWith(".md"));

it("reads what the manual is written with", () => {
  expect(spans("a **b** `c` [d](e.md#f)")).toEqual([{ text: "a " }, { text: "b", kind: "bold" }, { text: " " }, { text: "c", kind: "code" }, { text: " " }, { text: "d", kind: "link", to: "e.md#f" }]);
  expect(headingId("RIFE / 补帧，怎么用")).toBe("rife--补帧怎么用");
  const [h, l, t, c] = parse("# x\n1. a\n   - b\n2. c\n\n| p | q |\n|---|---|\n| 1 | 2 |\n```\n- no list\n```");
  expect([h.kind, l.kind, t.kind, c.kind]).toEqual(["head", "list", "table", "code"]);
  expect(parse("> a\n>\n> **b**\n\nc").map((x) => x.kind)).toEqual(["quote", "text"]);
  expect(l.kind === "list" && [l.ordered, l.items.length, l.items[0].sub.length]).toEqual([true, 2, 1]);
});

it("loses nothing of a page and never stops", () => {
  for (const f of [...pages, ...pages.map((x) => join("en", x))]) {
    const text = readFileSync(join(DIR, f), "utf-8"), kinds = parse(text).map((b) => b.kind);
    expect(kinds.filter((k) => k === "head").length, f).toBe((text.match(/^#+ /gm) ?? []).length);
    expect(kinds.filter((k) => k === "image").length, f).toBe((text.match(/^!\[/gm) ?? []).length);
  }
});

it("opens a page that exists, wherever one is", () => {
  const at = { space: "create", tab: "shot", lower: "time", kind: "gen", empty: false };
  const asked = [at, { ...at, empty: true }, { ...at, lower: "tree" }, { ...at, tab: "cut" }, { ...at, tab: "seam" }, { ...at, tab: "project" }, ...["swap", "edit", "dub"].map((kind) => ({ ...at, kind })),
    ...["image", "sound", "film", "up", "take", "sheet"].map((space) => ({ ...at, space }))].map(pageFor);
  const chapters = asked.map((to) => {
    const [page, part] = to.split("#");
    expect(pages, to).toContain(`${page}.md`);
    return part ? [...readFileSync(join(DIR, `${page}.md`), "utf-8").matchAll(/^## (.+)$/gm)][Number(part) - 1]?.[1].trim() : page;
  });
  expect(chapters).toEqual(["shot", "first-clip", "joining", "finishing", "joining", "projects", "换人", "改一段视频", "视频配音", "pictures", "sound", "从歌或旁白开始", "放大和补帧", "只取动作、深度或声音", "人物卡"]);
  expect(new Set(asked).size).toBeGreaterThan(9);
});
