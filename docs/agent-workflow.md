# Agent workflow: multi-agent orchestration and PASS/FAIL quality gates

The render code in `src/` is driven by an **LLM agent orchestrator** that splits each video into roles, runs review rounds, and only hands a video to the human owner once every gate passes. This document describes how that loop works in practice.

## 1. Roles

One orchestrator ("captain") runs the loop and is the only voice to the owner. Under it, each agent has exactly one job and signs its notes.

**Makers** (produce the video)

| Role | Owns |
|---|---|
| Writer | idea, angle, script, loop line back to the opening |
| Image | stills, real CC/PD photos, generated clips, credits |
| Audio | voice, music bed, SFX, -14 LUFS mix |
| Editor | cuts, timing, motion, loop join |
| Visuals | on-screen captions, colour, labels, safe zone, cover |
| Packaging | post caption, title, hashtags, pinned comment |

Long-form adds a showrunner (series bible, world rules), punch-up, continuity, art director, thumbnail/title and a retention analyst who predicts drop-off points in the first 30 s.

**Checkers** (each scores 0-10 and must write concrete fixes; "looks good" is not an answer)

| Checker | Question it answers |
|---|---|
| Creative | Is this a genuine "wait, is that true?" idea a 19-year-old would send to a friend? |
| Writer-checker | Statement opener in ≤ 2 s, a "but…" turn by ~8-10 s, ~3 words/s, no question opener, no outro |
| Director | A cut every ~2 s, frame 1 is the most striking true image, last frame matches the first for a loop |
| Image | Right subject (not "similar"), sharp, no AI artefacts or garbled text, licences recorded |
| Sound | Bed fits the energy and ducks under voice, SFX on cuts and reveals, -14 LUFS, no clipping, no dead air |
| Spelling & captions | On-screen words match the voice exactly, numbers consistent, inside the safe zone |
| Fact | Every number traced to a fetched source written next to the script |
| QA | Runs the automated checks and watches the render frame by frame on a 1 s contact sheet |
| Overall | Watches as a viewer, muted and with sound; compares head-to-head with the current quality base |

**Audience panel:** seven simulated viewer personas (a fast scroller, a curious learner, a visual snob, a sound-on listener, a sharer, a global viewer, and a model of the owner's own taste). Long-form swaps in a teen, a parent watching with a child (family-safe check) and a comedy fan.

**Senior critics:** a deliberately skeptical reviewer adds a block to every idea list, plan, script and pre-post report with its top three problems and a verdict of **BLOCK / FIX / GRUDGING PASS**; BLOCK stops the item. Before any concept it demands proof of demand (outlier videos or search data), a competition gap, and a one-line edge. A licence/legal reviewer signs every pre-post report as PASS or FLAG.

## 2. The loop

```mermaid
flowchart TD
    M[Makers build v1] --> C[Checkers score 0-10<br/>+ concrete fixes]
    C -->|any role < 9| F[Captain picks fixes,<br/>routes each to the ONE owning role]
    F --> R[Rebuild] --> C
    C -->|all >= 9, beats base,<br/>automated gate PASS| K[Captain final passes:<br/>is this the best we can make?]
    K -->|flaw| F
    K --> S[Rules gate<br/>every rule, yes/no + evidence]
    S -->|FAIL| F
    S --> P[Audience panel<br/>all 7 YES >= 9]
    P -->|feedback| F
    P --> O[Owner reviews and locks]
    O --> Q[Upload queue]
```

- **Rounds.** One round = every checker reviews → the captain picks fixes → rebuild. Up to **20 rounds**. The loop stops early only when **every role scores ≥ 9**, the Overall checker says it **beats the current base**, and the **automated gate prints PASS**. If a role is still below 9 after 20 rounds, the captain reports which one and why, plainly.
- **One owner per flaw.** Each fix goes to the single role that owns it, which fixes and re-checks before the captain looks again. This keeps rebuilds small and accountable.
- **Logged.** Every round is written to `crew_log.md` in the video's folder: round, each role's score and fixes, what changed.
- **Report.** The captain's message to the owner is one short note: the hook line, the lowest role score and its reason, what changed, and the ask to lock.
- **Human lock.** Only the owner marks a video LOCKED. Nothing is queued for posting without it.

## 3. PASS/FAIL gates

### 3.1 Automated pre-flight (`src/qa/quality_gate.py`)

Layered, scriptable checks. Every hard check must pass; the script writes `gate_report.md` and a `GATE_PASS` marker, and deletes the marker on any failure.

| Layer | Check |
|---|---|
| L1 files | `reel.mp4`, `cover.jpg`, `caption.txt` present |
| L2 format | 1080x1920, 30 fps, audio stream |
| L3 length | duration within the format's window (e.g. 35-45 s for a short sketch, 65-90 s for a story) |
| L4 loudness | integrated loudness -14 LUFS ± 0.6 |
| L5 speech | Whisper transcript vs script word match ≥ 0.95 (`whisper_check.py`) |
| L6 hard cuts | no hidden camera cuts inside b-roll segments (`clip_cuts.py` + `clip_cuts_rel.py`, run both) |
| L7 credits | every external asset has a licence and is commercial-safe |
| L8 review | every reviewer role ≥ 9 |

Format-specific gates live alongside it: a cover check (1080x1920, cover text 2-6 words, letters large enough to survive the 1:1 and 4:5 grid crops, no em dash or ellipsis), a caption-text check, a safe-zone check, and a **hook score ≥ 75** for the spoken opening line (rewrite below 75; never trade a true number for points).

### 3.2 Rules gate ("second brain")

The last gate before the owner sees a video, and again right before anything posts.

1. Runs the automated pre-flight in strict mode. There is no "legacy" flag: every rule applies to every video, no matter when it was built.
2. Walks the **rules ledger** (every rule the owner has set, newest wins) and answers each one yes/no **with evidence**: a timestamp in the video, a file, or a caption line. The answers go to `second_brain.md`.
3. **Re-checks the whole queue** within the hour whenever a new rule lands. A locked video that breaks a later rule does not post until it is fixed and re-locked.
4. **Waivers** are explicit: a `WAIVER` file must quote the owner's words and name the exact layer. Otherwise a failed hard check stays a FAIL.

### 3.3 The quality base

The newest video the owner locks becomes **the base**. The next video must match or beat it on every row of a scorecard before it can be marked READY:

| Row | Measure |
|---|---|
| Hook score | spoken hook ≥ 75 |
| Frame-1 wow | frame 1 is the most surprising true image of the story |
| Energy | voice settings and ~3 words/s; payoff lines land with a lift |
| Proof | real photos/clips at the moments that answer "is it true?" |
| Pace | longest shot ≤ 3.5 s; total length in the format window |
| Gates | Whisper ≥ 0.95, -14 LUFS, safe zone PASS, caption text PASS |
| Packaging | searchable first caption line, one share line, title + cover text agree |
| One-listen | read aloud once, every sentence can be pictured; one idea |

If a video cannot reach the base on a row, the captain says which row and why. A miss is never hidden.

## 4. How the system learns

- **Lessons file.** Every role reads a shared `LESSONS.md` before every build and every upload, and adds a line each time something slips.
- **Nightly huddle.** Each role reports what it learned that day (post results, panel notes, comment wins, outlier finds). The captain writes the key notes to a team-notes file and turns them into either a new rule in the ledger or tomorrow's tasks.
- **Decisions are explicit.** When the owner gives an instruction, a senior reviewer first judges it (right, overkill, risky), states what is adopted, changed or skipped, and logs skipped items with the reason.
- **Format templates are versioned.** Long-form scripts pick from named hook templates (contrast number, in media res, impossible fact, question with stake, listing-voice twist) and record which one was used, so repetition across episodes is visible.

## 5. Mapping to the code

| Workflow step | Code |
|---|---|
| Script with timing markers | `examples/pro_reel.json`, `src/pilots/animated_short/lines.py` |
| Voice + word timings | `src/tts/backends.py`, `src/pilots/*/tts.py` |
| Build | `src/reels/*.py`, `src/pilots/*/render.py`, `audio.py` |
| Frame-by-frame review | `pro_reel.py review`, `contact_sheet.py`, `sheets.sh`, `sheet.py` |
| Speech check | `src/qa/whisper_check.py` |
| B-roll check | `src/qa/clip_cuts.py`, `src/qa/clip_cuts_rel.py` |
| Licence record | `src/media/media_fetch.py` → `credits.json` |
| Automated gate | `src/qa/quality_gate.py` |
| Queue | `src/upload/drive_sync.py` |
