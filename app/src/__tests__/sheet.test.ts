import { describe, expect, it } from "vitest";
import { moveCut, moveViews, widthsOf, type Column } from "../create/CharacterSheet";

const cols: Column[] = [["a", 0, 0.25], ["b", 0.25, 0.25], ["c", 0.5, 0.25], ["d", 0.75, 0.25]].map(([id, x, w]) => ({ id, x, w, base: w }) as Column);
describe("the lines between the columns of a character sheet", () => {
  it("gives one column more and takes it from all to its right alike", () => {
    const m = moveCut(cols, 0, 0.4);
    expect(m.map((c) => +c.w.toFixed(3))).toEqual([0.4, 0.2, 0.2, 0.2]);
    expect(m[3].x + m[3].w).toBeCloseTo(1);
    expect(widthsOf(m)).toEqual({ a: 1.6, b: 0.8, c: 0.8, d: 0.8 });
    expect(widthsOf(cols)).toEqual({});
  });
  it("leaves the columns to the left alone and none too narrow", () => {
    const m = moveCut(cols, 1, 0.3);
    expect(m[0]).toEqual(cols[0]);
    expect(moveCut(cols, 1, 0).map((c) => +c.w.toFixed(3))[1]).toBe(0.1);
    expect(moveCut(cols, 0, 1).every((c) => c.w >= 0.0999)).toBe(true);
  });
  it("takes the views along", () => {
    const [p] = moveViews([{ id: "c", rect: [0.5, 0, 0.25, 1], usual: 0.25 }], cols, moveCut(cols, 0, 0.4));
    expect(p.rect.map((n) => +n.toFixed(3))).toEqual([0.6, 0, 0.2, 1]);
  });
});
