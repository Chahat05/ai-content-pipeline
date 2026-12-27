"""Synthesized music bed + SFX (no third-party samples), mix with voice, loudnorm to -14 LUFS -> mix.wav"""
import json, math, random, subprocess, re
import numpy as np, soundfile as sf
import importlib.util
SR = 48000
T = json.load(open("timeline.json")); DUR = T["total"]; N = int(DUR * SR)
spec = importlib.util.spec_from_file_location("R", "render.py"); R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
rng = np.random.default_rng(7)
def tt(n): return np.arange(n) / SR
def env_exp(n, k): return np.exp(-tt(n) * k)
def place(buf, x, t, g=1.0):
    i = int(t * SR); j = min(len(buf), i + len(x))
    if i < len(buf) and j > i: buf[i:j] += x[:j - i] * g

# ------------------------------------------------ instruments
def pluck(f, d=0.35, k=9):
    n = int(d * SR); x = tt(n)
    return (np.sin(2 * np.pi * f * x) + 0.35 * np.sin(2 * np.pi * 4 * f * x) * env_exp(n, 30)) * env_exp(n, k)
def bass(f, d=0.25):
    n = int(d * SR); x = tt(n)
    s = np.sin(2 * np.pi * f * x) + 0.4 * np.sin(2 * np.pi * 2 * f * x) + 0.15 * np.sign(np.sin(2 * np.pi * f * x))
    a = np.minimum(1, x / 0.005); return s * a * env_exp(n, 7)
def kick():
    n = int(0.25 * SR); x = tt(n); f = 50 + 90 * np.exp(-x * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 14)
def hat(d=0.05):
    n = int(d * SR); s = rng.standard_normal(n); s = np.diff(s, prepend=0); return s * env_exp(n, 70) * 0.5
def bell(f, d=1.2):
    n = int(d * SR); x = tt(n)
    return (np.sin(2 * np.pi * f * x) + 0.5 * np.sin(2 * np.pi * 2.76 * f * x) * env_exp(n, 6) + 0.25 * np.sin(2 * np.pi * 5.4 * f * x) * env_exp(n, 12)) * env_exp(n, 3.5)
def nf(m): return 440 * 2 ** ((m - 69) / 12)

# ------------------------------------------------ music bed
BPM = 116; beat = 60 / BPM
prog = [(48, [60, 64, 67, 72]), (45, [57, 60, 64, 69]), (41, [57, 60, 65, 69]), (43, [55, 59, 62, 67])]
mus = np.zeros(N + SR)
t_tense0 = R.L0("n12") - 0.15; t_tense1 = R.wfind("n12", "From") - 0.12
t_off = R.wfind("n09", "offended")
b = 0; t = 0.0
while t < DUR:
    bar = int(b // 4) % 4; root, ch = prog[bar]; pos = b % 4
    tense = t_tense0 <= t < t_tense1; gap = t_off - 0.05 <= t < t_off + 0.7
    if not gap:
        if tense:
            place(mus, 0.5 * pluck(nf(84), 0.08, 40), t)  # clock tick
            if pos == 0: place(mus, 0.5 * bass(nf(36), 1.6), t)
        else:
            if pos in (0, 2): place(mus, 0.9 * kick(), t)
            place(mus, 0.25 * hat(), t); place(mus, 0.15 * hat(), t + beat / 2)
            place(mus, 0.55 * bass(nf(root), beat * 0.9), t); place(mus, 0.35 * bass(nf(root + 12), beat * 0.4), t + beat / 2)
            for k in range(2):
                place(mus, 0.22 * pluck(nf(ch[(int(pos) * 2 + k) % 4] + 12)), t + k * beat / 2)
            if t > R.L0("n13") and pos == 0: place(mus, 0.12 * bell(nf(ch[0] + 24), 1.5), t)
    b += 1; t += beat
mus = mus[:N]

# ------------------------------------------------ sfx
sfx = np.zeros(N + 5 * SR)
def whoosh(d=0.4, up=True):
    n = int(d * SR); s = rng.standard_normal(n)
    # crude sweep: moving-average lowpass with varying window via cumulative mix
    out = np.zeros(n); a = 0.0
    for i0 in range(0, n, 256):
        fr = i0 / n; cut = (0.02 + 0.25 * (fr if up else 1 - fr))
        seg = s[i0:i0 + 256]; o = np.zeros(len(seg))
        for j, v in enumerate(seg): a += cut * (v - a); o[j] = a
        out[i0:i0 + 256] = o
    e = np.sin(np.pi * np.linspace(0, 1, n)) ** 2; return out * e * 2.2
WH = whoosh(0.35)
def boom():
    n = int(1.2 * SR); x = tt(n); f = 30 + 70 * np.exp(-x * 6)
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 3) + 0.3 * rng.standard_normal(n) * env_exp(n, 25))
def stamp():
    n = int(0.4 * SR); x = tt(n); f = 70 + 120 * np.exp(-x * 40)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 12) + 0.6 * rng.standard_normal(n) * env_exp(n, 60)
def click(): n = int(0.02 * SR); return rng.standard_normal(n) * env_exp(n, 200)
def ding(f=1318): return 0.5 * (bell(f, 0.6) + 0.6 * bell(f * 1.335, 0.6))
def pop():
    n = int(0.09 * SR); x = tt(n); f = 300 + 900 * x / 0.09
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 30)
def kaching():
    a = 0.6 * bell(2637, 0.9) + 0.5 * bell(3136, 0.9); m = rng.standard_normal(int(0.15 * SR)) * env_exp(int(0.15 * SR), 30) * 0.4
    a[:len(m)] += m; out = np.zeros(int(1.0 * SR)); out[:len(a)] += a; out[int(0.08 * SR):int(0.08 * SR) + len(a)][:len(out) - int(0.08 * SR)] += 0.6 * bell(3951, 0.9)[:len(out) - int(0.08 * SR)]
    return out
def boing():
    n = int(0.5 * SR); x = tt(n); f = 180 + 220 * x / 0.5 + 40 * np.sin(2 * np.pi * 14 * x)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 5)
def whistle_up(d=1.4):
    n = int(d * SR); x = tt(n); f = 400 + 2200 * (x / d) ** 2
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.minimum(1, x / 0.05) * np.exp(-((x - d) ** 2) * 0) * (1 - x / d) * 0.6
def sting():
    s = sum(bass(nf(m), 1.0) for m in (37, 43, 49)) * 0.5; return s
def warble():
    n = int(0.7 * SR); x = tt(n); f = 600 + 300 * np.sin(2 * np.pi * 9 * x)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 3) * 0.5
def roll(d):
    n = int(d * SR); out = np.zeros(n); k = 0.0
    while k < d - 0.05:
        place(out, 0.4 * hat(0.06) + 0.2 * kick()[:int(0.06 * SR)], k); k += 0.05
    return out * np.linspace(0.3, 1, n)
def crash():
    n = int(1.5 * SR); s = rng.standard_normal(n); s = np.diff(s, prepend=0); return s * env_exp(n, 2.5) * 0.5
def chime():
    out = np.zeros(int(1.6 * SR))
    for i, m in enumerate((84, 88, 91, 96)): place(out, 0.35 * bell(nf(m), 1.2), i * 0.07)
    return out

ev = []
for c in R.CUT[1:-1]: ev.append((c - 0.3, WH, 0.3))
ev += [(0.0, boom(), 0.7), (R.wfind("n01", "sold"), stamp(), 0.9), (R.wfind("n01", "five"), pop(), 0.4)]
ts = R.wfind("n02", "snapped"); ev += [(ts, click(), 0.8), (ts + 0.06, click(), 0.6)]
for w in R.LN["g01"]["words"]:
    for k in range(3): ev.append((w["s"] + k * 0.07, click(), 0.25))
tv = R.wfind("n03", "views"); t0 = R.L0("n03")
tw_ = R.wfind("n03", "woke")
for k in range(8): ev.append((tw_ + (tv - tw_) * (1 - (0.7 ** k)), ding(1318 + 40 * k), 0.18))
ev += [(tv, kaching(), 0.45), (R.L0("b01"), pop(), 0.5), (R.L0("b01") + 0.02, ding(1568), 0.25), (R.L0("g02"), pop(), 0.5)]
ev += [(R.wfind("n05", "billion"), kaching(), 0.5), (R.wfind("n06", "two"), kaching(), 0.5), (R.wfind("n06", "yacht") + 0.35, whoosh(0.5, False), 0.3),
       (R.wfind("n07", "fifty"), ding(1046), 0.4), (R.L1("n07") + 0.02, pop(), 0.5)]
ev += [(R.wfind("n08", "six"), stamp(), 0.7), (R.wfind("n08", "six") + 0.05, kaching(), 0.3)]
ev += [(R.wfind("n09", "offended"), sting(), 0.6), (R.wfind("n09", "offended"), stamp(), 0.5)]
ev += [(R.wfind("n10", "Gravity"), boom(), 0.4), (R.wfind("n10", "Cats"), boing(), 0.45), (R.wfind("n10", "Cars"), boing(), 0.45), (R.L1("n10") - 0.05, whistle_up(0.9), 0.3)]
ev += [(R.L0("a01") - 0.35, warble(), 0.5), (R.wfind("n11", "One") - 0.05, ding(880), 0.25), (R.L0("g03"), pop(), 0.4)]
tw = R.wfind("n12", "winning"); tf = R.wfind("n12", "From")
ev += [(tw, roll(max(0.3, tf - tw)), 0.35), (R.wfind("n12", "Five"), stamp(), 0.5), (R.wfind("n12", "Moon"), crash(), 0.6), (R.wfind("n12", "Moon"), boom(), 0.6)]
ev += [(R.wfind("n13", "bought"), chime(), 0.5), (R.wfind("n13", "tides"), whoosh(0.6), 0.4), (R.wfind("n13", "five-star"), kaching(), 0.4)]
ev += [(R.wfind("n14", "ocean"), ding(1046), 0.3), (R.L0("n15"), stamp(), 0.6), (R.L0("n15") + 0.05, chime(), 0.4)]
for t_, x, g in ev: place(sfx, x, max(0, t_), g)
sfx = sfx[:N]

# ------------------------------------------------ mix with ducking
v, sr = sf.read("voice.wav"); v = v[:N] if len(v) >= N else np.pad(v, (0, N - len(v)))
win = int(0.05 * SR); e = np.convolve(np.abs(v), np.ones(win) / win, "same")
duck = np.where(e > 0.01, 0.45, 1.0); k = int(0.15 * SR); duck = np.convolve(duck, np.ones(k) / k, "same")
mix_ = v * 1.0 + mus * 0.16 * duck + sfx * 0.32 * (0.55 + 0.45 * duck)
fade = np.ones(N); fl = int(0.3 * SR); fade[-fl:] = np.linspace(1, 0.4, fl)
mix_ = mix_ * fade
mix_ = mix_ / (np.abs(mix_).max() + 1e-9) * 0.8
sf.write("premix.wav", np.stack([mix_, mix_], 1).astype(np.float32), SR)
# two-pass loudnorm to -14 LUFS
r = subprocess.run(["ffmpeg", "-v", "info", "-i", "premix.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
js = json.loads(r[r.rfind("{"):r.rfind("}") + 1])
af = f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "premix.wav", "-af", af, "-ar", "48000", "mix.wav"], check=True)
print("mix ok", js["input_i"])
