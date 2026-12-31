/** Script files (text, Word): dropped on any text field, or opened with a button. */
import type { Core } from "./api";

const TEXT = /\.(txt|md|markdown|docx|fountain|srt|lrc)$/i;

export const readTextFile = async (core: Core, f: File) => (await core.upload<{ text: string }>(`/api/text-file?name=${encodeURIComponent(f.name)}`, f)).text;

export function openTextFile(core: Core): Promise<string> {
  return new Promise((done, fail) => {
    const i = document.createElement("input");
    i.type = "file";
    i.accept = ".txt,.md,.docx,.fountain,.srt,.lrc";
    i.onchange = () => { const f = i.files?.[0]; if (f) readTextFile(core, f).then(done, fail); };
    i.click();
  });
}

/** Puts text where the caret is, as if it was typed: React hears of it. */
function type(el: HTMLTextAreaElement, text: string) {
  const a = el.selectionStart ?? el.value.length, b = el.selectionEnd ?? a;
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(el, el.value.slice(0, a) + text + el.value.slice(b));
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.focus();
}

/** For the whole window. A file dropped where nothing takes it would otherwise open in the window, in place of the program. */
export function catchDrops(core: Core, fail: (e: unknown) => void) {
  const files = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
  const over = (e: DragEvent) => {
    if (!files(e) || e.defaultPrevented) return;
    e.preventDefault();
    e.dataTransfer!.dropEffect = e.target instanceof HTMLTextAreaElement ? "copy" : "none";
  };
  const text = (e: DragEvent) => {
    const el = e.target, f = e.dataTransfer?.files[0];
    if (!(el instanceof HTMLTextAreaElement) || el.disabled || el.readOnly || !f || !TEXT.test(f.name)) return;
    e.preventDefault();
    e.stopPropagation();
    void readTextFile(core, f).then((s) => type(el, s)).catch(fail);
  };
  const rest = (e: DragEvent) => { if (files(e)) e.preventDefault(); };
  window.addEventListener("dragover", over);
  window.addEventListener("drop", text, true);
  window.addEventListener("drop", rest);
  return () => { window.removeEventListener("dragover", over); window.removeEventListener("drop", text, true); window.removeEventListener("drop", rest); };
}
