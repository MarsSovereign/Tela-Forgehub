// A 3D set seen through a camera one walks about with: only the picture, the keys and the mouse. What it looks like there is good enough to choose by; the pictures are Blender's.
import * as THREE from "three";
import { fovOf, type V3 } from "./floor";
import { Set3D } from "./floorWorld";

export interface Eye { pos: V3; aim: V3; lens: number }
/** What the middle of the view is on. */
export interface Hit { at: V3; thing: string }
const KEYS: Record<string, V3> = { w: [0, 0, 1], arrowup: [0, 0, 1], s: [0, 0, -1], arrowdown: [0, 0, -1], a: [-1, 0, 0], arrowleft: [-1, 0, 0], d: [1, 0, 0], arrowright: [1, 0, 0], e: [0, 1, 0], q: [0, -1, 0] };
/** Parts of the building, as the builder names them, in words; a piece of furniture has its own name. */
export const thingName = (name: string) => name.replace(/[._]\d+$/, "").replace(/_/g, " ").trim();
const ROUND = (v: number) => Math.round(v * 1000) / 1000;
/** Where one looks, as an angle round and one up, and back. */
export const anglesOf = (pos: V3, aim: V3): [number, number] => { const d = aim.map((x, i) => x - pos[i]), l = Math.hypot(...d) || 1; return [Math.atan2(d[0], -d[2]), Math.asin(Math.max(-1, Math.min(1, d[1] / l)))]; };
export const aheadOf = (round: number, up: number): V3 => [Math.sin(round) * Math.cos(up), Math.sin(up), -Math.cos(round) * Math.cos(up)];
/** One step of walking: along the floor the way one looks, and straight up or down. */
export function stepOf(keys: Iterable<string>, round: number, far: number): V3 {
  let x = 0, y = 0, z = 0; for (const k of keys) { const v = KEYS[k]; if (v) { x += v[0]; y += v[1]; z += v[2]; } }
  const l = Math.hypot(x, y, z) || 1, s = Math.sin(round), c = Math.cos(round); return [(x * c + z * s) / l * far, y / l * far, (x * s - z * c) / l * far];
}

export class PlaceWorld {
  set = new Set3D(); r = new THREE.WebGLRenderer({ antialias: true }); cam = new THREE.PerspectiveCamera(45, 16 / 9, .03, 400); ray = new THREE.Raycaster();
  pos: V3 = [0, 1.6, 3]; round = 0; up = 0; lens = 28; ratio = 16 / 9; keys = new Set<string>(); frame = 0; last = 0; dirty = true; grip: { x: number; y: number } | null = null; watch: ResizeObserver;
  constructor(private box: HTMLDivElement, private moved: () => void) {
    this.r.setPixelRatio(Math.min(2, devicePixelRatio)); box.appendChild(this.r.domElement); this.ray.layers.enable(1);
    const el = this.r.domElement; el.tabIndex = 0;
    el.addEventListener("pointerdown", (e) => { el.focus(); el.setPointerCapture(e.pointerId); this.grip = { x: e.clientX, y: e.clientY }; });
    el.addEventListener("pointermove", (e) => { if (!this.grip) return; const k = fovOf(this.lens, this.ratio) * Math.PI / 180 / Math.max(1, el.clientHeight); this.round -= (e.clientX - this.grip.x) * k; this.up = Math.max(-1.5, Math.min(1.5, this.up + (e.clientY - this.grip.y) * k)); this.grip = { x: e.clientX, y: e.clientY }; this.changed(); });
    for (const k of ["pointerup", "pointercancel"]) el.addEventListener(k, () => { this.grip = null; });
    el.addEventListener("wheel", (e) => { e.preventDefault(); this.lens = Math.max(12, Math.min(100, Math.round(this.lens * (e.deltaY < 0 ? 1.06 : 1 / 1.06)))); this.changed(); }, { passive: false });
    el.addEventListener("keydown", (e) => { const k = e.key.toLowerCase(); if (KEYS[k] && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); e.stopPropagation(); this.keys.add(k); } else if (k === "shift") this.keys.add(k); });
    el.addEventListener("keyup", (e) => this.keys.delete(e.key.toLowerCase())); el.addEventListener("blur", () => this.keys.clear());
    this.watch = new ResizeObserver(() => { this.dirty = true; }); this.watch.observe(box);
    const loop = (now: number) => {
      this.frame = requestAnimationFrame(loop); const dt = Math.min(.1, (now - this.last) / 1000); this.last = now;
      const d = stepOf(this.keys, this.round, dt * (this.keys.has("shift") ? 3.6 : 1.4)); if (Math.hypot(...d) > 1e-6) { this.pos = this.pos.map((v, i) => v + d[i]) as V3; this.pos[1] = Math.max(.1, this.pos[1]); this.changed(); }
      if (this.dirty) { this.dirty = false; this.draw(); }
    };
    this.frame = requestAnimationFrame(loop);
  }
  private changed() { this.dirty = true; this.moved(); }
  /** Another build of the same place may come while one stands in it: one stays where one is. */
  async load(url: string) { const r = await this.set.place(url, null); this.dirty = true; return r; }
  go(e: Eye) { this.pos = [...e.pos]; [this.round, this.up] = anglesOf(e.pos, e.aim); this.lens = e.lens; this.changed(); }
  eye(): Eye { const a = aheadOf(this.round, this.up), h = this.hit(), far = h ? Math.max(.5, Math.hypot(...h.at.map((v, i) => v - this.pos[i]))) : 3; return { pos: this.pos.map(ROUND) as V3, aim: this.pos.map((v, i) => ROUND(v + a[i] * far)) as V3, lens: this.lens }; }
  hit(): Hit | null {
    if (!this.set.room) return null;
    this.aim(); this.ray.setFromCamera(new THREE.Vector2(0, 0), this.cam); const h = this.ray.intersectObject(this.set.room, true)[0]; if (!h) return null;
    let o: THREE.Object3D | null = h.object, name = ""; while (o && o !== this.set.room) { if (o.name && !/^(part|mesh|scene|root)/i.test(o.name)) name = o.name; o = o.parent; }
    return { at: [h.point.x, h.point.y, h.point.z].map(ROUND) as V3, thing: thingName(name) };
  }
  private aim() { const a = aheadOf(this.round, this.up); this.cam.aspect = this.ratio; this.cam.fov = fovOf(this.lens, this.ratio); this.cam.position.set(...this.pos); this.cam.lookAt(this.pos[0] + a[0], this.pos[1] + a[1], this.pos[2] + a[2]); this.cam.updateProjectionMatrix(); this.cam.updateMatrixWorld(); }
  private draw() {
    const w = this.box.clientWidth, h = this.box.clientHeight; if (!w || !h) return;
    const size = this.r.getSize(new THREE.Vector2()); if (size.x !== w || size.y !== h) this.r.setSize(w, h);
    this.aim(); this.r.render(this.set.scene, this.cam);
  }
  free() { cancelAnimationFrame(this.frame); this.watch.disconnect(); void this.set.place("", null); this.r.dispose(); this.r.forceContextLoss(); this.r.domElement.remove(); }
}
