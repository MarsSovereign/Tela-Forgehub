import { describe, expect, it } from "vitest";
import ref from "./schedules_ref.json";
import { knotsFor, PIKA6 } from "../create/schedules";
import { FACE_HOW, faceFormat, faceWorks, setFace, sidesOf, faceLook, faceLoras, absPath, checkpointNames, dwdNames, loraNames, joinRef, KINDS, kindOf, loraPatch, loraRows, modeOf, toKind, nearAspect, refTagOf, retag, splitRef, takeSeconds, writeRequest, type Params, type Project, type Take, waitsFor } from "../create/model";

describe("schedules", () => {
  it("match the WebUI's sigma lists", () => {
    for (const [key, want] of Object.entries(ref)) {
      const [name, steps, shift] = key.split("|");
      expect(knotsFor(name, Number(steps), shift), key).toBe(want);
    }
    expect(knotsFor("pika6", 0, "")).toBe(PIKA6);
    expect(knotsFor("nope", 4, "")).toBe("");
  });
});

describe("shot model", () => {
  it("the mode follows from the inputs, and can be forced", () => {
    expect(modeOf({})).toBe("standard");
    expect(modeOf({ ref_items: ["a.png"] })).toBe("multiref");
    expect(modeOf({ ref_items: ["a.png"], first_frame: "b.png" })).toBe("fl2va");
    expect(modeOf({ canvas_path: "c.mp4", first_frame: "b.png" })).toBe("inpaint");
    expect(modeOf({ first_frame: "b.png", _mode: "multiref" })).toBe("multiref");
    expect(modeOf({ video_submode: "swap", ref_items: ["a.png"] })).toBe("swap");
  });

  it("reference specs split and join, drive letters stay", () => {
    for (const s of ["C:/a b.png:768:prompt", "media/x.png:match", "v.mp4:w0", "C:/a.png", "a.png:0.5mp:w0-2:prompt"]) expect(joinRef(splitRef(s))).toBe(s);
    expect(splitRef("C:/a.png:768")).toEqual({ file: "C:/a.png", size: "768", tail: "" });
    expect(refTagOf(["a.png", "v.mp4", "b.png:max", "s.wav"], 2)).toBe("<Picture 2>");
  });

  it("LoRA rows survive the round trip through the core's fields", () => {
    const rows = loraRows({ lora: "a", lora_strength: 0.7, lora_mode: "fold", lora2: "b", lora2_strength: 0.3, extra_loras: [{ file: "c", strength: 1, mode: "auto", enabled: false }] });
    expect(rows.map((r) => [r.file, r.strength, r.enabled])).toEqual([["a", 0.7, true], ["b", 0.3, true], ["c", 1, false]]);
    expect(loraRows(loraPatch(rows))).toEqual(rows);
    expect(loraPatch([]).lora).toBe("none");
  });

  it("lengths and paths", () => {
    expect(takeSeconds({ trim: null, params: { seconds: 2 } } as unknown as Take)).toBeCloseTo(56 / 24);
    expect(takeSeconds({ trim: { in: 0.5, out: 1.5 }, params: {} } as unknown as Take)).toBe(1);
    const p = { folder: "D:/p" } as Project;
    expect(absPath(p, "media/a.png")).toBe("D:/p/media/a.png");
    expect(absPath(p, "C:/x.png")).toBe("C:/x.png");
  });
});

describe("AI writing", () => {
  it("asks by what the shot holds", () => {
    expect(writeRequest({})).toBeNull();
    expect(writeRequest({ prompt: "fox" })).toMatchObject({ what: "polish", body: { mode: "video_base", raw_text: "fox" } });
    expect(writeRequest({ ref_items: ["v.mp4", "a.png:768"] })).toMatchObject({ what: "write", body: { mode: "video_multiref", images: ["a.png:768"], other_refs: ["<Video 1>"] } });
    expect(writeRequest({ last_frame: "b.png" })).toMatchObject({ body: { mode: "video_fl2va", frame_role: "last" } });
    expect(writeRequest({ prompt: "fox", audio_mode: "none" })!.body.raw_text).not.toBe("fox");
  });

  it("tags follow their material", () => {
    expect(retag("<Picture 1> meets <Picture 2>", ["a.png", "b.png"], ["b.png"])).toBe("<Picture 1> meets <Picture 1>");
    expect(retag("<Picture 1> and <Picture 2>", ["a.png", "b.png"], ["b.png", "a.png"])).toBe("<Picture 2> and <Picture 1>");
    expect(retag("<Picture 1>", ["a.png"], ["a.png:768", "c.png"])).toBe("<Picture 1>");
  });
});

it("a cover takes the film's aspect", () => {
  expect(["576x320", "320x576", "640x640", "1680x720"].map(nearAspect)).toEqual(["16:9", "9:16", "1:1", "21:9"]);
});

describe("the four kinds of a shot", () => {
  const go = (p: Params, k: Parameters<typeof toKind>[1], e?: "viggle" | "inpaint") => ({ ...p, ...toKind(p, k, e) });
  it("names what a shot is", () => {
    expect(["gen", "swap", "edit", "edit", "dub", "gen"]).toEqual([{}, { video_submode: "swap" }, { video_submode: "swap", swap_engine: "viggle_edit" }, { canvas_path: "a.mp4" }, { dub_video: "a.mp4" }, { extend_clip: "a.mp4" }].map((p) => kindOf(p)));
  });
  it("goes from any to any, whatever material is left over", () => {
    const p = { dub_video: "a.mp4", extend_clip: "b.mp4", canvas_path: "c.mp4", guide_video: "d.mp4", ref_items: ["e.png"], aspect: "9:16" };
    for (const a of KINDS) for (const b of KINDS) expect(kindOf(go(go(p, a), b))).toBe(b);
    expect(modeOf(go(go(p, "dub"), "gen"))).toBe("extend");                              // the clip it goes on from is material of the generated shot
    expect(modeOf({ ...go(p, "gen"), extend_clip: "" })).toBe("multiref");                // what lies on the other pages plays no part
  });
  it("gives back the engine and the shape it took", () => {
    const s = go(go({ video_submode: "swap", swap_engine: "viggle_swap" }, "edit", "viggle"), "swap");
    expect(s.swap_engine).toBe("viggle_swap");
    const e = go({ aspect: "9:16", audio_mode: "generate" }, "edit", "inpaint");
    expect([e.aspect, e.audio_mode]).toEqual(["auto", "auto"]);                       // a repainted clip keeps its size and its sound
    for (const k of ["gen", "dub"] as const) expect([go(e, k).aspect, go(e, k).audio_mode]).toEqual(["9:16", "generate"]);
    expect(go({ audio_mode: "custom_file" }, "edit", "inpaint").audio_mode).toBe("custom_file");
  });
});

it("each model list holds what its field can use", () => {
  const loras = [["a/pi_dwd.st", "dwd"], ["pi_dwd.st", "dwd"], ["codec.st", "codecopsd"], ["rv.st", "refvsr"], ["ideo.st", "ideogram"], ["turbo.st", "h3"], ["odd.st", "unknown"]].map(([name, family]) => ({ name, family }));
  expect(dwdNames(loras)).toEqual(["a/pi_dwd.st"]);
  expect(loraNames(loras)).toEqual(["turbo.st", "odd.st"]);
  expect(loraNames(loras, true)).toEqual(["ideo.st", "odd.st"]);
  const main = [{ name: "v", family: "h3", role: "video" }, { name: "i", family: "h3", role: "image" }, { name: "r", family: "h3", role: "remake" }, { name: "ideo", family: "ideogram" }];
  expect((["video", "swap", "image"] as const).map((x) => checkpointNames(main, x))).toEqual([["v"], ["v"], ["v", "i", "ideo"]]);
  const viggle = [...main, { name: "Edit/viggle_swap_x", family: "h3", role: "remake" }, { name: "viggle_EDIT_x", family: "h3", role: "remake" }];
  expect((["viggle_swap", "viggle_edit"] as const).map((x) => checkpointNames(viggle, x))).toEqual([["r", "Edit/viggle_swap_x"], ["r", "viggle_EDIT_x"]]);
});

describe("face motion", () => {
  it("puts a prompt into the LoRA's sections", () => {
    const own = faceFormat('A man in a red coat. He says: "Hi."', ["a.png:768"]);
    expect(own).toMatch(/^face_motion:\nsubject_definitions:\n<Subject 1> is the person as seen in <Picture 1>\.\ndetailed_description: A man in a red coat\. He says: "Hi\."\n/);
    expect(faceFormat(own, ["a.png"])).toBe(own);
    const six = "subject_definitions:\n<Subject 1> is the man in <Picture 1>.\n\nsummary: x\nretention_analysis:\nkeep it\n\ndetailed_description: [Shot 1] He nods.\nThen stops.\noverall_soundscape: rain\nnon_diegetic_music: N/A";
    expect(faceFormat(six)).toBe("face_motion:\nsubject_definitions:\n<Subject 1> is the man in <Picture 1>.\ndetailed_description: [Shot 1] He nods.\nThen stops.\noverall_soundscape: rain\nnon_diegetic_music: N/A");
    const two = faceFormat(own, ["a.png:768", "b.png"], [], "RL");
    expect(two).toContain("<Subject 1> is the person as seen in <Picture 1>. <Subject 2> is the person as seen in <Picture 2>, initially on the left.\ndetailed_description: A man in a red coat.");
    expect(two.match(/face_motion:/g)).toHaveLength(1);
    const both = faceFormat("Hi", ["a.png", "b.png"], [], "LR");                  // picked the other way round afterwards
    expect(faceFormat(both, ["a.png", "b.png"], [], "RL")).toBe(faceFormat("Hi", ["a.png", "b.png"], [], "RL"));
    expect(faceWorks({ ...FACE_HOW, body: "gnm", look: "photo", shape: "photo" })).toEqual({ ...FACE_HOW, body: "gnm" });
    expect(setFace({ guide: "erase" })).toContain("body and clothes are those of the guide");
    const pick = (who: 0 | 1, x: number) => ({ who, at: 0, shape: [[[x, 0], [x + 0.1, 0], [x, 1]] as [number, number][]] });
    expect([sidesOf({ who: "P", picks: [pick(0, 0.7), pick(1, 0.1)] }), sidesOf({ who: "P", picks: [pick(0, 0.7)] }), sidesOf({ who: "LR" }), sidesOf({})]).toEqual(["RL", "1", "LR", "1"]);
    expect(faceFormat("Hi", ["a.png", "b.png"], [], "LR")).toContain("<Picture 1>, initially on the left. <Subject 2> is the person as seen in <Picture 2>, initially on the right.");
    expect(faceFormat("@Li waves", [], ["Li"])).toContain("<Subject 1> is @Li .");
  });
  it("knows its LoRAs and turns a shot into one with references", () => {
    expect(faceLoras(["a/other.safetensors", "h3_face_motion_512p.safetensors", "x/h3_face_motion_384p.safetensors"])).toEqual(["x/h3_face_motion_384p.safetensors", "h3_face_motion_512p.safetensors"]);
    expect([faceLook("x_512p.safetensors"), faceLook("x_384p.safetensors")]).toEqual(["gnm_studio", "per_person"]);
    expect(modeOf({ face_motion: { mesh: "h.mp4" } })).toBe("multiref");
  });
});
describe("what a new shot waits for", () => {
  const open = (p: Params, shared: string[] = []) => waitsFor(p, shared).filter((s) => !s.done).map((s) => s.keys[0]);
  it("follows the kind of the shot", () => {
    expect(open({})).toEqual(["prompt", "checkpoint"]);
    expect(open({ _mode: "fl2va", prompt: "x" })).toEqual(["first_frame", "checkpoint"]);
    expect(open({ _mode: "fl2va", prompt: "x", last_frame: "a.png", checkpoint: "m" })).toEqual([]);
    expect(open({ _mode: "multiref", prompt: "x", checkpoint: "m" })).toEqual(["ref_items"]);
    expect(open({ _mode: "multiref", prompt: "x", checkpoint: "m" }, ["a.png"])).toEqual([]);
    expect(open(toKind({ checkpoint: "auto" }, "swap"))).toEqual(["guide_video", "role_image", "checkpoint"]);
    expect(open(toKind({}, "edit", "viggle"))).toEqual(["guide_video", "custom_prompt", "checkpoint"]);
    expect(open(toKind({}, "edit", "paint"))).toEqual(["rf_src", "rf_regions", "checkpoint"]);                  // taking something out needs no words
    expect(open({ ...toKind({}, "edit", "paint"), rf_act: "replace" })).toContain("prompt");
    expect(open(toKind({}, "dub"))[0]).toBe("dub_video");
  });
});

it("a background picture takes Viggle's edit model on the swap page itself, and leaves again with it", async () => {
  const { swapEngine, backgroundPatch, waitsFor, modelPatch } = await import("../create/model");
  const p: Record<string, any> = { video_submode: "swap", swap_engine: "viggle_swap", role_image: "a.png", prompt_style: "concise", checkpoint: "swap.safetensors" };
  const put = (q: typeof p, file: string) => { const x = backgroundPatch(q, file), e = swapEngine({ ...q, ...x }, "viggle_swap"); return { ...q, ...x, ...e, ...modelPatch(q, e) }; };
  const both = put(p, "bg.png");
  expect(both).toMatchObject({ swap_engine: "viggle_edit", prompt_style: "h3_6section", keep_bg: false, checkpoint: "" });
  expect(kindOf(both)).toBe("swap");
  expect(waitsFor(both).map((x) => x.keys[0])).toEqual(["guide_video", "role_image", "checkpoint"]);              // the words are written from the form, as for any swap
  expect(put({ ...both, prompt_style: "concise" }, "other.png").prompt_style).toBe("concise");                     // the user's own choice stays
  expect(put(both, "")).toMatchObject({ swap_engine: "viggle_swap", prompt_style: "concise", checkpoint: "swap.safetensors" });
  const plain = { ...both, ...swapEngine(both, "ref2va") };
  expect(plain).toMatchObject({ swap_engine: "ref2va", prompt_style: "concise" });
  expect({ ...plain, ...swapEngine(plain, "viggle_swap") }.swap_engine).toBe("viggle_edit");
  const edit = { ...both, ...toKind(both, "edit", "viggle") };
  expect(kindOf(edit)).toBe("edit");
  expect({ ...edit, ...toKind(edit, "swap") }).toMatchObject({ swap_engine: "viggle_edit", _swap_place: true });
  const gen = { ...both, ...toKind(both, "gen") };
  expect(kindOf({ ...gen, ...toKind(gen, "swap") })).toBe("swap");
});
