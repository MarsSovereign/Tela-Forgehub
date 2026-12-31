import { expect, test } from "vitest";
import { nextName, routeLabel, type Project, type Route } from "../create/model";

test("a route is told apart by its scene when there are several", () => {
  const route = (id: string, scene: string, name = "主线") => ({ id, scene, name, ids: [] }) as unknown as Route;
  const one = { scenes: [{ id: "a", name: "A" }], routes: [route("1", "a")] } as unknown as Project;
  const two = { scenes: [...one.scenes, { id: "b", name: "B" }], routes: [...one.routes, route("2", "b"), route("3", "b", "x")] } as unknown as Project;
  expect(routeLabel(one, one.routes[0])).toBe("主线");
  expect(two.routes.map((r) => routeLabel(two, r))).toEqual(["A", "B · 主线", "B · x"]);
});

test("the next episode counts on", () => {
  const n = (x: string) => nextName(x, (k) => `episode ${k}`);
  expect([n("Fox"), n("Fox 2"), n("狐狸 第 9 集"), n("ep09"), n("2049 之后的故事")]).toEqual(["Fox · episode 2", "Fox 3", "狐狸 第 10 集", "ep10", "2049 之后的故事 · episode 2"]);
});
