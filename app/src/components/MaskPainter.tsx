import "./image.css";
import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n";

/**
 * Paint a black/white mask over an image at the image's own resolution.
 * White = repaint, black = keep. `mask`: one to go on from. Feather and grow are left to tela (:feather=, :grow=).
 */
export function MaskPainter({ src, mask, onSave, onClose }: { src: string; mask?: string; onSave: (pngDataUrl: string) => void; onClose: () => void }) {
  const t = useT();
  const imgRef = useRef<HTMLImageElement>(null);
  const maskRef = useRef<HTMLCanvasElement>(null);
  const [brush, setBrush] = useState(48);
  const [erase, setErase] = useState(false);
  const [ready, setReady] = useState(false);
  const drawing = useRef(false);
  const last = useRef<[number, number] | null>(null);

  useEffect(() => {
    const img = imgRef.current;
    if (!img) return;
    const init = () => {
      const c = maskRef.current!;
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      const g = c.getContext("2d")!;
      g.fillStyle = "#000";
      g.fillRect(0, 0, c.width, c.height);
      if (!mask) return setReady(true);
      const old = new Image();
      old.crossOrigin = "anonymous";
      old.onload = () => { g.drawImage(old, 0, 0, c.width, c.height); setReady(true); };
      old.onerror = () => setReady(true);
      old.src = mask;
    };
    if (img.complete && img.naturalWidth) init();
    else img.onload = init;
  }, [src, mask]);

  const toMask = (e: React.PointerEvent): [number, number] => {
    const c = maskRef.current!;
    const r = c.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * c.width, ((e.clientY - r.top) / r.height) * c.height];
  };

  const stroke = (to: [number, number]) => {
    const c = maskRef.current!;
    const g = c.getContext("2d")!;
    const scale = c.width / c.getBoundingClientRect().width;
    g.strokeStyle = g.fillStyle = erase ? "#000" : "#fff";
    g.lineWidth = brush * scale;
    g.lineCap = g.lineJoin = "round";
    const from = last.current ?? to;
    g.beginPath();
    g.moveTo(from[0], from[1]);
    g.lineTo(to[0], to[1]);
    g.stroke();
    last.current = to;
  };

  const fill = (color: string) => {
    const c = maskRef.current!;
    const g = c.getContext("2d")!;
    g.fillStyle = color;
    g.fillRect(0, 0, c.width, c.height);
  };

  const invert = () => {
    const c = maskRef.current!;
    const g = c.getContext("2d")!;
    const d = g.getImageData(0, 0, c.width, c.height);
    for (let i = 0; i < d.data.length; i += 4) {
      d.data[i] = d.data[i + 1] = d.data[i + 2] = 255 - d.data[i];
    }
    g.putImageData(d, 0, 0);
  };

  return (
    <div className="modal" onClick={onClose}>
      <div className="dialog wide" onClick={(e) => e.stopPropagation()}>
        <h3>{t("mask.title")}</h3>
        <div className="mask-stage">
          <img ref={imgRef} src={src} alt="" />
          <canvas
            ref={maskRef}
            className="mask-layer"
            onPointerDown={(e) => {
              drawing.current = true;
              last.current = null;
              (e.target as HTMLElement).setPointerCapture(e.pointerId);
              stroke(toMask(e));
            }}
            onPointerMove={(e) => drawing.current && stroke(toMask(e))}
            onPointerUp={() => {
              drawing.current = false;
              last.current = null;
            }}
          />
        </div>
        <div className="actions">
          <label className="check">{t("mask.brush")} <input type="range" min={4} max={240} value={brush} onChange={(e) => setBrush(Number(e.target.value))} /> {brush}px</label>
          <label className="check"><input type="checkbox" checked={erase} onChange={(e) => setErase(e.target.checked)} /> {t("mask.erase")}</label>
          <button className="ghost" onClick={invert}>{t("mask.invert")}</button>
          <button className="ghost" onClick={() => fill("#000")}>{t("mask.clear")}</button>
          <span className="grow" />
          <button onClick={onClose}>{t("act.cancel")}</button>
          <button className="primary" disabled={!ready} onClick={() => onSave(maskRef.current!.toDataURL("image/png"))}>{t("mask.use")}</button>
        </div>
      </div>
    </div>
  );
}
