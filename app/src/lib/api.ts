// Talks to the core service. In the desktop app the shell hands over {port, token};
// in a plain browser (vite dev without Tauri) they come from ?port=&token= in the URL.
import { invoke } from "@tauri-apps/api/core";

export interface CoreInfo {
  port: number;
  token: string;
}

export interface LoraSpec {
  name: string;
  strength: number;
  mode: "fold" | "branch" | "auto";
  enabled: boolean;
}

export interface RefSpec {
  path: string;
  size: string;
  windows: string;
  prompt_only: boolean;
}

export interface AudioSpec {
  mode: "auto" | "generate" | "none" | "forced" | "file";
  path: string;
  start: number | null;
  end: number | null;
}

export interface MaskSpec {
  path: string;
  invert: boolean;
  grow: number;
  feather: number;
}

export interface LatentSpec {
  mode: "off" | "split" | "refine" | "same";
  model: string;
  ratio: number;
  s2: number;
  denoise: number;
  steps: number;
  sampler: string;
}

export interface UpscaleSpec {
  name: string;
  scale: number;
  quant: string;
}

export type GenKind = "video" | "image";
export type GenMode = "t2v" | "i2v" | "fl2v" | "ref" | "canvas";
export type Scheduler = "custom" | "simple" | "beta57" | "beta";

export interface GenParams {
  kind: GenKind;
  mode: GenMode;
  prompt: string;
  negative: string;
  checkpoint: string;
  loras: LoraSpec[];
  text_encoder: string;
  first_frame: string;
  last_frame: string;
  refs: RefSpec[];
  audio: AudioSpec;
  canvas: string;
  mask: MaskSpec;
  denoise: number;
  facefix: boolean;
  sampler: string;
  scheduler: Scheduler;
  steps: number;
  knots: string;
  cfg: number;
  shift: string;
  width: number;
  height: number;
  seconds: number;
  seed: number;
  latent: LatentSpec;
  upscale: UpscaleSpec;
  dit_quant: string;
  attn_quant: string;
  spark: "auto" | "on" | "off";
  step_cache: string;
  vram_budget: string;
  extra: string;
}

/** @deprecated M1 name */
export type VideoParams = GenParams;

export interface Job {
  id: string;
  kind: string;
  title: string;
  params: GenParams;
  command: string[];
  output: string;
  parent: string;
  preview: string;
  preview_n: number;
  preview_steps: { step: string; n: number }[];
  preview_info: string;
  meta?: { after?: { shot: string; take: string }; part?: string; project?: string; shot?: string; stage?: string; result?: unknown; brief?: boolean; motion_of?: { shot: string; kind: string }; set?: string; walk?: unknown; /** of a set: the user's own pictures, the sides that are made into photographs, the sides that are taken large */ shoot?: boolean; real?: string[]; sides?: string[]; keyframe_of?: { shot: string; route: string; at: number }; model?: string; character?: { id: string; view: string } };
  status: "queued" | "running" | "done" | "failed" | "canceled";
  progress: number;
  stage: string;
  step: string;
  part?: string;                 // "2/3": which part of a clip made in parts
  error: string;
  created: number;
  started: number;
  finished: number;
  log: string[];
  can_retry?: boolean;
}

export interface ShutdownState { armed: boolean; delay: number; due: number; error: string }
export interface QueueState { paused: boolean; order: string[]; ids?: string[]; expect?: Record<string, number>; shutdown: ShutdownState; left?: LeftJob[] }
/** What the last run of the program did not finish. */
export interface LeftJob { id: string; title: string; kind: string; count: number; time: number }

export interface HistoryItem {
  id: string;
  title: string;
  params: GenParams & { upscale_of?: string };
  output: string;
  parent?: string;
  created: number;
  seconds: number;
}

export interface ModelFile {
  family?: string;
  role?: string;             // of a main model: video | image | remake
  name: string;
  path: string;
  root: string;
  size: number;
}

export type ModelIndex = Record<"checkpoint" | "lora" | "text_encoder" | "vae" | "latent_upscaler" | "upscaler" | "pixel_upscaler" | "refmod" | "dial", ModelFile[]>;

export interface FileInfo {
  path: string;
  kind: "image" | "video" | "audio" | "other";
  exists: boolean;
  width?: number;
  height?: number;
  frames?: number;
  duration?: number;
  has_audio?: boolean;
}

export interface Recipe {
  name: string;
  source: "forgehub" | "webui";
  params: Partial<GenParams>;
}

export interface Voice { id: string; name: string; language?: string; desc?: string }
export interface VoiceEngine { id: string; name: string; ready: boolean }
export type Space = "create" | "image" | "sound" | "film" | "up" | "take" | "sheet" | "floor";

export interface LlmService { id: string; name: string; base: string; key: string; model: string }
export interface SkillRef { path: string; files: string[]; on: boolean }
export interface LlmScene { on: boolean; service: string; model: string; mode: "add" | "replace"; skills: SkillRef[] }
export interface SkillInfo {
  path: string; kind: "file" | "skill" | "shelf" | "none"; name: string; about: string; chars?: number;
  files?: { file: string; chars: number; first: boolean }[];
  skills?: { path: string; name: string; about: string; chars: number }[];
}
export interface Need { ok: boolean; items: { id: string; ok: boolean }[] }
export interface Settings {
  setup_done: boolean;
  tela_exe: string;
  model_roots: string[];
  ffmpeg: string;
  output_dir: string;
  projects_dir: string;
  language: string;
  vram_budget_gb: number;       // 0 = automatic, like the next one
  ram_budget_gb: number;
  spill_dir: string;
  ace_exe: string;
  voice_exe: string;
  blender: string;
  audio_python: string;
  vocal_model: string;
  whisper_model: string;
  gpu_device: number;
  gpu_limit: number;
  text_quant: string;
  video_codec: string;
  video_preset: string;
  notify_sound: boolean;
  notify_desktop: boolean;
  llm_services: LlmService[];
  llm_default: string;
  llm_scenes: Record<string, LlmScene>;
  llm_auto_analyze: boolean;
  llm_free_gpu: boolean;
  download_source: string;
  update_check: boolean;
  theme: string;
  mcp_enabled: boolean;
  mcp_port: number;
  mcp_lan: boolean;
  mcp_ask: boolean;
  assistant_manner: string;
}

/** A render another program wants, waiting for the user. */
export interface AskItem { id: string; tool: string; args: Record<string, unknown> }

interface Place { path: string; found: boolean; free_gb: number }
export interface SettingsStatus {
  version: string;
  data_dir: string;
  ffmpeg: { path: string; version: string };
  roots: (Place & { files: number; size_gb: number })[];
  sound: Record<string, boolean>;
  sound_auto: Record<string, string>;
  own: { tela: string; models: string };
  output: Place;
  projects: Place & { own: string };
  spill: Place;
  vram_tiers: Partial<{ low: number; mid: number; high: number }>;
}

export interface SystemInfo {
  tela_version: string;
  tela_found: boolean;
  gpus: { name: string; mem_used: number; mem_total: number; util: number; temp: number; power: number }[];
  host: { cpu: number; ram_used: number; ram_total: number };
  gpu_holder: string | null;
}

/** Another program, or the assistant, wants a shot staged: the window does it, see create/direct.ts. */
export interface StageAsk { type: "stage"; id: string; project: string; shot: string; wish: string; layout: string; film: boolean }
export type CoreEvent = StageAsk | { type: "job"; job: Job; line?: string } | { type: "project"; id: string; what: string } | { type: "models" } | { type: "assistant"; id: string } | { type: "asks"; items: AskItem[] }
  | ({ type: "queue"; ids: string[] } & Pick<QueueState, "paused" | "order" | "expect">) | ({ type: "shutdown" } & ShutdownState) | { type: "left"; left: LeftJob[] };

export const DEFAULT_PARAMS: GenParams = {
  kind: "video",
  mode: "t2v",
  prompt: "",
  negative: "",
  checkpoint: "",
  loras: [],
  text_encoder: "",
  first_frame: "",
  last_frame: "",
  refs: [],
  audio: { mode: "auto", path: "", start: null, end: null },
  canvas: "",
  mask: { path: "", invert: false, grow: 0, feather: 0 },
  denoise: 1,
  facefix: false,
  sampler: "lcm",
  scheduler: "custom",
  steps: 0,
  knots: "",
  cfg: 1,
  shift: "",
  width: 320,
  height: 576,
  seconds: 2,
  seed: -1,
  latent: { mode: "off", model: "", ratio: 0.5, s2: 2, denoise: 0.45, steps: 0, sampler: "" },
  upscale: { name: "off", scale: 2, quant: "auto" },
  dit_quant: "int8",
  attn_quant: "int8",
  spark: "auto",
  step_cache: "off",
  vram_budget: "auto",
  extra: "",
};

/** Fill anything missing (older history records, partial recipes) from the defaults. */
export function normalizeParams(p: Partial<GenParams>): GenParams {
  const d = DEFAULT_PARAMS;
  return {
    ...d,
    ...p,
    audio: { ...d.audio, ...(p.audio ?? {}) },
    mask: { ...d.mask, ...(p.mask ?? {}) },
    latent: { ...d.latent, ...(p.latent ?? {}) },
    upscale: { ...d.upscale, ...(p.upscale ?? {}) },
    loras: (p.loras ?? d.loras).map((l) => ({ ...l })),
    refs: (p.refs ?? d.refs).map((r) => ({ ...r })),
  };
}

const isTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function getCoreInfo(): Promise<CoreInfo> {
  if (isTauri()) return invoke<CoreInfo>("core_info");
  const q = new URLSearchParams(window.location.search);
  const port = Number(q.get("port"));
  const token = q.get("token") ?? "";
  if (!port || !token) throw new Error("open with ?port=<core port>&token=<token> outside the desktop app");
  return { port, token };
}

/** A refused request; `detail` is the core's own answer when it is more than a text. */
export class ApiError extends Error {
  constructor(message: string, public status: number, public detail: unknown) {
    super(message);
  }
}

export class Core {
  constructor(private info: CoreInfo) {}

  get base() {
    return `http://127.0.0.1:${this.info.port}`;
  }

  async req<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(this.base + path, {
      method,
      headers: { "X-Forgehub-Token": this.info.token, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) {
      let detail = `${r.status}`;
      let raw: unknown = null;
      try {
        const j = await r.json();
        raw = j.detail;
        detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
      } catch {
        /* keep the status */
      }
      throw new ApiError(detail, r.status, raw);
    }
    return r.json() as Promise<T>;
  }

  async upload<T>(path: string, body: Blob): Promise<T> {
    const r = await fetch(this.base + path, { method: "POST", headers: { "X-Forgehub-Token": this.info.token }, body });
    if (!r.ok) throw new ApiError((await r.json().catch(() => null))?.detail ?? `${r.status}`, r.status, null);
    return r.json() as Promise<T>;
  }

  /** A small still of a picture. */
  manualImage(name: string) { return `${this.base}/api/manual-image/${encodeURIComponent(name)}?token=${encodeURIComponent(this.info.token)}`; }
  stepUrl(job: string, step: number, i: number) { return `${this.base}/api/jobs/${job}/preview/${step}/${i}?token=${encodeURIComponent(this.info.token)}`; }
  thumbUrl(path: string) { return `${this.mediaUrl(path)}&thumb=1`; }
  mediaUrl(path: string) {
    return mediaUrl(this.base, this.info.token, path);
  }

  events(onEvent: (e: CoreEvent) => void, onState: (open: boolean) => void): () => void {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const open = () => {
      ws = new WebSocket(`ws://127.0.0.1:${this.info.port}/api/events?token=${encodeURIComponent(this.info.token)}`);
      ws.onopen = () => onState(true);
      ws.onmessage = (m) => onEvent(JSON.parse(m.data));
      ws.onclose = () => {
        onState(false);
        if (!closed) retry = setTimeout(open, 1000);
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }
}

export function mediaUrl(base: string, token: string, path: string) {
  return `${base}/media?path=${encodeURIComponent(path)}&token=${encodeURIComponent(token)}`;
}

/** Merge a recipe into the current parameters; prompt, inputs and seed stay as they are. */
export function applyRecipe(current: GenParams, recipe: Partial<GenParams>): GenParams {
  const { prompt: _p, negative: _n, seed: _s, first_frame: _f, last_frame: _l, refs: _r, canvas: _c, mask: _m, ...rest } = recipe;
  return normalizeParams({ ...current, ...rest, loras: rest.loras ?? current.loras });
}

/** tela renders 17k+5 frames at 24 fps. */
export function framesFor(seconds: number): number {
  const n = Math.max(5, Math.round(seconds * 24) + 1);
  return 17 * Math.ceil((n - 5) / 17) + 5;
}

export function round32(v: number): number {
  return Math.max(32, Math.round(v / 32) * 32);
}

/** ComfyUI-style size tiers: megapixels at an aspect ratio, sides snapped to 32. */
export function sizeFor(aspect: [number, number], mp: number): [number, number] {
  const scale = Math.sqrt((mp * 1024 * 1024) / (aspect[0] * aspect[1]));
  return [round32(aspect[0] * scale), round32(aspect[1] * scale)];
}

export function stage1Size(p: GenParams): [number, number] {
  if ((p.latent.mode === "split" || p.latent.mode === "refine") && p.latent.ratio > 0 && p.latent.ratio < 1) {
    return [round32(p.width * p.latent.ratio), round32(p.height * p.latent.ratio)];
  }
  return [p.width, p.height];
}

export function isImagePath(path: string) {
  return /\.(png|jpe?g|webp)$/i.test(path);
}

export function refTag(refs: RefSpec[], index: number): string {
  const kind = (p: string) => (isImagePath(p) ? "Picture" : /\.(wav|mp3|flac|m4a|ogg)$/i.test(p) ? "Audio" : "Video");
  const k = kind(refs[index].path);
  const n = refs.slice(0, index + 1).filter((r) => kind(r.path) === k).length;
  return `<${k} ${n}>`;
}
