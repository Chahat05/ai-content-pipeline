"""edge-tts per line with word boundaries + per-line timeout/retry.
Then assembles voice.wav and timeline.json. usage: python tts.py [force_ids...]"""
import os, sys, json, asyncio, subprocess
import numpy as np, soundfile as sf
for k in list(os.environ):
    if k.lower() in ("http_proxy", "https_proxy", "all_proxy"): os.environ.pop(k)
import edge_tts
from lines import LINES, VOICES
os.makedirs("vo", exist_ok=True)
SR = 48000

async def one(lid, spk, text):
    if os.path.exists(f"vo/{lid}.words.json"): return
    v, r, p = VOICES[spk]
    c = edge_tts.Communicate(text, v, rate=r, pitch=p, boundary="WordBoundary"); words = []
    with open(f"vo/{lid}.mp3", "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio": f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7; words.append({"word": ch["text"], "start": st, "end": st + ch["duration"] / 1e7})
    json.dump(words, open(f"vo/{lid}.words.json", "w"))
    print("ok", lid, len(words), flush=True)

async def go():
    for lid, spk, text, _ in LINES:
        if lid in sys.argv[1:]:
            for e in (".words.json", ".mp3"):
                if os.path.exists(f"vo/{lid}{e}"): os.remove(f"vo/{lid}{e}")
        for k in range(6):
            if os.path.exists(f"vo/{lid}.words.json"): break
            try: await asyncio.wait_for(one(lid, spk, text), 30)
            except Exception as e: print("retry", lid, k, type(e).__name__, e, flush=True); await asyncio.sleep(3)
asyncio.run(go())

def load(fn):
    w = subprocess.run(["ffmpeg", "-v", "error", "-i", fn, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(w, np.float32).copy()

LEAD = 0.12
t = LEAD; segs = []; out = []
for lid, spk, text, gap in LINES:
    a = load(f"vo/{lid}.mp3")
    # trim leading/trailing silence
    env = np.abs(a) > 0.01
    i0 = max(0, np.argmax(env) - int(0.02 * SR)); i1 = len(a) - max(0, np.argmax(env[::-1]) - int(0.05 * SR))
    a = a[i0:i1]; off = i0 / SR
    words = json.load(open(f"vo/{lid}.words.json"))
    toks = text.split()
    # map boundary words back to script tokens (punctuation kept for captions)
    j = 0; ws = []
    for w in words:
        bw = w["word"].lower().strip(".,?!'\"")
        while j < len(toks) and bw.split()[0] not in toks[j].lower(): j += 1
        if j >= len(toks): break
        n = len(w["word"].split())
        ws.append(dict(w=" ".join(toks[j:j + n]), s=round(t + w["start"] - off, 3), e=round(t + w["end"] - off, 3))); j += n
    segs.append(dict(id=lid, spk=spk, text=text, start=round(t, 3), end=round(t + len(a) / SR, 3), words=ws))
    out.append((int(t * SR), a))
    t += len(a) / SR + gap
total = t + 0.9
buf = np.zeros(int(total * SR) + SR, np.float32)
for i, a in out: buf[i:i + len(a)] += a
buf = buf[:int(total * SR)]
sf.write("voice.wav", buf, SR)
json.dump(dict(total=round(total, 3), lines=segs), open("timeline.json", "w"), indent=1)
print("total", round(total, 2), "words", sum(len(s["words"]) for s in segs))
