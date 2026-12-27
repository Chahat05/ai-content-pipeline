#!/usr/bin/env python3
"""Community-picked moments: top Twitch clips per channel -> 9:16 captioned clips.
Usage: python3 topclips.py --channels <channel_a> <channel_b> --range 24hr --per 2 --out runs/top_YYYYMMDD
"""
import argparse, json, os, subprocess, sys, wave
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from clipper import write_ass, render

def sh(cmd): return subprocess.run(cmd, capture_output=True, text=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channels", nargs="+", required=True)
    ap.add_argument("--range", default="24hr")  # 24hr | 7d | 30d
    ap.add_argument("--per", type=int, default=2)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="base")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    from faster_whisper import WhisperModel
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    done = []
    for ch in a.channels:
        r = sh([sys.executable, "-m", "yt_dlp", "--flat-playlist", "--playlist-items", f"1-{a.per}", "--print",
                "%(url)s\t%(title)s\t%(view_count)s", f"https://www.twitch.tv/{ch}/clips?filter=clips&range={a.range}"])
        for line in r.stdout.strip().splitlines():
            url, title, views = line.split("\t")
            slug = f"{ch}_{url.rstrip('/').split('/')[-1][:24]}"
            raw = os.path.join(a.out, slug + "_raw.mp4")
            sh([sys.executable, "-m", "yt_dlp", "-f", "best", "-o", raw, url])
            if not os.path.exists(raw): continue
            wav = raw.replace(".mp4", ".wav")
            sh(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-ac", "1", "-ar", "16000", wav])
            with wave.open(wav) as w:
                arr = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            segs, _ = model.transcribe(arr, word_timestamps=True, vad_filter=True, language="en")
            words = [{"w": x.word.strip(), "s": x.start, "e": x.end} for s in segs for x in (s.words or [])]
            ass = os.path.join(a.out, slug + ".ass"); write_ass(words, ass)
            dst = os.path.join(a.out, slug + ".mp4"); render(raw, ass, dst)
            os.remove(raw); os.remove(wav)
            done.append({"channel": ch, "url": url, "title": title, "views": views, "file": dst,
                         "transcript": " ".join(w["w"] for w in words)})
            print(json.dumps(done[-1])[:400], flush=True)
    json.dump(done, open(os.path.join(a.out, "clips.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
