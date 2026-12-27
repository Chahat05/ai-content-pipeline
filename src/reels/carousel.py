#!/usr/bin/env python3
"""Render a branded image carousel from a JSON spec: {"slides":[{"kicker":..,"title":..,"body":..,"code":..}]}"""
import json, sys, os, textwrap
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
BG = (17, 19, 22); LIME = (198, 255, 61); WHITE = (245, 245, 245); GREY = (150, 155, 160); CODEBG = (32, 35, 40)
F = os.environ.get("SYSTEM_FONT_DIR", "/usr/share/fonts/truetype/dejavu/").rstrip("/") + "/"
HANDLE = os.environ.get("WATERMARK", "@yourhandle")
bold = lambda s: ImageFont.truetype(F + "DejaVuSans-Bold.ttf", s)
reg = lambda s: ImageFont.truetype(F + "DejaVuSans.ttf", s)
mono = lambda s: ImageFont.truetype(F + "DejaVuSansMono.ttf", s)

def wrap(d, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= width: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def slide(s, i, n, out, logo, y0=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    x, mw = 90, W - 180
    y = 130 if y0 is None else y0
    if s.get("kicker"):
        d.text((x, y), s["kicker"].upper(), font=bold(34), fill=LIME); y += 70
    tf = bold(s.get("tsize", 76))
    for ln in wrap(d, s["title"], tf, mw):
        d.text((x, y), ln, font=tf, fill=WHITE); y += int(tf.size * 1.18)
    y += 30
    if s.get("body"):
        bf = reg(40)
        for para in s["body"].split("\n"):
            for ln in wrap(d, para, bf, mw):
                d.text((x, y), ln, font=bf, fill=GREY); y += 54
            y += 18
    if s.get("code"):
        cf = mono(38); lines = []
        for para in s["code"].split("\n"):
            lines += textwrap.wrap(para, 40) or [""]
        bh = len(lines) * 52 + 60
        d.rounded_rectangle((x - 20, y, x + mw + 20, y + bh), 24, fill=CODEBG, outline=LIME, width=3)
        yy = y + 30
        for ln in lines:
            d.text((x + 10, yy), ln, font=cf, fill=WHITE); yy += 52
    if y0 is None:
        return slide(s, i, n, out, logo, max(130, (H - 180 - (y - 130)) // 2))
    # footer
    lg = Image.open(logo).convert("RGBA").resize((70, 70))
    im.paste(lg, (90, H - 120), lg)
    d.text((180, H - 103), HANDLE, font=bold(32), fill=WHITE)
    d.text((W - 90 - d.textlength(f"{i}/{n}", font=reg(30)), H - 100), f"{i}/{n}", font=reg(30), fill=GREY)
    if i < n:
        d.text((W - 90 - d.textlength("swipe →", font=bold(30)), H - 160), "swipe →", font=bold(30), fill=LIME)
    im.save(out, quality=95)

if __name__ == "__main__":
    spec = json.load(open(sys.argv[1])); outdir = os.path.dirname(sys.argv[1])
    logo = sys.argv[2]
    n = len(spec["slides"])
    for i, s in enumerate(spec["slides"], 1):
        slide(s, i, n, os.path.join(outdir, f"slide_{i:02d}.jpg"), logo)
    print("ok", n)
