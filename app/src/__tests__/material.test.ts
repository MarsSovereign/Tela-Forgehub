import { describe, expect, it } from "vitest";
import { addCard, cardsOf, changeFile, changeUse, counted, found, freeName, named, noteMaterial, ofMode, quarrels, removeCard, renamed, setSound, unnamed, useOf } from "../create/material";
import { modeOf, type Params } from "../create/model";

const after = (p: Params, x: Params): Params => ({ ...p, ...x });
const put = (p: Params, file: string, use: string) => after(p, addCard(p, file, use));

describe("the files of a shot", () => {
  it("go where their use puts them, and that alone decides how the shot is made", () => {
    let p: Params = { _mode: "gen", seconds: 6, aspect: "16:9", prompt: "" };
    expect(modeOf(p)).toBe("standard");
    p = put(p, "a.png", "ref");
    expect([modeOf(p), p.ref_items]).toEqual(["multiref", ["a.png"]]);
    p = put(p, "b.png", "first");
    expect([modeOf(p), p.first_frame]).toEqual(["fl2va", "b.png"]);
    p = put(p, "c.png", "first");                                          // the one that was there becomes a reference
    expect([p.first_frame, p.ref_items]).toEqual(["c.png", ["a.png", "b.png"]]);
    p = put(p, "d.png", "key");
    expect(p.mid_frames).toEqual([{ file: "d.png", at: 3 }]);
    p = put(p, "e.mp4", "extend");
    expect([modeOf(p), p.aspect, p._aspect]).toEqual(["extend", "auto", "16:9"]);
    p = after(p, removeCard(p, found(p, "e.mp4")!));
    expect([modeOf(p), p.aspect]).toEqual(["fl2va", "16:9"]);
    expect(cardsOf(p).map((c) => [c.role, c.file])).toEqual([["first", "c.png"], ["key", "d.png"], ["ref", "a.png"], ["ref", "b.png"]]);
  });
  it("change their use without losing what was set", () => {
    let p: Params = { _mode: "gen", prompt: "<Picture 1> meets <Picture 2>", ref_items: ["a.png:768", "b.png"], material: { "a.png": { name: "红", desc: "a girl" } } };
    p = after(p, changeUse(p, found(p, "a.png")!, "last"));
    expect([p.last_frame, p.ref_items, p.material["a.png"].desc]).toEqual(["a.png", ["b.png"], "a girl"]);
    p = after(p, changeUse(p, found(p, "a.png")!, "storyboard"));
    expect([p.last_frame, p.ref_items, useOf(p, found(p, "a.png")!)]).toEqual(["", ["b.png", "a.png"], "storyboard"]);
    p = after(p, changeUse(p, found(p, "a.png")!, "ref"));
    expect(useOf(p, found(p, "a.png")!)).toBe("ref");
    p = after(p, changeFile(p, found(p, "a.png")!, "z.png"));
    expect([p.ref_items, p.material]).toEqual([["b.png", "z.png"], { "z.png": { name: "红", desc: "a girl", use: "" } }]);
  });
  it("sounds: a recording that is locked, and a video's own", () => {
    let p: Params = { _mode: "gen", ref_items: ["v.wav", "m.mp4"], ref_trims: { "v.wav": [2, 5], "m.mp4": [1, null] } };
    p = after(p, changeUse(p, found(p, "v.wav")!, "lock"));
    expect([p.audio_mode, p.audio_file, p.audio_start, p.ref_items]).toEqual(["custom_file", "v.wav", 2, ["m.mp4"]]);
    expect(modeOf(p)).toBe("multiref");
    p = after(p, changeUse(p, found(p, "v.wav")!, "voice"));
    expect([p.audio_mode, p.audio_file, p.ref_items]).toEqual(["generate", "", ["m.mp4", "v.wav"]]);
    p = after(p, setSound(p, "m.mp4", "lock"));
    expect([p.audio_file, p.audio_start, cardsOf(p).filter((c) => c.file === "m.mp4").length]).toEqual(["m.mp4", 1, 1]);
    expect(counted(p)).toEqual([["video.ref", 1], ["lock", 1], ["audio.voice", 1]]);
    p = after(p, removeCard(p, found(p, "m.mp4")!));
    expect([p.audio_mode, p.audio_file]).toEqual(["generate", ""]);
  });
  it("a control video brings its ControlNet and takes it away again", () => {
    let p = after({}, addCard({}, "c.mp4", "control", { nets: ["tile", "h3_union"] }));
    expect([p.controlnet, p.control_media]).toEqual(["h3_union", "c.mp4"]);
    expect(quarrels(p, { taken: () => false })).toEqual(["netPlain"]);
    p = after(p, removeCard(p, found(p, "c.mp4")!));
    expect([p.controlnet, p.control_media]).toEqual(["off", ""]);
    expect(quarrels({ controlnet: "x" })).toEqual([]);                          // without a file it plays no part
  });
  it("what belonged to a file that is gone stands on its own again", () => {
    const p: Params = { ref_items: ["a.png", "coat.png"], material: { "a.png": { name: "红" }, "coat.png": { owner: "a.png" } } };
    expect(removeCard(p, found(p, "a.png")!).material).toEqual({ "coat.png": { owner: "" } });
    expect(changeFile(p, found(p, "a.png")!, "b.png").material["coat.png"].owner).toBe("b.png");
  });
});

it("a locked sound goes with its video", () => {
  const p: Params = { _mode: "gen", ref_items: ["a.mp4"], audio_mode: "custom_file", audio_file: "a.mp4", audio_start: 3 };
  expect(changeFile(p, found(p, "a.mp4")!, "b.mp4")).toMatchObject({ ref_items: ["b.mp4"], audio_file: "b.mp4", audio_start: 0 });
  expect(after(p, changeUse(p, found(p, "a.mp4")!, "extend"))).toMatchObject({ extend_clip: "a.mp4", audio_mode: "generate", audio_file: "" });
});
it("a control picture is a picture", () => {
  const p = after({}, addCard({}, "pose.png", "control"));
  expect(cardsOf(p).map((c) => [c.kind, c.role])).toEqual([["image", "control"]]);
});
it("the prompt is left alone when no number changes", () => expect("prompt" in addCard({ prompt: "x", ref_items: ["a.png"] }, "b.png", "ref")).toBe(false));

describe("names", () => {
  it("change only where they stand", () => {
    expect(renamed("@图1 @图10 ＠图1", "图1", "小明", ["图1", "图10"])).toBe("@小明 @图10 ＠小明");
    expect(renamed("@小明爸爸和@小明", "小明", "阿明", ["小明", "小明爸爸"])).toBe("@小明爸爸和@阿明");
  });
  const p: Params = { _mode: "gen", ref_items: ["a.png", "b.png"], last_frame: "l.png", material: { "a.png": { name: "图1" }, "l.png": { name: "End" } } };
  it("stand for the tags and turn back into them", () => {
    const own = named("<Subject 1> is from <Picture 1>, not <Picture 2>; ends on <Picture 3>.", p);
    expect(own).toBe("<Subject 1> is from @图1, not <Picture 2>; ends on @End.");
    expect(unnamed(own, p)).toBe("<Subject 1> is from <Picture 1>, not <Picture 2>; ends on <Picture 3>.");
    expect(unnamed("@图12 @图1", p)).toBe("@图12 <Picture 1>");
    expect(named("<Picture 1>", p, ["s.png"])).toBe("<Picture 1>");                         // the scene's own comes first
  });
  it("are given once only", () => expect(freeName(p, "图", [{ name: "图2" }])).toBe("图3"));
  it("the writing model is told what the material is for", () => {
    const said = noteMaterial({ ...p, material: { "a.png": { desc: "a girl", owner: "c1" } }, mid_frames: [{ file: "m.png", at: 2 }] }, [], [{ id: "c1", name: "小红" }]);
    expect(said).toContain("<Picture 1>: a girl; belongs to @小红.");
    expect(said).toContain("At 2 s the shot passes through a given picture;");
    expect(noteMaterial(p)).toBe("");
  });
});

it("settings of a version made while tabs decided keep their meaning", () => {
  expect(ofMode({ video_submode: "standard", ref_image: "a.png", ref_items: ["b.png"], first_frame: "c.png" })).toMatchObject({ _mode: "gen", ref_items: ["a.png"], ref_image: "", first_frame: "" });
  expect(ofMode({ video_submode: "multiref", ref_items: ["b.png"], last_frame: "c.png", extend_clip: "d.mp4" })).toMatchObject({ ref_items: ["b.png"], last_frame: "", extend_clip: "" });
  expect(ofMode({ video_submode: "extend", extend_clip: "a.mp4", ref_items: ["b.png"] }).ref_items).toEqual([]);
  expect(ofMode({ video_submode: "extend", extend_clip: "a.mp4", ref_items: ["b.png"], material: {} }).ref_items).toEqual(["b.png"]);
  expect(ofMode({ video_submode: "dub", dub_video: "a.mp4" })).toEqual({ video_submode: "dub", dub_video: "a.mp4" });
});
