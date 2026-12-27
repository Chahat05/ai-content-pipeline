#!/usr/bin/env python3
"""Automated PASS/FAIL quality gate for a finished render folder. Nothing moves to the upload queue without PASS.

Checks (thresholds in config.yaml -> quality_gate, defaults below):
  L1 files      reel.mp4, cover.jpg and caption.txt exist
  L2 format     1080x1920 video, 30 fps, has an audio stream
  L3 length     duration inside [min_s, max_s]
  L4 loudness   integrated loudness within lufs_target +/- lufs_tol (ffmpeg ebur128)
  L5 speech     transcript of the render matches the script (qa/whisper.json ratio >= min_word_match), when present
  L6 hard cuts  b-roll clips listed in broll.json contain no internal camera cuts (qa/clip_cuts_rel.py logic)
  L7 credits    every asset in credits.json has a licence and commercial_ok == true
  L8 review     review.json: every reviewer role scored >= min_review_score (written by the agent review loop)

Writes <folder>/gate_report.md (one line per check) and <folder>/GATE_PASS only when every hard check passes.
usage: python -m src.qa.quality_gate <render_folder>
"""
import json, os, re, subprocess, sys

DEFAULTS = dict(min_s=15, max_s=90, lufs_target=-14.0, lufs_tol=0.6, min_word_match=0.95, min_review_score=9)


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                          "-of", "json", path], capture_output=True, text=True).stdout
    return json.loads(out or "{}")


def lufs(path):
    err = subprocess.run(["ffmpeg", "-i", path, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    return float(m[-1]) if m else None


def main(folder):
    th = dict(DEFAULTS)
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
        from src.common import config
        th.update(config.get(config.load(), "quality_gate", {}) or {})
    except SystemExit:
        pass  # no config.yaml: defaults
    R = []
    def chk(ok, layer, msg, hard=True): R.append(("PASS" if ok else ("FAIL" if hard else "WARN"), layer, msg))
    f = lambda n: os.path.join(folder, n)

    for n in ("reel.mp4", "cover.jpg", "caption.txt"):
        chk(os.path.exists(f(n)), "L1 files", n)
    if os.path.exists(f("reel.mp4")):
        p = probe(f("reel.mp4")); st = p.get("streams", [])
        v = next((s for s in st if s.get("codec_type") == "video"), {})
        chk((v.get("width"), v.get("height")) == (1080, 1920), "L2 format", f"{v.get('width')}x{v.get('height')} == 1080x1920")
        chk(v.get("r_frame_rate") in ("30/1", "30000/1001"), "L2 format", f"fps {v.get('r_frame_rate')}")
        chk(any(s.get("codec_type") == "audio" for s in st), "L2 format", "audio stream present")
        dur = float(p.get("format", {}).get("duration", 0))
        chk(th["min_s"] <= dur <= th["max_s"], "L3 length", f"{dur:.1f}s in [{th['min_s']}, {th['max_s']}]")
        L = lufs(f("reel.mp4"))
        chk(L is not None and abs(L - th["lufs_target"]) <= th["lufs_tol"], "L4 loudness", f"{L} LUFS ~ {th['lufs_target']}")
    wj = f("qa/whisper.json")
    if os.path.exists(wj):
        r = json.load(open(wj)).get("ratio", 0)
        chk(r >= th["min_word_match"], "L5 speech", f"word match {r:.3f} >= {th['min_word_match']}")
    else:
        chk(False, "L5 speech", "qa/whisper.json missing (run src/qa/whisper_check.py)", hard=False)
    bj = f("broll.json")
    if os.path.exists(bj):
        for clip in json.load(open(bj)):
            cuts = clip.get("cuts", [])
            chk(not cuts, "L6 hard cuts", f"{clip.get('file')} internal cuts {cuts}")
    cj = f("credits.json")
    if os.path.exists(cj):
        for c in json.load(open(cj)):
            chk(bool(c.get("license")) and c.get("commercial_ok") is True, "L7 credits", f"{c.get('file')}: {c.get('license')}")
    rj = f("review.json")
    if os.path.exists(rj):
        for role, sc in json.load(open(rj)).items():
            chk(sc >= th["min_review_score"], "L8 review", f"{role} {sc} >= {th['min_review_score']}")
    else:
        chk(False, "L8 review", "review.json missing (agent review loop has not signed off)")

    ok = all(s != "FAIL" for s, _, _ in R)
    with open(f("gate_report.md"), "w") as out:
        out.write(f"# Quality gate: {'PASS' if ok else 'FAIL'}\n\n")
        for s, layer, msg in R: out.write(f"- {s} | {layer} | {msg}\n")
    if ok: open(f("GATE_PASS"), "w").write("ok\n")
    elif os.path.exists(f("GATE_PASS")): os.remove(f("GATE_PASS"))
    for s, layer, msg in R: print(f"{s:4} {layer:12} {msg}")
    print("GATE PASS" if ok else "GATE FAIL"); sys.exit(0 if ok else 1)


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    main(sys.argv[1])
