import { stepsOf, type Asset } from "../create/model";
import { speakers, songBrief, talk } from "../create/prompts";
import { describe, expect, it, test } from "vitest";
import { nextSpeaker, shotsFrom, spoken, videoFrame, withDialogue } from "../create/prompts";

test("dialogue goes in at the caret, for whoever speaks next", () => {
  const a = withDialogue("She turns.", 10, 10, "Chinese");
  expect(a.text).toBe("She turns.\n(S1) says: <d>[Chinese] </d>");
  expect(a.text.slice(a.caret)).toBe("</d>");
  expect(nextSpeaker(a.text, a.text.length)).toBe(2);
  expect(withDialogue("hello", 0, 5, "English").text).toBe("(S1) says: <d>[English] hello</d>");
  expect(spoken(a.text).filter((x) => x.who).map((x) => x.text)).toEqual(["(S1) says: <d>[Chinese] </d>"]);
});

test("the frame fits what the shot has", () => {
  expect(videoFrame("t2v", {}, ["image", "image", "audio"], 124)).toContain("<Subject 2> is the character or visual element from <Picture 2>");
  expect(videoFrame("t2v", { first_frame: "a", last_frame: "b" }, [], 124)).toContain("5.17-second mark");
});

test("a shot list from elsewhere", () => {
  expect(shotsFrom('[{"prompt":"a","seconds":3},{"prompt":"b","chain":true}]')!.shots.map((s) => [s.seconds, s.join])).toEqual([[3, "cut"], [5, "continue"]]);
  expect(shotsFrom("一只猫走过")).toBeNull();
  expect(shotsFrom("[1,2]")).toBeNull();
});

describe("the brief for a song's cover", () => {
  const song = (x: object) => ({ id: "a", name: "夜车", file: "s.flac", kind: "audio", bin: "", source: "generated", ...x }) as Asset;
  it("tells the style, the lyrics and the wish, and leaves out what is not there", () => {
    const b = songBrief(song({ params: { prompt: "city pop", lyrics: "[Verse]\n末班车" } }), "霓虹灯");
    expect(b).toContain("夜车"); expect(b).toContain("city pop"); expect(b).toContain("末班车"); expect(b).toContain("霓虹灯");
    expect(songBrief(song({}), "")).not.toMatch(/undefined|Lyrics:|wish for the picture/);
    expect(songBrief(song({ heard: { language: "zh", lines: [{ start: 0, end: 1, text: "听到的词" }] } }), "")).toContain("听到的词");
  });
});

describe("speakers", () => {
  it("finds who speaks, once each", () => {
    expect(speakers("阿明（小声）：走吧\n@小雨: Go!\n阿明：好\n没有名字的一行")).toEqual(["阿明", "小雨"]);
  });
});

describe("talk", () => {
  it("counts the lines and how long they take", () => {
    expect(talk("a man stands")).toEqual({ lines: 0, seconds: 0, open: false });
    expect(talk("(S1) says: <d>[Chinese] 今天天气真的很好啊我们走</d>\n(S2) says: <d>[English] five words are said here</d>")).toEqual({ lines: 2, seconds: 5.2, open: false });
  });
  it("sees a tag without its half", () => {
    expect(talk("<d>one").open).toBe(true);
    expect(talk("one</d>").open).toBe(true);
    expect(talk("<d>one <d>two</d>").open).toBe(true);
  });
});

describe("stepsOf", () => {
  it.each([[["--steps", "6"], "6"], [["--knots", "1,0.9,0.5,0"], "3"], [["--steps", "6", "--latent-upscaler", "C:/u.safetensors:4+2:cfg=1"], "4+2"], [["--steps", "6", "--latent-upscaler", "none:denoise=0.4:steps=4"], "6+4"],
    [["--steps", "8", "--stop-after-step", "3", "--stop-preview", "o.mp4"], "3/8"], [["--steps", "8", "--stop-after-step", "3"], "3+5"], [["--size", "1x1"], ""], [undefined, ""]])("%j", (c, x) => expect(stepsOf(c as string[])).toBe(x));
});
