// Geometry of the outpaint frame: one rectangle around the turned picture. What it leaves out is cropped, what lies outside the picture is new.
export interface Rect { x: number; y: number; w: number; h: number }
export const MARGIN = 0.12;

/** Size of a picture turned by `deg`, as the core gets it. */
export function turned(w: number, h: number, deg: number): [number, number] {
  const a = (deg * Math.PI) / 180, c = Math.abs(Math.cos(a)), s = Math.abs(Math.sin(a));
  return [Math.round(w * c + h * s), Math.round(w * s + h * c)];
}

export function cropAndPad(f: Rect, w: number, h: number) {
  const x0 = Math.max(0, f.x), y0 = Math.max(0, f.y), x1 = Math.min(w, f.x + f.w), y1 = Math.min(h, f.y + f.h);
  const r = (v: number) => Math.max(0, Math.round(v));
  return {
    crop: { x: r(x0), y: r(y0), w: r(x1 - x0), h: r(y1 - y0) },
    pad: { l: r(-f.x), t: r(-f.y), r: r(f.x + f.w - w), b: r(f.y + f.h - h) },
  };
}

/** The smallest frame of a shape that holds the whole picture. */
export function frameFor(w: number, h: number, ratio: string): Rect {
  const [a, b] = ratio.split(":").map(Number), q = a / b;
  const W = w / h > q ? w : h * q, H = w / h > q ? w / q : h;
  return { x: (w - W) / 2, y: (h - H) / 2, w: W, h: H };
}

export function ratioOf(aspect: string, size: string): number {
  const [w, h] = (aspect === "custom" ? size.toLowerCase().split("x") : aspect.split(":")).map(Number);
  return w > 0 && h > 0 ? w / h : 1;
}
