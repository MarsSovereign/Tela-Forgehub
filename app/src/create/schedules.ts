// Sigma schedules on H3's flow: sigma(t) = shift*t / (1 + (shift-1)*t). Same names and values as in Tela WebUI
// (checked against schedules_ref.json); the ComfyUI ones follow the ComfyUI schedulers of the same name.
export const SCHEDULES = ["simple", "linear", "sgm_uniform", "karras", "beta", "normal", "beta57", "beta_comfy", "exponential", "kl_optimal", "linear_quadratic"];
export const PIKA6 = "1,0.972973,0.923077,0.8,0.571429,0.333333,0";

function lgamma(z: number): number {
  const g = [76.18009172947146, -86.50532032941677, 24.01409824083091, -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
  let ser = 1.000000000190015;
  g.forEach((c, i) => (ser += c / (z + i + 1)));
  return (z + 0.5) * Math.log(z + 5.5) - (z + 5.5) + Math.log((2.5066282746310005 * ser) / z);
}

function betaCf(a: number, b: number, x: number): number {
  const floor = (v: number) => (Math.abs(v) < 1e-30 ? 1e-30 : v);
  let c = 1;
  let d = 1 / floor(1 - ((a + b) * x) / (a + 1));
  let h = d;
  for (let m = 1; m <= 200; m++) {
    const even = (m * (b - m) * x) / ((a + 2 * m - 1) * (a + 2 * m));
    const odd = (-(a + m) * (a + b + m) * x) / ((a + 2 * m) * (a + 2 * m + 1));
    for (const k of [even, odd]) {
      d = 1 / floor(1 + k * d);
      c = floor(1 + k / c);
      h *= d * c;
    }
    if (Math.abs(d * c - 1) < 1e-12) break;
  }
  return h;
}

function betaPpf(p: number, a: number, b: number): number {
  const cdf = (x: number) => {
    if (x <= 0 || x >= 1) return x <= 0 ? 0 : 1;
    const front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x));
    return x < (a + 1) / (a + b + 2) ? (front * betaCf(a, b, x)) / a : 1 - (front * betaCf(b, a, 1 - x)) / b;
  };
  let lo = 0;
  let hi = 1;
  for (let i = 0; i < 60; i++) {
    const m = (lo + hi) / 2;
    if (cdf(m) < p) lo = m;
    else hi = m;
  }
  return (lo + hi) / 2;
}

/** Sigma list for a schedule, as text for --knots; "" for an unknown name. */
export function knotsFor(name: string, steps: number, shiftText: string): string {
  if (name === "pika6") return PIKA6;
  if (!SCHEDULES.includes(name)) return "";
  const n = Math.max(2, Math.min(60, Math.round(steps > 0 ? steps : 20)));
  const s = Math.max(0.5, Math.min(20, parseFloat(shiftText.match(/[0-9]+(\.[0-9]+)?/)?.[0] ?? "") || 3));
  const sh = (t: number) => (s * t) / (1 + (s - 1) * t);
  const min = sh(0.001);
  const half = Math.floor(n / 2);
  const rest = n - half;
  const bend = half - 0.025 * n;
  const at = (i: number): number => {
    const t = 1 - i / n;
    const r = i / (n - 1);
    switch (name) {
      case "linear": return t;
      case "simple": return sh(t);
      case "sgm_uniform": return sh(Math.pow(t, 0.75));
      case "karras": return (Math.pow(1 + (i / n) * (Math.pow(0.02, 1 / 7) - 1), 7) - 0.02) / 0.98;
      case "beta": return 0.25 * t + 0.375 * (1 - Math.cos(Math.PI * t));
      case "normal": return sh(1 + (min - 1) * r);
      case "beta57": return sh((Math.round(betaPpf(t, 0.5, 0.7) * 999) + 1) / 1000);
      case "beta_comfy": return sh((Math.round(betaPpf(t, 0.6, 0.6) * 999) + 1) / 1000);
      case "exponential": return Math.exp(Math.log(min) * r);
      case "kl_optimal": return Math.tan(r * Math.atan(min) + (1 - r) * Math.atan(1));
      default: {                                   // linear_quadratic: not shifted, as in ComfyUI
        if (i < half) return 1 - (i * 0.025) / half;
        const q = bend / (half * rest * rest);
        return 1 - (q * i * i + (0.025 / half - (2 * bend) / (rest * rest)) * i + q * half * half);
      }
    }
  };
  const out = [1];
  for (let i = 1; i < n; i++) {
    let v = Math.round(Math.max(0.0001, Math.min(0.9999, at(i))) * 1e4) / 1e4;
    if (v >= out[i - 1]) v = Math.round(Math.max(0.0001, out[i - 1] - 0.0001) * 1e4) / 1e4;
    out.push(v);
  }
  return [...out, 0].map((v) => String(Number(v.toFixed(4)))).join(",");
}

/** The noise at the start of each step and the 0 at the end, when the form says it; tela's own schedule is not known here. */
export function noiseOf(p: { knots?: unknown }): number[] {
  const k = String(p.knots ?? "").split(",").map((x) => x.trim()).filter(Boolean).map(Number);
  return k.length > 1 && k.every((x, i) => Number.isFinite(x) && x >= 0 && x <= 1 && (!i || x < k[i - 1])) ? k : [];
}
const r5 = (v: number) => Math.round(v * 1e5) / 1e5;
/** Steps a to b (from 1) as a stretch of noise; its ends lie between two steps, so neighbours never share one. */
export function spanOf(k: number[], a: number, b: number): { lo: number; hi: number } {
  const n = k.length - 1, from = Math.max(1, Math.min(a, b)), to = Math.min(n, Math.max(a, b));
  return { hi: from <= 1 ? 1 : r5((k[from - 2] + k[from - 1]) / 2), lo: to >= n ? 0 : r5((k[to - 1] + k[to]) / 2) };
}
/** Which steps (from 1) begin inside a stretch of noise. */
export const stepsIn = (k: number[], s: { lo: number; hi: number }): number[] => k.slice(0, -1).flatMap((x, i) => (x >= s.lo && x <= s.hi ? [i + 1] : []));
