#!/usr/bin/env python3
"""Highlight clipper: VOD -> loud moments -> 9:16 captioned clips.

Usage:
  python3 clipper.py <vod_url_or_file> --out out_dir [--n 8] [--model base]
Steps: audio-only download -> per-second loudness -> top peaks ->
transcribe only peak windows -> download only those video sections ->
render vertical clips with burned word captions -> candidates.json.
"""
import argparse, json, os, subprocess, sys, wave
import numpy as np

def run(cmd, **kw):
    print("+", " ".join(cmd)[:200], flush=True)
    return subprocess.run(cmd, check=True, **kw)

def get_audio(src, out):
    wav = os.path.join(out, "audio.wav")
    if os.path.exists(wav):
        return wav
    if os.path.exists(src):
        inp = src
    else:
        a = os.path.join(out, "audio.%(ext)s")
        subprocess.run([sys.executable, "-m", "yt_dlp", "-N", "16", "--fixup", "never", "-f", "audio_only/bestaudio/worst", "-o", a, src])
        inp = [os.path.join(out, f) for f in os.listdir(out) if f.startswith("audio.") and "temp" not in f and not f.endswith(".part")][0]
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", inp, "-ac", "1", "-ar", "16000", wav])
    return wav

def loudness(wav):
    with wave.open(wav) as w:
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    n = len(data) // sr
    rms = np.sqrt((data[: n * sr].reshape(n, sr) ** 2).mean(axis=1) + 1e-9)
    db = 20 * np.log10(rms + 1e-9)
    # excitement = loudness relative to a 2-minute rolling median
    k = 120
    pad = np.pad(db, (k // 2, k // 2), mode="edge")
    base = np.array([np.median(pad[i : i + k]) for i in range(n)])
    score = np.convolve(db - base, np.ones(5) / 5, mode="same")
    return score

def peaks(score, n, gap=90, pre=40, post=20):
    order = np.argsort(score)[::-1]
    picked = []
    for t in order:
        if all(abs(t - p) > gap for p in picked) and t > pre:
            picked.append(int(t))
        if len(picked) >= n:
            break
    return [(max(0, p - pre), min(len(score), p + post), float(score[p])) for p in sorted(picked)]

def transcribe(wav, s, e, model):
    seg = wav.replace("audio.wav", f"seg_{s}.wav")
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(s), "-to", str(e), "-i", wav, seg])
    with wave.open(seg) as w:
        arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    segs, _ = model.transcribe(arr, word_timestamps=True, vad_filter=True, language="en")
    words = []
    for sg in segs:
        for w in sg.words or []:
            words.append({"w": w.word.strip(), "s": w.start, "e": w.end})
    os.remove(seg)
    return words

def ass_time(t):
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def write_ass(words, path, per=3):
    head = """[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: C,DejaVu Sans,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,2,2,60,60,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for i in range(0, len(words), per):
        g = words[i : i + per]
        txt = " ".join(x["w"] for x in g).upper().replace("{", "").replace("}", "")
        lines.append(f"Dialogue: 0,{ass_time(g[0]['s'])},{ass_time(g[-1]['e'] + 0.05)},C,,0,0,0,,{txt}")
    open(path, "w").write(head + "\n".join(lines) + "\n")

def get_video(src, s, e, out, idx):
    raw = os.path.join(out, f"raw_{idx}.mp4")
    if os.path.exists(src):
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(s), "-to", str(e), "-i", src, "-c", "copy", raw])
    else:
        run([sys.executable, "-m", "yt_dlp", "-N", "16", "-f", "best[height<=1080]/best", "--download-sections", f"*{s}-{e}",
             "--force-keyframes-at-cuts", "-o", raw, src])
    return raw

def render(raw, ass, dst):
    vf = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bg];"
          "[0:v]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-120,ass=" + ass + "[v]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-filter_complex", vf, "-map", "[v]", "-map", "0:a?",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "128k",
         "-movflags", "+faststart", dst])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=8); ap.add_argument("--model", default="base")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    wav = get_audio(a.src, a.out)
    sc = loudness(wav)
    wins = peaks(sc, a.n)
    from faster_whisper import WhisperModel
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    cands = []
    for i, (s, e, z) in enumerate(wins):
        words = transcribe(wav, s, e, model)
        ass = os.path.join(a.out, f"clip_{i}.ass"); write_ass(words, ass)
        dst = os.path.join(a.out, f"clip_{i}.mp4")
        try:
            raw = get_video(a.src, s, e, a.out, i); render(raw, ass, dst); os.remove(raw)
        except subprocess.CalledProcessError as ex:
            print("render failed", i, ex, file=sys.stderr); dst = None
        cands.append({"i": i, "start": s, "end": e, "hype": round(z, 2), "file": dst,
                      "transcript": " ".join(w["w"] for w in words)})
    json.dump({"src": a.src, "candidates": cands}, open(os.path.join(a.out, "candidates.json"), "w"), indent=1)
    print(json.dumps(cands, indent=1)[:3000])

if __name__ == "__main__":
    main()
