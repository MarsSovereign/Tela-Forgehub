import { expect, test } from "vitest";
import { backgroundPatch, swapExtras, peoplePatch, swapPeople } from "../create/model";

const p = { extra_ref_images: ["hat.png", "cup.png"], extra_ref_roles: ["outfit", "prop"], keep_bg: true };

test("a background goes last, so the other pictures keep their numbers, and the clip's own background goes", () => {
  const q = { ...p, ...backgroundPatch(p, "room.png") };
  expect(q).toMatchObject({ extra_ref_images: ["hat.png", "cup.png", "room.png"], extra_ref_roles: ["outfit", "prop", "bg"], keep_bg: false });
  expect(swapExtras(q).bg).toBe(2);
  expect({ ...q, ...backgroundPatch(q, "") }).toMatchObject(p);
});
test("exchanging the picture keeps its place and what was chosen for the background since", () => {
  const q = { extra_ref_images: ["room.png", "hat.png"], extra_ref_roles: ["bg", "outfit"], keep_bg: true };
  expect(backgroundPatch(q, "park.png:max")).toEqual({ extra_ref_images: ["park.png:max", "hat.png"], extra_ref_roles: ["bg", "outfit"] });
});
test("clearing an empty slot changes nothing", () => expect(backgroundPatch(p, "")).toEqual({}));

test("several people: pictures are counted behind the extra ones", () => {
  const q = { extra_ref_images: ["hat.png"], swap_people: [{ who: "a", desc: "", image: "" }, { who: "b", desc: "", image: "x.png" }, { who: "c", desc: "", image: "" }] };
  expect(swapPeople(q).map((x) => x.picture)).toEqual([1, 3, 3]);
});

test("what was seen becomes rows; names already given stay", () => {
  const p = { role_image: "a.png", target_desc: "", swap_people: [{ who: "mine", desc: "", image: "b.png" }] };
  const seen = { new: [{ picture: 1, desc: "one" }, { picture: 1, desc: "two" }, { picture: 2, desc: "three" }], old: ["left", "right"] };
  expect(peoplePatch(p, seen)).toMatchObject({ target_desc: "left", role_desc: "one", swap_people: [{ who: "mine", desc: "two", image: "" }, { who: "", desc: "three", image: "b.png" }] });
});
