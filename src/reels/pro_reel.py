#!/usr/bin/env python3
"""
pro_reel.py — spec-driven faceless short-form video pipeline (1080x1920, 30 fps, H.264 + AAC).

    script + shots (spec.json)  ->  voice (edge-tts, word timings)  ->  real page captures (Playwright, DPR 3)
                                ->  frame renderer (PIL: chapters, page pans/zooms, highlights, cursor, captions)
                                ->  SFX (synthesised, license-clean)  ->  mux + loudness  ->  review frames + cover

USAGE (each stage is a short job; run in order):
    python3 pro_reel.py SPEC voice       # TTS -> build/voice.mp3 + build/timeline.json (word + marker times)
    python3 pro_reel.py SPEC capture     # screenshots -> build/cap_<page>.png + .json (phrase rectangles)
    python3 pro_reel.py SPEC render 0 2  # render part 0 of 2 (run parts in separate calls or `render all`)
    python3 pro_reel.py SPEC render 1 2
    python3 pro_reel.py SPEC mux         # concat parts + SFX + loudnorm voice -> <out_dir>/reel.mp4
    python3 pro_reel.py SPEC review      # frame every 2 s -> build/review/*.jpg + contact sheet build/review_sheet.jpg
    python3 pro_reel.py SPEC cover       # <out_dir>/cover.jpg from spec["cover"]
    python3 pro_reel.py SPEC still 3.2   # one frame at t=3.2 s -> build/still.png (fast iteration)

SPEC (JSON) keys
  out_dir              output folder (reel.mp4, cover.jpg; build/ inside it)
  voice, rate          edge-tts voice (default en-US-AndrewMultilingualNeural) and rate ("+8%")
  hook                 [["FREE","FOR"],["STUDENTS"]] lines of words shown in the top band all reel; words in
                       hook_accent get lime.  hook_accent: ["FREE"]
  countdown_pill       {"text":"9 DAYS LEFT","at":"@deadline"}  pill under the hook from that marker on
  script               list of lines. Inline syntax:
                         {@name}            marker: time of the next spoken word (shots/highlights hang on these)
                         [DISPLAY|spoken]   caption shows DISPLAY, voice reads "spoken" ($19.99 -> nineteen ninety-nine)
                         line starting "~"  caption style = serif italic (else bold caps)
  pages                {key:{"url":..,"phrases":[..],"expand":["FAQ question text",..]}}  captured at 412 css px, DPR 3
  shots                ordered list; each has "at" ("@marker", "@marker+1.3", or seconds) and "type":
     page:      page, focus (phrase), zoom [z0,z1], anchor (0..1 of visible area, default .38), scroll_from (css px,
                animates in), chip ("01 · US · AI PRO"), hl [{p:phrase, at, style: mark|strike|box|under}],
                cursor {to: phrase, at, click: true, from:[x,y]}, sticker {old:"$19.99/mo", new:"$0", at, pos, rot},
                punch {at, zoom, p}  (mid-shot snap-zoom onto phrase p = a second "cut"), tag {text, at, pos} (lime pill)
     chapter:   n, N, title, label, accent ("lime"|"blue")
     bigtype:   kicker (mono), old (struck), new (accent), serif (italic line)
     countdown: from, to, label, sub
     cta:       kicker, word, serif, sub
  cover                {"t": s, "shift": 260, "kicker": "..."}  hook frame, no captions, shifted into the 3:4 grid crop
  Daily run: copy a spec.json, rewrite script/pages/shots, then voice -> capture -> render 0..3 of 4 (4 parallel
  procs ~25 s total) -> mux -> review (read build/review_sheet.jpg, fix, re-render) -> cover. Check phrases print no
  'missing' at capture; a missing phrase aborts render with its name.

Layout (IG safe zones): hook band y 0-430; page panel x 28-1052 from y 430 (fades dark from y 1180);
captions centred x=500, y~1390 (clear of bottom 320 px and right 140 px); watermark y 1540.
Design: dark #111316, lime #C6FF3D, second accent blue #6EA8FF. Hard cuts only (4-frame punch-in), no crossfades.
Fonts ($FONTS_DIR, OFL): Poppins Black/ExtraBold (punch caps), Instrument Serif Italic (serif lines), JetBrains Mono (kickers).
Network note: behind an authenticating proxy, Chromium picks it up from HTTPS_PROXY; --disable-http2 avoids h2 hangs on some sites.
"""
import asyncio, json, math, os, re, subprocess, sys, wave
from urllib.parse import urlparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.environ.get("FONTS_DIR", os.path.join(HERE, "..", "..", "assets", "fonts"))
W, H, FPS = 1080, 1920, 30
BG = (17, 19, 22); LIME = (198, 255, 61); BLUE = (110, 168, 255); WHITE = (255, 255, 255)
GREY = (150, 156, 166); RED = (255, 77, 77); PANEL = (24, 27, 32)
PX0, PY0, PW = 28, 430, 1024          # page panel
PH = H - PY0
CAP_Y, CAP_X, CAP_MAXW = 1385, 500, 860
ACC = {"lime": LIME, "blue": BLUE}

_fc = {}
def font(name, size):
    k = (name, size)
    if k not in _fc:
        path = {"black": "Poppins-Black.ttf", "xbold": "Poppins-ExtraBold.ttf", "semi": "Poppins-SemiBold.ttf",
                "serif": "InstrumentSerif-Italic.ttf", "mono": "JetBrainsMono[wght].ttf"}[name]
        f = ImageFont.truetype(os.path.join(FONTS, path), size)
        if name == "mono":
            try: f.set_variation_by_axes([700])
            except Exception: pass
        _fc[k] = f
    return _fc[k]

ease = lambda x: 0.5 - 0.5 * math.cos(math.pi * max(0, min(1, x)))
eout = lambda x: 1 - (1 - max(0, min(1, x))) ** 3
def back(x):  # overshoot pop
    x = max(0, min(1, x)); c = 1.7; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2

# ------------------------------------------------------------------ spec / paths
if len(sys.argv) < 3: sys.exit(__doc__)
SPEC_PATH = sys.argv[1]; SPEC = json.load(open(SPEC_PATH))
OUT = SPEC["out_dir"]; B = os.path.join(OUT, "build"); os.makedirs(B, exist_ok=True)

def pw_proxy():
    v = next((os.getenv(k) for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy") if os.getenv(k)), None)
    if not v: return None
    u = urlparse(v); d = {"server": f"{u.scheme}://{u.hostname}:{u.port}"}
    if u.username: d.update(username=u.username, password=u.password or "")
    return d

# ------------------------------------------------------------------ script parsing
def parse_script():
    """-> pieces: list of dict(kind word|marker, spoken, display, style, line, group)"""
    pieces = []; gid = 0
    for li, raw in enumerate(SPEC["script"]):
        style = "serif" if raw.startswith("~") else "caps"; line = raw.lstrip("~")
        for m in re.finditer(r"\{@([\w-]+)\}|\[([^|\]]+)\|([^\]]+)\]|(\S+)", line):
            if m.group(1): pieces.append(dict(kind="marker", name=m.group(1))); continue
            if m.group(2):
                gid += 1; disp, spoken = m.group(2), m.group(3)
                # trailing punctuation right after ] stays attached via next token, fine
                for k, sw in enumerate(spoken.split()):
                    pieces.append(dict(kind="word", spoken=sw, display=disp if k == 0 else None, group=gid, style=style, line=li))
                continue
            tok = m.group(4); gid += 1
            # punctuation glued after a ] group, e.g. "[$0|zero]." -> attach to previous display
            if re.fullmatch(r"[.,!?;:]+", tok) and pieces and pieces[-1]["kind"] == "word":
                g = pieces[-1]["group"]
                for p in pieces:
                    if p.get("group") == g and p.get("display"): p["display"] += tok
                continue
            pieces.append(dict(kind="word", spoken=tok, display=tok, group=gid, style=style, line=li))
    return pieces

# ------------------------------------------------------------------ stage: voice
def stage_voice():
    for k in [k for k in os.environ if k.lower() in ("http_proxy", "https_proxy", "all_proxy")]: os.environ.pop(k)
    import edge_tts
    pieces = parse_script(); words = [p for p in pieces if p["kind"] == "word"]
    # spoken string with char spans
    spans = []; s = ""
    lines = {}
    for p in words: lines.setdefault(p["line"], []).append(p)
    for li in sorted(lines):
        for p in lines[li]:
            st = len(s); s += p["spoken"]; spans.append((st, len(s), p)); s += " "
        s = s.rstrip() + "\n"
    text = s.strip()
    voice = SPEC.get("voice", "en-US-AndrewMultilingualNeural"); rate = SPEC.get("rate", "+8%")
    mp3 = os.path.join(B, "voice.mp3")
    async def go():
        for attempt in range(5):
            try:
                c = edge_tts.Communicate(text, voice, rate=rate, proxy=None, boundary="WordBoundary"); ev = []
                with open(mp3, "wb") as f:
                    async for ch in c.stream():
                        if ch["type"] == "audio": f.write(ch["data"])
                        elif ch["type"] == "WordBoundary":
                            st = ch["offset"] / 1e7; ev.append((ch["text"], st, st + ch["duration"] / 1e7))
                return ev
            except Exception as e:
                print("retry", attempt, type(e).__name__); await asyncio.sleep(3 * (attempt + 1))
        sys.exit("edge-tts failed 5x")
    ev = asyncio.run(go())
    # align boundary events to pieces by char position
    cur = 0
    for wtxt, st, en in ev:
        i = text.find(wtxt, cur)
        if i < 0: i = text.lower().find(wtxt.lower(), cur)
        if i < 0: continue
        cur = i + len(wtxt)
        for a, b, p in spans:
            if a < cur and b > i:
                p.setdefault("t0", st); p["t1"] = en
    # fill gaps (rare) by interpolation
    last = 0
    for p in words:
        if "t0" not in p: p["t0"] = last; p["t1"] = last + 0.15
        last = p["t1"]
    # caption units = groups
    units = []
    for p in words:
        if units and units[-1]["group"] == p["group"]:
            units[-1]["t1"] = p["t1"]
        else:
            units.append(dict(group=p["group"], text=p["display"], t0=p["t0"], t1=p["t1"], style=p["style"], line=p["line"]))
    markers = {}; pend = []
    for p in pieces:
        if p["kind"] == "marker": pend.append(p["name"])
        else:
            for n in pend: markers[n] = p.get("t0", 0)
            pend = []
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3],
                               capture_output=True, text=True).stdout)
    json.dump(dict(units=units, markers=markers, voice_dur=dur, text=text), open(os.path.join(B, "timeline.json"), "w"), indent=1)
    nw = len(text.split())
    print(f"voice {dur:.2f}s, {nw} words, {nw/dur:.2f} w/s; markers:", {k: round(v, 2) for k, v in markers.items()})

# ------------------------------------------------------------------ stage: capture
JS_RECTS = """(phrases)=>{const out={};for(const ph of phrases){const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;out[ph]=null;
const norm=s=>s.replace(/\\s+/g,' ');
while(n=w.nextNode()){const t=norm(n.textContent);const i=t.indexOf(ph);if(i<0)continue;const st=getComputedStyle(n.parentElement);
if(st.visibility=='hidden'||st.display=='none')continue; if(t.length!=n.textContent.length)continue;
const r=document.createRange();r.setStart(n,i);r.setEnd(n,i+ph.length);const rs=[...r.getClientRects()].filter(x=>x.width>0);if(!rs.length)continue;
out[ph]=rs.map(x=>[x.left+scrollX,x.top+scrollY,x.width,x.height]);break;}}return out;}"""
JS_EXPAND = """(qs)=>{let n=0;for(const q of qs){const el=[...document.querySelectorAll('*')].filter(e=>e.children.length==0&&e.textContent.includes(q))[0];if(!el)continue;
let t=el;while(t&&!(t.tagName=='BUTTON'||t.tagName=='SUMMARY'||t.getAttribute('role')=='button'||t.hasAttribute('aria-expanded')))t=t.parentElement;
const tgt=t||el; if(tgt.getAttribute&&tgt.getAttribute('aria-expanded')=='true')continue; tgt.click();n++;}return n}"""
def stage_capture(only=None):
    from playwright.async_api import async_playwright
    async def main():
        async with async_playwright() as p:
            b = await p.chromium.launch(proxy=pw_proxy(), args=["--disable-http2", "--disable-quic"])
            for key, pg_spec in SPEC["pages"].items():
                if only and key != only: continue
                c = await b.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=3, is_mobile=True,
                                        has_touch=True, ignore_https_errors=True, locale="en-US")
                pg = await c.new_page()
                await pg.goto(pg_spec["url"], wait_until="domcontentloaded", timeout=45000); await pg.wait_for_timeout(5000)
                if pg_spec.get("expand"):
                    print(key, "expanded", await pg.evaluate(JS_EXPAND, pg_spec["expand"])); await pg.wait_for_timeout(1200)
                h = await pg.evaluate("document.documentElement.scrollHeight")
                for y in range(0, h, 600): await pg.evaluate(f"scrollTo(0,{y})"); await pg.wait_for_timeout(180)
                await pg.evaluate("scrollTo(0,0)"); await pg.wait_for_timeout(1500)
                await pg.screenshot(path=os.path.join(B, f"cap_{key}.png"), full_page=True)
                r = await pg.evaluate(JS_RECTS, pg_spec["phrases"])
                json.dump(dict(url=pg.url, rects=r), open(os.path.join(B, f"cap_{key}.json"), "w"), indent=0)
                miss = [k for k, v in r.items() if not v]
                print(key, pg.url, "h", h, "missing:", miss); await c.close()
            await b.close()
    asyncio.run(main())

# ------------------------------------------------------------------ timing helpers
TL = None; PAGES = {}; SHOTS = []
def load():
    global TL, SHOTS
    TL = json.load(open(os.path.join(B, "timeline.json")))
    for k in SPEC["pages"]:
        PAGES[k] = dict(img=Image.open(os.path.join(B, f"cap_{k}.png")).convert("RGB"),
                        rects=json.load(open(os.path.join(B, f"cap_{k}.json")))["rects"])
    SHOTS = []
    for s in SPEC["shots"]:
        s = dict(s); s["t0"] = T(s["at"]); SHOTS.append(s)
    SHOTS.sort(key=lambda s: s["t0"])
    for i, s in enumerate(SHOTS): s["t1"] = SHOTS[i + 1]["t0"] if i + 1 < len(SHOTS) else total_dur()
def T(at, base=0.0):
    if isinstance(at, (int, float)): return float(at)
    m = re.fullmatch(r"@([\w-]+)([+-][\d.]+)?", at)
    if m: return max(0.0, TL["markers"][m.group(1)] + float(m.group(2) or 0) - 0.03)
    if at.startswith("+"): return base + float(at[1:])
    return float(at)
def total_dur(): return TL["voice_dur"] + SPEC.get("tail", 0.8)

def prect(page, phrase):
    r = PAGES[page]["rects"].get(phrase)
    if not r: raise SystemExit(f"phrase not captured on {page}: {phrase!r}")
    return [[v * 3 for v in q] for q in r]   # css -> screenshot px
def union(rs):
    x0 = min(r[0] for r in rs); y0 = min(r[1] for r in rs); x1 = max(r[0] + r[2] for r in rs); y1 = max(r[1] + r[3] for r in rs)
    return x0, y0, x1, y1

# ------------------------------------------------------------------ drawing primitives
def text_c(d, xy, s, f, fill, anchor="mm", stroke=0, sfill=(0, 0, 0), spacing=0):
    if spacing:
        tw = sum(d.textlength(ch, font=f) for ch in s) + spacing * (len(s) - 1)
        x = xy[0] - tw / 2 if anchor[0] == "m" else xy[0]
        for ch in s:
            d.text((x, xy[1]), ch, font=f, fill=fill, anchor="l" + anchor[1]); x += d.textlength(ch, font=f) + spacing
        return tw
    d.text(xy, s, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=sfill)

def draw_cursor(im, x, y, press=0.0):
    d = ImageDraw.Draw(im)
    sc = 1.9 * (1 - 0.12 * press)
    pts = [(0, 0), (0, 25), (6, 19.5), (10.5, 29), (14.5, 27.2), (10.2, 18), (18, 18)]
    P = [(x + px * sc, y + py * sc) for px, py in pts]
    d.polygon([(a + 3, b + 4) for a, b in P], fill=(0, 0, 0, 90))
    d.polygon(P, fill=(255, 255, 255), outline=(0, 0, 0), width=3)

def ripple(im, x, y, k):
    if not (0 < k < 1): return
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov); r = 18 + 70 * eout(k)
    d.ellipse((x - r, y - r, x + r, y + r), outline=LIME + (int(255 * (1 - k)),), width=7)
    im.alpha_composite(ov)

def rounded_mask(w, h, r):
    m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255); return m
PANEL_MASK = None

# ------------------------------------------------------------------ shot renderers (draw into panel area of RGBA frame)
def page_view(s, lt, dur, punch):
    pg = PAGES[s["page"]]; img = pg["img"]
    z0, z1 = s.get("zoom", [1.2, 1.3]); z = z0 + (z1 - z0) * ease(lt / max(dur, 0.01))
    z *= 1 + 0.07 * (1 - eout(punch))            # hard-cut punch-in
    if isinstance(s["focus"], str): fx0, fy0, fx1, fy1 = union(prect(s["page"], s["focus"]))
    else: fx0 = fx1 = s["focus"][0] * 3; fy0 = fy1 = s["focus"][1] * 3
    fx, fy = (fx0 + fx1) / 2, (fy0 + fy1) / 2
    if s.get("scroll_from"): fy += s["scroll_from"] * 3 * (1 - ease(lt / s.get("scroll_t", 0.9)))
    pu = s.get("punch"); pk = 0.0
    if pu:  # mid-shot snap zoom onto a phrase (reads as a second hard cut)
        pk = eout((s["t0"] + lt - T(pu["at"], s["t0"])) / 0.16)
        if pk > 0:
            px0, py0, px1, py1 = union(prect(s["page"], pu.get("p", s["focus"])))
            z = z + (pu["zoom"] * (1 + 0.03 * ease((s["t0"] + lt - T(pu["at"], s["t0"])) / 2)) - z) * pk
            fx = fx + ((px0 + px1) / 2 - fx) * pk; fy = fy + ((py0 + py1) / 2 - fy) * pk
            fx0, fx1 = px0, px1
    sc = PW * z / img.width
    cw, ch = img.width / z, PH / sc
    anchor = s.get("anchor", 0.27)
    x0 = (img.width - cw) / 2 if pk == 0 else fx - cw / 2       # keep lines whole: centre on page, shift only if needed
    if fx0 < x0 + 20: x0 = fx0 - 20
    if fx1 > x0 + cw - 20: x0 = fx1 - cw + 20
    x0 = min(max(0, x0), img.width - cw); y0 = min(max(0, fy - anchor * ch), img.height - ch)
    crop = img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((PW, PH), Image.BILINEAR)
    def tr(px, py): return PX0 + (px - x0) * sc, PY0 + (py - y0) * sc
    return crop, tr, sc

def draw_page(fr, s, t):
    lt = t - s["t0"]; dur = s["t1"] - s["t0"]
    crop, tr, sc = page_view(s, lt, dur, lt / 0.13)
    # highlights (marker style uses multiply so the page text stays crisp)
    for h in s.get("hl", []):
        ht = T(h["at"], s["t0"]) if "at" in h else s["t0"] + 0.15
        k = (t - ht) / 0.28
        if k <= 0: continue
        style = h.get("style", "mark"); rs = prect(s["page"], h["p"])
        for i, r in enumerate(rs):
            kk = eout(k - i * 0.6)
            if kk <= 0: continue
            ax, ay = tr(r[0], r[1]); bx, by = tr(r[0] + r[2], r[1] + r[3])
            ax -= PX0; bx -= PX0; ay -= PY0; by -= PY0; pad = 6 * sc / 2.2
            if style == "mark":
                x1 = ax - pad + (bx - ax + 2 * pad) * kk
                reg = (int(ax - pad), int(ay - pad * 0.3), int(x1), int(by + pad * 0.3))
                if reg[2] > reg[0] and reg[3] > reg[1]:
                    sub = crop.crop(reg); col = Image.new("RGB", sub.size, (215, 255, 110))
                    crop.paste(ImageChops.multiply(sub, col), reg[:2])
            elif style in ("strike", "under"):
                d = ImageDraw.Draw(crop); yy = (ay + by) / 2 if style == "strike" else by + 2
                d.line((ax - pad, yy, ax - pad + (bx - ax + 2 * pad) * kk, yy), fill=RED if style == "strike" else (120, 200, 0),
                       width=max(5, int(3.2 * sc / 2.2 * 2)))
            elif style == "box":
                d = ImageDraw.Draw(crop); a = int(255 * kk)
                d.rounded_rectangle((ax - 2 * pad, ay - 2 * pad, bx + 2 * pad, by + 2 * pad), 14, outline=(60, 120, 255), width=6)
    fr.paste(crop, (PX0, PY0), PANEL_MASK)
    # cursor
    cu = s.get("cursor")
    if cu:
        ct = T(cu["at"], s["t0"]) if "at" in cu else s["t0"] + 0.2
        r = union(prect(s["page"], cu["to"])); tx, ty = tr((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        sx, sy = cu.get("from", [900, 1250])
        k = ease((t - ct) / 0.55); x = sx + (tx - sx) * k; y = sy + (ty - sy) * k
        arc = math.sin(math.pi * k) * -60; x += arc * 0.3; y += arc
        press = 0.0
        if cu.get("click", True):
            kc = (t - ct - 0.6) / 0.45; ripple(fr, tx, ty, kc); press = 1.0 if 0 < kc < 0.15 else 0.0
        draw_cursor(fr, x, y, press)
    # sticker (price struck -> new)
    st = s.get("sticker")
    if st: draw_sticker(fr, st, t - T(st.get("at", s["t0"]), s["t0"]))
    tg = s.get("tag")
    if tg: draw_tag(fr, tg, t - T(tg.get("at", s["t0"]), s["t0"]))
    if s.get("chip"): draw_chip(fr, s["chip"], s.get("accent", "lime"))

def draw_chip(fr, text, accent):
    d = ImageDraw.Draw(fr); f = font("mono", 30); tw = sum(d.textlength(c, font=f) for c in text) + 3 * (len(text) - 1)
    x0, y0 = PX0 + 24, PY0 + 52
    d.rounded_rectangle((x0, y0, x0 + tw + 44, y0 + 56), 28, fill=(17, 19, 22, 235))
    d.ellipse((x0 + 16, y0 + 22, x0 + 28, y0 + 34), fill=ACC[accent])
    text_c(d, (x0 + 38, y0 + 29), text, f, WHITE, anchor="lm", spacing=3)

def draw_sticker(fr, st, lt):
    if lt < 0: return
    w, h = 560, 260; card = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
    d.rounded_rectangle((8, 8, w - 8, h - 8), 40, fill=(17, 19, 22, 245), outline=LIME, width=5)
    f_old = font("xbold", 70); f_new = font("black", 116)
    text_c(d, (w / 2, 72), st["old"], f_old, (170, 175, 185))
    tw = d.textlength(st["old"], font=f_old); ks = eout((lt - 0.25) / 0.25)
    if ks > 0: d.line((w / 2 - tw / 2 - 10, 76, w / 2 - tw / 2 - 10 + (tw + 20) * ks, 66), fill=RED, width=10)
    kn = (lt - 0.45) / 0.22
    if kn > 0:
        sc = back(kn); f2 = font("black", max(10, int(116 * sc)))
        text_c(d, (w / 2, 178), st["new"], f2, LIME)
    k = back(lt / 0.22); cw = max(2, int(w * k)); chh = max(2, int(h * k))
    card = card.resize((cw, chh), Image.BILINEAR).rotate(st.get("rot", -5), expand=True, resample=Image.BICUBIC)
    cx, cy = st.get("pos", [700, 1060]); fr.alpha_composite(card, (int(cx - card.width / 2), int(cy - card.height / 2)))

def draw_tag(fr, tg, lt):
    if lt < 0: return
    f = font("black", 64); d0 = ImageDraw.Draw(fr); tw = d0.textlength(tg["text"], font=f); w, h = int(tw + 90), 120
    card = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 60, fill=LIME); text_c(d, (w / 2, h / 2 + 4), tg["text"], f, BG)
    k = back(lt / 0.22); card = card.resize((max(2, int(w * k)), max(2, int(h * k)))).rotate(tg.get("rot", -3), expand=True, resample=Image.BICUBIC)
    cx, cy = tg.get("pos", [500, 1090]); fr.alpha_composite(card, (int(cx - card.width / 2), int(cy - card.height / 2)))

def panel_bg(fr):
    ImageDraw.Draw(fr).rounded_rectangle((PX0, PY0, PX0 + PW, H + 60), 44, fill=PANEL)

def draw_chapter(fr, s, t):
    lt = t - s["t0"]; panel_bg(fr); d = ImageDraw.Draw(fr); acc = ACC[s.get("accent", "lime")]
    cy = PY0 + 330
    k = back(lt / 0.2); f = font("black", max(10, int(400 * (0.75 + 0.25 * k))))
    num = f"{s['n']:02d}"
    text_c(d, (W / 2, cy), num, f, acc)
    ky = eout((lt - 0.08) / 0.25)
    text_c(d, (W / 2, cy + 270 + 40 * (1 - ky)), s["title"], font("xbold", 92), WHITE)
    km = eout((lt - 0.18) / 0.25)
    if km > 0: text_c(d, (W / 2, cy + 370), s["label"], font("mono", 38), (190, 196, 205), anchor="mm", spacing=9)
    # dash progress
    N = s["N"]; dw, gap = 64, 16; x = W / 2 - (N * dw + (N - 1) * gap) / 2
    for i in range(N):
        d.rounded_rectangle((x, cy + 440, x + dw, cy + 450), 5, fill=acc if i < s["n"] else (70, 75, 84)); x += dw + gap

def draw_bigtype(fr, s, t):
    lt = t - s["t0"]; panel_bg(fr); d = ImageDraw.Draw(fr); cy = PY0 + 360
    if s.get("kicker"): text_c(d, (W / 2, cy - 240), s["kicker"], font("mono", 40), (190, 196, 205), spacing=8)
    fo = font("black", 170); text_c(d, (W / 2, cy - 80), s["old"], fo, (120, 126, 136))
    tw = d.textlength(s["old"], font=fo); ks = eout((lt - 0.2) / 0.3)
    if ks > 0: d.line((W / 2 - tw / 2 - 16, cy - 70, W / 2 - tw / 2 - 16 + (tw + 32) * ks, cy - 96), fill=RED, width=18)
    kn = (lt - 0.5) / 0.22
    if kn > 0: text_c(d, (W / 2, cy + 140), s["new"], font("black", max(10, int(250 * back(kn)))), LIME)
    if s.get("serif") and lt > 0.8: text_c(d, (W / 2, cy + 330), s["serif"], font("serif", 84), WHITE)

def draw_countdown(fr, s, t):
    lt = t - s["t0"]; panel_bg(fr); d = ImageDraw.Draw(fr); cy = PY0 + 330
    k = eout(lt / 0.9); n = round(s["from"] + (s["to"] - s["from"]) * k)
    # flip tiles
    txt = f"{n:02d}"; tw, th = 250, 330; gap = 26; x = W / 2 - tw - gap / 2
    for ch in txt:
        d.rounded_rectangle((x, cy - th / 2, x + tw, cy + th / 2), 34, fill=(34, 38, 45))
        d.line((x, cy, x + tw, cy), fill=(17, 19, 22), width=6)
        text_c(d, (x + tw / 2, cy + 6), ch, font("black", 270), LIME if lt > 0.9 else WHITE); x += tw + gap
    text_c(d, (W / 2, cy + 250), s["label"], font("xbold", 84), WHITE)
    if s.get("sub"): text_c(d, (W / 2, cy + 340), s["sub"], font("mono", 36), (190, 196, 205), spacing=8)

def draw_cta(fr, s, t):
    lt = t - s["t0"]; panel_bg(fr); d = ImageDraw.Draw(fr); cy = PY0 + 300
    text_c(d, (W / 2, cy - 150), s["kicker"], font("mono", 42), (190, 196, 205), spacing=12)
    k = back(lt / 0.22); f = font("black", max(10, int(190 * (0.7 + 0.3 * k))))
    bw = d.textlength(s["word"], font=f) + 90
    d.rounded_rectangle((W / 2 - bw / 2, cy - 115, W / 2 + bw / 2, cy + 125), 60, fill=LIME)
    text_c(d, (W / 2, cy + 8), s["word"], f, (17, 19, 22))
    if lt > 0.35: text_c(d, (W / 2, cy + 235), s["serif"], font("serif", 86), WHITE)
    if s.get("sub") and lt > 0.7:
        text_c(d, (W / 2, cy + 345), s["sub"], font("mono", 34), LIME, spacing=6)

RENDER = dict(page=draw_page, chapter=draw_chapter, bigtype=draw_bigtype, countdown=draw_countdown, cta=draw_cta)

# ------------------------------------------------------------------ top band, captions
def draw_top(fr, t):
    d = ImageDraw.Draw(fr); f = font("black", 128); acc = set(SPEC.get("hook_accent", []))
    y = 175
    for line in SPEC["hook"]:
        words = line; sp = 30; tw = sum(d.textlength(w, font=f) for w in words) + sp * (len(words) - 1); x = W / 2 - tw / 2
        for w in words:
            d.text((x, y), w, font=f, fill=LIME if w in acc else WHITE, anchor="lm"); x += d.textlength(w, font=f) + sp
        y += 132
    cp = SPEC.get("countdown_pill")
    if cp and t >= T(cp["at"]):
        k = back((t - T(cp["at"])) / 0.22); f2 = font("mono", int(40 * max(0.3, k)))
        txt = cp["text"]; tw = sum(d.textlength(c, font=f2) for c in txt) + 4 * (len(txt) - 1); w = tw + 84; x0 = W / 2 - w / 2; y0 = PY0 - 34
        d.rounded_rectangle((x0, y0, x0 + w, y0 + 66), 33, fill=RED)
        blink = (int(t * 2) % 2 == 0)
        d.ellipse((x0 + 22, y0 + 27, x0 + 36, y0 + 41), fill=WHITE if blink else RED)
        text_c(d, (x0 + 50, y0 + 34), txt, f2, WHITE, anchor="lm", spacing=4)

CHUNKS = None
def build_chunks():
    units = TL["units"]; chunks = []; cur = []
    dd = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for i, u in enumerate(units):
        cur.append(u); nxt = units[i + 1] if i + 1 < len(units) else None
        f = font("black", 86) if u["style"] == "caps" else font("serif", 104)
        txt = " ".join(c["text"] if c["style"] == "serif" else c["text"].upper() for c in cur)
        brk = (not nxt or len(cur) >= (3 if u["style"] == "caps" else 4) or u["text"][-1:] in ".,!?:" or nxt["line"] != u["line"]
               or nxt["t0"] - u["t1"] > 0.4 or nxt["style"] != u["style"])
        if nxt and not brk:
            t2 = txt + " " + (nxt["text"] if nxt["style"] == "serif" else nxt["text"].upper())
            if dd.textlength(t2, font=f) > CAP_MAXW: brk = True
        if brk and nxt and len(cur) > 1 and cur[-1]["text"].lower() in STOP and cur[-1]["text"][-1:] not in ".,!?:":
            chunks.append(cur[:-1]); cur = [cur[-1]]; continue
        if brk: chunks.append(cur); cur = []
    return chunks
STOP = {"a", "an", "the", "of", "to", "and", "so", "for", "in", "it's", "i'll", "you", "your", "is", "but", "with"}

def draw_captions(fr, t):
    for ci, c in enumerate(CHUNKS):
        st = c[0]["t0"]; en = CHUNKS[ci + 1][0]["t0"] if ci + 1 < len(CHUNKS) else c[-1]["t1"] + 0.5
        en = min(en, c[-1]["t1"] + 0.6)
        if not (st <= t < en): continue
        d = ImageDraw.Draw(fr); serif = c[0]["style"] == "serif"
        f = font("serif", 104) if serif else font("black", 86)
        words = [(u["text"].strip() if serif else u["text"].upper().strip()) for u in c]
        words = [w.rstrip(",.") if not serif else w for w in words]
        sp = 22; widths = [d.textlength(w, font=f) for w in words]; tw = sum(widths) + sp * (len(words) - 1)
        x = CAP_X - tw / 2; kin = eout((t - st) / 0.12)
        for w, u, ww in zip(words, c, widths):
            active = u["t0"] <= t < (u["t1"] + 0.05)
            col = LIME if active else WHITE
            yy = CAP_Y + (1 - kin) * 18
            if active and not serif:
                s = 1 + 0.12 * (1 - eout((t - u["t0"]) / 0.1)); fa = font("black", int(86 * s))
                d.text((x + ww / 2, yy), w, font=fa, fill=col, anchor="mm", stroke_width=9, stroke_fill=(0, 0, 0))
            else:
                d.text((x + ww / 2, yy), w, font=f, fill=col, anchor="mm", stroke_width=0 if serif else 9, stroke_fill=(0, 0, 0))
            x += ww + sp
        return

GRAD = None
def frame_at(t):
    global GRAD
    fr = Image.new("RGBA", (W, H), BG + (255,))
    shot = next((s for s in SHOTS if s["t0"] <= t < s["t1"]), SHOTS[-1])
    RENDER[shot["type"]](fr, shot, t)
    if GRAD is None:
        g = np.zeros((H, W, 4), np.uint8); g[..., :3] = BG
        ys = np.arange(H); a = np.clip((ys - 1120) / 210, 0, 1) * 0.96
        g[..., 3] = (a[:, None] * 255).astype(np.uint8); GRAD = Image.fromarray(g, "RGBA")
    fr.alpha_composite(GRAD)
    draw_top(fr, t); draw_captions(fr, t)
    d = ImageDraw.Draw(fr); text_c(d, (60, 1545), SPEC.get("watermark", os.environ.get("WATERMARK", "@yourhandle")), font("mono", 28), (120, 126, 136), anchor="lm", spacing=2)
    return fr.convert("RGB")

def init_render():
    global PANEL_MASK, CHUNKS
    load(); PANEL_MASK = rounded_mask(PW, PH, 44); CHUNKS = build_chunks()

# ------------------------------------------------------------------ stage: render / still
def stage_render(part, nparts):
    init_render(); n = int(round(total_dur() * FPS)); per = math.ceil(n / nparts)
    a, b = part * per, min(n, (part + 1) * per)
    out = os.path.join(B, f"part{part}.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    for i in range(a, b): ff.stdin.write(frame_at(i / FPS).tobytes())
    ff.stdin.close(); ff.wait(); print("part", part, a, b, "->", out)

# ------------------------------------------------------------------ SFX (synthesised, license-clean)
SR = 48000
def sfx_whoosh(d=0.32):
    n = int(SR * d); x = np.random.randn(n); t = np.linspace(0, 1, n)
    out = np.zeros(n); y = 0; 
    cut = 0.02 + 0.25 * np.sin(np.pi * t)            # sweeping one-pole lowpass
    for i in range(n): y += cut[i] * (x[i] - y); out[i] = y
    env = np.sin(np.pi * t) ** 1.5; return out * env / (np.abs(out).max() + 1e-9)
def sfx_pop(f0=950, f1=520, d=0.07):
    t = np.arange(int(SR * d)) / SR; f = np.linspace(f0, f1, len(t)); ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 55)
def sfx_tick(): t = np.arange(int(SR * 0.025)) / SR; return np.random.randn(len(t)) * np.exp(-t * 300) * 0.8 + np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 200)
def sfx_click(): t = np.arange(int(SR * 0.04)) / SR; return np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 180) + np.random.randn(len(t)) * np.exp(-t * 400) * .5
def sfx_hit(d=0.6):
    t = np.arange(int(SR * d)) / SR; f = 90 * np.exp(-t * 6) + 45
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5) + np.random.randn(len(t)) * np.exp(-t * 60) * 0.3

def stage_mux():
    load()
    parts = sorted(p for p in os.listdir(B) if re.fullmatch(r"part\d+\.mp4", p))
    open(os.path.join(B, "parts.txt"), "w").write("".join(f"file '{p}'\n" for p in parts))
    dur = total_dur(); buf = np.zeros(int(SR * (dur + 1)))
    def add(sig, at, gain):
        i = int(at * SR); j = min(len(buf), i + len(sig)); buf[i:j] += sig[: j - i] * gain
    np.random.seed(7)
    for i, s in enumerate(SHOTS):
        if i == 0: add(sfx_hit(), 0.0, 0.55); continue
        if s["type"] == "chapter": add(sfx_hit(0.45), s["t0"], 0.4); add(sfx_whoosh(), max(0, s["t0"] - 0.12), 0.35)
        elif s["type"] == "countdown":
            for k in range(12): add(sfx_tick(), s["t0"] + k * 0.075, 0.25)
        else: add(sfx_whoosh(0.26), max(0, s["t0"] - 0.1), 0.28)
        for h in s.get("hl", []):
            ht = T(h["at"], s["t0"]) if "at" in h else s["t0"] + 0.15
            add(sfx_pop(), ht, 0.22)
        if s.get("cursor", {}).get("click", s.get("cursor") is not None):
            ct = T(s["cursor"]["at"], s["t0"]) if "at" in s["cursor"] else s["t0"] + 0.2
            add(sfx_click(), ct + 0.6, 0.35)
        if s.get("punch"): add(sfx_whoosh(0.18), T(s["punch"]["at"], s["t0"]) - 0.06, 0.22)
        if s.get("sticker"):
            st = T(s["sticker"].get("at", s["t0"]), s["t0"]); add(sfx_pop(1200, 700), st + 0.45, 0.3)
        if s["type"] in ("bigtype", "cta"): add(sfx_pop(1100, 600, 0.09), s["t0"] + 0.5, 0.3)
    pk = np.abs(buf).max(); buf = buf / pk * 0.5 if pk > 0 else buf      # SFX peaks ~ -6 dBFS before gain below
    sf = os.path.join(B, "sfx.wav")
    with wave.open(sf, "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(buf, -1, 1) * 32767).astype(np.int16).tobytes())
    out = os.path.join(OUT, "reel.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(B, "parts.txt"),
           "-i", os.path.join(B, "voice.mp3"), "-i", sf, "-filter_complex",
           "[1:a]aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11,apad[v];[2:a]volume=" + str(SPEC.get("sfx_gain", 0.32)) +
           "[s];[v][s]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.89[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{dur:.3f}",
           "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    r = subprocess.run(["ffmpeg", "-i", out, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    print("wrote", out, "dur", round(dur, 2), [l.strip() for l in r.splitlines() if l.strip().startswith(("I:", "LRA:"))][-2:])

def stage_review():
    out = os.path.join(OUT, "reel.mp4"); rd = os.path.join(B, "review"); os.makedirs(rd, exist_ok=True)
    for f in os.listdir(rd): os.remove(os.path.join(rd, f))
    subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-vf", "fps=1/2,scale=270:480", os.path.join(rd, "f%03d.jpg")], check=True)
    fs = sorted(os.listdir(rd)); cols = 8; rows = math.ceil(len(fs) / cols)
    sheet = Image.new("RGB", (cols * 276, rows * 500), (60, 60, 60)); d = ImageDraw.Draw(sheet)
    for i, f in enumerate(fs):
        sheet.paste(Image.open(os.path.join(rd, f)), ((i % cols) * 276, (i // cols) * 500))
        d.text(((i % cols) * 276 + 6, (i // cols) * 500 + 482), f"{i*2}s", fill=(255, 255, 0))
    sheet.save(os.path.join(B, "review_sheet.jpg"), quality=85); print("sheet", os.path.join(B, "review_sheet.jpg"), len(fs), "frames")

def stage_still(t):
    init_render(); frame_at(float(t)).save(os.path.join(B, "still.png")); print(os.path.join(B, "still.png"))

def stage_cover():
    """Cover: hook frame without captions, shifted down so the hook sits inside the 3:4 grid crop (y 240-1680)."""
    global CHUNKS
    init_render(); c = SPEC.get("cover", {}); CHUNKS = []
    if c.get("pill", True) and SPEC.get("countdown_pill"): SPEC["countdown_pill"]["at"] = 0
    im = frame_at(float(c.get("t", 1.2))); sh = int(c.get("shift", 230))
    cov = Image.new("RGB", (W, H), BG); cov.paste(im.crop((0, 0, W, H - sh)), (0, sh)); d = ImageDraw.Draw(cov)
    if c.get("kicker"): text_c(d, (W / 2, sh - 70), c["kicker"], font("mono", 40), (190, 196, 205), spacing=8)
    cov.save(os.path.join(OUT, "cover.jpg"), quality=93)
    g = cov.crop((0, 240, W, 1680)).resize((360, 480)); g.save(os.path.join(B, "cover_grid_preview.jpg"))
    print(os.path.join(OUT, "cover.jpg"))

if __name__ == "__main__":
    st = sys.argv[2]
    if st == "voice": stage_voice()
    elif st == "capture": stage_capture(sys.argv[3] if len(sys.argv) > 3 else None)
    elif st == "render":
        if sys.argv[3] == "all": [stage_render(i, 1) for i in [0]]
        else: stage_render(int(sys.argv[3]), int(sys.argv[4]))
    elif st == "mux": stage_mux()
    elif st == "review": stage_review()
    elif st == "still": stage_still(sys.argv[3])
    elif st == "cover": stage_cover()
