import { expect, test } from "vitest";
import { aheadOf, anglesOf, stepOf, thingName } from "./placeWorld";

test("looking and walking go the way one faces", () => {
  const [round, up] = anglesOf([1, 1, 1], [1, 1, -4]); expect([round, up]).toEqual([0, 0]);
  for (const aim of [[3, 2, 1], [-2, 0, 4], [0, 5, .1]] as [number, number, number][]) { const [a, b] = anglesOf([0, 0, 0], aim), d = aheadOf(a, b), l = Math.hypot(...aim); d.forEach((v, i) => expect(v).toBeCloseTo(aim[i] / l, 5)); }
  const near = (a: number[], b: number[]) => a.forEach((v, i) => expect(v).toBeCloseTo(b[i], 5));
  near(stepOf(["w"], 0, 2), [0, 0, -2]); near(stepOf(["d"], 0, 2), [2, 0, 0]); near(stepOf(["w"], Math.PI / 2, 2), [2, 0, 0]); near(stepOf(["d"], Math.PI / 2, 1), [0, 0, 1]); near(stepOf(["e", "shift"], 1, 1), [0, 1, 0]); near(stepOf(["a", "d"], 0, 1), [0, 0, 0]);
  expect(thingName("old_desk.003")).toBe("old desk");
});
