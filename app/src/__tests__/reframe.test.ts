import { describe, expect, it } from "vitest";
import { authorsWay, placed, reframeRequest } from "../create/Reframe";
import { editOf, kindOf, modelPatch, modeOf, settingsOf, toKind, type Params } from "../create/model";

describe("reframing a clip", () => {
  const go = (p: Params, ...a: [Parameters<typeof toKind>[1], Parameters<typeof toKind>[2]?]) => ({ ...p, ...toKind(p, ...a) });
  it("is a way of editing and leaves the others as they were", () => {
    const o = go({ aspect: "9:16", audio_mode: "generate" }, "edit", "outpaint");
    expect([modeOf(o), kindOf(o), editOf(o), o.audio_mode]).toEqual(["reframe", "edit", "outpaint", "auto"]);
    const p = go({ ...o, rf_src: "a.mp4", rf_first: "f.png" }, "edit", "paint");
    expect([p.rf_src, p.rf_first, editOf(p)]).toEqual(["a.mp4", "", "paint"]);
    const i = go(p, "edit", "inpaint");
    expect([modeOf(i), i.audio_mode]).toEqual(["inpaint", "auto"]);
    expect(go(p, "gen")).toMatchObject({ video_submode: "standard", audio_mode: "generate", aspect: "9:16" });
    expect(go(p, "swap").video_submode).toBe("swap");
    expect(go(p, "edit", "viggle")).toMatchObject({ video_submode: "swap", swap_engine: "viggle_edit" });
    expect(settingsOf({ steps: 6, rf_src: "a", rf_first: "b", rf_short: 768 })).toEqual({ steps: 6, rf_short: 768 });
  });
  it("puts the clip where the core does", () => {
    expect(placed({ rf_aspect: "1:1" }, 640, 360)).toMatchObject({ A: 1, w: 1, h: 0.5625, x: 0, y: 0.21875 });
    expect(placed({ rf_aspect: "16:9", rf_x: 1 }, 360, 640).h).toBe(1);
  });
  it("fills in the author's settings once", () => {
    const x = { ...authorsWay({ lora: "none" }, ["a/pika_h3_flex_ref2va_v1_bf16.safetensors"]) };
    expect(x.lora).toContain("pika");
    expect(authorsWay(x, ["a/pika_h3_flex_ref2va_v1_bf16.safetensors"]).extra_loras).toEqual([]);       // not a second time
    const y = authorsWay({ lora: "ref2v_turbo_4step.safetensors", latent_upscaler: "u" }, ["a/pika_h3_flex_ref2va_v1_bf16.safetensors"]);
    expect([y.lora_enabled, (y.extra_loras as { enabled: boolean }[])[0].enabled, y.latent_upscaler, y.sampler]).toEqual([false, true, "off", "res_multistep"]);
    expect(String(x.knots).split(",").length).toBe(Number(x.steps) + 1);
  });
  it("shows the writer the first moment", () => {
    const x = { base: "", mask: "", still: "s.png", at: 0, size: "", frames: 124, sound: true, prompt: "P" };
    expect(reframeRequest({ ref_items: ["r.png"] }, x).images).toEqual(["r.png", "s.png"]);
    expect(reframeRequest({ rf_first: "f.png", ref_items: ["r.png", "v.mp4"] }, x).images).toEqual(["f.png", "r.png"]);
  });
});

it("each method keeps the model it was used with", () => {
  const go = (p: Params, ...a: [Parameters<typeof toKind>[1], Parameters<typeof toKind>[2]?]) => ({ ...p, ...toKind(p, ...a) });
  const viggle = { checkpoint: "viggle.safetensors", knots: "", sampler: "res_multistep" }, own = { checkpoint: "base.safetensors", knots: "1,0.5,0", sampler: "lcm" };
  const swap: Params = { ...go({ video_submode: "standard", ...own }, "swap"), swap_engine: "ref2va" };
  expect(swap).toMatchObject(own);                                                   // the ordinary swap runs on the same model
  const there: Params = { ...swap, swap_engine: "viggle_swap", ...modelPatch(swap, { swap_engine: "viggle_swap" }) };
  expect(there).toMatchObject({ checkpoint: "", knots: "" });        // the old one does not run there, and nothing is chosen for the user
  const set = { ...there, ...viggle };
  const back = go(set, "edit", "paint");
  expect(back).toMatchObject(own);
  expect(go(back, "swap")).toMatchObject(viggle);
});
