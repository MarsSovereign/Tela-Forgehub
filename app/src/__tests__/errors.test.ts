import { expect, test } from "vitest";
import { entryOf, isAbsent } from "../create/absent";
import { noModel, readable } from "../lib/errors";

test("a full GPU and a missing version are said in the user's words", () => {
  const t = (k: string, v?: Record<string, string | number>) => `${k}|${v?.x ?? ""}`;
  expect(readable("gpu_full:ACE Music:1.6:tela: out of memory", t)).toBe("err.gpuTaken|ACE Music");
  expect(readable("gpu_full::1.6:tela: out of memory", t)).toBe("err.gpuFree|1.6");
  expect(readable("gpu_full:::CUDA out of memory", t)).toBe("err.gpuFull|");
  expect(readable("no_take:01", t)).toBe("cannot.no_take|01");
});
test("a model that is not here can be looked up in the library", () => {
  const t = (k: string, v?: Record<string, string | number>) => `${k}|${v?.x ?? ""}`;
  expect(noModel(new Error("'lora not found: H3/turbo.safetensors'"))).toBe("H3/turbo.safetensors");
  expect(readable("checkpoint not found: a b.safetensors", t)).toBe("err.noModel|a b.safetensors");
  expect(noModel("file not found: x.png")).toBe("");
  expect(readable("tela: lora 'nope x.safetensors' not found (searched: G:\\models\\loras [tela])", t)).toBe("err.noModel|nope x.safetensors");
  expect(readable("not_a_prompt:What should I write?\nTell me.", t)).toBe("err.notPrompt|What should I write?\nTell me.");
  const list = [{ id: "one", filename: "Turbo_int8.safetensors", also: ["old-name.safetensors"] }];
  expect(entryOf("H3\\turbo_INT8.safetensors", list)?.id).toBe("one");
  expect(entryOf("sub/old-name.safetensors", list)?.id).toBe("one");
  expect(entryOf("mine.safetensors", list)).toBeUndefined();
  expect([isAbsent("x", [{ name: "x" }]), isAbsent("y", [{ name: "x" }]), isAbsent("D:/m/y.safetensors", []), isAbsent("auto", []), isAbsent("y", undefined)]).toEqual([false, true, false, false, false]);
});
