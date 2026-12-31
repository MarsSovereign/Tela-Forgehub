import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { BRIEF } from "../i18n/llm";
import { absPath, materialOf, type Project } from "../create/model";
import { briefOf, ownScenes, sharedOf, withScene } from "../create/story";

const make = (x: object) => ({ id: "p", folder: "D:/p", scenes: [{ id: "a", name: "A", settings: {} }, { id: "f", name: "F", settings: { params: { steps: 9 }, refs_own: true } }], films: [{ scene: "f" }], ...x }) as unknown as Project;

describe("what the shots of a project share", () => {
  it("comes from the project, unless the scene has its own", () => {
    const p = make({ defaults: { params: { steps: 4 }, ref_items: ["x.png"], style: "clay" } });
    expect(sharedOf(p, "a")).toMatchObject({ params: { steps: 4 }, ref_items: ["x.png"], style: "clay" });
    expect(sharedOf(p, "f")).toMatchObject({ params: { steps: 9 }, ref_items: [], style: "clay" });      // a film numbers its own material
    expect(ownScenes(p)).toEqual([]);
  });
  it("reaches the shots that follow it, the draft size too", () => {
    const p = make({ defaults: { params: { steps: 4, cfg: 2, _draft: "0.5", _recipe: "r", prompt: "no" } } }), shot = { scene: "a" } as never;
    expect(withScene(p, shot, { _shared: true, _own: ["cfg"], cfg: 1 }, new Set(["prompt"]))).toEqual({ _shared: true, _own: ["cfg"], cfg: 1, steps: 4, _draft: "0.5" });
    expect(withScene(p, shot, { cfg: 1 }, new Set())).toEqual({ cfg: 1 });
  });
  it("tells the writer in the words of the core", () => {
    expect(briefOf(make({}), "a")).toBe("");
    expect(briefOf(make({ defaults: { style: "clay", avoid: "text" } }))).toBe(`${BRIEF}\nVisual style: clay\nTo be avoided: text`);
    const core = readFileSync(new URL("../../../core/forgehub_core/shared.py", import.meta.url), "utf-8").replace(/"\s*\n\s*"/g, "");
    expect(core).toContain(BRIEF);
  });
  it("finds the files of an outside folder", () => expect(absPath(make({ library: "E:/lib" }), "media/a/b.png")).toBe("E:/lib/a/b.png"));
});

describe("references taken over from the shot before", () => {
  it("are the files with their sizes and parts, nothing that only fits that shot", () => {
    const p = { prompt: "x", first_frame: "f.png", audio_file: "s.wav", ref_items: ["a.png:768", "", "v.mp4"], ref_trims: { "v.mp4": [1, 3], "old.mp4": [0, 1] }, refmods: [{ file: "m", strength: 1 }] }, got = materialOf(p);
    expect(got).toEqual({ ref_items: ["a.png:768", "v.mp4"], ref_trims: { "v.mp4": [1, 3] }, refmods: [{ file: "m", strength: 1 }] });
    expect(got.refmods[0]).not.toBe(p.refmods[0]);
    expect(materialOf({ prompt: "x", ref_items: [""] })).toEqual({});
  });
});
