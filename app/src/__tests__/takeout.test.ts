import { describe, expect, it } from "vitest";
import { momentOf, partsOf } from "../create/takeout";
import { controlPatch, swapPatch } from "../create/useElements";

describe("what is taken out of a video", () => {
  it("divides what is chosen, and leaves no scrap at the end", () => {
    expect(partsOf({ from: 1, to: null }, 11)).toEqual([{ from: 1, to: 11 }]);
    expect(partsOf({ from: 0, to: null, split: "fixed", split_sec: 5 }, 10.6)).toEqual([{ from: 0, to: 5 }, { from: 5, to: 10.6 }]);
    expect(partsOf({ from: 2, to: 9, split: "cuts", cuts: [1, 2.1, 4, 8, 12] }, 20)).toEqual([{ from: 2, to: 4 }, { from: 4, to: 8 }, { from: 8, to: 9 }]);
    expect(partsOf({ from: 5, to: 5 }, 20)).toEqual([]);
  });
  it("knows the moments of a part", () => {
    expect(momentOf({ from: 2, to: 4 }, "first", 9)).toBe(2);
    expect(momentOf({ from: 2, to: 4 }, "last", 9)).toBeCloseTo(4 - 1 / 24);
    expect(momentOf({ from: 2, to: 4 }, "at", 3)).toBe(3);
  });
  it("goes to a ControlNet without taking a swap apart, and keeps a model that is chosen", () => {
    const x = controlPatch({ video_submode: "swap", swap_engine: "ref2va", controlnet: "off" }, "a.mp4", ["v1.safetensors", "fun_union_2.0.safetensors"]);
    expect(x).toEqual({ control_media: "a.mp4", controlnet: "fun_union_2.0.safetensors" });
    expect(controlPatch({ video_submode: "standard", controlnet: "mine" }, "a.mp4", ["v1"])).toEqual({ control_media: "a.mp4" });
    expect(controlPatch({ video_submode: "swap", swap_engine: "viggle_edit" }, "a.mp4", ["v1"]).video_submode).toBe("standard");
  });
  it("gives a swap the clip and the stretch a grey video was made from", () => {
    const a = { id: "a", name: "", file: "takes/grey.mp4", kind: "video", bin: "", source: "generated", params: { element: { what: "grey", src: "media/x.mp4", start: 2, seconds: 3 } } };
    expect(swapPatch({ video_submode: "standard" }, a, "")).toMatchObject({ video_submode: "swap", swap_engine: "ref2va", motion: "grey", motion_video: "takes/grey.mp4", guide_video: "media/x.mp4", guide_in: 2, guide_out: 5, motion_from: 2 });
  });
});
