import { describe, expect, it } from "vitest";
import { mainPeople, putKeyframe, swapBy, swapByPatch, swapExtras } from "../create/model";

const box = (x: number, y: number, w: number, h: number): [number, number][][] => [[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]];
describe("the painted first frame of a swap", () => {
  it("stands in for the older one and leaves the other pictures alone", () => {
    const p = { extra_ref_images: ["hat.png"], extra_ref_roles: ["outfit"] };
    const one = { ...p, ...putKeyframe(p, 0, "a.png") }, two = { ...one, ...putKeyframe(one, 0, "b.png") };
    expect(swapExtras(two).rows).toEqual([["hat.png", "outfit"], ["b.png", "keyframe:0"]]);
    expect(swapExtras({ ...two, ...putKeyframe(two, 0, "") }).rows).toEqual([["hat.png", "outfit"]]);
  });
  it("is put aside while only the character's pictures are used", () => {
    const p = { extra_ref_images: ["a.png"], extra_ref_roles: ["keyframe:0"] };
    const look = { ...p, ...swapByPatch(p, "look") }, back = { ...look, ...swapByPatch(look, "frame") };
    expect([swapBy(p), swapBy(look), swapExtras(look).rows]).toEqual(["frame", "look", []]);
    expect(swapExtras(back).rows).toEqual([["a.png", "keyframe:0"]]);
  });
  it("picks the biggest people, from left to right", () => {
    const far = box(0, .4, .04, .1), man = box(.05, .1, .45, .9), woman = box(.55, .1, .4, .9);
    expect(mainPeople([far, woman, man], 2)).toEqual([man, woman]);
    expect(mainPeople([far], 2)).toBeNull();
  });
});
