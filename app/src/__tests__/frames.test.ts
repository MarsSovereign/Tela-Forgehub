import { describe, expect, it } from "vitest";
import { cropAndPad, frameFor, ratioOf, turned } from "../create/frames";
import { namedIn } from "../create/model";

describe("outpaint frame", () => {
  it("knows the size of a turned picture", () => {
    expect(turned(600, 400, 90)).toEqual([400, 600]);
    expect(turned(100, 100, 45)).toEqual([141, 141]);
  });
  it("crops what the frame leaves out and pads what lies outside", () => {
    expect(cropAndPad({ x: -50, y: 20, w: 300, h: 100 }, 200, 100)).toEqual({ crop: { x: 0, y: 20, w: 200, h: 80 }, pad: { l: 50, t: 0, r: 50, b: 20 } });
  });
  it("fits a shape around the whole picture", () => {
    expect(frameFor(600, 400, "16:9")).toMatchObject({ y: 0, h: 400 });
    expect(frameFor(600, 400, "1:1")).toEqual({ x: 0, y: -100, w: 600, h: 600 });
    expect(ratioOf("custom", "800x400")).toBe(2);
  });
});

it("finds the characters a prompt names", () => {
  const c = (name: string) => ({ id: name, name, desc: "", refs: [], voice: "", refmods: [] });
  expect(namedIn("@小美 走来", [c("小美"), c("Ann")]).map((x) => x.name)).toEqual(["小美"]);
});
