import { expect, it } from "vitest";
import { loraPatch, loraRows } from "../create/model";
import { knotsFor, noiseOf, spanOf, stepsIn, SCHEDULES } from "../create/schedules";

it("turns steps into a stretch of noise and back, for every schedule", () => {
  for (const name of SCHEDULES) for (const n of [2, 4, 8, 25]) {
    const k = noiseOf({ knots: knotsFor(name, n, "12") });
    expect(k.length, `${name} ${n}`).toBe(n + 1);
    for (let a = 1; a <= n; a++) for (let b = a; b <= n; b++) expect(stepsIn(k, spanOf(k, a, b)), `${name} ${n} ${a}-${b}`).toEqual(Array.from({ length: b - a + 1 }, (_, i) => a + i));
  }
});
it("knows no steps when the schedule is tela's own", () => {
  expect(noiseOf({})).toEqual([]);
  expect(noiseOf({ knots: "1,abc,0" })).toEqual([]);
  expect(noiseOf({ knots: "0.5,0.9,0" })).toEqual([]);
});
it("keeps the limits of a LoRA when the list is stored", () => {
  const rows = [{ file: "a", strength: 1, mode: "auto", enabled: true, when: [{ lo: 0, hi: 0.5, strength: 0.3 }], blocks: "0..4" }, { file: "b", strength: 1, mode: "auto", enabled: true, blocks: "3" }];
  expect(loraRows(loraPatch(rows))).toEqual(rows);
  expect(loraPatch([{ file: "c", strength: 1, mode: "auto", enabled: true }])).toMatchObject({ lora_when: [], lora_blocks: "" });
});
