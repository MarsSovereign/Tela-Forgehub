"""Builds a furnished set from a list and takes its pictures. Runs inside Blender, never in the program itself:

    blender -b --factory-startup --disable-autoexec --python-exit-code 3 -P blender_set.py -- job.json

The job says what to do, in this order: take (a model of the user's own -> source.blend), build (-> set.blend), glb (a light copy for the window), views (stills), walk (the frames of one camera).
Nothing of the list is ever run: it is names, numbers and colours only, checked before in set3d/spec.py.

Places are given as on the 3D stage: metres, x to the right, y up, z towards the viewer, the middle of the room at 0, 0. Blender has z up, so
(x, y, z) is (x, -z, y) there; an angle is the same in both. Lines that begin with @@ are read by set3d/blender.py."""
import json
import math
import os
import random
import re
import sys
import time

import bpy
from mathutils import Vector

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
LIB, OUT, THINGS = JOB["library"], JOB["out"], JOB["things"]
T = .15                                                  # how thick walls are


def say(what: str, value: object = "") -> None:
    print(f"@@ {what} {json.dumps(value, ensure_ascii=False)}", flush=True)


def B(x, y, z):
    return Vector((x, -z, y))


# ---- materials -----------------------------------------------------------------------------------------------------
class Make:
    def __init__(self, spec: dict):
        self.spec, self.mats, self.lib, self.notes = spec, {}, {}, []
        self.sc = bpy.context.scene
        self.col = self.sc.collection
        self.rnd = random.Random(7)
        self.at: dict[str, bpy.types.Object] = {}          # thing id -> its root

    def image(self, name: str, data: bool = False):
        i = bpy.data.images.load(os.path.join(LIB, "tex", name), check_existing=True)
        if data:
            i.colorspace_settings.name = "Non-Color"
        return i

    def mat(self, m: dict | None, default: dict) -> bpy.types.Material:
        """{tex, scale, tint} or {color}; rough, metal, glow for either. Made so that the light copy for the window can carry it."""
        m = {**default, **(m or {})}
        if (m or {}).get("color") and not (m or {}).get("tex"):
            m.pop("tex", None)
        key = json.dumps(m, sort_keys=True)
        if key in self.mats:
            return self.mats[key]
        o = bpy.data.materials.new(m.get("tex") or "paint")
        o.use_nodes = True
        n, k = o.node_tree.nodes, o.node_tree.links
        b = next(x for x in n if x.type == "BSDF_PRINCIPLED")
        b.inputs["Roughness"].default_value = float(m.get("rough", .6))
        b.inputs["Metallic"].default_value = float(m.get("metal", 0))
        o["metres"] = float(m.get("scale") or 1.5)
        files = {x: os.path.join(LIB, "tex", f"{m['tex']}_{x}.jpg") for x in ("Diffuse", "Rough", "nor_gl")} if m.get("tex") else {}
        if files and os.path.isfile(files["Diffuse"]):
            def tex(x, data):
                t = n.new("ShaderNodeTexImage")
                t.image = self.image(os.path.basename(files[x]), data)
                return t
            d = tex("Diffuse", False)
            if m.get("tint"):
                q = n.new("ShaderNodeMix")
                q.data_type, q.blend_type = "RGBA", "MULTIPLY"
                sock = [s for s in q.inputs if s.type == "RGBA"]
                q.inputs["Factor"].default_value = 1
                k.new(d.outputs[0], sock[0])
                sock[1].default_value = (*m["tint"], 1)
                k.new(next(s for s in q.outputs if s.type == "RGBA"), b.inputs["Base Color"])
            else:
                k.new(d.outputs[0], b.inputs["Base Color"])
            if os.path.isfile(files["Rough"]) and "rough" not in (m or {}):
                k.new(tex("Rough", True).outputs[0], b.inputs["Roughness"])
            if os.path.isfile(files["nor_gl"]):
                u = n.new("ShaderNodeNormalMap")
                u.inputs["Strength"].default_value = .6
                k.new(tex("nor_gl", True).outputs[0], u.inputs["Color"])
                k.new(u.outputs[0], b.inputs["Normal"])
        else:
            b.inputs["Base Color"].default_value = (*(m.get("color") or m.get("tint") or (.6, .6, .6)), 1)
        if m.get("glow"):
            b.inputs["Emission Color"].default_value = (*(m.get("color") or (1, .8, .55)), 1)
            b.inputs["Emission Strength"].default_value = float(m["glow"])
        self.mats[key] = o
        return o

    # ---- shapes ----------------------------------------------------------------------------------------------------
    def lay(self, o, m) -> None:
        """Its material, laid on in metres from the side each face looks to, with the grain along the longer way of the piece."""
        me, s = o.data, 1 / m.get("metres", 1.5)
        me.materials.clear()
        me.materials.append(m)
        uv = me.uv_layers.active or me.uv_layers.new()
        size = [max(v.co[i] for v in me.vertices) - min(v.co[i] for v in me.vertices) for i in range(3)]
        off = (self.rnd.random(), self.rnd.random()) if max(size) < 2.5 else (0, 0)
        for p in me.polygons:
            a = max(range(3), key=lambda i: abs(p.normal[i]))
            i, j = [x for x in range(3) if x != a]
            if size[i] > size[j] and size[j] < 1.2:       # not a wall: bricks lie
                i, j = j, i                              # v runs along the long side: wood is pictured with its grain that way
            for li in p.loop_indices:
                c = me.vertices[me.loops[li].vertex_index].co
                uv.data[li].uv = (c[i] * s + off[0], c[j] * s + off[1])

    def box(self, name, x0, x1, y0, y1, z0, z1, m, bevel=.003, parent=None):
        """Corners in the stage's metres; with a parent, in the parent's own."""
        bpy.ops.mesh.primitive_cube_add(size=1)
        o = bpy.context.object
        o.name = name
        dx, dy, dz = abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)
        for v in o.data.vertices:
            v.co = (v.co.x * dx, v.co.y * dz, v.co.z * dy)
        o.location = B((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        o.parent = parent
        self.lay(o, m)
        if bevel and min(dx, dy, dz) > bevel * 3:
            q = o.modifiers.new("edge", "BEVEL")
            q.width, q.segments = bevel, 2
        return o

    def part(self, shape, at, size, m, parent, name="part"):
        """One piece of a plain thing, in metres of its parent."""
        if shape == "box":
            return self.box(name, at[0] - size[0] / 2, at[0] + size[0] / 2, at[1] - size[1] / 2, at[1] + size[1] / 2, at[2] - size[2] / 2, at[2] + size[2] / 2, m, .004, parent)
        if shape == "ball":
            bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, radius=.5)
        elif shape == "wheel":                             # its axle from side to side
            bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=.5, depth=1, rotation=(0, math.pi / 2, 0))
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
        else:
            bpy.ops.mesh.primitive_cone_add(vertices=40, radius1=.28 if shape == "dish" else .5, radius2=.08 if shape == "hood" else .5, depth=1)
        o = bpy.context.object
        for v in o.data.vertices:
            v.co = (v.co.x * size[0], v.co.y * size[2], v.co.z * size[1])
        for p in o.data.polygons:
            p.use_smooth = shape == "ball" or len(p.vertices) == 4
        o.name, o.location, o.parent = name, B(*at), parent
        self.lay(o, m)
        return o

    def empty(self, name, x=0.0, y=0.0, z=0.0, turn=0.0, size=1.0):
        e = bpy.data.objects.new(name, None)
        self.col.objects.link(e)
        e.location, e.rotation_euler, e.scale = B(x, y, z), (0, 0, math.radians(turn)), (size,) * 3
        return e

    # ---- the room --------------------------------------------------------------------------------------------------
    def room(self) -> None:
        r = self.spec.get("room")
        if not r:
            g = self.spec.get("ground") or {}
            self.box("ground", -60, 60, -.1, 0, -60, 60, self.mat(g, {"color": [.35, .34, .32], "scale": 3}), 0)
            return
        w, d, h = r["w"] / 2, r["d"] / 2, r["h"]
        white = self.mat(r.get("trim"), {"color": [.82, .80, .75], "rough": .35})
        wall = self.mat(r.get("wall"), {"color": [.72, .71, .66], "rough": .85, "scale": 2})
        self.box("floor", -w, w, -.1, 0, -d, d, self.mat(r.get("floor"), {"color": [.35, .22, .13], "rough": .5, "scale": 1.8}), 0)
        self.box("ceiling", -w, w, h, h + .1, -d, d, self.mat(r.get("ceiling"), {"color": [.86, .85, .82], "rough": .9}), 0)
        for side in ("back", "front", "left", "right"):
            flat = side in ("back", "front")
            half, sign = (w, -1 if side == "back" else 1) if flat else (d, -1 if side == "left" else 1)
            at = (d if flat else w) * sign
            holes = sorted((o for o in r.get("openings") or [] if o["wall"] == side), key=lambda o: o["at"])

            def slab(name, a, b, y0, y1, m, near=0.0, far=T, bevel=0.0):          # a..b along the wall, near..far outwards from its face
                lo, hi = sorted((at + sign * near, at + sign * far))
                return self.box(name, a, b, y0, y1, lo, hi, m, bevel) if flat else self.box(name, lo, hi, y0, y1, a, b, m, bevel)
            end, x = half + (T if flat else 0), -half - (T if flat else 0)
            for o in holes:
                a, b, y0, y1 = o["at"] - o["w"] / 2, o["at"] + o["w"] / 2, o["y"], o["y"] + o["h"]
                slab(f"wall {side}", x, a, 0, h, wall)
                slab(f"wall {side}", a, b, y1, h, wall)
                if y0 > .01:
                    slab(f"wall {side}", a, b, 0, y0, wall)
                x = b
                self.opening(o, slab, a, b, y0, y1, white)
            slab(f"wall {side}", x, end, 0, h, wall)
            if r.get("skirting", True):
                x = -half
                for a, b in [(o["at"] - o["w"] / 2 - .07, o["at"] + o["w"] / 2 + .07) for o in holes if o["y"] < .1] + [(half, half)]:
                    if a > x:
                        slab("skirting", x, a, 0, .09, white, 0, -.015, .003)
                    x = b

    def opening(self, o, slab, a, b, y0, y1, white) -> None:
        if o["kind"] == "window":
            for n, x in (("l", (a, a + .06, y0, y1)), ("r", (b - .06, b, y0, y1)), ("b", (a, b, y0, y0 + .06)), ("t", (a, b, y1 - .06, y1))):
                slab(f"window {n}", *x, white, .05, .11, .003)
            n = max(1, round((b - a) / .85))
            for i in range(1, n):
                c = a + (b - a) * i / n
                slab("window bar", c - .025, c + .025, y0, y1, white, .06, .10, .003)
            if y1 - y0 > 1.1:
                slab("window bar", a, b, y0 + (y1 - y0) * .7 - .02, y0 + (y1 - y0) * .7 + .02, white, .06, .10, .003)
            slab("sill", a - .05, b + .05, y0 - .035, y0, white, .1, -.08, .003)
        elif o["kind"] == "door":
            leaf = self.mat(o.get("mat"), {"color": [.80, .78, .72], "rough": .4})
            slab("door", a + .01, b - .01, .005, y1 - .01, leaf, .02, .06)
            brass = self.mat(None, {"color": [.72, .52, .24], "rough": .3, "metal": 1})
            for z0, z1 in ((.18, .9), (1.05, y1 - .16)):
                for p, q in ((a + .11, (a + b) / 2 - .04), ((a + b) / 2 + .04, b - .11)):
                    if q - p > .1:
                        slab("door panel", p, q, z0, z1, leaf, .022, .010, .008)
            slab("door handle", a + .06, a + .18, 1.035, 1.052, brass, -.012, -.028, .006)
            slab("handle neck", a + .06, a + .08, 1.035, 1.052, brass, .02, -.02)
            slab("behind the door", a - .1, b + .1, -.05, y1 + .1, white, .07, .2)
        if o["kind"] != "opening":
            for n, x in (("l", (a - .07, a, 0 if y0 < .1 else y0, y1 + .07)), ("r", (b, b + .07, 0 if y0 < .1 else y0, y1 + .07)), ("t", (a, b, y1, y1 + .07))):
                if o["kind"] == "door":
                    slab(f"door frame {n}", *x, white, .02, -.02, .003)
        if o.get("curtains"):
            self.curtains(o, slab, a, b, y1)

    def curtains(self, o, slab, a, b, top) -> None:
        cloth = self.mat(o["curtains"], {"color": [.75, .70, .60], "rough": .9, "scale": .6})
        nt = cloth.node_tree
        if not any(n.type == "BSDF_TRANSLUCENT" for n in nt.nodes):        # daylight comes through
            pb, out = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            tr, mx = nt.nodes.new("ShaderNodeBsdfTranslucent"), nt.nodes.new("ShaderNodeMixShader")
            tr.inputs[0].default_value, mx.inputs[0].default_value = (.8, .74, .62, 1), .3
            nt.links.new(pb.outputs[0], mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out.inputs[0])
        rod = slab("curtain rod", a - .32, b + .32, top + .15, top + .17, self.mat(None, {"color": [.55, .42, .25], "rough": .35, "metal": 1}), -.09, -.11)
        m = rod.matrix_world
        wide = max(.3, (b - a) * .2)
        for p, q in ((a - .28, a - .28 + wide), (b + .28 - wide, b + .28)):
            probe = slab("x", p, q, .05, top + .15, cloth, -.05, -.15)          # only to learn where it goes
            bpy.context.view_layer.update()
            pts = [probe.matrix_world @ v.co for v in probe.data.vertices]
            lo, hi = [min(v[i] for v in pts) for i in range(3)], [max(v[i] for v in pts) for i in range(3)]
            bpy.data.objects.remove(probe)
            along = 0 if hi[0] - lo[0] > hi[1] - lo[1] else 1
            N, V = 140, []
            for i in range(N + 1):
                u = i / N
                wave = .035 * math.sin(u * 8 * 2 * math.pi) + .008 * math.sin(u * 23 + 1)
                for z, k in ((hi[2], .75), (lo[2], 1.0)):
                    v = [0, 0, z]
                    v[along], v[1 - along] = lo[along] + (hi[along] - lo[along]) * u, (lo[1 - along] + hi[1 - along]) / 2 + wave * k
                    V.append(v)
            me = bpy.data.meshes.new("curtain")
            me.from_pydata(V, [], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(N)])
            uv = me.uv_layers.new()
            for f in me.polygons:
                f.use_smooth = True
                for li in f.loop_indices:
                    c = me.vertices[me.loops[li].vertex_index].co
                    uv.data[li].uv = (c[along] / .6, c[2] / .6)
            c = bpy.data.objects.new("curtain", me)
            me.materials.append(cloth)
            self.col.objects.link(c)
        del m

    # ---- things from the library ------------------------------------------------------------------------------------
    def load(self, k: str) -> list:
        if k not in self.lib:
            old, f = set(bpy.data.objects), os.path.join(LIB, k, k + ".gltf")
            if os.path.isfile(f):
                bpy.ops.import_scene.gltf(filepath=f)
                new = [o for o in bpy.data.objects if o not in old]
            elif os.path.isfile(f[:-5] + ".blend"):
                with bpy.data.libraries.load(f[:-5] + ".blend") as (src, dst):
                    dst.objects = src.objects
                new = [o for o in dst.objects if o]
                for o in new:
                    self.col.objects.link(o)
            else:
                new = []
            bpy.context.view_layer.update()
            self.lib[k] = [o for o in new if o.type == "MESH"]
            for m in {s.material for o in self.lib[k] for s in o.material_slots if s.material and "frame" in k and "glass" in s.material.name.lower()}:
                b = next((x for x in (m.node_tree.nodes if m.node_tree else []) if x.type == "BSDF_PRINCIPLED"), None)
                if b:                                        # the glass of picture frames comes in as black and closed
                    for s in ("Alpha", "Base Color"):
                        for link in list(b.inputs[s].links):
                            m.node_tree.links.remove(link)
                    b.inputs["Alpha"].default_value, b.inputs["Base Color"].default_value = .07, (1, 1, 1, 1)
            for o in new:
                o.hide_render = True
                o["store"] = 1
        return self.lib[k]

    def bounds(self, objs) -> list:
        P = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
        return [(min(p[i] for p in P), max(p[i] for p in P)) for i in range(3)]

    def copy(self, o, parent, shift):
        c = o.copy()
        c.hide_render = False
        if "store" in c:
            del c["store"]
        self.col.objects.link(c)
        m = o.matrix_world.copy()
        m.translation -= Vector(shift)
        c.parent = parent
        c.matrix_parent_inverse.identity()
        c.matrix_basis = m
        return c

    def books(self, x0, x1, y, room, z, parent, full=1.0) -> None:
        """A row of them, their backs towards the front of the shelf (z). In the parent's metres."""
        if not hasattr(self, "single"):
            self.single = [(o, self.bounds([o])) for o in self.load("decorative_book_set_01")]
            self.single = [s for s in self.single if s[1][0][1] - s[1][0][0] > .012]
        x = x0
        for _ in range(400):
            if not self.single:
                return
            o, b = self.rnd.choice(self.single)
            w, h = b[0][1] - b[0][0], b[2][1] - b[2][0]
            if x >= x0 + (x1 - x0) * full or x + w > x1:
                return
            if h < room - .012:
                e = bpy.data.objects.new("book", None)
                self.col.objects.link(e)
                e.parent, e.location = parent, B(x, y, z - self.rnd.uniform(0, .02))
                self.copy(o, e, (b[0][0], b[1][0], b[2][0]))
                x += w + .0015

    def shelf(self, t, e) -> None:
        w, h, d = t["size"]
        m = self.mat(t.get("mat"), {"color": [.45, .30, .18], "rough": .5, "scale": 1.2})
        bays, rows = max(1, round(w / .72)), max(2, round(h / .38))
        self.box("back", -w / 2, w / 2, 0, h, -d / 2, -d / 2 + .012, m, 0, e)
        for i in range(bays + 1):
            x = -w / 2 + .012 + (w - .024) * i / bays
            self.box("side", x - .012, x + .012, 0, h, -d / 2, d / 2, m, .002, e)
        ys = [.07 + (h - .07) * i / rows for i in range(rows + 1)]
        self.box("foot", -w / 2, w / 2, 0, .06, -d / 2, d / 2 - .03, m, 0, e)
        for y in ys:
            self.box("board", -w / 2, w / 2, y - .022, y, -d / 2, d / 2 - .004, m, .002, e)
        if t.get("fill") == "books":
            for i in range(bays):
                a, b = -w / 2 + (w / bays) * i + .03, -w / 2 + (w / bays) * (i + 1) - .03
                for j in range(rows):
                    self.books(a, b, ys[j], ys[j + 1] - ys[j] - .022, d / 2 - .03, e, self.rnd.choice((.55, .75, .95, 1, 1)))

    def thing(self, t: dict):
        """Its root stands on the ground where it is wanted; what it is made of hangs below."""
        e = self.empty(t["id"], t["x"], t.get("y") or 0, t["z"], t["turn"], t.get("scale") or 1)
        e["thing"] = t["id"]
        if t.get("model"):
            src = self.load(t["model"])
            if not src:
                self.notes.append({"what": "gone", "a": t["id"]})
                return e
            (x0, x1), (y0, y1), (z0, z1) = self.bounds(src)
            for o in src:
                self.copy(o, e, ((x0 + x1) / 2, (y0 + y1) / 2, z0))
        elif t["shape"] == "shelf":
            self.shelf(t, e)
        else:
            s, main, dark = THINGS[t["shape"]], self.mat(t.get("mat"), {"color": [.55, .50, .44], "scale": 1.2}), self.mat(t.get("mat2") or None, {"color": [.12, .12, .13], "rough": .5})
            for shape, at, size, v in s["parts"]:
                self.part(shape, [a * b for a, b in zip(at, t["size"])], [a * b for a, b in zip(size, t["size"])], dark if v < .4 else main, e)
        self.at[t["id"]] = e
        return e

    def under(self, e) -> list:
        return [o for o in e.children_recursive if o.type == "MESH"]

    def adopt(self) -> None:
        """The user's own model, already open: turned and sized as asked, its middle over 0, 0 and its lowest point on the ground."""
        s, top = self.spec, [o for o in self.sc.objects if not o.parent]
        e = self.empty("own model", turn=s.get("turn") or 0, size=s.get("scale") or 1)
        for o in top:
            o.parent = e                                            # with the place it has: nothing is undone by its parent
            o.matrix_parent_inverse.identity()
        bpy.context.view_layer.update()
        seen = []                                                   # everything that will be in the pictures, also what is only an instance of something
        for i in bpy.context.evaluated_depsgraph_get().object_instances:
            if i.show_self and i.object.type in ("MESH", "CURVE", "SURFACE", "FONT", "META") and any(any(c) for c in i.object.bound_box):
                P = [i.matrix_world @ Vector(c) for c in i.object.bound_box]
                seen.append([(min(p[k] for p in P), max(p[k] for p in P)) for k in range(3)])
        if not seen:
            self.notes.append({"what": "gone", "a": "own model"})
            return

        def around(boxes) -> list:
            return [(min(q[k][0] for q in boxes), max(q[k][1] for q in boxes)) for k in range(3)]

        def wide(q) -> float:
            return max(q[0][1] - q[0][0], q[1][1] - q[1][0])
        seen.sort(key=wide)
        while len(seen) > 1:                                        # a ground that goes on for ever, or the dome of a sky, is not the place
            w, rest = wide(seen[-1]), wide(around(seen[:-1]))
            if w < 40 or w < 5 * rest or (w < 200 and seen[-1][2][1] - seen[-1][2][0] > .03 * w):
                break
            seen.pop()
        b = around(seen)
        e.location = (-(b[0][0] + b[0][1]) / 2, -(b[1][0] + b[1][1]) / 2, -b[2][0])
        bpy.context.view_layer.update()
        w = self.sc.world
        if s.get("turn") and w and w.node_tree:                     # what is outside turns along
            n, k = w.node_tree.nodes, w.node_tree.links
            for env in [x for x in n if x.type in ("TEX_ENVIRONMENT", "TEX_SKY") and "Vector" in x.inputs]:
                m, old = n.new("ShaderNodeMapping"), env.inputs["Vector"].links
                src = old[0].from_socket if old else n.new("ShaderNodeTexCoord").outputs["Generated"]
                before = src.node if old and src.node.type == "MAPPING" else None
                if before and before.inputs["Vector"].links:         # the file's own mapping comes after the turn
                    k.new(before.inputs["Vector"].links[0].from_socket, m.inputs["Vector"])
                    k.new(m.outputs[0], before.inputs["Vector"])
                else:
                    k.new(src, m.inputs["Vector"])
                    k.new(m.outputs[0], env.inputs["Vector"])
                m.inputs["Rotation"].default_value = (0, 0, -math.radians(s["turn"]))
        self.box_ = {"w": b[0][1] - b[0][0], "d": b[1][1] - b[1][0], "h": b[2][1] - b[2][0]}
        say("box", [round(self.box_[k], 3) for k in ("w", "h", "d")])

    def lit(self) -> bool:
        """Does it bring light of its own?"""
        w = self.sc.world
        sky = w and w.use_nodes and any(n.type in ("TEX_ENVIRONMENT", "TEX_SKY") for n in w.node_tree.nodes)
        return bool(sky) or any(o.type == "LIGHT" and not o.hide_render for o in self.sc.objects)

    def furnish(self) -> None:
        r, things = self.spec.get("room"), self.spec.get("things") or []
        flat = {t["id"] for t in things if t.get("shape") == "rug"}
        order = [t for t in things if not t.get("on")] + [t for t in things if t.get("on")]
        for n, t in enumerate(order):
            e = self.thing(t)
            bpy.context.view_layer.update()
            mine = self.under(e)
            if not mine:
                continue
            b = self.bounds(mine)
            if hang := t.get("hang"):
                self.hang(t["id"], e, mine, hang, r)
            elif t.get("on") in self.at:
                base = self.bounds(self.under(self.at[t["on"]]))
                e.location.x = min(max(e.location.x, base[0][0] + .02), base[0][1] - .02)
                e.location.y = min(max(e.location.y, base[1][0] + .02), base[1][1] - .02)
                e.location.z = self.surface(e.location.x, e.location.y, base, self.at[t["on"]], t.get("under")) + .001
            elif r and t["id"] not in flat:                       # nothing stands in a wall
                w, d, move = r["w"] / 2 - .012, r["d"] / 2 - .012, [0.0, 0.0]
                for i, lim in enumerate((w, d)):
                    if b[i][1] - b[i][0] < 2 * lim:
                        move[i] = max(0, -lim - b[i][0]) - max(0, b[i][1] - lim)
                e.location.x += move[0]
                e.location.y += move[1]
                if max(map(abs, move)) > .3:
                    self.notes.append({"what": "moved", "a": t["id"]})
            if n % 4 == 0:
                say("progress", [.1 + .5 * n / len(order), "furnish"])
        bpy.context.view_layer.update()
        self.check(things, flat, r)

    def surface(self, x, y, base, e, under=None) -> float:
        """How high a thing is at one spot: the highest board below `under`, so that something can stand inside a shelf too."""
        dg, mine, z = bpy.context.evaluated_depsgraph_get(), {o.name for o in self.under(e)}, (min(base[2][1], under) if under else base[2][1]) + .05
        for _ in range(12):
            hit, at, normal, _, o, _ = self.sc.ray_cast(dg, (x, y, z), (0, 0, -1))
            if not hit:
                break
            if o.name in mine and normal.z > .6:
                return at.z
            z = at.z - .002
        return base[2][1]

    def hang(self, name, e, mine, h, r) -> None:
        """Flat against its wall, or up against the ceiling, and inside the room."""
        if not r and h["wall"] != "ceiling":
            return self.hang_outside(name, e, mine, h)
        up = h["wall"] == "ceiling" or not r
        turn = 0 if up else {"back": 0, "front": 180, "left": 90, "right": -90}[h["wall"]]
        if not up:
            e.rotation_euler = (0, 0, math.radians(turn))
        bpy.context.view_layer.update()
        b, o = self.bounds(mine), e.location                        # as it will hang: how far it reaches from its root to each side
        lo, hi = [b[i][0] - o[i] for i in range(3)], [b[i][1] - o[i] for i in range(3)]

        def within(v, i, half):
            return min(half - hi[i], max(-half - lo[i], v)) if hi[i] - lo[i] < 2 * half else v
        if not r:
            e.location = (h["at"], -h.get("z", 0), 3 - hi[2])
            return
        w, d = r["w"] / 2 - .006, r["d"] / 2 - .006
        want = [h["at"], -h.get("z", 0)] if up else {"back": [h["at"], d - hi[1]], "front": [h["at"], -d - lo[1]], "left": [-w - lo[0], -h["at"]], "right": [w - hi[0], -h["at"]]}[h["wall"]]
        high = r["h"] - .004 - hi[2] if up else min(r["h"] - .03 - hi[2], max(.03 - lo[2], h["y"] - (lo[2] + hi[2]) / 2))
        at = [within(want[0], 0, w), within(want[1], 1, d)]
        if max(abs(at[0] - want[0]), abs(at[1] - want[1])) > .3:
            self.notes.append({"what": "moved", "a": name})
        e.location = (*at, high)

    def hang_outside(self, name, e, mine, h) -> None:
        """On the wall of a house or one that stands by itself: the one that looks the way asked for, at that spot, and is nearest to the middle of the place."""
        walls = {t["id"] for t in self.spec.get("things") or [] if t.get("shape") in ("house", "wall", "doorwall", "windowwall")}
        names = {o.name for k in walls if k in self.at for o in self.under(self.at[k])}
        turn, way = {"back": (0, (0, 1, 0)), "front": (180, (0, -1, 0)), "left": (90, (-1, 0, 0)), "right": (-90, (1, 0, 0))}[h["wall"]]
        e.rotation_euler = (0, 0, math.radians(turn))
        bpy.context.view_layer.update()
        dg, d, spots = bpy.context.evaluated_depsgraph_get(), Vector(way), []
        p = Vector((h["at"], 0, h["y"]) if way[1] else (0, -h["at"], h["y"])) - d * 60
        for _ in range(60):
            hit, at, normal, _, o, _ = self.sc.ray_cast(dg, p, d)
            if not hit:
                break
            if o.name in names and normal.dot(d) < -.7:
                spots.append(at.copy())
            p = at + d * .004
        if not spots:                                             # no wall there: standing on the ground it can at least be seen
            e.location = (h["at"], -h.get("z", 0), 0) if way[1] else (h.get("z", 0), -h["at"], 0)
            self.notes.append({"what": "moved", "a": name})
            return
        at, b, o = min(spots, key=lambda v: abs(v.dot(d))), self.bounds(mine), e.location.copy()
        i, sign = (1, way[1]) if way[1] else (0, way[0])
        loc = [at.x, at.y, h["y"] - ((b[2][0] + b[2][1]) / 2 - o[2])]
        loc[i] = at[i] - .006 * sign - ((b[i][1] - o[i]) if sign > 0 else (b[i][0] - o[i]))
        e.location = loc

    def check(self, things, flat, r) -> None:
        """What stands in each other, and what blocks a door: said, not changed."""
        rows = [(t, self.bounds(m)) for t in things if not t.get("on") and not t.get("hang") and t["id"] not in flat and t["id"] in self.at and (m := self.under(self.at[t["id"]]))]
        for i, (a, p) in enumerate(rows):
            for b, q in rows[i + 1:]:
                over = [min(p[k][1], q[k][1]) - max(p[k][0], q[k][0]) for k in range(3)]
                if min(over) <= .02:
                    continue
                small = min((p[0][1] - p[0][0]) * (p[1][1] - p[1][0]), (q[0][1] - q[0][0]) * (q[1][1] - q[1][0]))
                if over[0] * over[1] > .4 * small and not {a.get("shape"), b.get("shape")} & {"awning", "parasol", "busstop"}:      # one stands under those
                    self.notes.append({"what": "overlap", "a": a["id"], "b": b["id"]})
        for o in (r or {}).get("openings") or []:
            if o["kind"] != "door":
                continue
            w, d = r["w"] / 2, r["d"] / 2
            x, z = {"back": (o["at"], -d + .35), "front": (o["at"], d - .35), "left": (-w + .35, o["at"]), "right": (w - .35, o["at"])}[o["wall"]]
            for t, p in rows:
                if p[0][0] < x + .25 and p[0][1] > x - .25 and p[1][0] < -z + .25 and p[1][1] > -z - .25:
                    self.notes.append({"what": "door", "a": t["id"]})

    # ---- light ------------------------------------------------------------------------------------------------------
    def light(self) -> None:
        L, r = self.spec.get("light") or {}, self.spec.get("room")
        when = L.get("time") or "day"
        sky, sun, tint, low, fill, lamp = {"morning": (1.0, 4.0, (1, .86, .68), .45, 26, 1), "day": (1.2, 3.5, (1, .95, .87), .9, 28, .8), "evening": (.5, 3.2, (1, .62, .36), .22, 12, 1.6), "night": (.02, 0, (1, 1, 1), 1, 3, 2.2)}[when]
        w = bpy.data.worlds.new("sky")
        self.sc.world = w
        w.use_nodes = True
        n = w.node_tree
        bg = next(x for x in n.nodes if x.type == "BACKGROUND")
        bg.inputs[1].default_value = sky
        hdr = os.path.join(LIB, "hdri", f"{L.get('outside') or '-'}.hdr")
        if os.path.isfile(hdr):
            e, mp, tc = (n.nodes.new(x) for x in ("ShaderNodeTexEnvironment", "ShaderNodeMapping", "ShaderNodeTexCoord"))
            e.image = bpy.data.images.load(hdr)
            mp.inputs["Rotation"].default_value = (0, 0, math.radians(L.get("outside_turn") or 0))
            n.links.new(tc.outputs["Generated"], mp.inputs[0])
            n.links.new(mp.outputs[0], e.inputs[0])
            n.links.new(e.outputs[0], bg.inputs[0])
        else:
            bg.inputs[0].default_value = {"night": (.10, .14, .28, 1), "evening": (.85, .55, .42, 1)}.get(when, (.62, .76, .95, 1))
        holes = [o for o in (r or {}).get("openings") or [] if o["kind"] == "window"]
        inward = {"back": (0, -1), "front": (0, 1), "left": (1, 0), "right": (-1, 0)}        # Blender's x and y
        main = max(holes, key=lambda o: o["w"] * o["h"], default=None)
        dx, dy = inward[main["wall"]] if main else (.5, .8)
        if sun:
            s = bpy.data.lights.new("sun", "SUN")
            s.energy, s.color, s.angle = sun, tint, .02
            o = bpy.data.objects.new("sun", s)
            o.rotation_euler = Vector((dx - dy * .3, dy + dx * .3, -low)).to_track_quat("-Z", "Y").to_euler()
            self.col.objects.link(o)
        for h in holes:
            a = bpy.data.lights.new("window light", "AREA")
            a.shape, a.size, a.size_y = "RECTANGLE", h["w"] * .95, h["h"] * .95
            a.energy, a.color = fill * h["w"] * h["h"], (.86, .93, 1) if when != "evening" else (1, .78, .62)
            x, z = {"back": (h["at"], -r["d"] / 2 - .03), "front": (h["at"], r["d"] / 2 + .03), "left": (-r["w"] / 2 - .03, h["at"]), "right": (r["w"] / 2 + .03, h["at"])}[h["wall"]]
            o = bpy.data.objects.new("window light", a)
            o.location = B(x, h["y"] + h["h"] / 2, z)
            o.rotation_euler = Vector((*inward[h["wall"]], 0)).to_track_quat("-Z", "Y").to_euler()      # its width along the wall, whichever wall it is
            o.visible_camera = False
            self.col.objects.link(o)
        if (q := getattr(self, "box_", None)) and when != "night":          # a model without lamps: under a roof it would be dark
            hit, at, *_ = self.sc.ray_cast(bpy.context.evaluated_depsgraph_get(), (0, 0, min(1.5, q["h"] / 2)), (0, 0, 1))
            if hit:
                a = bpy.data.lights.new("soft light", "AREA")
                a.shape, a.size, a.size_y, a.energy, a.color = "RECTANGLE", q["w"] * .6, q["d"] * .6, 14 * q["w"] * q["d"], (1, .95, .88)
                o = bpy.data.objects.new("soft light", a)
                o.location, o.visible_camera = (0, 0, at.z - .12), False
                self.col.objects.link(o)
        for l in L.get("lamps") or []:
            p = bpy.data.lights.new("lamp", "POINT")
            p.energy, p.color, p.shadow_soft_size = l["power"] * lamp, l.get("color") or (1, .78, .52), .07
            o = bpy.data.objects.new("lamp", p)
            if l.get("in") in self.at:
                b = self.bounds(self.under(self.at[l["in"]]))
                hangs = next((t.get("hang") for t in self.spec["things"] if t["id"] == l["in"]), None)
                z = b[2][0] - .06 if hangs else b[2][0] + (b[2][1] - b[2][0]) * .86
                o.location = ((b[0][0] + b[0][1]) / 2, (b[1][0] + b[1][1]) / 2, z)
                for m in self.under(self.at[l["in"]]):       # the shade does not keep its own light in
                    m.visible_shadow = False
            else:
                o.location = B(*(l.get("at") or [0, 2, 0]))
            self.col.objects.link(o)

    # ---- where the pictures are taken from ----------------------------------------------------------------------------
    def views(self) -> list:
        """The list's own, and one from each corner that has a place to stand: in nothing, and with nothing right before the lens."""
        r, out, here = self.spec.get("room"), [dict(v) for v in self.spec.get("views") or []], set()
        if self.spec.get("file"):
            r = {k: max(1.6, v) for k, v in getattr(self, "box_", {"w": 5, "d": 5, "h": 3}).items()}
            for c in [o for o in self.sc.objects if o.type == "CAMERA" and o.data.type == "PERSP" and not o.name.startswith(("view: ", "cam: "))][:6]:
                m, name = c.matrix_world, re.sub(r"[^\w \-]+", "", c.name).strip()[:30] or "camera"
                if name.lower() not in here and not name.lower().startswith(("corner", "plan")):
                    here.add(name.lower())
                    p, a = m.translation, m @ Vector((0, 0, -3 / max(.001, m.to_scale().z)))
                    out.append({"name": name, "pos": [p.x, p.z, -p.y], "aim": [a.x, a.z, -a.y], "lens": max(12, min(100, c.data.lens))})
        dg, boxes = bpy.context.evaluated_depsgraph_get(), [self.bounds(u) for e in self.at.values() if (u := self.under(e))]

        def sees(p, a) -> float:
            d = (B(*a) - B(*p)).normalized()
            hit, at, *_ = self.sc.ray_cast(dg, B(*p), d)
            return (at - B(*p)).length if hit else 99

        def stands_in(p) -> bool:
            q = B(*p)
            below, at, *_ = self.sc.ray_cast(dg, q, (0, 0, -1))
            if below and q.z - at.z < min(.65, q.z * .5):              # between the boards of a shelf, or right over a cupboard
                return True
            return any(all(b[i][0] - .06 < q[i] < b[i][1] + .06 for i in range(3)) for b in boxes)
        w, d = (r["w"] / 2, r["d"] / 2) if r else (5, 5)
        eye = max(.5, min(1.6, r["h"] - .5)) if r else 1.7
        n = 0
        for sx, sz in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            best, aim = None, (-sx * w * .55, eye * .62, -sz * d * .55)
            for k in (.3, .5, .7, .95, 1.2, *(() if r else (2, 3, 4))):
                for side in ((k, k), (k, k + .6), (k + .6, k)):
                    p = (sx * (w - side[0]), eye, sz * (d - side[1]))
                    if side[0] > w or side[1] > d or stands_in(p):
                        continue
                    room = min(sees(p, aim), sees(p, (aim[0] * .3, eye * .6, aim[2])), sees(p, (aim[0], eye * .6, aim[2] * .3)))
                    if best is None or room > best[0] + .2:
                        best = (room, p)
                if best and best[0] > 1.1:
                    break
            if best:
                n += 1
                out.append({"name": f"corner {n}", "pos": best[1], "aim": aim, "lens": 20 if r else 26})
        return out or [{"name": "corner 1", "pos": (0, eye, 0), "aim": (0, eye * .8, -1), "lens": 20}]

    def expose(self) -> None:
        """A small picture from one corner says how bright the whole is to be: rooms differ a lot."""
        v, r = self.sc.view_settings, self.sc.render
        v.exposure = 0
        was = (r.resolution_x, r.resolution_y, self.sc.cycles.samples, r.filepath)
        r.resolution_x, r.resolution_y, self.sc.cycles.samples, r.filepath = 96, 54, 32, os.path.join(OUT, "probe.png")
        seen = []
        for c in [o for o in self.sc.objects if o.type == "CAMERA" and "corner" in o.name]:
            through(c)
            bpy.ops.render.render(write_still=True)
            i = bpy.data.images.load(r.filepath)
            px = list(i.pixels)
            lum = sorted(.2126 * px[k] + .7152 * px[k + 1] + .0722 * px[k + 2] for k in range(0, len(px), 4))
            seen.append(sum(lum[len(lum) // 10: len(lum) * 9 // 10]) / (len(lum) * .8))
            bpy.data.images.remove(i)
        want = {"night": .2, "evening": .32}.get((self.spec.get("light") or {}).get("time"), .44)
        r.resolution_x, r.resolution_y, self.sc.cycles.samples, r.filepath = was
        os.unlink(os.path.join(OUT, "probe.png"))
        if seen:
            v.exposure = max(-2.0, min(3.5, 2.2 * math.log2(want / max(.01, sum(seen) / len(seen)))))
            say("light", [round(sum(seen) / len(seen), 3), round(v.exposure, 2)])


# ---- the camera and the card ------------------------------------------------------------------------------------------
def camera(name, pos, aim, lens):
    c = bpy.data.objects.get(name) or bpy.data.objects.new(name, bpy.data.cameras.new(name))
    if c.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(c)
    c.data.lens, c.data.sensor_width, c.data.sensor_fit, c.data.clip_start = lens, 36, "AUTO", .02
    c.location = B(*pos)
    c.rotation_euler = (B(*aim) - B(*pos)).to_track_quat("-Z", "Y").to_euler()
    return c


def through(c) -> None:
    """Looks through this camera. Always the same one moves there: choosing another has Cycles read the whole scene anew, two seconds a picture."""
    sc = bpy.context.scene
    me = bpy.data.objects.get("cam: the one")
    if not me:
        me = bpy.data.objects.new("cam: the one", bpy.data.cameras.new("cam: the one"))
        sc.collection.objects.link(me)
    for k in ("lens", "sensor_width", "sensor_fit", "clip_start", "type", "ortho_scale"):
        if getattr(me.data, k) != getattr(c.data, k):
            setattr(me.data, k, getattr(c.data, k))
    me.location, me.rotation_euler = c.location, c.rotation_euler
    if sc.camera != me:
        sc.camera = me


def card() -> None:
    """Cycles on the card the program uses; on the processor when there is none it can work with."""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    p = bpy.context.preferences.addons["cycles"].preferences
    want, got = str(JOB.get("gpu") or "").lower(), []
    for kind in ("OPTIX", "CUDA"):
        try:
            p.compute_device_type = kind
            p.get_devices()
        except TypeError:
            continue
        mine = [d for d in p.devices if d.type == kind]
        got = [d for d in mine if want and want in d.id.lower()] or mine[:1]
        if got:
            for d in p.devices:
                d.use = d in got
            break
    sc.cycles.device = "GPU" if got else "CPU"
    sc.cycles.use_denoising, sc.cycles.max_bounces = True, 10
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.render.use_persistent_data = True
    if hasattr(sc.render.image_settings, "media_type"):                # a file that was going to be a video has no pictures to choose
        sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    say("card", [d.name for d in got] or ["CPU"])


def shoot(path, w, h, samples) -> None:
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.cycles.samples, sc.render.filepath = samples, path
    bpy.ops.render.render(write_still=True)


# ---- what can be asked for ----------------------------------------------------------------------------------------------
def plain() -> None:
    """A file of somebody else's as if it were new: nothing of how it was going to be rendered or was left standing gets in the way, and what
    would not be in its pictures is out of sight here too. Hidden things stay: others may be cut with them."""
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    sc, vl = bpy.context.scene, bpy.context.view_layer
    sc.timeline_markers.clear()                                         # a marker can choose the camera
    for k, v in (("use_compositing", False), ("use_sequencer", False), ("film_transparent", False), ("use_border", False), ("use_crop_to_border", False), ("use_multiview", False), ("use_simplify", False),
                 ("use_stamp", False), ("use_motion_blur", False), ("use_freestyle", False), ("pixel_aspect_x", 1), ("pixel_aspect_y", 1)):
        if hasattr(sc.render, k):
            setattr(sc.render, k, v)
    for v in sc.view_layers:
        v.use = v == vl
    vl.material_override = None
    shown = set()

    def look(c, on) -> None:
        on = on and not c.exclude and not c.collection.hide_render
        c.hide_viewport = c.collection.hide_viewport = False
        if on:
            shown.update(o.name for o in c.collection.objects)
        for x in c.children:
            look(x, on)
    look(vl.layer_collection, True)
    for o in sc.objects:
        if o.name not in shown:
            o.hide_render = True
        o.hide_viewport = o.hide_render
        if o.name in vl.objects:
            o.hide_set(False)
    vl.active_layer_collection = vl.layer_collection                    # where new things go
    vl.update()


def take() -> None:
    """Reads the user's file and keeps it with its pictures inside, so that the original can be moved or deleted."""
    src = JOB["source"]
    kind = os.path.splitext(src)[1].lower()
    if kind == ".blend":
        bpy.ops.wm.open_mainfile(filepath=src, load_ui=False, use_scripts=False)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if kind == ".fbx":
            bpy.ops.import_scene.fbx(filepath=src)
        elif kind == ".obj":
            bpy.ops.wm.obj_import(filepath=src)
        else:
            bpy.ops.import_scene.gltf(filepath=src)
    for group in (bpy.data.collections, bpy.data.objects, bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.node_groups, bpy.data.images, bpy.data.lights, bpy.data.cameras, bpy.data.worlds):
        for x in [x for x in group if x.library]:                       # from other files: here they become its own, or they would go back to their old place
            x.make_local()
    try:
        bpy.ops.file.pack_all()
    except RuntimeError as e:                                           # a picture that is not there: the rest still goes along
        print("not packed:", e)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "source.blend"), compress=True)
    say("progress", [1, "window"])


def build() -> None:
    own = JOB["spec"].get("file")
    if own:
        bpy.ops.wm.open_mainfile(filepath=JOB["base"], load_ui=False, use_scripts=False)
        plain()
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    card()
    m = Make(JOB["spec"])
    say("progress", [.05, "room"])
    if own:
        m.adopt()
    else:
        m.room()
    m.furnish()
    if not own or not m.lit():
        m.light()
    views = m.views()
    for v in views:
        camera(f"view: {v['name']}", v["pos"], v["aim"], v["lens"])
    say("progress", [.65, "light"])
    m.expose()
    for o in [o for o in bpy.data.objects if "store" in o]:            # the originals; their copies share what they are made of
        bpy.data.objects.remove(o)
    say("views", views)
    say("notes", m.notes)
    say("things", {k: [round(v, 3) for v in (b[0][0], b[0][1], b[2][0], b[2][1], -b[1][1], -b[1][0])] for k, e in m.at.items() if (u := m.under(e)) for b in [m.bounds(u)]})
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "set.blend"), compress=True)


def views() -> None:
    sc, want, (w, h) = bpy.context.scene, JOB.get("views"), JOB["size"]
    tall = {c["name"] for c in JOB.get("cams") or [] if c.get("tall")}
    for c in JOB.get("cams") or []:                                    # where the user stood; they are not part of the file
        camera(f"view: {c['name']}", c["pos"], c["aim"], c["lens"])
    cams = [o for o in sc.objects if o.type == "CAMERA" and o.name.startswith("view: ") and (not want or o.name[6:] in want)]
    for n, c in enumerate(cams):
        through(c)
        shoot(os.path.join(OUT, JOB.get("prefix", "") + c.name[6:].replace(" ", "_") + ".png"), *((h, w) if c.name[6:] in tall else (w, h)), JOB["samples"])
        say("progress", [JOB.get("from", .7) + (1 - JOB.get("from", .7)) * (n + 1) / len(cams), "pictures"])
    if JOB.get("plan") and bpy.data.objects.get("ceiling"):            # from above, without the ceiling
        up = [o for o in sc.objects if o.name.startswith("ceiling")]
        for o in up:
            o.hide_render = True
        r = JOB["spec"]["room"]
        c = camera("cam: plan", (0, 12, .001), (0, 0, 0), 35)
        c.data.type, c.data.ortho_scale = "ORTHO", max(r["w"], r["d"] * w / h) + .5
        c.rotation_euler = (0, 0, 0)
        through(c)
        shoot(os.path.join(OUT, "plan.png"), w, h, JOB["samples"])
        for o in up:
            o.hide_render = False


def glb() -> None:
    """A copy that is light enough to move about in the window: small pictures, fewer faces."""
    for i in bpy.data.images:
        if i.size[0] > 512:
            i.scale(512, max(1, round(512 * i.size[1] / i.size[0])))
    if JOB["spec"].get("file"):                                        # mirrored halves and the like are part of it
        dg = bpy.context.evaluated_depsgraph_get()
        done = [(o, bpy.data.meshes.new_from_object(o.evaluated_get(dg))) for o in bpy.context.scene.objects if o.type == "MESH" and o.modifiers and not o.hide_render]
        for o, me in done:
            o.modifiers.clear()
            o.data = me
    for me in {o.data for o in bpy.context.scene.objects if o.type == "MESH"}:
        if len(me.polygons) > 2500:
            users = [o for o in bpy.data.objects if o.data == me]
            tmp = bpy.data.objects.new("tmp", me)
            bpy.context.scene.collection.objects.link(tmp)
            q = tmp.modifiers.new("less", "DECIMATE")
            q.ratio = max(.02, 2500 / len(me.polygons))
            less = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
            for o in users:
                o.data = less
            bpy.data.objects.remove(tmp)
    for o in [o for o in bpy.context.scene.objects if o.type in ("LIGHT", "CAMERA")]:
        bpy.data.objects.remove(o)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "set.glb"), export_format="GLB", export_image_format="JPEG", export_jpeg_quality=72, export_apply=False, export_animations=False, use_renderable=True, export_extras=True, export_yup=True)
    say("progress", [1, "window"])


def clay() -> None:
    """The set as a bare model: one grey for everything, no pictures on it, plain soft light. It tells where things are and nothing about what they
    look like, so the video model makes real materials of its own instead of copying ours."""
    grey = bpy.data.materials.new("clay")
    grey.use_nodes = True
    b = next(x for x in grey.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (.42, .42, .42, 1), .9
    for o in bpy.data.objects:
        if o.type not in ("MESH", "CURVE", "SURFACE", "FONT"):
            if o.type == "LIGHT":
                o.data.color, o.data.use_nodes = (1, 1, 1), False
                for k in ("shadow_soft_size", "angle"):
                    if hasattr(o.data, k):
                        setattr(o.data, k, max(getattr(o.data, k), .35))
            continue
        made = [s.material for s in o.material_slots if s.material]
        if made and all(any(n.type == "BSDF_PRINCIPLED" and n.inputs["Transmission Weight"].default_value > .5 for n in m.node_tree.nodes) for m in made if m.node_tree):
            o.hide_render = True                                     # panes of glass: as good as not there
            continue
        if not o.material_slots and hasattr(o.data, "materials"):
            o.data.materials.append(grey)
        for s in o.material_slots:
            s.material = grey
    sc = bpy.context.scene
    sc.world = bpy.data.worlds.new("clay")
    sc.world.use_nodes = True
    b = next(x for x in sc.world.node_tree.nodes if x.type == "BACKGROUND")
    b.inputs[0].default_value, b.inputs[1].default_value = (.5, .5, .5, 1), .7


def walk() -> None:
    """The frames of one camera while people walk, then the first view without them. Everything that moves comes ready from the window."""
    sc, W, (w, h) = bpy.context.scene, JOB["walk"], JOB["size"]
    if W.get("clay"):
        clay()
    turn = bpy.data.objects.new("as in the window", None)                # below it y is up, as on the stage
    turn.rotation_euler = (math.pi / 2, 0, 0)
    sc.collection.objects.link(turn)

    def paint(c, rough=.75):
        m = bpy.data.materials.new("plain")
        m.use_nodes = True
        b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*c, 1), rough
        return m

    def ball(at, half, m, parent):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=1)
        o = bpy.context.object
        for p in o.data.polygons:
            p.use_smooth = True
        o.data.materials.append(m)
        o.parent, o.location, o.scale = parent, at, half
        return o
    people, shown, things = [], [], []
    for a in W["people"]:
        light, dark, nodes = paint(a["light"]), paint(a["dark"]), {}
        for name, (parent, at) in a["joints"].items():
            e = bpy.data.objects.new(name, None)
            e.rotation_mode = "ZYX"                                          # as three.js turns things
            sc.collection.objects.link(e)
            e.parent, e.location = nodes.get(parent, turn), at
            nodes[name] = e
        shown += [ball(at, half, dark if d else light, nodes[j]) for j, at, half, d in a["balls"]]
        people.append(nodes)
    for i in W.get("props") or []:
        g = bpy.data.objects.new("prop", None)
        sc.collection.objects.link(g)
        g.parent, g.location, g.rotation_euler = turn, (i["x"], i.get("y") or 0, i["z"]), (0, math.radians(i["turn"]), 0)
        g.rotation_mode = "ZXY"                                                # round y, then tipped round its own x
        things.append(g)
        for shape, at, size, v in THINGS[i["kind"]]["parts"]:
            if shape == "box":
                bpy.ops.mesh.primitive_cube_add(size=1)
            elif shape == "ball":
                bpy.ops.mesh.primitive_uv_sphere_add(radius=.5)
            elif shape == "wheel":
                bpy.ops.mesh.primitive_cylinder_add(vertices=36, radius=.5, depth=1, rotation=(0, math.pi / 2, 0))
                bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
            else:
                bpy.ops.mesh.primitive_cone_add(vertices=36, radius1=.08 if shape == "hood" else .5, radius2=.28 if shape == "dish" else .5, depth=1, rotation=(math.pi / 2, 0, 0))
                bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
            o = bpy.context.object
            o.data.materials.append(paint((v, v, v)))
            o.parent, o.location, o.scale = g, [a * b for a, b in zip(at, i["size"])], [a * b for a, b in zip(size, i["size"])]
    all_, t0 = W["frames"], time.time()
    sc.cycles.denoiser = "OPTIX" if sc.cycles.device == "GPU" and bpy.context.preferences.addons["cycles"].preferences.compute_device_type == "OPTIX" else "OPENIMAGEDENOISE"
    for n, f in enumerate(all_):
        for nodes, pose in zip(people, f["people"]):
            for name, v in pose.items():
                e = nodes[name]
                e.location, e.rotation_euler = v[:3], v[3:6]
                if len(v) > 6:
                    e.scale = (v[6],) * 3
        for g, (x, y, z, a, *tip) in zip(things, f.get("props") or []):
            g.location, g.rotation_euler = (x, y, z), (math.radians(tip[0]) if tip else 0, math.radians(a), 0)
        through(camera("cam: walk", f["pos"], f["aim"], f["lens"]))
        shoot(os.path.join(OUT, f"{n:05d}.png"), w, h, JOB["samples"])
        if n % 2 == 0:
            say("progress", [.02 + .9 * (n + 1) / len(all_), "film"])
            if n == 10:
                say("pace", round((time.time() - t0) / 11, 2))
    for o in shown:
        o.hide_render = True
    f = all_[0]
    for g, (x, y, z, a, *tip) in zip(things, f.get("props") or []):
        g.location, g.rotation_euler = (x, y, z), (math.radians(tip[0]) if tip else 0, math.radians(a), 0)
    through(camera("cam: walk", f["pos"], f["aim"], f["lens"]))
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    k = 1344 / max(w, h)
    shoot(os.path.join(OUT, "empty.png"), round(w * k / 2) * 2, round(h * k / 2) * 2, 128)


for n, what in enumerate(JOB["do"]):
    if what not in ("build", "take") and not n:
        bpy.ops.wm.open_mainfile(filepath=JOB["blend"], load_ui=False, use_scripts=False)
        bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection
        card()
    {"take": take, "build": build, "views": views, "glb": glb, "walk": walk}[what]()
say("done")
