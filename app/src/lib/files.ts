// Native file dialogs in the desktop app; a plain path prompt in a browser (dev only).
import { open, save } from "@tauri-apps/plugin-dialog";
import { openUrl, revealItemInDir } from "@tauri-apps/plugin-opener";

export type PickKind = "image" | "video" | "audio" | "media" | "zip" | "text" | "model";

const MORE = { image: ["bmp", "tif", "tiff", "avif", "heic", "jfif"], video: ["m4v", "avi", "wmv", "flv", "ts", "mts", "mpg", "mpeg", "3gp", "gif"], audio: ["aac", "opus", "wma", "aiff", "amr"] };      // turned into the ones above on their way in
const FILTERS: Record<PickKind, { name: string; extensions: string[] }[]> = {
  image: [{ name: "Image", extensions: ["png", "jpg", "jpeg", "webp", ...MORE.image] }],
  video: [{ name: "Video", extensions: ["mp4", "mov", "mkv", "webm", ...MORE.video] }],
  audio: [{ name: "Audio", extensions: ["wav", "mp3", "flac", "m4a", "ogg", ...MORE.audio] }],
  text: [{ name: "Skill", extensions: ["md", "markdown", "txt"] }],
  model: [{ name: "3D", extensions: ["blend", "glb", "gltf", "fbx", "obj"] }],
  zip: [{ name: "Zip", extensions: ["zip"] }],
  media: [{ name: "Media", extensions: ["png", "jpg", "jpeg", "webp", "mp4", "mov", "mkv", "webm", "wav", "mp3", "flac", "m4a", "ogg", ...MORE.image, ...MORE.video, ...MORE.audio] }],
};

const isTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function pickFiles(kind: PickKind, multiple = false): Promise<string[]> {
  if (!isTauri()) {
    const p = window.prompt("path");
    return p ? [p.trim().replace(/^"|"$/g, "")] : [];
  }
  const r = await open({ multiple, directory: false, filters: FILTERS[kind] });
  if (!r) return [];
  return Array.isArray(r) ? r : [r];
}

async function pickOne(directory: boolean): Promise<string> {
  if (!isTauri()) return window.prompt("path")?.trim() ?? "";
  const r = await open({ multiple: false, directory, filters: directory ? undefined : [{ name: "Program", extensions: ["exe"] }] });
  return typeof r === "string" ? r : "";
}
export const pickFolder = () => pickOne(true);
export const pickProgram = () => pickOne(false);

export async function pickSavePath(suggested: string): Promise<string | null> {
  if (!isTauri()) return window.prompt("save to", suggested);
  const ext = suggested.split(".").pop() ?? "";
  return save({ defaultPath: suggested, filters: ext ? [{ name: ext.toUpperCase(), extensions: [ext] }] : [] });
}

/** A web page, in the user's own browser. */
export async function openSite(url: string) {
  if (isTauri()) await openUrl(url); else window.open(url, "_blank", "noopener");
}

export async function reveal(path: string) {
  if (isTauri()) await revealItemInDir(path);
}

export const DRAG_MIME = "application/x-forgehub-path";
