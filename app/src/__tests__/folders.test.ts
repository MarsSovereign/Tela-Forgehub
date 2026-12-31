import { describe, expect, it } from "vitest";
import { countIn, folderOf, foldersOf, inside } from "../create/folders";
import type { Asset } from "../create/model";

const a = (id: string, file: string) => ({ id, file, name: id, kind: "image" }) as Asset;
describe("folders of material", () => {
  const list = [a("1", "media/x.png"), a("2", "media/角色/主角/y.png"), a("3", "media/角色/z.png"), a("4", "takes/old.png")], info = { folders: ["空", "角色", "角色 2"], made: { "4": "软件生成/首帧" } };
  it("come from the disk and from where things lie, each after the one it is in", () => {
    const all = foldersOf(list, info);
    expect(new Set(all)).toEqual(new Set(["空", "角色", "角色/主角", "角色 2", "软件生成", "软件生成/首帧"]));
    expect(all.indexOf("角色/主角")).toBe(all.indexOf("角色") + 1);
    expect(list.map((x) => folderOf(x, info))).toEqual(["", "角色/主角", "角色", "软件生成/首帧"]);
  });
  it("hold what lies in them, or what lies below as well", () => {
    expect(countIn(list, ["", "角色", "空"], info, false)).toEqual({ "": 1, 角色: 1, 空: 0 });
    expect(countIn(list, ["", "角色", "空"], info, true)).toEqual({ "": 4, 角色: 2, 空: 0 });
    expect(inside("角色 2", "角色", true)).toBe(false);
  });
});
