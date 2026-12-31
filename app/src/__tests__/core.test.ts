import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { DICTS, LANGUAGES, translate } from "../i18n";
import { applyRecipe, DEFAULT_PARAMS, framesFor, mediaUrl, normalizeParams, refTag, sizeFor, stage1Size } from "../lib/api";
import { formatTc, frameAt } from "../components/Monitor";

const SRC = join(__dirname, "..");
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) return f === "__tests__" || f === "i18n" ? [] : sources(p);
    return /\.(tsx?|css)$/.test(f) ? [p] : [];
  });
}

describe("i18n", () => {
  it("every language has every key, with the same placeholders", () => {
    const base = DICTS["zh-CN"];
    for (const lang of Object.keys(LANGUAGES) as (keyof typeof LANGUAGES)[]) {
      expect(Object.keys(DICTS[lang]).sort()).toEqual(Object.keys(base).sort());
      for (const [k, v] of Object.entries(base)) {
        const vars = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort();
        expect(vars(DICTS[lang][k as keyof typeof base]), `${lang} ${k}`).toEqual(vars(v));
      }
    }
  });

  it("no Chinese text is hard-coded outside the dictionaries", () => {
    const offenders = sources(SRC).filter((p) => /[\u4e00-\u9fff]/.test(readFileSync(p, "utf8").replace(/\/\/.*$|\/\*[\s\S]*?\*\//gm, "")));
    expect(offenders).toEqual([]);
  });

  it("fills placeholders", () => {
    expect(translate("en", "ws.later", { m: "M3" })).toBe("This workspace arrives in M3.");
  });
});

describe("helpers", () => {
  it("a recipe keeps the prompt and seed but replaces sampling", () => {
    const cur = { ...DEFAULT_PARAMS, prompt: "fox", seed: 7, sampler: "euler" };
    const out = applyRecipe(cur, { prompt: "other", seed: 1, sampler: "lcm", loras: [{ name: "a", strength: 1, mode: "fold", enabled: true }] });
    expect([out.prompt, out.seed, out.sampler, out.loras.length]).toEqual(["fox", 7, "lcm", 1]);
  });

  it("media urls escape the path and token", () => {
    expect(mediaUrl("http://127.0.0.1:1", "a&b", "G:\\x y.mp4")).toBe("http://127.0.0.1:1/media?path=G%3A%5Cx%20y.mp4&token=a%26b");
  });

  it("timecode is mm:ss:ff at 24 fps", () => {
    expect(formatTc(0)).toBe("00:00:00");
    expect(formatTc(61.5)).toBe("01:01:12");
  });
});

describe("M2 helpers", () => {
  it("frame counts follow tela's 17k+5 rule like the core", () => {
    expect([0.1, 2, 3, 10].map(framesFor)).toEqual([5, 56, 73, 243]);
  });
  it("size tiers land on the usual sizes", () => {
    expect(sizeFor([9, 16], 0.18)).toEqual([320, 576]);
    expect(sizeFor([16, 9], 0.18)).toEqual([576, 320]);
  });
  it("latent split samples stage 1 at the ratio", () => {
    const p = normalizeParams({ width: 640, height: 1152, latent: { mode: "split", model: "u", ratio: 0.5, s2: 2, denoise: 0.45, steps: 0, sampler: "" } });
    expect(stage1Size(p)).toEqual([320, 576]);
    expect(stage1Size(normalizeParams({ width: 640, height: 1152 }))).toEqual([640, 1152]);
  });
  it("reference tags count per kind", () => {
    const refs = ["a.png", "v.mp4", "b.jpg", "s.wav"].map((path) => ({ path, size: "", windows: "", prompt_only: false }));
    expect(refs.map((_, i) => refTag(refs, i))).toEqual(["<Picture 1>", "<Video 1>", "<Picture 2>", "<Audio 1>"]);
  });
  it("old records get every new field, and recipes keep the inputs", () => {
    const old = normalizeParams({ prompt: "x", checkpoint: "c" } as never);
    expect(old.latent.mode).toBe("off");
    expect(old.audio.mode).toBe("auto");
    const cur = normalizeParams({ prompt: "keep", first_frame: "f.png", mode: "i2v" });
    const next = applyRecipe(cur, { first_frame: "other.png", sampler: "euler", latent: { mode: "split" } as never });
    expect(next.first_frame).toBe("f.png");
    expect(next.prompt).toBe("keep");
    expect(next.sampler).toBe("euler");
    expect(next.latent.ratio).toBe(0.5);   // partial nested values are filled in
  });
});

describe("frames of a video", () => {
  it("steps one frame at a time, also where the middle of a frame is an exact number of microseconds", () => {
    let t = 0.5 / 24;
    for (let n = 1; n < 200; n++) { t = Math.floor(((frameAt(t) + 1.5) / 24) * 1e6) / 1e6; expect(frameAt(t)).toBe(n); }
    for (let n = 198; n >= 0; n--) { t = Math.floor(((frameAt(t) - 0.5) / 24) * 1e6) / 1e6; expect(frameAt(t)).toBe(n); }
    expect(frameAt(Math.floor((7 / 24) * 1e6) / 1e6)).toBe(7);
  });
});
