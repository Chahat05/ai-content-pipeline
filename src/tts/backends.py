#!/usr/bin/env python3
"""Pluggable TTS stage: text line -> wav + word timings [{"w", "s", "e"}].

Backends
  chatterbox  Chatterbox by Resemble AI (MIT licence), runs locally. Built-in voice only: no voice cloning of real
              people. `exaggeration` / `cfg_weight` control delivery (higher exaggeration = more animated).
              Chatterbox does not emit word timings, so they come from a faster-whisper forced pass on the output.
  edge        edge-tts (Microsoft online voices). Emits word boundaries natively. Handy for drafts; check the voice
              licence before publishing anything made with it.

usage:
  python -m src.tts.backends chatterbox "This man sold the Moon for five dollars." out.wav [--exaggeration 0.6 --cfg 0.3]
  python -m src.tts.backends edge "..." out.mp3 [--voice en-US-AndrewMultilingualNeural --rate +10%]
Writes <out>.words.json next to the audio.
"""
import argparse, asyncio, json, os


def align_words(audio_path, model_size="base.en"):
    """Word timestamps from faster-whisper (used for backends that don't emit them)."""
    from faster_whisper import WhisperModel
    m = WhisperModel(model_size, device="cpu", compute_type="int8")
    segs, _ = m.transcribe(audio_path, word_timestamps=True, vad_filter=False, language="en")
    return [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for s in segs for w in (s.words or [])]


def chatterbox(text, out, exaggeration=0.5, cfg_weight=0.4, device=None):
    import torch, torchaudio
    from chatterbox.tts import ChatterboxTTS
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = ChatterboxTTS.from_pretrained(device=device)
    wav = model.generate(text, exaggeration=exaggeration, cfg_weight=cfg_weight)
    torchaudio.save(out, wav, model.sr)
    return align_words(out)


def edge(text, out, voice="en-US-AndrewMultilingualNeural", rate="+0%", pitch="+0Hz", retries=5):
    import edge_tts

    async def go():
        c = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary"); words = []
        with open(out, "wb") as f:
            async for ch in c.stream():
                if ch["type"] == "audio": f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    st = ch["offset"] / 1e7; words.append({"w": ch["text"], "s": st, "e": st + ch["duration"] / 1e7})
        return words

    for k in range(retries):
        try:
            return asyncio.run(asyncio.wait_for(go(), 40))
        except Exception as e:  # network hiccups are common; back off and retry
            print("retry", k, type(e).__name__)
            import time; time.sleep(2 * (k + 1))
    raise SystemExit("edge-tts failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("backend", choices=["chatterbox", "edge"]); ap.add_argument("text"); ap.add_argument("out")
    ap.add_argument("--exaggeration", type=float, default=float(os.environ.get("TTS_EXAGGERATION", 0.5)))
    ap.add_argument("--cfg", type=float, default=float(os.environ.get("TTS_CFG_WEIGHT", 0.4)))
    ap.add_argument("--voice", default=os.environ.get("EDGE_VOICE", "en-US-AndrewMultilingualNeural"))
    ap.add_argument("--rate", default="+0%"); ap.add_argument("--pitch", default="+0Hz")
    a = ap.parse_args()
    if a.backend == "chatterbox":
        words = chatterbox(a.text, a.out, a.exaggeration, a.cfg)
    else:
        words = edge(a.text, a.out, a.voice, a.rate, a.pitch)
    json.dump(words, open(os.path.splitext(a.out)[0] + ".words.json", "w"), indent=1)
    print(a.out, len(words), "words")


if __name__ == "__main__":
    main()
