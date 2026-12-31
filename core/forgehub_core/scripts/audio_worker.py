"""Sound work done by VoiceStudio's python, or another the user chose (torch, faster-whisper, librosa, demucs): run as a program.

  separate   song -> vocals.wav + the rest       (Demucs; with --model: audio-separator and that ONNX file)
  listen     speech or singing -> words with times (faster-whisper)
  measure    loudness curve, beats and tempo     (librosa)

Prints one JSON object as its last line. Ported from the author's MV nodes (mv_plan.py).
"""
import argparse
import json
import os
import sys


def demucs(a):
    if a.cache:
        os.environ["HF_HUB_CACHE"] = a.cache               # before anything reads it
    import librosa
    import numpy as np
    import soundfile as sf
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    model = get_model("htdemucs")
    pcm, sr = librosa.load(a.src, sr=model.samplerate, mono=False)
    wav = torch.from_numpy(np.atleast_2d(pcm)).float()
    wav = wav.repeat(2, 1) if wav.shape[0] == 1 else wav[:2]
    mean, std = wav.mean(), wav.std() + 1e-8
    with torch.no_grad():
        made = apply_model(model, ((wav - mean) / std)[None], device="cuda" if torch.cuda.is_available() else "cpu")[0] * std + mean
    voice = made[model.sources.index("vocals")]
    sf.write(a.vocals, voice.numpy().T, sr)
    if a.rest:
        sf.write(a.rest, (wav - voice).numpy().T, sr)
    return {"vocals": a.vocals, "rest": a.rest}


def separate(a):
    if not a.model:
        return demucs(a)
    from audio_separator.separator import Separator
    folder = os.path.dirname(os.path.abspath(a.vocals))
    sep = Separator(output_dir=folder, model_file_dir=os.path.dirname(os.path.abspath(a.model)), output_format="WAV", log_level=30)
    sep.load_model(os.path.basename(a.model))
    made = [p if os.path.isabs(p) else os.path.join(folder, p) for p in sep.separate(a.src)]
    voice = next((p for p in made if "(vocals)" in os.path.basename(p).lower()), None)
    if voice is None:
        raise SystemExit(f"this model makes no vocal track: {[os.path.basename(p) for p in made]}")
    rest = next((p for p in made if p != voice), None)
    os.replace(voice, a.vocals)
    if rest and a.rest:
        os.replace(rest, a.rest)
    for p in made:
        if os.path.exists(p):
            os.unlink(p)
    return {"vocals": a.vocals, "rest": a.rest if rest else ""}


def listen(a):
    import librosa
    from faster_whisper import WhisperModel
    pcm, _ = librosa.load(a.src, sr=16000, mono=True)
    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=max(4, (os.cpu_count() or 8) // 2))
    # no lyrics as initial_prompt: Whisper takes prompted lines as already heard and skips them
    parts, info = model.transcribe(pcm, language=a.lang or None, word_timestamps=True, vad_filter=a.speech, condition_on_previous_text=False)
    total, lines, words = max(len(pcm) / 16000, 0.1), [], []
    for s in parts:
        lines.append({"text": s.text.strip(), "start": round(s.start, 3), "end": round(s.end, 3)})
        words += [{"word": w.word, "start": round(w.start, 3), "end": round(w.end, 3)} for w in s.words or []]
        print(f"progress {min(1.0, s.end / total):.3f}", flush=True)
    return {"language": info.language, "lines": lines, "words": words}


def align(a):
    """Known words -> when each is sung or said. Whisper is not asked what it hears but where these lines are, 30 s at a time."""
    import librosa
    from faster_whisper import WhisperModel
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.tokenizer import Tokenizer
    with open(a.text, encoding="utf-8") as f:
        lines = [x.strip() for x in f if x.strip()]
    pcm, _ = librosa.load(a.src, sr=16000, mono=True)
    model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=max(4, (os.cpu_count() or 8) // 2))
    sound, wide = model.feature_extractor(pcm), 3000             # 10 ms a frame
    total = min(sound.shape[-1], len(pcm) // 160)
    tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=a.lang or "en")
    gap = "，" if a.lang in ("zh", "ja", "yue") else ", "

    def place(some, heard, frames, at):
        """[(sureness, [word])] of each line."""
        text, out = tok.encode(" " + gap.join(some) if gap != "，" else gap.join(some)), []
        found = model.find_alignment(tok, [text], heard, frames)[0]
        k, seen = 0, ""
        for i, line in enumerate(some):
            want, words = len("".join(line.split())), []
            seen = ""
            while k < len(found) and len(seen) < want:
                w = found[k]
                k += 1
                bare = "".join(w["word"].split())
                if not seen and not bare.strip("，,"):
                    continue                                      # between two lines
                seen += bare
                if bare:
                    words.append({"word": w["word"], "start": round(at + float(w["start"]), 3), "end": round(at + float(w["end"]), 3), "p": float(w["probability"])})
            if words:                                             # the first word takes the silence before it
                words[0]["start"] = max(words[0]["start"], round(words[0]["end"] - 0.6, 3))
            real = [w["p"] for w in words if any(c.isalnum() for c in w["word"])]
            out.append((sum(real) / len(real) if real else 0.0, words))
        return out

    done, pos, words, sure = 0, 0, [], []
    while done < len(lines) and pos < total - 20:
        last = pos + wide >= total
        frames, at = min(wide, total - pos), pos / 100
        heard = model.encode(pad_or_trim(sound[:, pos:pos + wide]))
        some = lines[done:done + 14]
        while len(some) > 1 and len(tok.encode(gap.join(some))) > 200:
            some.pop()
        got = place(some, heard, frames, at)
        while got and not (last and done + len(some) == len(lines)) and (got[-1][0] < 0.3 or not got[-1][1] or got[-1][1][-1]["end"] > at + frames / 100 - 0.1):
            some.pop()                                            # not in this window, or not all of it
            got = place(some, heard, frames, at) if some else []
        if not got:
            pos += wide // 2
        else:
            for p, x in got:
                sure.append(round(p, 3))
                words += x if p >= 0.3 else []
            done += len(got)
            pos = max(pos + 100, round(got[-1][1][-1]["end"] * 100) - 10) if got[-1][1] else pos + wide // 2
        print(f"progress {min(1.0, done / len(lines)):.3f}", flush=True)
    return {"language": a.lang, "sure": sure + [0.0] * (len(lines) - len(sure)), "words": [{k: v for k, v in w.items() if k != "p"} for w in words], "lines": []}


def measure(a):
    import librosa
    import numpy as np
    pcm, sr = librosa.load(a.src, sr=22050, mono=True)
    hop = 441                                                # 20 ms
    rms = librosa.feature.rms(y=pcm, frame_length=882, hop_length=hop)[0]
    tempo, beats = librosa.beat.beat_track(y=pcm, sr=sr, units="time")
    return {"seconds": round(len(pcm) / sr, 3), "hop": hop / sr, "rms": [round(float(v), 4) for v in rms], "bpm": round(float(np.atleast_1d(tempo)[0]), 1),
            "beats": [round(float(b), 3) for b in beats]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=("separate", "listen", "align", "measure"))
    for k in ("--src", "--model", "--vocals", "--rest", "--lang", "--out", "--cache", "--text"):
        p.add_argument(k, default="")
    p.add_argument("--speech", action="store_true")
    a = p.parse_args()
    made = {"separate": separate, "listen": listen, "align": align, "measure": measure}[a.task](a)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(made, f, ensure_ascii=False)
    print(json.dumps({"ok": True}), flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
