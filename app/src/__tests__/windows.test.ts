import { describe, expect, it } from "vitest";
import type { Take } from "../create/model";
import { asSeconds, beats, clashes, cutsOf, dropBeat, fits, framesFor, planFor, planOfClip, planOf, putBeat, repeats, scopeOf, SEP, switchScope, tidy } from "../create/windows";

describe("windows of a long shot", () => {
  it("lie where tela puts them", () => {
    const p = planOf(447, 141, 39);
    expect(p.spans.map((s) => [s.from, s.start, s.end])).toEqual([[0, 0, 141], [102, 141, 243], [204, 243, 345], [306, 345, 447]]);
    expect([p.size, p.overlap]).toEqual([141, 39]);
    expect(planOf(481, 141, 39).spans).toHaveLength(5);                    // tela's own guide: 20 s, 5 windows
    expect(planOf(1433, 141, null).spans).toHaveLength(14);                // 60 s, 14 windows
    expect(planOf(141, 141, 39).spans).toHaveLength(1);
    expect(planOf(481, 141, 39).spans[4]).toEqual({ from: 340, start: 447, end: 481 });
    expect(planOf(720, 209, 39).spans).toHaveLength(4);
  });
  it("come out even at the lengths offered", () => {
    const list = fits({ window_frames: 141, window_overlap: 39 });
    expect(list.slice(0, 4).map((x) => x.frames)).toEqual([243, 345, 447, 549]);
    for (const x of list) { expect(framesFor((x.frames / 24).toFixed(2))).toBe(x.frames); expect(planOf(x.frames, 141, 39).spans).toHaveLength(x.windows); }
  });
  it("come out even in a shot that goes on from another", () => {
    const p = { window_frames: 141, window_overlap: 39 };
    for (const held of [[22, 0], [39, 22]] as [number, number][]) for (const x of fits(p, held)) {
      const plan = planFor({ ...p, seconds: asSeconds(x.frames) }, held);
      expect([plan.spans.length, plan.total - held[0] - held[1]]).toEqual([x.windows, x.fresh]);
      expect(plan.spans.at(-1)!.end - plan.spans.at(-1)!.start).toBe(102);
    }
  });
  it("have a text each", () => {
    let t = putBeat("a", 2, "c d");
    expect(beats(t)).toEqual(["a", "", "c d"]);
    t = putBeat(t, 1, "b ");
    expect(beats(t)).toEqual(["a", "b ", "c d"]);
    expect(beats(putBeat(t, 2, ""))).toEqual(["a", "b "]);
    expect(putBeat("a" + SEP + "b", 1, "")).toBe("a");
    expect(tidy("x\n\n||\n\ny ")).toBe("x" + SEP + "y");
    expect(beats("x || y")).toEqual(["x", "y"]);
    expect(dropBeat("x || y || z", 1)).toBe("x" + SEP + "z");
    expect([repeats(["a", "", ""], 2), repeats(["", "b"], 0), repeats([""], 0)]).toEqual([0, 1, -1]);
  });
  it("choose their references", () => {
    expect(switchScope("C:/a.png:match:prompt", 1, 3)).toBe("C:/a.png:match:w0,2:prompt");
    expect(switchScope("C:/a.png:match:w0,2:prompt", 1, 3)).toBe("C:/a.png:match:prompt");
    expect(switchScope("a.png:w1", 1, 3)).toBe("a.png:w1");
    expect([...scopeOf("a.png:w0-2,4")!]).toEqual([0, 1, 2, 4]);
  });
  it("say what does not go with them", () => {
    expect(clashes({ latent_upscaler: "x", latent_upscaler_mode: "split", cfg: 2, sampler: "dpmpp_2m", window_blend: "warmup" }, "standard")).toEqual(["split", "cfg", "sampler"]);
    expect(clashes({ latent_upscaler: "x", latent_upscaler_mode: "refine", sampler: "dpmpp_2m", window_blend: "auto" }, "standard")).toEqual([]);
  });
  it("mark where they meet in a version", () => {
    const k = { kind: "video", params: { window_mode: "manual", video_submode: "standard", seconds: 18.63, window_frames: 141, window_overlap: 39 } } as unknown as Take;
    expect(cutsOf(k)).toEqual([141, 243, 345]);
    expect(cutsOf({ ...k, params: { ...k.params, window_mode: "off" } })).toEqual([]);
  });
});

it("a swap in windows is as long as its clip", () => {
  const p = { video_submode: "swap", swap_engine: "viggle_edit", window_mode: "manual", window_frames: 141, window_overlap: 39 };
  expect(planOfClip(p, 124).spans).toHaveLength(1);
  const { spans, total } = planOfClip(p, 360);
  expect([total, spans.length, spans[spans.length - 1].end]).toEqual([362, 4, 362]);
  expect(cutsOf({ kind: "video", duration: 15, params: p } as Parameters<typeof cutsOf>[0])).toEqual(spans.slice(1).map((s) => s.start));
  expect(clashes({ ...p, pins: "0", keyframe_until: 0.9, ref_mask: "m.png", cfg: 3 }, "swap")).toEqual(["until", "mask"]);
  expect(clashes({ ...p, extra_ref_images: ["a.png"], extra_ref_roles: ["keyframe:0"], keyframe_until: 0 }, "swap")).toEqual([]);
  expect(clashes({ ...p, swap_engine: "ref2va", ref_tokens: "codec", sampler: "dpmpp_2m" }, "swap")).toEqual(["sampler", "tokens"]);
});
