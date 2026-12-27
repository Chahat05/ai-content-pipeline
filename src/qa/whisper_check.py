"""Transcribe a rendered video with faster-whisper and score it against the script in timeline.json (word match ratio).
usage: python whisper_check.py video.mp4   (run inside a pilot build folder) -> qa/whisper.json"""
import os, sys, json, re, difflib, subprocess, tempfile
import soundfile as sf
from faster_whisper import WhisperModel
MP4 = sys.argv[1]
WAV = os.path.join(tempfile.gettempdir(), "qa16.wav")
os.makedirs("qa", exist_ok=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", MP4, "-ac", "1", "-ar", "16000", WAV], check=True)
T = json.load(open("timeline.json")); script = " ".join(l["text"] for l in T["lines"])
m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=2)
x, _ = sf.read(WAV, dtype="float32")
segs, _ = m.transcribe(x, beam_size=1, vad_filter=False); heard = " ".join(s.text.strip() for s in segs)
NUM = {"5": "five", "50": "fifty", "2": "two", "1": "one", "6": "six", "10": "ten", "$5": "five dollars", "$6": "six dollars", "$50": "fifty dollars"}
def norm(s):
    s = s.lower().replace("-", " ").replace("$", " $")
    s = re.sub(r"\$(\d+)", lambda m: NUM.get(m.group(1), m.group(1)) + " dollars", s)
    s = re.sub(r"\b(\d+)\b", lambda m: NUM.get(m.group(1), m.group(1)), s)
    s = s.replace("a.m.", "am").replace("a m", "am")
    s = re.sub(r"[^a-z ]", " ", s).replace("pick up", "pickup")
    return [w for w in s.split() if w != "dollars"]
a, b = norm(script), norm(heard)
r = difflib.SequenceMatcher(None, a, b).ratio()
diffs = [(" ".join(a[i1:i2]), " ".join(b[j1:j2])) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes() if op != "equal"]
json.dump(dict(ratio=r, heard=heard, diffs=diffs), open("qa/whisper.json", "w"), indent=1)
print("match", round(r, 3)); print(diffs)
