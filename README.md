# ai-content-pipeline

**An end-to-end, code-first pipeline that turns an idea into a finished, quality-checked short-form video (9:16) or documentary-style long video, then drops it into a Google Drive upload queue.**

Every frame, caption, sound effect and music bed is generated in Python. A multi-agent review loop, run by an LLM agent orchestrator, scores each render against written rules, and an automated PASS/FAIL quality gate blocks anything that does not meet the bar.

```mermaid
flowchart LR
    A[Idea<br/>outlier research + hook] --> B[Script<br/>spec.json / lines.py<br/>markers + display/spoken text]
    B --> C[TTS<br/>edge-tts / Chatterbox<br/>+ word timings]
    C --> D[Visuals<br/>PIL frames, page captures,<br/>licensed stock, procedural art]
    D --> E[Render<br/>ffmpeg H.264/AAC<br/>parallel chunks, -14 LUFS mix]
    E --> F{Quality gate<br/>PASS / FAIL}
    F -- FAIL: fixes routed<br/>to the owning agent --> B
    F -- PASS --> G[Drive / upload queue<br/>drafts → scheduled → posted]
```

## What it does

- **Idea → script:** scripts are JSON specs with inline timing markers (`{@price}`), display-vs-spoken pairs (`[$19.99|nineteen ninety-nine]`) and caption styles, so on-screen text and voice never drift.
- **TTS:** pluggable backends: edge-tts (used by the current reel and pilot modules) and an experimental **Chatterbox** (Resemble AI, MIT, local) backend. Word-level timings drive karaoke captions, shot changes and SFX placement.
- **Visuals:** a PIL frame renderer with camera moves (zoom, pan, punch-in), highlights, cursor + click ripples, stickers, chapter cards and countdowns; real web pages captured with Playwright at DPR 3; licence-tracked stock from Pixabay, Freesound, Wikimedia Commons and NASA; fully procedural cartoon scenes.
- **Audio:** synthesized, licence-clean SFX and music beds (whoosh, pop, hit, chimes, pads, ostinato), voice ducking and two-pass loudnorm to -14 LUFS.
- **Render:** raw RGB frames piped into ffmpeg, split into parallel chunks and concatenated; contact sheets and stills for fast visual review.
- **Quality gate:** format, length, loudness, Whisper transcript-vs-script match, b-roll hard-cut detection, licence checks and agent review scores, written to `gate_report.md`.
- **Clipping:** a stream/VOD highlight finder (loudness peaks vs a rolling median → Whisper on peak windows only → 9:16 blurred-background clips with burned captions).
- **Delivery:** finished folders mirrored into a Drive queue (drafts / scheduled / posted) and moved between states without re-uploading.

## Architecture

| Stage | Module | Notes |
|---|---|---|
| Script spec | `examples/*.json`, `src/pilots/*/lines.py` | markers, display/spoken pairs, caption styles |
| TTS | `src/tts/backends.py` | Chatterbox (MIT) + edge-tts, Whisper alignment for word timings |
| Reels (screen-capture explainer) | `src/reels/pro_reel.py` | staged CLI: `voice → capture → render N/M → mux → review → cover` |
| Reels (text beats) | `src/reels/text_reel.py` | big type, strike-through, typing, result, CTA beats |
| Carousels | `src/reels/carousel.py` | 1080x1350 slides from JSON |
| Animated short | `src/pilots/animated_short/` | every frame drawn in code (2x supersampled), multi-voice cast, procedural score + SFX |
| Documentary | `src/pilots/documentary/` | 1080p Ken Burns, crossfades, grain, vignette, particles, title cards, SRT |
| Stock media | `src/media/media_fetch.py` | queued downloads + `credits.json` per asset (commercial-safe licences only) |
| Clipper | `src/clipper/clipper.py`, `topclips.py` | VOD → highlight clips; community top clips → captioned verticals |
| QA | `src/qa/` | `quality_gate.py`, `whisper_check.py`, `clip_cuts.py`, `clip_cuts_rel.py` |
| Delivery | `src/upload/drive_sync.py` | Drive queue via the Google Workspace CLI |
| Orchestration | [`docs/agent-workflow.md`](docs/agent-workflow.md) | maker / checker agents, review rounds, PASS/FAIL gates |

## Tech stack

Python 3.11+ · NumPy · Pillow · OpenCV · SciPy · soundfile · **Chatterbox TTS (MIT)** · edge-tts · faster-whisper · Playwright (Chromium) · yt-dlp · **ffmpeg / ffprobe** (libx264, AAC, loudnorm, ebur128, ASS subtitles) · Google Workspace CLI (Drive) · an LLM agent orchestrator for the review loop.

## How to run

```bash
git clone <this repo> && cd ai-content-pipeline
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
# system: ffmpeg + ffprobe on PATH
cp config.example.yaml config.yaml && cp .env.example .env   # fill values; both files are gitignored
set -a && source .env && set +a
```

**Text reel (fastest demo, needs only ffmpeg + Pillow):**
```bash
python src/reels/text_reel.py examples/text_reel.json path/to/logo.png out/text_reel.mp4
```

**Carousel:**
```bash
python src/reels/carousel.py examples/carousel.json path/to/logo.png   # slide_01.jpg ... next to the spec
```

**Screen-capture explainer reel (staged so each step fits a short job):**
```bash
S=examples/pro_reel.json
python src/reels/pro_reel.py $S voice
python src/reels/pro_reel.py $S capture
python src/reels/pro_reel.py $S render 0 2 & python src/reels/pro_reel.py $S render 1 2 & wait
python src/reels/pro_reel.py $S mux
python src/reels/pro_reel.py $S review     # contact sheet for visual QA
python src/reels/pro_reel.py $S cover
```

**TTS on its own:**
```bash
python -m src.tts.backends chatterbox "This man sold the Moon for five dollars." out/line.wav --exaggeration 0.6 --cfg 0.3
```

**Highlight clips from a VOD:**
```bash
python src/clipper/clipper.py <vod_url_or_file> --out runs/demo --n 8
```

**Stock media with licence records:**
```bash
python src/media/media_fetch.py wiki "salt mine" out/media 3
python src/media/media_fetch.py fetch out/media
python src/media/media_fetch.py credits out/media
```

**Quality gate → upload queue:**
```bash
python src/qa/whisper_check.py out/pro_reel_demo/reel.mp4      # from a build folder with timeline.json
python -m src.qa.quality_gate out/pro_reel_demo                 # writes gate_report.md, GATE_PASS on success
python -m src.upload.drive_sync drafts out/pro_reel_demo "2027-01-02 0830 demo"
```

The pilots (`src/pilots/animated_short`, `src/pilots/documentary`) run from inside their folder and expect their own `fonts/`, `img/` and narration lines (gitignored): `python tts.py && python audio.py && ./renderall.sh v1`.

## Sample outputs

> Placeholders: renders are kept out of git. Add your own GIFs/thumbnails under `docs/img/` and link them here.

| Output | Preview | Notes |
|---|---|---|
| Screen-capture explainer reel (9:16, ~30 s) | `docs/img/pro_reel.gif` *(placeholder)* | page pans, highlights, cursor, word-by-word captions |
| Animated short (9:16, ~60 s) | `docs/img/animated_short.gif` *(placeholder)* | all frames drawn in code, 5-voice cast |
| Documentary sample (16:9, ~2 min) | `docs/img/documentary.jpg` *(placeholder)* | Ken Burns + procedural score |
| Highlight clip (9:16) | `docs/img/clip.gif` *(placeholder)* | loudness-peak detection + burned captions |
| Quality gate report | `docs/img/gate_report.png` *(placeholder)* | PASS/FAIL per layer |

## Design principles

- **Licence-clean by construction:** synthesized SFX and music, MIT/Apache voices, stock only under commercial-safe licences, a `credits.json` row for every external asset.
- **Specs, not timelines:** a reel is a JSON file; changing a line re-times every shot, caption and sound effect.
- **Gates over taste:** nothing reaches the queue without `GATE_PASS` and every agent reviewer at or above the bar.
- **No secrets in code:** keys, folder IDs and handles come from env vars via `config.yaml`.

## License

MIT. See [LICENSE](LICENSE).
