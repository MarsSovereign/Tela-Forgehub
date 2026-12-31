"""RIFE 4.26 on ONNX Runtime with DirectML: any DirectX 12 card, no torch, no CUDA. Used by rife_interp.py and seam_bridge.py.

weights/rife426.onnx is hzwer's Practical-RIFE 4.26 (MIT), 16-bit. It takes and gives limited-range YUV planes, so the colours
are converted on the card as well.
"""
import json
import os
import queue
import subprocess
import sys
import threading
from fractions import Fraction

import numpy as np
import onnxruntime as ort

MODEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "weights", "rife426.onnx")
# limited-range YUV <-> RGB, per matrix: Rv Gu Gv Bu, Kr Kb
MATRIX = {"bt709": (1.793, .213, .533, 2.112, .2126, .0722), "bt601": (1.596, .392, .813, 2.017, .299, .114)}


def stop(why: str):
    sys.exit(f"error: {why}")                    # the queue shows the line with "error"


class Rife:
    def __init__(self, w: int, h: int, matrix: str):
        self.w, self.h = w, h
        self.pw, self.ph = -w % 64, -h % 64
        o = ort.SessionOptions()
        o.log_severity_level, o.enable_mem_pattern = 3, False
        for name, v in (("h", h + self.ph), ("w", w + self.pw), ("h2", (h + self.ph) // 2), ("w2", (w + self.pw) // 2)):
            o.add_free_dimension_override_by_name(name, v)
        self.s = ort.InferenceSession(MODEL, o, providers=[("DmlExecutionProvider", {"performance_preference": "high_performance"}), "CPUExecutionProvider"])
        if "DmlExecutionProvider" not in self.s.get_providers():
            print("DirectML 不可用，改用 CPU，会很慢", flush=True)
        self.k = np.array(MATRIX[matrix], np.float32)

    def planes(self, f: np.ndarray):
        """A yuv420p frame as the two inputs of the model, its edges repeated up to a multiple of 64."""
        n, w, h = self.w * self.h, self.w, self.h
        y, uv = f[:n].reshape(1, 1, h, w), f[n:].reshape(1, 2, h // 2, w // 2)
        if self.pw or self.ph:
            y = np.pad(y, ((0, 0), (0, 0), (0, self.ph), (0, self.pw)), mode="edge")
            uv = np.pad(uv, ((0, 0), (0, 0), (0, self.ph // 2), (0, self.pw // 2)), mode="edge")
        return y, uv

    def between(self, a, b, t: float) -> bytes:
        """The frame at time t (0..1) between two frames given as planes()."""
        y, uv = self.s.run(None, {"ya": a[0], "uva": a[1], "yb": b[0], "uvb": b[1], "t": np.array([t], np.float32), "k": self.k})
        return y[0, 0, :self.h, :self.w].tobytes() + uv[0, :, :self.h // 2, :self.w // 2].tobytes()


class Clip:
    """What has to be known of the source; the size is the one ffmpeg hands out, so a phone clip lying on its side is turned."""

    def __init__(self, ffmpeg: str, src: str):
        self.ffmpeg, self.src = ffmpeg, src
        here, ext = os.path.dirname(ffmpeg), os.path.splitext(ffmpeg)[1]
        beside = os.path.join(here, "ffprobe" + ext)
        d = json.loads(subprocess.run([beside if here and os.path.isfile(beside) else "ffprobe", "-v", "error", "-count_packets", "-show_entries",
                                       "stream=index,codec_type,codec_name,width,height,nb_read_packets,r_frame_rate,avg_frame_rate,color_space,color_primaries,color_transfer,color_range"
                                       ":stream_side_data=rotation:stream_disposition=attached_pic", "-of", "json", src],
                                      capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout)["streams"]
        v = next((s for s in d if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
        if v is None:
            stop("补帧需要视频")
        self.audio = next((s["codec_name"] for s in d if s.get("codec_type") == "audio"), "")
        self.w, self.h, self.total = int(v["width"]), int(v["height"]), int(v.get("nb_read_packets") or 0)
        turn = next((x["rotation"] for x in v.get("side_data_list") or [] if "rotation" in x), 0)
        if int(turn) % 180:
            self.w, self.h = self.h, self.w
        rate = lambda k: Fraction(v[k]) if v.get(k) and not v[k].startswith("0/") and not v[k].endswith("/0") else Fraction(0)
        r, avg = rate("r_frame_rate"), rate("avg_frame_rate")
        self.uneven = bool(r and avg) and abs(r / avg - 1) > .01                    # a varying rate, as phones record it
        self.fps = (Fraction(round(avg)) if self.uneven else r or avg) or Fraction(24)
        self.matrix = "bt709" if "709" in str(v.get("color_space") or "") else "bt601"
        known = lambda *ks: [(k, flag, v[k]) for k, flag in ks if v.get(k) and v[k] != "unknown"]
        self.tags = [x for _, flag, val in known(("color_space", "-colorspace"), ("color_primaries", "-color_primaries"), ("color_transfer", "-color_trc"), ("color_range", "-color_range")) for x in (flag, val)]
        self.x264 = ":".join(f"{flag}={val}" for _, flag, val in known(("color_primaries", "colorprim"), ("color_transfer", "transfer"), ("color_space", "colormatrix")))
        # yuv420p has half the lines and columns for colour: an odd edge is cut
        self.cut = (self.w % 2 or self.h % 2)
        self.w, self.h = self.w // 2 * 2, self.h // 2 * 2

    def frames(self):
        """The frames as raw yuv420p, read ahead in a thread."""
        vf = [f"fps={self.fps}"] if self.uneven else []
        vf += [f"crop={self.w}:{self.h}:0:0"] if self.cut else []
        p = subprocess.Popen([self.ffmpeg, "-v", "error", "-i", self.src, "-map", "0:V:0", *(["-vf", ",".join(vf)] if vf else ["-fps_mode", "passthrough"]), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"], stdout=subprocess.PIPE)
        q: queue.Queue = queue.Queue(8)
        size = self.w * self.h * 3 // 2

        def read():
            while len(buf := p.stdout.read(size)) == size:
                q.put(np.frombuffer(buf, np.uint8))
            q.put(None)
        threading.Thread(target=read, daemon=True).start()
        while (f := q.get()) is not None:
            yield f
        if p.wait():
            stop("读取视频失败")


class Writer:
    """x264 with the source's colour tags and sound, fed from a thread: drawing never waits for the encoder to take a frame."""

    def __init__(self, c: Clip, dst: str, fps: Fraction, crf: int):
        # the raw input carries the tags too: ffmpeg converts the colours of an untagged one
        cmd = [c.ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{c.w}x{c.h}", "-r", str(fps), *c.tags, "-i", "-"]
        if c.audio:
            keep = c.audio in ("aac", "mp3", "ac3", "eac3", "opus", "alac") or not dst.lower().endswith(".mp4")
            cmd += ["-i", c.src, "-map", "0:v", "-map", "1:a", *(["-c:a", "copy"] if keep else ["-c:a", "aac", "-b:a", "256k"])]
        cmd += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", *c.tags]
        if c.x264:                              # with a rawvideo input ffmpeg drops primaries/transfer unless x264 writes them itself
            cmd += ["-x264-params", c.x264]
        self.p = subprocess.Popen([*cmd, dst], stdin=subprocess.PIPE)
        self.q: queue.Queue = queue.Queue(16)
        self.broken = False
        self.t = threading.Thread(target=self._feed, daemon=True)
        self.t.start()

    def _feed(self):
        while (b := self.q.get()) is not None:
            if not self.broken:
                try:
                    self.p.stdin.write(b)
                except OSError:
                    self.broken = True

    def write(self, b) -> None:
        if self.broken:
            stop(f"编码失败：{self.p.wait()}")
        self.q.put(b)

    def close(self) -> None:
        self.q.put(None)
        self.t.join()
        try:
            self.p.stdin.close()
        except OSError:
            pass
        if self.p.wait():
            stop(f"编码失败：{self.p.returncode}")
