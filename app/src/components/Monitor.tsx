import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n";
import { isImagePath } from "../lib/api";

const FPS = 24;

/** Media URLs look like http://…/media?path=<file>&token=…; judge by the file. */
function isImageUrl(url: string) {
  try {
    return isImagePath(new URL(url).searchParams.get("path") ?? url);
  } catch {
    return isImagePath(url);
  }
}

export function Monitor({ src, compare, preview, caption, onCompareOff }: {
  src: string | null;
  compare?: string | null;      // B side for A/B
  preview?: string | null;      // live preview picture while rendering
  caption: string;
  onCompareOff?: () => void;
}) {
  const t = useT();
  const ref = useRef<HTMLVideoElement>(null);
  const refB = useRef<HTMLVideoElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [loop, setLoop] = useState(true);
  const [time, setTime] = useState(0);

  const step = (frames: number) => {
    for (const v of [ref.current, refB.current]) {
      if (!v) continue;
      v.pause();
      v.currentTime = Math.max(0, Math.min(v.duration || 0, v.currentTime + frames / FPS));
    }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const v = ref.current;
      if (!v) return;
      if (e.code === "Space") {
        e.preventDefault();
        if (v.paused) v.play();
        else v.pause();
      } else if (e.code === "ArrowLeft") step(-1);
      else if (e.code === "ArrowRight") step(1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // B follows A: same play state, pulled back when it drifts more than a frame.
  const syncB = () => {
    const a = ref.current, b = refB.current;
    if (!a || !b) return;
    if (Math.abs(b.currentTime - a.currentTime) > 1 / FPS) b.currentTime = a.currentTime;
    if (a.paused !== b.paused) {
      if (a.paused) b.pause();
      else b.play().catch(() => {});
    }
  };

  const view = (s: string, r: React.RefObject<HTMLVideoElement | null>, main: boolean) =>
    isImageUrl(s) ? (
      <img key={s} src={s} alt="" />
    ) : (
      <video
        ref={r} key={s} src={s} controls={main} autoPlay loop={loop} muted={!main}
        onTimeUpdate={main ? (e) => { setTime(e.currentTarget.currentTime); syncB(); } : undefined}
        onPlay={main ? syncB : undefined} onPause={main ? syncB : undefined} onSeeked={main ? syncB : undefined}
      />
    );

  return (
    <div className="monitor" ref={boxRef}>
      <div className={`screen ${compare && !preview ? "ab" : ""}`}>
        {preview ? (
          <div className="side live">
            <img src={preview} alt="" />
            <span className="badge">{t("monitor.preview")}</span>
          </div>
        ) : src ? (
          <>
            <div className="side">{view(src, ref, true)}{compare && <span className="badge">A</span>}</div>
            {compare && <div className="side">{view(compare, refB, false)}<span className="badge">B</span></div>}
          </>
        ) : (
          <div className="empty">{t("monitor.empty")}</div>
        )}
      </div>
      <div className="transport">
        <button className="ghost" title={t("monitor.prevFrame")} onClick={() => step(-1)}>◀|</button>
        <button className="ghost" title={t("monitor.nextFrame")} onClick={() => step(1)}>|▶</button>
        <span className="tc">{formatTc(time)}</span>
        <label className="check">
          <input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} /> {t("monitor.loop")}
        </label>
        {compare && <button className="ghost" onClick={onCompareOff}>{t("act.compareOff")}</button>}
        <span className="caption" title={caption}>{caption}</span>
        <button className="ghost" title={t("monitor.fullscreen")} onClick={() => boxRef.current?.requestFullscreen()}>⛶</button>
      </div>
    </div>
  );
}

/** The frame shown at a time of a video: a frame lasts until the next one starts. */
export const frameAt = (sec: number) => Math.floor(sec * FPS + 0.01);

export function formatTc(sec: number) {
  const f = frameAt(sec);
  const s = Math.floor(f / FPS);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(Math.floor(s / 60))}:${pad(s % 60)}:${pad(f % FPS)}`;
}
