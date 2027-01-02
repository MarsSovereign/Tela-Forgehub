// The 3D picture of a stage, with three.js. What is where is worked out in floor.ts; this draws it, and tells what was clicked and dragged.
// Layer 0 is what the cameras film. Layer 1 is for the person at work: grid, paths, marks, cameras, the frame round what is selected.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { camAt, depthRange, fovOf, itemAt, lengthOf, legsOf, poseAt, ratioOf, rigAt, FPS, RIG, THINGS, type Actor, type Cam, type Floor, type Item, type Span, type V3 } from "./floor";

export type Pick = { kind: "item" | "actor" | "cam" | "mark" | "aim" | "way"; id: string; n?: number } | null;
export type Look = "free" | "top" | "cam";
interface Hooks { onSelect: (p: Pick) => void; onMove: (p: NonNullable<Pick>, x: number, z: number) => void; onDrop: () => void; onFloor: (x: number, z: number) => void; onView: (pos: V3, aim: V3, done: boolean) => void; onMenu: (p: Pick, x: number, y: number) => void }

const grey = (v: number) => new THREE.Color(v, v, v).convertSRGBToLinear();
const BACK = grey(.5), FLOORGREY = .42;
const unit = { box: new THREE.BoxGeometry(1, 1, 1), cyl: new THREE.CylinderGeometry(.5, .5, 1, 28), ball: new THREE.SphereGeometry(.5, 28, 18), dish: new THREE.CylinderGeometry(.5, .28, 1, 28), hood: new THREE.CylinderGeometry(.08, .5, 1, 28), wheel: new THREE.CylinderGeometry(.5, .5, 1, 28).rotateZ(Math.PI / 2) };
const shades = new Map<number, THREE.Material>();
const shade = (v: number) => { let m = shades.get(v); if (!m) shades.set(v, m = new THREE.MeshLambertMaterial({ color: grey(v) })); return m; };
const over = (o: THREE.Object3D) => { o.traverse((x) => x.layers.set(1)); return o; };
const tagged = (o: THREE.Object3D, p: Pick) => { o.userData.pick = p; return o; };
const pickOf = (o: THREE.Object3D | null): Pick => { for (; o; o = o.parent) if (o.userData.pick) return o.userData.pick as Pick; return null; };

/** A person, from the figure's plan in floor.ts. */
class Figure {
  root: THREE.Group; joints: Record<string, THREE.Group> = {}; light = new THREE.MeshLambertMaterial(); dark = new THREE.MeshLambertMaterial();
  constructor() {
    for (const [k, [up, at]] of Object.entries(RIG.joints)) { const g = new THREE.Group(); g.position.set(...at); this.joints[k] = g; this.joints[up]?.add(g); }
    for (const [j, at, half, dark] of RIG.balls) { const o = new THREE.Mesh(unit.ball, dark ? this.dark : this.light); o.position.set(...at); o.scale.set(half[0] * 2, half[1] * 2, half[2] * 2); o.castShadow = o.receiveShadow = true; this.joints[j].add(o); }
    this.root = this.joints.root;
  }
  paint(c: string) { this.light.color.set(c); this.dark.color.set(c).multiplyScalar(.42); }
  pose(a: Actor, t: number, f?: Floor) { for (const [k, v] of Object.entries(rigAt(a, t, f))) { const g = this.joints[k]; g.position.set(v[0], v[1], v[2]); g.rotation.set(v[3], v[4], v[5]); if (v.length > 6) g.scale.setScalar(v[6]); } }
  free() { this.light.dispose(); this.dark.dispose(); }
}

function build(i: Item): THREE.Group {
  const g = new THREE.Group();
  for (const [shape, at, size, v] of THINGS[i.kind]?.[3] ?? THINGS.box[3]) { const m = new THREE.Mesh(unit[shape], shade(v)); m.position.set(...at); m.scale.set(...size); m.castShadow = m.receiveShadow = true; g.add(m); }
  return g;
}
const flat = (color: string, opacity = 1) => new THREE.MeshBasicMaterial({ color, transparent: opacity < 1, opacity, depthTest: false });
function lineOf(points: V3[], color: string, wide = .018): THREE.Mesh | null {
  const p = points.filter((x, n) => !n || Math.hypot(x[0] - points[n - 1][0], x[1] - points[n - 1][1], x[2] - points[n - 1][2]) > 1e-3).map((x) => new THREE.Vector3(...x));
  return p.length < 2 ? null : new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(p, false, "centripetal"), Math.min(160, p.length * 4), wide, 6), flat(color, .85));
}

/** The scene itself, without a window: also what the guide video is taken of. */
export class Set3D {
  scene = new THREE.Scene(); items = new Map<string, { g: THREE.Group; kind: string }>(); people = new Map<string, Figure>(); eye = new THREE.PerspectiveCamera(40, 1.8, .03, 200);
  /** The light of the place, when it was set: with shadows, and less from everywhere else. */
  private lamps: { sky: THREE.HemisphereLight; sun: THREE.DirectionalLight; fill: THREE.DirectionalLight } | null = null;
  lit(l: Floor["light"]) {
    const { sky, sun, fill } = this.lamps!, on = l?.from !== undefined, soft = !!l?.soft;
    if (!on) { sky.intensity = 1.9; sun.intensity = 1.7; fill.intensity = .5; sun.position.set(-3, 6, 5); sun.castShadow = false; return; }
    const a = (l!.from! * Math.PI) / 180, h = ((l!.high ?? 45) * Math.PI) / 180; sky.intensity = soft ? 1.6 : 1.3; fill.intensity = 0; sun.intensity = soft ? 1.7 : 2.9; sun.castShadow = true; sun.shadow.radius = soft ? 9 : 2; sun.position.set(Math.sin(a) * Math.cos(h) * 30, Math.sin(h) * 30, Math.cos(a) * Math.cos(h) * 30);
  }
  constructor() {
    this.scene.background = BACK;
    const sky = new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 1.9), sun = new THREE.DirectionalLight(0xffffff, 1.7), fill = new THREE.DirectionalLight(0xffffff, .5); sun.position.set(-3, 6, 5); fill.position.set(5, 3, -4);
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), shade(FLOORGREY)); ground.rotation.x = -Math.PI / 2; ground.position.y = -.002; ground.name = "ground";
    this.scene.add(sky, sun, fill, ground); for (const l of [sky, sun, fill]) l.layers.enable(1);
    this.lamps = { sky, sun, fill }; ground.receiveShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -.0006; sun.shadow.normalBias = .02; Object.assign(sun.shadow.camera, { left: -12, right: 12, top: 12, bottom: -12, near: 1, far: 70 });
  }
  /** A finely made place, in its light copy. Its light here is only good enough to work by; the film's is Blender's. */
  room: THREE.Group | null = null; shell: [THREE.Object3D, number, number][] = []; from = "";
  async place(url: string, size: { w: number; d: number } | null): Promise<boolean> {
    if (url === this.from) return false;
    this.from = url; const old = this.room; this.room = null; this.shell = [];
    if (old) { this.scene.remove(old); drop(old); }
    if (!url) return true;
    const g = (await new GLTFLoader().loadAsync(url)).scene;
    if (url !== this.from) { drop(g); return false; }                     // another was asked for in the meantime
    g.updateMatrixWorld(true); this.room = g; this.scene.add(g);
    if (size) g.traverse((o) => {                                          // walls and what is in them, with the side they are on: from outside one looks over them
      const m = o as THREE.Mesh; if (!m.isMesh || !/^(wall|ceiling|window|sill|door|curtain|skirting|behind|handle)/.test(o.name)) return;
      const c = new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3()), x = Math.abs(c.x) / (size.w / 2), z = Math.abs(c.z) / (size.d / 2);
      this.shell.push(o.name.startsWith("ceiling") ? [o, 0, 0] : x > z ? [o, Math.sign(c.x) * size.w / 2, 0] : [o, 0, Math.sign(c.z) * size.d / 2]);
    });
    return true;
  }
  /** Seen from outside (p), or as a camera sees it. */
  open(p: THREE.Vector3 | null) { for (const [o, x, z] of this.shell) o.visible = !p || (x ? p.x * Math.sign(x) < Math.abs(x) : z ? p.z * Math.sign(z) < Math.abs(z) : p.y < 2.2); }
  set(f: Floor) {
    const gone = new Set(this.items.keys());
    for (const i of f.items) {
      gone.delete(i.id); let x = this.items.get(i.id);
      if (!x || x.kind !== i.kind) { if (x) this.scene.remove(x.g); x = { g: build(i), kind: i.kind }; tagged(x.g, { kind: "item", id: i.id }); this.scene.add(x.g); this.items.set(i.id, x); }
      x.g.scale.set(...i.size);
    }
    this.lit(f.light);
    for (const id of gone) { this.scene.remove(this.items.get(id)!.g); this.items.delete(id); }
    const left = new Set(this.people.keys());
    for (const a of f.actors) { left.delete(a.id); let p = this.people.get(a.id); if (!p) { p = new Figure(); tagged(p.root, { kind: "actor", id: a.id }); this.scene.add(p.root); this.people.set(a.id, p); } p.paint(a.color); }
    for (const id of left) { const p = this.people.get(id)!; this.scene.remove(p.root); p.free(); this.people.delete(id); }
  }
  at(f: Floor, t: number) {
    for (const a of f.actors) this.people.get(a.id)?.pose(a, t, f);
    for (const i of f.items) { const g = this.items.get(i.id)?.g, p = itemAt(i, t, f); if (g) { g.position.set(p.x, p.y, p.z); g.rotation.set(((p.pitch ?? 0) * Math.PI) / 180, (p.turn * Math.PI) / 180, 0, "YXZ"); } }
  }
  look(c: Cam, t: number, f: Floor, ratio = ratioOf(f)) {
    const v = camAt(c, t, f); this.eye.aspect = ratio; this.eye.fov = fovOf(v.lens, ratio); this.eye.position.set(...v.pos); this.eye.up.set(0, 1, 0); this.eye.lookAt(...v.aim); this.eye.updateProjectionMatrix(); return this.eye;
  }
}

const drop = (g: THREE.Object3D) => g.traverse((o) => { const m = o as THREE.Mesh; if (!m.isMesh) return; m.geometry.dispose(); for (const x of [m.material].flat()) { for (const v of Object.values(x)) if (v instanceof THREE.Texture) v.dispose(); x.dispose(); } });

/** How far everything is: white near, black far, spread as 1/z. */
const depthLook = ([near, far]: [number, number]) => new THREE.ShaderMaterial({ uniforms: { a: { value: 1 / near }, b: { value: 1 / far } }, vertexShader: "varying float z; void main() { vec4 p = modelViewMatrix * vec4(position, 1.0); z = -p.z; gl_Position = projectionMatrix * p; }", fragmentShader: "uniform float a; uniform float b; varying float z; void main() { gl_FragColor = vec4(vec3(clamp((1.0 / z - b) / (a - b), 0.0, 1.0)), 1.0); }" });

/** The frames of one camera, one after the other as JPEG. */
export async function film(f: Floor, c: Cam, take: (jpg: Blob, n: number, all: number) => Promise<void>, going: () => boolean, span: Span): Promise<number> {
  const [w, h] = f.size.split("x").map(Number), all = span.frames, canvas = document.createElement("canvas"), r = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true }), set = new Set3D();
  try {
    r.setPixelRatio(1); r.setSize(w, h, false); r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap; set.set(f);
    if (c.guide === "depth") { r.outputColorSpace = THREE.LinearSRGBColorSpace; set.scene.overrideMaterial = depthLook(depthRange(f, c, span)); set.scene.background = new THREE.Color(0); }
    for (let n = 0; n < all; n++) {
      if (!going()) return 0;
      const t = span.at + n / FPS; set.at(f, t); r.render(set.scene, set.look(c, t, f, w / h));
      const jpg = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, "image/jpeg", .95));
      if (!jpg) throw new Error("no picture");
      await take(jpg, n, all);
    }
    return all;
  } finally { (set.scene.overrideMaterial as THREE.Material | null)?.dispose(); r.dispose(); r.forceContextLoss(); }
}

/** The window one works in: the whole stage, a small picture of what the camera sees, and the mouse. */
export class World {
  set3d = new Set3D(); r: THREE.WebGLRenderer; cam = new THREE.PerspectiveCamera(45, 1, .05, 400); ctl: OrbitControls; helpers = new THREE.Group(); ray = new THREE.Raycaster();
  f: Floor | null = null; sel: Pick = null; shown = ""; t = 0; mode: Look = "free"; hooks: Hooks; small = { x: 0, y: 0, w: 0, h: 0 }; dirty = true; frame = 0; home: { pos: THREE.Vector3; aim: THREE.Vector3 } | null = null; quiet = false; held = false; /** of a model of the user's own nobody knows the roof: from outside everything above the heads is left away */ cut = false; roof = new THREE.Plane(new THREE.Vector3(0, -1, 0), 2.35); watch: ResizeObserver;
  drag: { p: NonNullable<Pick>; dx: number; dz: number; y: number; moved: boolean } | null = null; down: { x: number; y: number } | null = null; labels: HTMLDivElement;
  constructor(private box: HTMLDivElement, hooks: Hooks) {
    this.hooks = hooks; this.r = new THREE.WebGLRenderer({ antialias: true }); this.r.setPixelRatio(Math.min(2, devicePixelRatio)); this.r.autoClear = false; this.r.localClippingEnabled = true; this.r.shadowMap.enabled = true; this.r.shadowMap.type = THREE.PCFSoftShadowMap; box.appendChild(this.r.domElement);
    this.labels = document.createElement("div"); this.labels.className = "floor-labels"; box.appendChild(this.labels);
    this.cam.layers.enable(1); this.cam.position.set(5, 4.5, 8); this.ray.layers.enable(1);
    const grid = new THREE.GridHelper(20, 20, 0x777777, 0x5d5d5d); grid.position.y = .001; (grid.material as THREE.Material).transparent = true; (grid.material as THREE.Material).opacity = .55; this.set3d.scene.add(over(grid), this.helpers);
    this.ctl = new OrbitControls(this.cam, this.r.domElement); this.ctl.target.set(0, .8, 0); this.ctl.maxPolarAngle = Math.PI * .497; this.ctl.zoomToCursor = true;
    this.ctl.addEventListener("change", () => { this.dirty = true; if (this.mode === "cam" && !this.quiet) this.tell(false); }); this.ctl.addEventListener("start", () => { this.held = true; }); this.ctl.addEventListener("end", () => { this.held = false; if (this.mode === "cam") this.tell(true); });
    const el = this.r.domElement; el.addEventListener("pointerdown", this.onDown, true); el.addEventListener("pointermove", this.onMove); el.addEventListener("pointerup", this.onUp); el.addEventListener("dblclick", this.onDouble);
    el.addEventListener("contextmenu", (e) => { e.preventDefault(); if (this.down && Math.hypot(e.clientX - this.down.x, e.clientY - this.down.y) < 4) this.hooks.onMenu(this.hit(e), e.clientX, e.clientY); });
    this.watch = new ResizeObserver(() => { this.dirty = true; }); this.watch.observe(box);
    const loop = () => { this.frame = requestAnimationFrame(loop); this.ctl.update(); if (this.dirty) { this.dirty = false; this.draw(); } }; loop();
  }
  free() {
    cancelAnimationFrame(this.frame); this.watch.disconnect(); this.ctl.dispose(); this.r.dispose(); this.r.forceContextLoss(); this.r.domElement.remove(); this.labels.remove();
  }
  show(f: Floor, sel: Pick, shown: string, t: number, mode: Look) {
    const other = f.id !== this.f?.id, turned = mode !== this.mode || (mode === "cam" && shown !== this.shown);
    this.f = f; this.sel = sel; this.shown = shown; this.t = t;
    const c = mode === "cam" && !this.held ? f.cams.find((x) => x.id === shown) : undefined, off = (a: V3, b: THREE.Vector3) => Math.hypot(a[0] - b.x, a[1] - b.y, a[2] - b.z) > .003;
    if (other || turned || (c && (off(camAt(c, 0, f).pos, this.cam.position) || off(camAt(c, 0, f).aim, this.ctl.target)))) this.point(mode, other);      // moved in the form, or by undo
    this.set3d.set(f); this.set3d.at(f, t); this.help(); this.dirty = true;
  }
  place(url: string, size: { w: number; d: number } | null) { return this.set3d.place(url, size).then((x) => { if (!x) return; this.set3d.room?.traverse((o) => { for (const m of [(o as THREE.Mesh).material ?? []].flat()) m.clippingPlanes = [this.roof]; }); this.dirty = true; }); }
  private tell(done: boolean) { const p = this.cam.position, a = this.ctl.target; this.hooks.onView([p.x, p.y, p.z], [a.x, a.y, a.z], done); }
  /** Where the big picture is looked at from. */
  private point(mode: Look, fresh: boolean) {
    const f = this.f!, c = f.cams.find((x) => x.id === this.shown);
    if (this.mode === "free" && !fresh) this.home = { pos: this.cam.position.clone(), aim: this.ctl.target.clone() };
    this.mode = mode; this.quiet = true; this.ctl.enableRotate = mode !== "top"; this.ctl.maxPolarAngle = mode === "cam" ? Math.PI * .95 : Math.PI * .497;
    if (mode === "cam" && c) { const v = camAt(c, 0, f); this.cam.position.set(...v.pos); this.ctl.target.set(...v.aim); }
    else if (mode === "top") { const a = this.home?.aim ?? this.ctl.target; this.cam.position.set(a.x, 13, a.z + .01); this.ctl.target.set(a.x, 0, a.z); }
    else if (this.home && !fresh) { this.cam.position.copy(this.home.pos); this.ctl.target.copy(this.home.aim); }
    else if (c ?? f.cams[0]) { const v = (c ?? f.cams[0]).pos, a = (c ?? f.cams[0]).aim; this.cam.position.set(v[0] + (v[0] - a[0]) * .35 + 1.5, v[1] + 2.6, v[2] + (v[2] - a[2]) * .35); this.ctl.target.set(a[0], .7, a[2]); this.home = null; }
    this.ctl.update(); this.quiet = false;
  }
  /** Paths, marks and cameras over the scene. */
  private help() {
    const f = this.f!, T = lengthOf(f);
    for (const o of [...this.helpers.children]) { this.helpers.remove(o); o.traverse((x) => { const m = x as THREE.Mesh; if (m.geometry && !Object.values(unit).includes(m.geometry as never)) m.geometry.dispose(); if (m.material && !(m.material instanceof Array)) m.material.dispose(); }); }
    for (const a of f.actors) {
      for (const w of legsOf(a)) { const l = lineOf([[w.x, .02, w.z], [w.tx, .02, w.tz]], a.color, this.sel?.id === a.id ? .028 : .016); if (l) this.helpers.add(l); }
      a.marks.forEach((m, n) => { const on = this.sel?.kind === "mark" && this.sel.id === a.id && this.sel.n === n, d = new THREE.Mesh(new THREE.CylinderGeometry(on ? .17 : .12, on ? .17 : .12, .015, 28), flat(on ? "#f0b860" : a.color)); d.position.set(m.x, .025, m.z); this.helpers.add(tagged(d, { kind: "mark", id: a.id, n })); });
    }
    for (const i of f.items) if (i.way?.length) {
      const own = this.sel?.id === i.id, l = lineOf([[i.x, .02, i.z], ...i.way.map((w): V3 => [w.x, .02, w.z])], "#c9cdd6", own ? .026 : .014); if (l) this.helpers.add(l);
      i.way.forEach((w, n) => { const on = own && this.sel?.kind === "way" && this.sel.n === n, d = new THREE.Mesh(new THREE.CylinderGeometry(on ? .17 : .12, on ? .17 : .12, .015, 4), flat(on ? "#f0b860" : "#c9cdd6")); d.position.set(w.x, .025, w.z); this.helpers.add(tagged(d, { kind: "way", id: i.id, n })); });
    }
    for (const c of f.cams) {
      const on = c.id === this.shown, color = on ? "#e0a44a" : "#7fb59c", way: V3[] = [];
      if (c.move !== "still" || c.also) for (let i = 0; i <= 24; i++) way.push(camAt(c, (i / 24) * T, f).pos);
      const l = way.length ? lineOf(way, color, .014) : null; if (l) this.helpers.add(l);
      if (this.mode === "cam" && on) continue;
      const v = camAt(c, this.t, f), g = new THREE.Group(), body = new THREE.Mesh(unit.box, flat(color)), cone = new THREE.Mesh(new THREE.ConeGeometry(.17, .24, 4), flat(color, .9)); body.scale.set(.17, .17, .27); cone.rotation.set(-Math.PI / 2, Math.PI / 4, 0); cone.position.z = .22;
      g.add(body, cone); g.position.set(...v.pos); g.lookAt(...v.aim); this.helpers.add(tagged(g, { kind: "cam", id: c.id }));
      if (on) { const b = new THREE.Mesh(unit.ball, flat("#f0b860", .9)); b.scale.setScalar(.16); b.position.set(...v.aim); this.helpers.add(tagged(b, { kind: "aim", id: c.id })); const s = lineOf([v.pos, v.aim], "#f0b860", .004); if (s) this.helpers.add(s); }
    }
    const o = this.sel?.kind === "item" || this.sel?.kind === "way" ? this.set3d.items.get(this.sel.id)?.g : this.sel?.kind === "actor" ? this.set3d.people.get(this.sel.id)?.root : null;
    if (o) { o.updateMatrixWorld(true); const b = new THREE.BoxHelper(o, 0xf0b860); (b.material as THREE.Material).depthTest = false; this.helpers.add(b); }
    over(this.helpers);
  }
  private draw() {
    const w = this.box.clientWidth, h = this.box.clientHeight, f = this.f; if (!w || !h || !f) return;
    const size = this.r.getSize(new THREE.Vector2()); if (size.x !== w || size.y !== h) this.r.setSize(w, h);
    const c = f.cams.find((x) => x.id === this.shown), ratio = ratioOf(f), full = this.mode === "cam" && !!c;
    this.r.setScissorTest(true); this.r.setViewport(0, 0, w, h); this.r.setScissor(0, 0, w, h);
    this.cam.aspect = w / h;
    if (full) {                                       // its frame in the middle, what is beside it as well
      const fit = Math.min(w / ratio, h) * .94, k = Math.tan((fovOf(c!.lens, ratio) * Math.PI) / 360) * (h / fit); this.cam.fov = (Math.atan(k) * 360) / Math.PI; this.small = { x: (w - fit * ratio) / 2, y: (h - fit) / 2, w: fit * ratio, h: fit };
    } else this.cam.fov = 45;
    this.cam.updateProjectionMatrix(); this.set3d.open(full ? null : this.cam.position); this.roof.constant = this.cut && !full ? 2.35 : 1e6; this.r.clear(); this.r.render(this.set3d.scene, this.cam); this.set3d.open(null); this.roof.constant = 1e6;
    if (c && !full) {
      const a = Math.min(w * .3, 380), b = Math.min(a / ratio, h * .42), sw = Math.round(b * ratio), sh = Math.round(b), x = w - sw - 12, y = 12;
      this.small = { x, y, w: sw, h: sh }; this.r.setViewport(x, h - y - sh, sw, sh); this.r.setScissor(x, h - y - sh, sw, sh); this.r.clear(); this.r.render(this.set3d.scene, this.set3d.look(c, this.t, f));
    }
    this.r.setScissorTest(false); this.names(w, h, c, full);
  }
  private names(w: number, h: number, c: Cam | undefined, full: boolean) {
    const f = this.f!, s = this.small, out: string[] = [], esc = (x: string) => x.replace(/[&<>"]/g, (y) => `&#${y.charCodeAt(0)};`);
    const at = (p: THREE.Vector3, text: string, color: string) => { const v = p.project(this.cam); if (v.z < 1 && Math.abs(v.x) < 1 && Math.abs(v.y) < 1) out.push(`<span style="left:${((v.x + 1) / 2) * w}px;top:${((1 - v.y) / 2) * h}px;color:${color}">${esc(text)}</span>`); };
    if (!full) { for (const a of f.actors) { const p = poseAt(a, this.t); at(new THREE.Vector3(p.x, a.height + .14, p.z), a.name, "#cfe0ff"); } for (const x of f.cams) at(new THREE.Vector3(...camAt(x, this.t, f).pos).add(new THREE.Vector3(0, .24, 0)), x.name, x.id === this.shown ? "#f0b860" : "#a9d4c0"); }
    this.labels.innerHTML = out.join("") + (c ? `<div class="floor-frame ${full ? "full" : ""}" style="left:${s.x}px;top:${s.y}px;width:${s.w}px;height:${s.h}px">${full ? "" : `<b>${esc(c.name)}</b>`}</div>` : "");
  }

  // ---- the mouse -----------------------------------------------------------------------------------
  private aimAt(e: { clientX: number; clientY: number }) { const b = this.r.domElement.getBoundingClientRect(); this.ray.setFromCamera(new THREE.Vector2(((e.clientX - b.left) / b.width) * 2 - 1, 1 - ((e.clientY - b.top) / b.height) * 2), this.cam); }
  private overSmall(e: PointerEvent | MouseEvent) { const b = this.r.domElement.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top, s = this.small; return this.mode !== "cam" && !!this.f?.cams.length && x > s.x && x < s.x + s.w && y > s.y && y < s.y + s.h; }
  private hit(e: { clientX: number; clientY: number }): Pick {
    this.aimAt(e); const on = this.ray.intersectObjects(this.helpers.children.filter((o) => o.userData.pick), true)[0]; if (on) return pickOf(on.object);
    return pickOf(this.ray.intersectObjects([...[...this.set3d.items.values()].map((x) => x.g), ...[...this.set3d.people.values()].map((x) => x.root)], true)[0]?.object ?? null);
  }
  private ground(e: { clientX: number; clientY: number }, y = 0) { this.aimAt(e); const p = new THREE.Vector3(); return this.ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -y), p) && p.length() < 90 ? p : null; }
  private onDown = (e: PointerEvent) => {
    this.down = { x: e.clientX, y: e.clientY };
    if (e.button !== 0 || this.overSmall(e)) return;
    const p = this.hit(e), f = this.f!; if (!p || this.mode === "cam") return;
    const c = f.cams.find((x) => x.id === p.id), i = f.items.find((x) => x.id === p.id), a = f.actors.find((x) => x.id === p.id), y = p.kind === "cam" ? c!.pos[1] : p.kind === "aim" ? c!.aim[1] : p.kind === "way" ? 0 : i?.y ?? 0, g = this.ground(e, y);
    const was = p.kind === "cam" ? [c!.pos[0], c!.pos[2]] : p.kind === "aim" ? [c!.aim[0], c!.aim[2]] : p.kind === "way" ? [i!.way![p.n!].x, i!.way![p.n!].z] : p.kind === "item" ? [i!.x, i!.z] : p.kind === "mark" ? [a!.marks[p.n!].x, a!.marks[p.n!].z] : [a!.marks[0].x, a!.marks[0].z];
    this.ctl.enabled = false; this.r.domElement.setPointerCapture(e.pointerId);
    this.drag = g && { p, dx: was[0] - g.x, dz: was[1] - g.z, y, moved: false }; if (!this.drag) this.hooks.onSelect(p);
  };
  private onMove = (e: PointerEvent) => {
    const d = this.drag; if (!d) { if (!e.buttons) this.r.domElement.style.cursor = this.overSmall(e) || (this.mode !== "cam" && this.hit(e)) ? "pointer" : ""; return; }
    if (!d.moved && this.down && Math.hypot(e.clientX - this.down.x, e.clientY - this.down.y) < 4) return;
    const g = this.ground(e, d.y); if (!g) return;
    if (!d.moved) { d.moved = true; if (this.sel?.id !== d.p.id || this.sel.kind !== d.p.kind || this.sel.n !== d.p.n) this.hooks.onSelect(d.p); }
    const near = (v: number) => (e.altKey ? v : Math.round(v * 20) / 20); this.hooks.onMove(d.p, near(g.x + d.dx), near(g.z + d.dz));
  };
  private onUp = (e: PointerEvent) => {
    const d = this.drag, still = !!this.down && Math.hypot(e.clientX - this.down.x, e.clientY - this.down.y) < 4; this.drag = null; this.ctl.enabled = true;
    if (e.button !== 0) return;
    if (d?.moved) return this.hooks.onDrop();
    if (still && this.overSmall(e)) return this.hooks.onSelect({ kind: "cam", id: this.shown });
    if (still && this.mode !== "cam") this.hooks.onSelect(d?.p ?? this.hit(e));
  };
  private onDouble = (e: MouseEvent) => { if (this.mode === "cam" || this.overSmall(e)) return; const g = this.ground(e); if (g) this.hooks.onFloor(Math.round(g.x * 20) / 20, Math.round(g.z * 20) / 20); };
  /** The middle of what is looked at, on the floor: where new things go. */
  middle(): [number, number] { const a = this.ctl.target; return [Math.round(a.x * 4) / 4, Math.round(a.z * 4) / 4]; }
  view(): [V3, V3] { const p = this.cam.position, a = this.ctl.target; return [[p.x, Math.max(.2, p.y), p.z], [a.x, a.y, a.z]]; }
}
