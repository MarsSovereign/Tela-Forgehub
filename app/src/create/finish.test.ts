import { describe, expect, it } from "vitest";
import { placeOf } from "./Finish";
import type { Card } from "./story";
import { spectrumAt } from "./Timeline";

describe("finishing", () => {
  it("puts a frame of a version on the timeline, or nowhere when it is cut away", () => {
    const take = { id: "t", frames: 100, trim: { in: 1, out: 3 } };
    const cards = [{ shot: { id: "s" }, take, index: 0, start: 48, frames: 24, fade: 0, joined: false, speed: 2 }] as unknown as Card[];
    expect(placeOf(cards, "s", "t", 34)).toBe(53);
    expect(placeOf(cards, "s", "t", 5)).toBeNull();
    expect(placeOf(cards, "s", "old", 34)).toBeNull();
  });
  it("finds the pitch of a tone", () => {
    const ch = Float32Array.from({ length: 4000 }, (_, i) => Math.sin((2 * Math.PI * 1000 * i) / 16000));
    const s = spectrumAt(ch, 2000);
    expect(s.indexOf(Math.max(...s))).toBe(32);
    expect(s[120]).toBeLessThan(0.3);
  });
});

describe("questions", () => {
  it("never uses window.confirm, which the desktop program answers too late", () => {
    const files = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    expect(Object.keys(files).length).toBeGreaterThan(20);
    expect(Object.entries(files).filter(([f, s]) => !f.endsWith(".test.ts") && /window\.confirm\(|[^.\w]confirm\(/.test(s)).map(([f]) => f)).toEqual([]);
  });
});
