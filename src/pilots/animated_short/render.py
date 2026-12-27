"""The Man Who Sold the Moon for $5 — every frame drawn in code (PIL, 2x supersampled -> 1080x1920).
usage: python render.py still T out.png | chunk F0 F1 out.mp4 | sheet out.jpg | first3 out.jpg"""
import sys, os, json, math, random, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS, SS = 1080, 1920, 30, 2
HERE = os.path.dirname(os.path.abspath(__file__))
T = json.load(open(os.path.join(HERE, "timeline.json")))
DUR = T["total"]
LN = {l["id"]: l for l in T["lines"]}

# ---------------------------------------------------------------- palette (style lock)
INK = (20, 18, 30); NAVY = (24, 28, 72); NAVY2 = (44, 30, 104); PURPLE = (88, 48, 160)
MOONC = (255, 236, 160); CRATER = (240, 198, 92); CRATER_D = (222, 170, 70)
SKIN = (232, 166, 120); SKIN_D = (205, 132, 92); HAIR = (58, 38, 30)
HOOD = (46, 196, 182); HOOD_D = (28, 146, 138); PANTS = (52, 62, 120)
PINK = (255, 76, 136); ORANGE = (255, 150, 30); YEL = (255, 214, 10); WHITE = (255, 255, 255)
GREEN = (100, 214, 90); GREEN_D = (60, 160, 70); RED = (236, 60, 52); BLUE = (64, 136, 255)
CREAM = (255, 246, 226); SAND = (250, 212, 130); SEA = (36, 140, 226); SEA_L = (120, 204, 252)
SKY_DAY = (120, 200, 255); GREY = (200, 200, 214); MONEY = (120, 200, 120); MONEY_D = (60, 140, 70)
OL = 9  # base outline width (world px)

FONTS = {}
def font(name, size):
    k = (name, int(size))
    if k not in FONTS:
        FONTS[k] = ImageFont.truetype(os.path.join(HERE, "fonts", {"anton": "Anton-Regular.ttf", "black": "Poppins-Black.ttf", "xb": "Poppins-ExtraBold.ttf"}[name]), max(4, int(size)))
    return FONTS[k]

# ---------------------------------------------------------------- helpers
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def lerp(a, b, x): return a + (b - a) * x
def ease(x): x = clamp(x); return x * x * (3 - 2 * x)
def eout(x): x = clamp(x); return 1 - (1 - x) ** 3
def back(x):  # overshoot pop 0->1
    x = clamp(x); c = 2.2; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2
def mix(c1, c2, x): return tuple(int(lerp(a, b, clamp(x))) for a, b in zip(c1, c2))
def ws(lid, i):
    w = LN[lid]["words"]; return w[i]["s"] if i < len(w) else LN[lid]["end"]
def we(lid, i): return LN[lid]["words"][i]["e"]
def wfind(lid, word, k=0):
    n = 0
    for w in LN[lid]["words"]:
        if word.lower() in w["w"].lower():
            if n == k: return w["s"]
            n += 1
    raise KeyError((lid, word))
def L0(lid): return LN[lid]["start"]
def L1(lid): return LN[lid]["end"]

# mouth envelopes per character line (30 fps)
ENV = {}
def _env(lid):
    if lid in ENV: return ENV[lid]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(HERE, "vo", lid + ".mp3"), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
    a = np.abs(np.frombuffer(raw, np.float32)); hop = 16000 // FPS
    e = np.array([a[i:i + hop].mean() for i in range(0, len(a), hop)]); e = e / (e.max() + 1e-6)
    # align with trimmed start: find first loud sample like tts.py
    i0 = int(np.argmax(np.abs(np.frombuffer(raw, np.float32)) > 0.01) / hop)
    ENV[lid] = e[max(0, i0 - 1):]; return ENV[lid]
def mouth(spk, t):
    for l in T["lines"]:
        if l["spk"] == spk and l["start"] <= t <= l["end"]:
            e = _env(l["id"]); i = int((t - l["start"]) * FPS)
            v = e[i] if i < len(e) else 0
            return clamp((v - 0.12) * 2.2)
    return 0.0
def blink(t, seed=0.0, every=3.1):
    p = (t + seed * 1.7) % every; return p < 0.11

# ---------------------------------------------------------------- drawing context with camera
class Ctx:
    def __init__(self, bg, cam=(1.0, W / 2, H / 2), shake=(0, 0)):
        self.img = bg.copy() if isinstance(bg, Image.Image) else Image.new("RGB", (W * SS, H * SS), bg)
        self.d = ImageDraw.Draw(self.img)
        self.z, self.cx, self.cy = cam; self.sx, self.sy = shake
    def P(self, x, y):
        return (((x - self.cx) * self.z + W / 2 + self.sx) * SS, ((y - self.cy) * self.z + H / 2 + self.sy) * SS)
    def S(self, v): return v * self.z * SS
    def circle(self, x, y, r, fill, ol=INK, w=OL):
        self.ellipse(x, y, r, r, fill, ol, w)
    def ellipse(self, x, y, rx, ry, fill, ol=INK, w=OL):
        X, Y = self.P(x, y); RX, RY = self.S(rx), self.S(ry)
        if RX < 0.5 or RY < 0.5: return
        self.d.ellipse([X - RX, Y - RY, X + RX, Y + RY], fill=fill, outline=ol if w else None, width=max(1, int(self.S(w))) if w else 0)
    def rect(self, x0, y0, x1, y1, fill, ol=INK, w=OL, r=0):
        a = self.P(x0, y0); b = self.P(x1, y1)
        if b[0] - a[0] < 1 or b[1] - a[1] < 1: return
        self.d.rounded_rectangle([a[0], a[1], b[0], b[1]], radius=self.S(r), fill=fill, outline=ol if w else None, width=max(1, int(self.S(w))) if w else 0)
    def poly(self, pts, fill, ol=INK, w=OL):
        P = [self.P(*p) for p in pts]
        if fill is not None: self.d.polygon(P, fill=fill)
        if w and ol is not None: self.d.line(P + [P[0]], fill=ol, width=max(1, int(self.S(w))), joint="curve"); self._caps(P, w, ol)
    def _caps(self, P, w, ol):
        r = self.S(w) / 2
        for X, Y in P: self.d.ellipse([X - r, Y - r, X + r, Y + r], fill=ol)
    def line(self, pts, col=INK, w=OL, caps=True):
        P = [self.P(*p) for p in pts]
        self.d.line(P, fill=col, width=max(1, int(self.S(w))), joint="curve")
        if caps:
            r = self.S(w) / 2
            for X, Y in (P[0], P[-1]): self.d.ellipse([X - r, Y - r, X + r, Y + r], fill=col)
    def text(self, x, y, s, fname, size, fill=WHITE, stroke=0, sfill=INK, anchor="mm"):
        X, Y = self.P(x, y)
        self.d.text((X, Y), s, font=font(fname, self.S(size)), fill=fill, anchor=anchor, stroke_width=int(self.S(stroke)), stroke_fill=sfill)
    def tw(self, s, fname, size): return font(fname, size * 4).getlength(s) / 4
    def rot_text(self, x, y, s, fname, size, ang, fill, stroke=0, sfill=INK, box=None, boxw=10, pad=30):
        f = font(fname, self.S(size)); tw = f.getbbox(s); w = tw[2] - tw[0]; h = tw[3] - tw[1]
        p = int(self.S(pad)); st = int(self.S(stroke))
        im = Image.new("RGBA", (int(w + 2 * p + 2 * st), int(h + 2 * p + 2 * st)), (0, 0, 0, 0)); dd = ImageDraw.Draw(im)
        if box: dd.rounded_rectangle([2, 2, im.width - 3, im.height - 3], radius=int(self.S(18)), outline=box, width=int(self.S(boxw)))
        dd.text((im.width / 2, im.height / 2), s, font=f, fill=fill, anchor="mm", stroke_width=st, stroke_fill=sfill)
        im = im.rotate(ang, resample=Image.BICUBIC, expand=True)
        X, Y = self.P(x, y); self.img.paste(im, (int(X - im.width / 2), int(Y - im.height / 2)), im)
    def burst(self, x, y, n, r, c1, c2, rot=0.0):
        X, Y = self.P(x, y); R = r * SS
        self.d.rectangle([0, 0, W * SS, H * SS], fill=c1)
        for i in range(n):
            a0 = rot + 2 * math.pi * i / n; a1 = a0 + math.pi / n
            self.d.polygon([(X, Y), (X + R * math.cos(a0), Y + R * math.sin(a0)), (X + R * math.cos(a1), Y + R * math.sin(a1))], fill=c2)
    def star4(self, x, y, r, col):
        self.poly([(x, y - r), (x + r * .25, y - r * .25), (x + r, y), (x + r * .25, y + r * .25), (x, y + r), (x - r * .25, y + r * .25), (x - r, y), (x - r * .25, y - r * .25)], col, None, 0)
    def star5(self, x, y, r, fill, w=6):
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5; rr = r if i % 2 == 0 else r * 0.45
            pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
        self.poly(pts, fill, INK, w)

# ---------------------------------------------------------------- backgrounds (precomputed, screen-fixed)
BG = {}
def vgrad(c1, c2, dots=None, seed=1, stars=0):
    k = (c1, c2, dots, seed, stars)
    if k in BG: return BG[k]
    a = np.linspace(0, 1, H * SS)[:, None, None]
    img = (np.array(c1)[None, None, :] * (1 - a) + np.array(c2)[None, None, :] * a)
    img = np.repeat(img, W * SS, axis=1).astype(np.uint8)
    im = Image.fromarray(img); d = ImageDraw.Draw(im)
    if dots:  # pop-art halftone
        col, step = dots
        for yy in range(0, H * SS, step * SS):
            for xx in range(((yy // (step * SS)) % 2) * step * SS // 2, W * SS, step * SS):
                r = SS * step * 0.16 * (0.4 + yy / (H * SS))
                d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=col)
    rnd = random.Random(seed)
    for _ in range(stars):
        x = rnd.uniform(0, W * SS); y = rnd.uniform(0, H * SS * 0.75); r = rnd.uniform(1.5, 4.5) * SS
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 220))
    BG[k] = im; return im

def twinkles(c, t, seed=3, n=14, ymax=900):
    rnd = random.Random(seed)
    for i in range(n):
        x = rnd.uniform(60, 1020); y = rnd.uniform(120, ymax); ph = rnd.uniform(0, 6.28); sp = rnd.uniform(2, 4)
        s = 0.5 + 0.5 * math.sin(t * sp + ph)
        c.star4(x, y, 8 + 14 * s, (255, 248, 200))

# ---------------------------------------------------------------- cast
def gary(c, x, y, s=1.0, expr="neutral", m=0.0, bl=False, look=(0, 0), pose="phone", t=0.0, body=True, lids=0.0):
    """x,y = head centre. expr: neutral bored smug shock sleep happy deadpan"""
    S = lambda v: v * s
    if body: y = y + math.sin(t * 3.4) * 7 * s  # idle breathing bob
    if body:
        # torso (hoodie)
        c.rect(x - S(150), y + S(110), x + S(150), y + S(470), HOOD, INK, OL, r=S(70))
        c.line([(x - S(40), y + S(140)), (x - S(30), y + S(250))], HOOD_D, 7 * s); c.line([(x + S(40), y + S(140)), (x + S(30), y + S(250))], HOOD_D, 7 * s)
        c.rect(x - S(70), y + S(300), x + S(70), y + S(380), HOOD_D, INK, 6 * s, r=S(20))  # pocket
        if pose == "phone":
            for sd in (-1, 1):
                c.line([(x + sd * S(130), y + S(170)), (x + sd * S(150), y + S(330)), (x + sd * S(50), y + S(300))], INK, 52 * s)
                c.line([(x + sd * S(130), y + S(170)), (x + sd * S(150), y + S(330)), (x + sd * S(50), y + S(300))], HOOD, 36 * s)
            c.rect(x - S(55), y + S(220), x + S(55), y + S(330), (40, 40, 52), INK, 7 * s, r=S(16))
            c.rect(x - S(42), y + S(232), x + S(42), y + S(318), (120, 220, 255), None, 0, r=S(8))
            for sd in (-1, 1): c.circle(x + sd * S(48), y + S(300), S(24), SKIN, INK, 7 * s)
        elif pose == "cash":  # right arm up waving a $5 bill
            c.line([(x - S(130), y + S(170)), (x - S(155), y + S(380))], INK, 52 * s); c.line([(x - S(130), y + S(170)), (x - S(155), y + S(380))], HOOD, 36 * s)
            c.circle(x - S(155), y + S(395), S(25), SKIN, INK, 7 * s)
            wav = math.sin(t * 9) * 10
            hx, hy = x + S(250), y - S(60 + wav)
            c.line([(x + S(130), y + S(170)), (x + S(230), y + S(60)), (hx, hy)], INK, 52 * s); c.line([(x + S(130), y + S(170)), (x + S(230), y + S(60)), (hx, hy)], HOOD, 36 * s)
            bill(c, hx + S(20), hy - S(70), 0.9 * s)
            c.circle(hx, hy, S(26), SKIN, INK, 7 * s)
        elif pose == "point":
            c.line([(x - S(130), y + S(170)), (x - S(155), y + S(380))], INK, 52 * s); c.line([(x - S(130), y + S(170)), (x - S(155), y + S(380))], HOOD, 36 * s)
            c.circle(x - S(155), y + S(395), S(25), SKIN, INK, 7 * s)
            c.line([(x + S(130), y + S(170)), (x + S(260), y - S(40))], INK, 52 * s); c.line([(x + S(130), y + S(170)), (x + S(260), y - S(40))], HOOD, 36 * s)
            c.circle(x + S(265), y - S(48), S(26), SKIN, INK, 7 * s); c.line([(x + S(270), y - S(60)), (x + S(300), y - S(110))], INK, 22 * s); c.line([(x + S(270), y - S(60)), (x + S(300), y - S(110))], SKIN, 10 * s, caps=False)
        else:  # arms down
            for sd in (-1, 1):
                c.line([(x + sd * S(130), y + S(170)), (x + sd * S(165), y + S(390))], INK, 52 * s); c.line([(x + sd * S(130), y + S(170)), (x + sd * S(165), y + S(390))], HOOD, 36 * s)
                c.circle(x + sd * S(165), y + S(405), S(25), SKIN, INK, 7 * s)
    # head
    c.circle(x - S(118), y + S(5), S(28), SKIN, INK, 7 * s); c.circle(x + S(118), y + S(5), S(28), SKIN, INK, 7 * s)
    c.ellipse(x, y, S(120), S(128), SKIN, INK, OL * s)
    # hair (messy tuft)
    hp = [(x - S(124), y - S(10)), (x - S(128), y - S(70)), (x - S(100), y - S(118)), (x - S(60), y - S(150)), (x - S(30), y - S(175)), (x, y - S(150)),
          (x + S(30), y - S(182)), (x + S(55), y - S(148)), (x + S(95), y - S(160)), (x + S(105), y - S(115)), (x + S(130), y - S(70)), (x + S(124), y - S(10)),
          (x + S(100), y - S(70)), (x + S(40), y - S(95)), (x - S(10), y - S(80)), (x - S(60), y - S(95)), (x - S(100), y - S(60))]
    c.poly(hp, HAIR, INK, 7 * s)
    ex, ey = S(44), y - S(12)
    lx, ly = look
    if expr == "sleep" or bl:
        for sd in (-1, 1): c.line([(x + sd * ex - S(26), ey + S(4)), (x + sd * ex, ey + S(14)), (x + sd * ex + S(26), ey + S(4))], INK, 8 * s)
    else:
        big = 1.25 if expr == "shock" else 1.0
        for sd in (-1, 1):
            c.ellipse(x + sd * ex, ey, S(30 * big), S(36 * big), WHITE, INK, 6 * s)
            pr = S(13 if expr != "shock" else 9)
            c.circle(x + sd * ex + S(lx * 10), ey + S(4 + ly * 10), pr, INK, None, 0)
            c.circle(x + sd * ex + S(lx * 10) + S(4), ey + S(ly * 10) - S(1), S(4), WHITE, None, 0)
        lid = {"bored": 0.55, "deadpan": 0.45, "smug": 0.35}.get(expr, 0.0) + lids
        if lid > 0:
            for sd in (-1, 1):
                top = ey - S(38); bot = ey - S(38) + S(72 * lid)
                c.rect(x + sd * ex - S(32), top - S(4), x + sd * ex + S(32), bot, SKIN, None, 0)
                c.line([(x + sd * ex - S(31), bot), (x + sd * ex + S(31), bot)], INK, 6 * s)
    # brows
    bro = {"neutral": (0, 0), "bored": (-4, 2), "deadpan": (0, 0), "smug": (6, -14), "shock": (-26, 0), "happy": (-10, 0), "sleep": (6, 0)}[expr]
    for sd in (-1, 1):
        rise = bro[0] + (bro[1] if sd > 0 else 0)
        c.line([(x + sd * ex - S(26), ey - S(52) + S(rise) + (S(4) if sd < 0 else 0)), (x + sd * ex + S(26), ey - S(54) + S(rise) - (S(4) if sd < 0 else 0))], INK, 9 * s)
    c.line([(x - S(4), y + S(20)), (x + S(10), y + S(40)), (x - S(6), y + S(44))], SKIN_D, 6 * s)  # nose
    my = y + S(74)
    if m > 0.08:
        c.ellipse(x, my, S(34), S(8 + 26 * m), (120, 30, 40), INK, 6 * s)
        if m > 0.4: c.ellipse(x, my + S(6 + 14 * m), S(16), S(6 * m), (240, 110, 120), None, 0)
    elif expr == "smug": c.line([(x - S(34), my + S(2)), (x + S(5), my + S(6)), (x + S(38), my - S(12))], INK, 8 * s)
    elif expr == "shock": c.ellipse(x, my + S(4), S(20), S(26), (120, 30, 40), INK, 6 * s)
    elif expr == "happy": c.poly([(x - S(40), my - S(8)), (x + S(40), my - S(8)), (x + S(22), my + S(22)), (x - S(22), my + S(22))], (120, 30, 40), INK, 6 * s)
    elif expr == "sleep": c.ellipse(x, my, S(12), S(9), (120, 30, 40), INK, 5 * s)
    else: c.line([(x - S(28), my), (x + S(28), my)], INK, 8 * s)

def bill(c, x, y, s=1.0, ang=0):
    c.rect(x - 95 * s, y - 50 * s, x + 95 * s, y + 50 * s, MONEY, INK, 7 * s, r=10 * s)
    c.rect(x - 78 * s, y - 36 * s, x + 78 * s, y + 36 * s, None, MONEY_D, 4 * s, r=6 * s)
    c.circle(x, y, 28 * s, (170, 230, 160), MONEY_D, 4 * s)
    c.text(x, y + 2 * s, "$5", "anton", 40 * s, MONEY_D)

def moon(c, x, y, r, face=None, m=0.0, bl=False, t=0.0, glow=True, look=(0, 0)):
    if glow:
        for k, a in ((1.5, 0.10), (1.3, 0.18), (1.14, 0.3)): c.circle(x, y, r * k, mix(NAVY2, (255, 240, 170), a), None, 0)
    c.circle(x, y, r, MOONC, INK, max(6, r * 0.035))
    for dx, dy, rr in ((-0.45, -0.35, 0.16), (0.42, -0.42, 0.11), (0.5, 0.35, 0.14), (-0.5, 0.42, 0.1), (0.05, 0.62, 0.08), (-0.1, -0.7, 0.07)):
        c.circle(x + dx * r, y + dy * r, rr * r, CRATER, CRATER_D, max(3, r * 0.018))
    if not face: return
    ex = r * 0.28; ey = y - r * 0.08
    if bl or face == "sleep":
        for sd in (-1, 1): c.line([(x + sd * ex - r * .1, ey), (x + sd * ex + r * .1, ey + r * .03)], INK, r * .03)
    else:
        for sd in (-1, 1):
            c.ellipse(x + sd * ex, ey, r * .12, r * .14, WHITE, INK, r * .022)
            c.circle(x + sd * ex + look[0] * r * .04, ey + r * .02 + look[1] * r * .04, r * .055, INK, None, 0)
            c.circle(x + sd * ex + look[0] * r * .04 + r * .02, ey, r * .018, WHITE, None, 0)
    if face == "offended":
        for sd in (-1, 1): c.line([(x + sd * (ex + r * .14), ey - r * .2), (x + sd * (ex - r * .12), ey - r * .12)], INK, r * .04)
        c.line([(x - r * .16, y + r * .36), (x, y + r * .29), (x + r * .16, y + r * .36)], INK, r * .035)
    elif face in ("happy", "smug"):
        for sd in (-1, 1): c.line([(x + sd * (ex - r * .1), ey - r * .22), (x + sd * (ex + r * .12), ey - r * .25)], INK, r * .03)
        if m > 0.08: c.ellipse(x, y + r * .3, r * .14, r * (.04 + .1 * m), (130, 40, 50), INK, r * .022)
        elif face == "smug": c.line([(x - r * .15, y + r * .3), (x + r * .02, y + r * .33), (x + r * .18, y + r * .22)], INK, r * .035)
        else: c.poly([(x - r * .2, y + r * .24), (x + r * .2, y + r * .24), (x + r * .1, y + r * .38), (x - r * .1, y + r * .38)], (130, 40, 50), INK, r * .022)
        c.circle(x - r * .5, y + r * .12, r * .08, (255, 180, 150), None, 0); c.circle(x + r * .5, y + r * .12, r * .08, (255, 180, 150), None, 0)
    elif face == "neutral":
        c.line([(x - r * .12, y + r * .3), (x + r * .12, y + r * .3)], INK, r * .03)

def tag(c, x, y, s, txt, col=PINK, ang=0, tcol=WHITE):
    c.rot_text(x, y, txt, "anton", 70 * s, ang, tcol, 4 * s, INK, box=None, pad=10)

def cat(c, x, y, s=1.0, ang=0.0, col=ORANGE):
    ca, sa = math.cos(ang), math.sin(ang)
    R = lambda dx, dy: (x + (dx * ca - dy * sa) * s, y + (dx * sa + dy * ca) * s)
    c.line([R(60, 10), R(110, -20), R(120, -70)], INK, 26 * s); c.line([R(60, 10), R(110, -20), R(120, -70)], col, 13 * s)
    bx, by = R(20, 20); c.ellipse(bx, by, 70 * s, 48 * s, col, INK, 7 * s)
    for dx in (-30, 50): px, py = R(dx, 62); c.ellipse(px, py, 16 * s, 22 * s, col, INK, 6 * s)
    hx, hy = R(-50, -30)
    c.poly([R(-95, -45), R(-90, -110), R(-55, -70)], col, INK, 6 * s); c.poly([R(-5, -45), R(-10, -110), R(-45, -70)], col, INK, 6 * s)
    c.circle(hx, hy, 52 * s, col, INK, 7 * s)
    for dx in (-22, 22): ex, ey = R(-50 + dx, -38); c.circle(ex, ey, 11 * s, WHITE, INK, 4 * s); c.circle(ex, ey, 5 * s, INK, None, 0)
    mx, my = R(-50, -8); c.ellipse(mx, my, 10 * s, 12 * s, (120, 30, 40), INK, 4 * s)

def car(c, x, y, s=1.0, ang=0.0, col=RED):
    ca, sa = math.cos(ang), math.sin(ang)
    R = lambda dx, dy: (x + (dx * ca - dy * sa) * s, y + (dx * sa + dy * ca) * s)
    c.poly([R(-150, 20), R(-150, -30), R(-80, -40), R(-50, -95), R(60, -95), R(100, -40), R(150, -30), R(150, 20)], col, INK, 8 * s)
    c.poly([R(-40, -45), R(-20, -82), R(40, -82), R(70, -45)], (190, 235, 255), INK, 6 * s)
    for dx in (-90, 90): wx, wy = R(dx, 25); c.circle(wx, wy, 34 * s, (50, 50, 60), INK, 7 * s); c.circle(wx, wy, 13 * s, GREY, None, 0)

def wig(c, x, y, s=1.0):
    for dx, dy in ((-50, 0), (-25, -25), (10, -32), (45, -18), (55, 10), (20, 15), (-20, 18)):
        c.circle(x + dx * s, y + dy * s, 34 * s, (120, 70, 40), INK, 6 * s)
    for dx, dy in ((-50, 0), (-25, -25), (10, -32), (45, -18), (55, 10), (20, 15), (-20, 18)):
        c.circle(x + dx * s, y + dy * s, 26 * s, (140, 86, 50), None, 0)

def alien(c, x, y, s=1.0, m=0.0, bl=False, t=0.0):
    S = lambda v: v * s
    c.line([(x - S(40), y - S(110)), (x - S(70), y - S(190))], INK, 8 * s); c.circle(x - S(70), y - S(195), S(16), PINK, INK, 5 * s)
    c.line([(x + S(40), y - S(110)), (x + S(70), y - S(190))], INK, 8 * s); c.circle(x + S(70), y - S(195), S(16), PINK, INK, 5 * s)
    c.rect(x - S(110), y + S(80), x + S(110), y + S(330), GREEN_D, INK, OL * s, r=S(60))
    c.ellipse(x, y, S(135), S(125), GREEN, INK, OL * s)
    if bl: c.line([(x - S(50), y - S(15)), (x + S(50), y - S(15))], INK, 9 * s)
    else:
        c.ellipse(x, y - S(15), S(62), S(58), WHITE, INK, 7 * s); c.circle(x + S(8), y - S(8), S(28), (40, 20, 60), None, 0); c.circle(x + S(16), y - S(20), S(9), WHITE, None, 0)
        c.line([(x - S(60), y - S(88)), (x + S(55), y - S(70))], INK, 9 * s)  # grumpy brow
    if m > 0.08: c.ellipse(x, y + S(70), S(30), S(6 + 22 * m), (40, 20, 60), INK, 5 * s)
    else: c.line([(x - S(32), y + S(78)), (x, y + S(68)), (x + S(32), y + S(78))], INK, 8 * s)
    # phone in hand
    c.line([(x + S(100), y + S(130)), (x + S(170), y + S(90))], INK, 44 * s); c.line([(x + S(100), y + S(130)), (x + S(170), y + S(90))], GREEN_D, 28 * s)
    c.rect(x + S(150), y + S(10), x + S(220), y + S(120), (40, 40, 52), INK, 6 * s, r=S(12))
    c.circle(x + S(175), y + S(90), S(22), GREEN, INK, 6 * s)

def ufo(c, x, y, s=1.0, t=0.0):
    c.ellipse(x, y - 30 * s, 110 * s, 80 * s, (190, 240, 255), INK, 7 * s)
    c.ellipse(x, y + 20 * s, 260 * s, 60 * s, GREY, INK, 8 * s)
    for i in range(5):
        on = (int(t * 6) + i) % 2
        c.circle(x - 180 * s + i * 90 * s, y + 25 * s, 14 * s, YEL if on else PINK, INK, 4 * s)

def rocket(c, x, y, s=1.0, t=0.0):
    S = lambda v: v * s
    fl = 1 + 0.25 * math.sin(t * 40)
    c.poly([(x - S(55), y + S(230)), (x, y + S(230) + S(170 * fl)), (x + S(55), y + S(230))], ORANGE, INK, 7 * s)
    c.poly([(x - S(30), y + S(230)), (x, y + S(230) + S(100 * fl)), (x + S(30), y + S(230))], YEL, None, 0)
    c.poly([(x - S(85), y + S(120)), (x - S(170), y + S(250)), (x - S(85), y + S(230))], RED, INK, 7 * s)
    c.poly([(x + S(85), y + S(120)), (x + S(170), y + S(250)), (x + S(85), y + S(230))], RED, INK, 7 * s)
    c.rect(x - S(90), y - S(150), x + S(90), y + S(240), WHITE, INK, OL * s, r=S(40))
    c.poly([(x - S(90), y - S(120)), (x, y - S(330)), (x + S(90), y - S(120))], RED, INK, OL * s)
    c.circle(x, y - S(40), S(50), (120, 210, 255), INK, 8 * s); c.circle(x - S(15), y - S(55), S(14), WHITE, None, 0)
    c.text(x, y + S(110), "SPACE", "anton", 46 * s, INK); c.text(x, y + S(160), "AGENCY", "anton", 40 * s, INK)

def tycoon(c, x, y, s=1.0, m=0.0, t=0.0):
    S = lambda v: v * s; y = y + math.sin(t * 4) * 8 * s
    c.rect(x - S(165), y + S(110), x + S(165), y + S(470), PURPLE, INK, OL * s, r=S(70))
    c.poly([(x - S(40), y + S(115)), (x, y + S(260)), (x + S(40), y + S(115))], WHITE, INK, 6 * s)
    c.poly([(x - S(14), y + S(140)), (x + S(14), y + S(140)), (x + S(20), y + S(240)), (x, y + S(265)), (x - S(20), y + S(240))], YEL, INK, 5 * s)
    c.ellipse(x, y, S(125), S(120), (250, 205, 160), INK, OL * s)
    # sunglasses
    for sd in (-1, 1): c.rect(x + sd * S(48) - S(38), y - S(30), x + sd * S(48) + S(38), y + S(15), INK, INK, 4 * s, r=S(12))
    c.line([(x - S(12), y - S(14)), (x + S(12), y - S(14))], INK, 8 * s)
    c.circle(x + S(30), y - S(22), S(8), WHITE, None, 0); c.circle(x - S(66), y - S(22), S(8), WHITE, None, 0)
    # top hat
    c.rect(x - S(150), y - S(118), x + S(150), y - S(88), INK, INK, 4 * s, r=S(10))
    c.rect(x - S(95), y - S(300), x + S(95), y - S(100), INK, INK, 4 * s, r=S(14))
    c.rect(x - S(95), y - S(160), x + S(95), y - S(125), YEL, None, 0)
    # grin
    c.poly([(x - S(55), y + S(45)), (x + S(55), y + S(45)), (x + S(35), y + S(80 + 10 * m)), (x - S(35), y + S(80 + 10 * m))], WHITE, INK, 6 * s)
    c.rect(x + S(5), y + S(46), x + S(25), y + S(70), YEL, INK, 3 * s)
    c.line([(x - S(60), y + S(28)), (x - S(18), y + S(40))], (120, 80, 50), 12 * s); c.line([(x + S(60), y + S(28)), (x + S(18), y + S(40))], (120, 80, 50), 12 * s)

def yacht(c, x, y, s=1.0, t=0.0):
    bob = math.sin(t * 3) * 8 * s
    c.poly([(x - 260 * s, y + bob), (x + 260 * s, y + bob), (x + 190 * s, y + 90 * s + bob), (x - 210 * s, y + 90 * s + bob)], WHITE, INK, 8 * s)
    c.rect(x - 150 * s, y - 90 * s + bob, x + 130 * s, y + bob, WHITE, INK, 8 * s, r=16 * s)
    for i in range(4): c.rect(x - 120 * s + i * 62 * s, y - 70 * s + bob, x - 80 * s + i * 62 * s, y - 35 * s + bob, (120, 210, 255), INK, 4 * s, r=6 * s)
    c.line([(x - 230 * s, y + 40 * s + bob), (x + 220 * s, y + 40 * s + bob)], BLUE, 8 * s)

def grandma(c, x, y, s=1.0, m=0.0, t=0.0, bl=False):
    S = lambda v: v * s; y = y + math.sin(t * 3) * 7 * s
    c.rect(x - S(155), y + S(110), x + S(155), y + S(470), (240, 120, 170), INK, OL * s, r=S(70))
    for i in range(4): c.circle(x, y + S(170 + i * 70), S(10), WHITE, INK, 3 * s)
    c.circle(x, y - S(150), S(60), (225, 225, 235), INK, 7 * s)  # bun
    c.ellipse(x, y, S(118), S(122), (240, 196, 160), INK, OL * s)
    c.poly([(x - S(120), y + S(10)), (x - S(110), y - S(80)), (x - S(40), y - S(120)), (x + S(40), y - S(120)), (x + S(110), y - S(80)), (x + S(120), y + S(10)),
            (x + S(90), y - S(50)), (x, y - S(75)), (x - S(90), y - S(50))], (225, 225, 235), INK, 6 * s)
    for sd in (-1, 1):
        c.circle(x + sd * S(44), y - S(5), S(32), (255, 255, 255), INK, 7 * s)
        if bl: c.line([(x + sd * S(44) - S(14), y - S(5)), (x + sd * S(44) + S(14), y - S(5))], INK, 6 * s)
        else: c.circle(x + sd * S(44), y - S(2), S(10), INK, None, 0)
    c.line([(x - S(12), y - S(5)), (x + S(12), y - S(5))], INK, 6 * s)
    c.circle(x - S(78), y + S(45), S(18), (255, 160, 160), None, 0); c.circle(x + S(78), y + S(45), S(18), (255, 160, 160), None, 0)
    c.line([(x - S(30), y + S(60)), (x, y + S(75)), (x + S(30), y + S(60))], INK, 8 * s)
    # lasagna dish held out
    ly = y + S(260)
    c.rect(x - S(190), ly - S(20), x + S(190), ly + S(90), (200, 200, 210), INK, 8 * s, r=S(18))
    c.rect(x - S(165), ly - S(60), x + S(165), ly + S(10), (250, 190, 80), INK, 7 * s, r=S(10))
    c.line([(x - S(150), ly - S(35)), (x + S(150), ly - S(35))], RED, 12 * s)
    for i in range(3):  # steam
        sx = x - S(80) + i * S(80); ph = t * 3 + i
        c.line([(sx, ly - S(80)), (sx + S(14 * math.sin(ph)), ly - S(120)), (sx - S(10 * math.sin(ph)), ly - S(160))], WHITE, 7 * s)
    for sd in (-1, 1): c.circle(x + sd * S(195), ly + S(30), S(26), (240, 196, 160), INK, 7 * s)

def phone_frame(c, x0, y0, x1, y1, scr=CREAM):
    c.rect(x0 - 8, y0 + 14, x1 + 8, y1 + 22, (0, 0, 0), None, 0, r=70)
    c.rect(x0, y0, x1, y1, (34, 34, 46), INK, OL, r=70)
    c.rect(x0 + 24, y0 + 24, x1 - 24, y1 - 24, scr, None, 0, r=50)
    c.rect((x0 + x1) / 2 - 70, y0 + 34, (x0 + x1) / 2 + 70, y0 + 64, (34, 34, 46), None, 0, r=15)

def listing_card(c, x, y, s, t, k0, k1, k2, k3, price="$5", strike=None, price_t=None):
    """listing UI; k*: reveal times of title, condition, price, pickup."""
    S = lambda v: v * s
    c.rect(x - S(330), y - S(430), x + S(330), y + S(470), WHITE, INK, 7 * s, r=S(30))
    c.rect(x - S(330), y - S(430), x + S(330), y - S(350), PINK, INK, 7 * s, r=S(30))
    c.rect(x - S(326), y - S(380), x + S(326), y - S(350), PINK, None, 0)
    c.text(x, y - S(390), "MARKETPLACE", "black", 38 * s, WHITE)
    c.rect(x - S(290), y - S(320), x + S(290), y + S(40), NAVY, INK, 6 * s, r=S(20))
    for i, (dx, dy) in enumerate(((-200, -260), (180, -200), (-240, -40), (220, 10), (-120, 0))): c.star4(x + S(dx), y + S(dy), S(12), (255, 248, 200))
    moon(c, x + S(10), y - S(140), S(120), None, glow=False)
    c.rect(x + S(110), y - S(310), x + S(280), y - S(255), (30, 30, 30), None, 0, r=S(12)); c.text(x + S(195), y - S(282), "1 PHOTO", "xb", 26 * s, WHITE)
    rows = [(k0, "MOON.", "black", 70, INK), (k1, "Slightly used.", "xb", 44, (90, 90, 110))]
    yy = y + S(105)
    for kt, txt, fn, sz, col in rows:
        a = back((t - kt) / 0.25) if kt is not None else 0
        if t >= (kt or 1e9): c.text(x - S(290) + S(16 * (1 - a)), yy, txt, fn, sz * s, col, anchor="lm")
        yy += S(80)
    if t >= k2:
        a = back((t - k2) / 0.3); sc = lerp(0.3, 1.0, a)
        if strike is not None and t >= strike:
            c.text(x - S(290), yy + S(10), price, "anton", 96 * s, (170, 170, 180), anchor="lm")
            w = c.tw(price, "anton", 96 * s)
            c.line([(x - S(300), yy + S(15)), (x - S(290) + w + S(10), yy + S(5))], RED, 12 * s)
            if price_t is not None and t >= price_t:
                b = back((t - price_t) / 0.3)
                c.text(x - S(150), yy + S(10), "$6", "anton", 130 * s * lerp(0.4, 1, b), GREEN_D, 3 * s, INK, anchor="lm")
        else:
            c.text(x - S(290), yy + S(10), price, "anton", 110 * s * sc, GREEN_D, 3 * s, INK, anchor="lm")
    if t >= k3:
        a = back((t - k3) / 0.3)
        c.rot_text(x + S(160), y + S(355), "PICKUP ONLY", "anton", 52 * s * lerp(0.5, 1, a), -6, WHITE, 3 * s, INK, box=None, pad=8)

def bubble(c, x, y, w, txt, col, tcol, side, a, size=54):
    if a <= 0: return
    s = lerp(0.4, 1, back(a))
    h = 120 * s; ww = w * s
    x0 = x - ww / 2; x1 = x + ww / 2
    c.rect(x0, y - h / 2, x1, y + h / 2, col, INK, 7, r=50 * s)
    tx = x1 - 40 if side > 0 else x0 + 40
    c.poly([(tx - 20, y + h / 2 - 4), (tx + 20 * side + 10 * side, y + h / 2 + 34), (tx + 20, y + h / 2 - 4)], col, None, 0)
    c.text(x, y, txt, "xb", size * s, tcol)

def review_card(c, x, y, s, stars, title, body, who, t, t0, col=WHITE):
    a = back((t - t0) / 0.35); sc = lerp(0.3, 1, a) * s
    S = lambda v: v * sc
    c.rect(x - S(340), y - S(200), x + S(340), y + S(200), col, INK, 8 * s, r=S(30))
    for i in range(5):
        on = i < stars
        tt = clamp((t - t0 - 0.25 - 0.09 * i) / 0.2)
        c.star5(x - S(220) + i * S(110), y - S(110), S(44) * (lerp(0.3, 1.0, back(tt)) if on else 1.0), YEL if (on and tt > 0) else (215, 215, 225), 5 * s)
    c.text(x, y - S(15), title, "black", 46 * sc, INK)
    c.text(x, y + S(55), body, "xb", 38 * sc, (80, 80, 100))
    c.text(x, y + S(135), who, "xb", 30 * sc, (140, 140, 160))

def counter_box(c, x, y, s, label, val, col=PINK):
    c.rect(x - 360 * s, y - 95 * s, x + 360 * s, y + 95 * s, WHITE, INK, 8 * s, r=28 * s)
    c.text(x, y - 46 * s, label, "black", 34 * s, (110, 110, 130))
    c.text(x, y + 22 * s, val, "anton", 96 * s, col, 3 * s, INK)

def ocean(c, t, y0, amp, col=SEA, colL=SEA_L, sad=False, speed=2.0):
    pts = [(-200, 2400)]
    for i in range(0, 1481, 40):
        x = -200 + i; pts.append((x, y0 + amp * math.sin(x / 90 + t * speed)))
    pts.append((1280, 2400)); c.poly(pts, col, INK, 8)
    pts2 = [(-200, 2400)] + [(-200 + i, y0 + 90 + amp * 0.6 * math.sin((-200 + i) / 70 - t * speed * 1.2)) for i in range(0, 1481, 40)] + [(1280, 2400)]
    c.poly(pts2, colL, None, 0)

# ---------------------------------------------------------------- shots
SHOTS = []
def shot(t0, t1):
    def deco(fn): SHOTS.append((t0, t1, fn)); return fn
    return deco

E = lambda lid: L1(lid)
CUT = [0, L0("n02") - 0.1, L0("g01") - 0.08, L0("n03") - 0.1, L0("n04") - 0.05, L0("n05") - 0.15, L0("n06") - 0.05, L0("n07") - 0.05, L0("n08") - 0.1,
       L0("n09") - 0.15, L0("n10") - 0.1, wfind("n10", "Gravity") - 0.05, L0("n11") - 0.1, L0("g03") - 0.1, L0("n12") - 0.15, wfind("n12", "From") - 0.12,
       L0("n13") - 0.1, L0("m01") - 0.05, L0("n14") - 0.15, L0("n15") - 0.1, DUR]

def cam_push(t, t0, t1, z0, z1, c0=(540, 960), c1=(540, 960)):
    x = ease((t - t0) / max(0.01, t1 - t0))
    return (lerp(z0, z1, x), lerp(c0[0], c1[0], x), lerp(c0[1], c1[1], x))

def punch(t, t0, amt=0.07, dur=0.22):  # zoom punch on cut
    return 1 + amt * (1 - eout((t - t0) / dur))

def shake(t, t0, amp=22, dur=0.4, seed=1):
    if t < t0 or t > t0 + dur: return (0, 0)
    k = 1 - (t - t0) / dur; r = random.Random(int(t * 1000) + seed)
    return (r.uniform(-1, 1) * amp * k, r.uniform(-1, 1) * amp * k)

def addsh(*ss): return (sum(s[0] for s in ss), sum(s[1] for s in ss))

# --- S1 hook: the Moon with a price tag, SOLD stamp slams
def s_hook(t):
    t0, t1 = CUT[0], CUT[1]
    ts = wfind("n01", "sold"); td = wfind("n01", "five")
    z, cx, cy = cam_push(t, t0, t1, 1.04, 1.16, (540, 880), (540, 840))
    c = Ctx(vgrad(NAVY, NAVY2, ((60, 50, 140), 34), 2, 120), (z, cx, cy), addsh(shake(t, ts + 0.05, 30, 0.45), shake(t, td, 14, 0.3, 4)))
    c.burst(540, 620, 22, 2600, NAVY, (44, 38, 120), rot=t * 0.35)
    twinkles(c, t, 5, 16, 1000)
    bob = math.sin(t * 2.4) * 10
    moon(c, 560, 570 + bob, 310, "shock" if t >= ts else "neutral", bl=blink(t, 0.3), look=(-0.6, 1))
    if t >= ts:  # moon gasps
        c.ellipse(560, 570 + bob + 110, 36, 46, (130, 40, 50), INK, 8)
    # string + price tag
    c.line([(790, 760 + bob), (860, 880), (830, 960)], INK, 7)
    sw = math.sin(t * 5) * 3
    c.rot_text(800, 1010, " $5 ", "anton", 120, sw, INK, 0, INK, pad=14) if False else None
    c.poly([(680, 950), (920, 950), (965, 1020), (920, 1090), (680, 1090)], YEL, INK, 9); c.circle(925, 1020, 13, NAVY, INK, 5)
    c.text(795, 1022, "$5", "anton", 112, INK)
    gary(c, 290, 950, 0.88, "smug" if t > td else "neutral", 0, blink(t, 1.1), (1, -0.6), "cash", t)
    if t >= ts:  # confetti burst
        rnd = random.Random(5); k = t - ts
        for i in range(26):
            a = rnd.uniform(0, 6.28); sp = rnd.uniform(500, 1100); col = [YEL, PINK, WHITE, ORANGE, GREEN][i % 5]
            x = 560 + math.cos(a) * sp * k; y = 400 + math.sin(a) * sp * k + 900 * k * k
            if k < 1.6: c.rect(x - 14, y - 22, x + 14, y + 22, col, INK, 4, r=4)
    if t < ts:
        c.rot_text(540, 300, "FOR SALE", "anton", 120, -4, WHITE, 7, INK, pad=10)
    else:
        sc = lerp(3.0, 1.0, eout((t - ts) / 0.2))
        c.rot_text(540, 330, "SOLD", "anton", 230 * sc, 10, RED, 0, INK, box=RED, boxw=18, pad=26)
    return c

@shot(CUT[0], CUT[1])
def _s1(t): return s_hook(t)

# --- S2 bored room, 2 a.m., snaps a photo
@shot(CUT[1], CUT[2])
def _s2(t):
    t0, t1 = CUT[1], CUT[2]; tsn = wfind("n02", "snapped")
    z, cx, cy = cam_push(t, t0, t1, 1.12, 1.0, (520, 900), (540, 920))
    z *= punch(t, t0)
    c = Ctx((70, 60, 120), (z, cx, cy), shake(t, tsn, 10, 0.25))
    c.rect(-300, -300, 1380, 1250, (88, 74, 150), None, 0)  # wall
    for i in range(-2, 9): c.line([(i * 150, -300), (i * 150, 1250)], (80, 66, 140), 30, caps=False)
    c.rect(-300, 1250, 1380, 2400, (60, 44, 80), INK, 8)  # floor
    # window with moon
    c.rect(560, 280, 960, 760, NAVY, INK, 12, r=10)
    moon(c, 770, 470, 110, None, glow=False)
    c.line([(760, 280), (760, 760)], INK, 10); c.line([(560, 520), (960, 520)], INK, 10)
    # clock 2:00
    c.rect(170, 330, 470, 470, INK, (255, 255, 255), 6, r=20); c.text(320, 402, "2:00", "anton", 100, (255, 80, 80))
    c.text(320, 290, "A.M.", "black", 34, WHITE, 3, INK)
    # couch + gary
    c.rect(40, 1040, 1040, 1330, (200, 70, 90), INK, OL, r=60); c.rect(70, 900, 1010, 1080, (220, 90, 110), INK, OL, r=50)
    bored = t < tsn
    gary(c, 470, 850, 1.0, "bored" if bored else "happy", 0, blink(t, 0.2, 2.4), (1, -0.5) if not bored else (0.2, 0.5), "phone", t)
    if bored:
        for i in range(3):  # bored sigh puffs
            p = ((t - t0) * 0.8 + i / 3) % 1
            c.text(640 + p * 80, 760 - p * 140, "z", "anton", 40 + 30 * p, (200, 200, 230), 3, INK)
    else:
        c.text(220, 620, "SNAP!", "anton", 90 * lerp(0.5, 1, back((t - tsn) / 0.25)), YEL, 5, INK)
    # camera flash
    fl = 1 - clamp((t - tsn) / 0.18) if t >= tsn else 0
    return c, fl

# --- S3 the listing being typed
@shot(CUT[2], CUT[3])
def _s3(t):
    t0, t1 = CUT[2], CUT[3]
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.08, (540, 760), (540, 800)); z *= punch(t, t0)
    c = Ctx(vgrad((255, 120, 170), (255, 190, 90), ((255, 150, 190), 30), 3), (z, cx, cy))
    phone_frame(c, 160, 130, 920, 1400)
    k = [ws("g01", 0), ws("g01", 1), ws("g01", 3), ws("g01", 5)]
    listing_card(c, 540, 720, 0.98, t, *k)
    # typing thumb
    # gary face inset (speaking)
    c.circle(215, 1150, 115, YEL, INK, 8)
    gary(c, 215, 1165, 0.58, "deadpan", mouth("GARY", t), blink(t, 0.5), (1, -0.3), body=False)
    return c

# --- S4 sleeping, views explode
@shot(CUT[3], CUT[4])
def _s4(t):
    t0, t1 = CUT[3], CUT[4]; tw = wfind("n03", "woke"); tv = wfind("n03", "views")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.1, (540, 900), (540, 860)); z *= punch(t, t0)
    day = ease((t - tw) / 0.6)
    wall = mix((70, 60, 120), (255, 214, 170), day)
    c = Ctx(wall, (z, cx, cy), shake(t, tv, 16, 0.4))
    c.rect(560, 520, 920, 880, mix(NAVY, SKY_DAY, day), INK, 12, r=10)
    if day < 1: moon(c, 740, 680 + 200 * day, 80, None, glow=False)
    if day > 0: c.circle(660, 860 - 200 * day, 64, YEL, INK, 8)
    c.line([(740, 520), (740, 880)], INK, 10); c.line([(560, 700), (920, 700)], INK, 10)
    # bed
    c.rect(80, 1000, 1000, 1330, (110, 160, 255), INK, OL, r=40); c.rect(80, 900, 330, 1060, WHITE, INK, OL, r=40)
    awake = t >= tw
    gary(c, 250, 880, 0.85, "shock" if awake and t > tv else ("neutral" if awake else "sleep"), 0, False, (1, -1), body=False)
    c.rect(170, 990, 1000, 1180, (255, 120, 150), INK, OL, r=40)  # blanket
    if not awake:
        for i in range(3):
            p = ((t - t0) * 0.7 + i / 3) % 1
            c.text(380 + p * 120, 820 - p * 200, "Z", "anton", 50 + 50 * p, WHITE, 4, INK)
    # counter
    a = clamp((t - (t0 + 0.3)) / max(0.1, tv + 0.3 - (t0 + 0.3)))
    v = int(10_000_000 * (a ** 3)); v = 10_000_000 if t >= tv + 0.3 else v
    counter_box(c, 510, 360, 1.0, "VIEWS", f"{v:,}", PINK)
    # notification pings stacking
    n = int(clamp((t - t0) / (tv - t0)) * 5)
    for i in range(n):
        c.rect(150 + i * 14, 300 - i * 0, 420 + i * 14, 370, WHITE, INK, 6, r=20) if False else None
    for i in range(n):
        yy = 780 - i * 0; xx = 880 + 0
    if t > tv:
        c.rot_text(400, 560, "OVERNIGHT!", "anton", 90 * lerp(0.4, 1, back((t - tv) / 0.25)), -6, YEL, 6, INK, pad=10)
    return c

# --- S5 the first message
@shot(CUT[4], CUT[5])
def _s5(t):
    t0, t1 = CUT[4], CUT[5]
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.06, (540, 900), (540, 880)); z *= punch(t, t0)
    c = Ctx(vgrad((120, 220, 255), (90, 160, 255), ((140, 230, 255), 30), 4), (z, cx, cy))
    phone_frame(c, 150, 170, 900, 880, (236, 240, 250))
    c.text(540, 250, "1 NEW MESSAGE", "black", 40, PINK)
    bubble(c, 450, 400, 560, "Is this still available?", WHITE, INK, -1, (t - L0("b01") + 0.05) / 0.3, 44)
    bubble(c, 600, 600, 430, "Yes. Pickup only.", BLUE, WHITE, 1, (t - L0("g02")) / 0.3, 46)
    if L0("n04") <= t < L0("b01"):  # typing dots
        for i in range(3): c.circle(260 + i * 50, 420, 14 + 6 * math.sin(t * 12 - i), (150, 150, 170), None, 0)
    gary(c, 520, 990, 0.85, "deadpan", mouth("GARY", t), blink(t, 0.7), (0, -0.8), "phone", t)
    return c

# --- S6 bidding war (3 sub-shots) with price ticker
def ticker(c, t, val, col=GREEN):
    c.rect(130, 250, 890, 380, INK, WHITE, 6, r=26)
    c.text(510, 285, "CURRENT BID", "black", 32, (190, 190, 210))
    c.text(510, 340, val, "anton", 64, col)
def bid_card(c, t, t0, y, txt1, txt2):
    a = back((t - t0) / 0.3)
    x = lerp(1400, 510, eout((t - t0) / 0.3))
    c.rect(x - 360, y - 85, x + 360, y + 85, YEL, INK, 8, r=30)
    c.text(x, y - 34, txt1, "black", 38, INK); c.text(x, y + 30, txt2, "anton", 66, RED, 0)

@shot(CUT[5], CUT[6])
def _s6a(t):
    t0, t1 = CUT[5], CUT[6]; tb = wfind("n05", "billion")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.08, (540, 900), (540, 880)); z *= punch(t, t0)
    c = Ctx(vgrad(NAVY, (10, 10, 40), ((40, 40, 100), 34), 5, 100), (z, cx, cy), shake(t, tb, 18, 0.4))
    up = 300 * ease((t - t0) / (t1 - t0))
    c.burst(540, 900, 20, 2600, NAVY, (32, 32, 90), rot=-t * 0.3)
    twinkles(c, t, 7, 12, 1300)
    for i in range(6):
        p = ((t - t0) * 1.3 + i / 6) % 1
        c.circle(520 + (i - 2.5) * 70 * p, 1330 + 160 * p, 40 + 80 * p, mix(WHITE, (170, 170, 200), p), INK, 5)
    rocket(c, 520 + math.sin(t * 50) * 3, 1000 - up * 0.6, 1.15, t)
    ticker(c, t, "$1,000,000,000" if t >= tb else ("$" + f"{int(1e9 * clamp((t - t0) / (tb - t0)) ** 4):,}" if t > t0 + 1.2 else "$5"))
    if t >= wfind("n05", "space"): bid_card(c, t, wfind("n05", "space"), 500, "THE SPACE AGENCY", "$1 BILLION")
    return c

@shot(CUT[6], CUT[7])
def _s6b(t):
    t0, t1 = CUT[6], CUT[7]; tb = wfind("n06", "two"); ty = wfind("n06", "yacht")
    z, cx, cy = cam_push(t, t0, t1, 1.12, 1.0, (540, 860), (540, 900)); z *= punch(t, t0)
    c = Ctx(vgrad((255, 200, 60), (255, 120, 60), ((255, 220, 120), 30), 6), (z, cx, cy), addsh(shake(t, tb, 16, 0.35), shake(t, ty, 12, 0.3, 3)))
    c.burst(540, 760, 24, 2600, (255, 190, 60), (255, 210, 90), rot=t * 0.3)
    ocean(c, t, 1180, 18)
    if t >= ty: yacht(c, 540 + 500 * (1 - eout((t - ty) / 0.4)), 1440, 1.2, t)
    tycoon(c, 520, 880, 0.92, 0, t)
    # money rain
    rnd = random.Random(11)
    for i in range(10):
        x = rnd.uniform(140, 900); sp = rnd.uniform(250, 420); ph = rnd.uniform(0, 3)
        y = 200 + ((t - t0) * sp + ph * 300) % 1300
        if t > tb: bill(c, x, y, 0.45)
    ticker(c, t, "$2,000,000,000" if t >= tb else "$1,000,000,000")
    if t >= tb: bid_card(c, t, tb, 500, "A BILLIONAIRE", "$2B + A YACHT" if t >= ty else "$2 BILLION")
    return c

@shot(CUT[7], CUT[8])
def _s6c(t):
    t0, t1 = CUT[7], CUT[8]; tf = wfind("n07", "fifty"); tl = wfind("n07", "lasagna")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.1, (540, 900), (540, 880)); z *= punch(t, t0)
    c = Ctx(vgrad((255, 170, 200), (200, 120, 255), ((255, 200, 220), 30), 7), (z, cx, cy), shake(t, tl, 10, 0.3))
    c.burst(540, 800, 20, 2600, (250, 160, 210), (255, 190, 225), rot=t * 0.2)
    grandma(c, 540, 800, 0.95, 0, t, blink(t, 0.4, 2.2))
    ticker(c, t, "$2,000,000,000")
    if t >= tf: bid_card(c, t, tf, 500, "SOMEONE'S GRANDMA", "$50 + LASAGNA" if t >= tl else "$50")
    if t >= tl:
        for i in range(5):
            a = (t - tl) * 2 + i
            c.star4(200 + i * 160, 680 - 30 * math.sin(a * 2), 18, WHITE)
    return c

# --- S7 Gary raises the price
@shot(CUT[8], CUT[9])
def _s7(t):
    t0, t1 = CUT[8], CUT[9]; tr = wfind("n08", "raised"); t6 = wfind("n08", "six")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.1, (540, 860), (540, 820)); z *= punch(t, t0)
    c = Ctx(vgrad((60, 220, 170), (30, 150, 160), ((90, 240, 190), 30), 8), (z, cx, cy), shake(t, t6, 18, 0.4))
    c.burst(540, 700, 22, 2600, (50, 200, 160), (70, 225, 180), rot=-t * 0.25)
    listing_card(c, 520, 520, 0.68, t, t0 - 10, t0 - 10, t0 - 10, t0 - 10, "$5", strike=tr, price_t=t6)
    gary(c, 540, 965, 0.8, "smug", 0, blink(t, 0.9), (-0.5, -1), "point" if t >= tr else "phone", t)
    if t >= t6: c.rot_text(800, 300, "GENIUS.", "anton", 80 * lerp(0.4, 1, back((t - t6) / 0.25)), -10, YEL, 5, INK, pad=10)
    return c

# --- S8 the Moon is offended
@shot(CUT[9], CUT[10])
def _s8(t):
    t0, t1 = CUT[9], CUT[10]; ts = wfind("n09", "saw"); to = wfind("n09", "offended")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.35, (540, 820), (540, 700)); z *= punch(t, t0)
    red = ease((t - to) / 0.3)
    c = Ctx(vgrad(mix(NAVY, (120, 20, 40), red), mix(NAVY2, (60, 10, 30), red), ((60, 50, 140), 34), 9, 140), (z, cx, cy), shake(t, to, 24, 0.5))
    twinkles(c, t, 9, 14, 1300)
    face = "sleep" if t < ts else ("offended" if t >= to else "neutral")
    moon(c, 540, 760, 380, face, bl=False, t=t, look=(0, 0))
    # tiny phone the moon is reading
    if t >= ts:
        c.rect(430, 1110, 650, 1260, (34, 34, 46), INK, 7, r=20); c.rect(445, 1125, 635, 1245, WHITE, None, 0, r=12)
        c.text(540, 1160, "MOON. $6", "anton", 40, INK); c.text(540, 1210, "slightly used", "xb", 24, (90, 90, 110))
    if t >= to:
        for sd in (-1, 1):  # steam
            for i in range(3):
                p = ((t - to) * 2 + i / 3) % 1
                c.circle(540 + sd * (420 + 60 * p), 480 - 200 * p, 30 + 30 * p, mix(WHITE, (255, 160, 160), p), INK, 5)
        c.rot_text(540, 330, "EXCUSE ME?!", "anton", 96 * lerp(0.4, 1, back((t - to) / 0.25)), 4, YEL, 6, INK, pad=10)
    return c

# --- S9 chaos: tides quit, ocean sulks
@shot(CUT[10], CUT[11])
def _s9a(t):
    t0, t1 = CUT[10], CUT[11]; ts = wfind("n10", "oceans")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.12, (540, 900), (540, 980)); z *= punch(t, t0)
    c = Ctx(vgrad((120, 200, 255), (200, 235, 255)), (z, cx, cy))
    c.circle(860, 300, 90, YEL, INK, 8)
    flat = ease((t - t0) / 0.6)
    ocean(c, t, 760, 40 * (1 - flat), SEA, SEA_L, speed=2 * (1 - flat))
    c.rect(-300, 1100, 1380, 2400, SAND, INK, 8)
    c.rect(150, 1040, 330, 1075, ORANGE, INK, 6, r=16); cat(c, 820, 1090, 0.7, 0)
    # sign + flopping fish
    sa = back((t - t0 - 0.3) / 0.3)
    if sa > 0:
        c.rect(196, 1000 - 0, 214, 1160, (150, 100, 60), INK, 5)
        c.rot_text(205, 960, "TIDES: CLOSED", "anton", 46 * lerp(0.4, 1, sa), 5, RED, 0, INK, box=INK, boxw=6, pad=16) if False else None
        c.rect(90, 900, 320, 1010, WHITE, INK, 7, r=10); c.text(205, 932, "TIDES", "anton", 40, INK); c.text(205, 978, "CLOSED", "anton", 40, RED)
    fy = 1180 - abs(math.sin(t * 7)) * 90; fa = math.sin(t * 7) * 0.5
    c.ellipse(560, fy, 60, 30, (255, 140, 80), INK, 6); c.poly([(610, fy), (660, fy - 30 + 20 * fa), (660, fy + 30 + 20 * fa)], (255, 140, 80), INK, 6); c.circle(530, fy - 6, 7, INK, None, 0)
    for i in range(3): c.ellipse(300 + i * 220, 1200 + (i % 2) * 40, 40, 14, (235, 190, 110), None, 0)
    if t >= ts:  # sulking ocean face
        a = back((t - ts) / 0.3)
        for sd in (-1, 1):
            c.ellipse(540 + sd * 130, 900, 58 * a, 36 * a, WHITE, INK, 7); c.circle(540 + sd * 130, 916, 18 * a, INK, None, 0)
            c.rect(540 + sd * 130 - 60, 860, 540 + sd * 130 + 60, 890, SEA_L, None, 0)
            c.line([(540 + sd * 80, 845), (540 + sd * 185, 868)], INK, 11)
        c.line([(450, 1020), (540, 985), (630, 1020)], INK, 11)
        c.text(540 + 40 * math.sin(t * 2), 690, "...", "anton", 110, WHITE, 5, INK)
    c.rot_text(540, 440, "THE TIDES QUIT", "anton", 92 * lerp(0.4, 1, back((t - t0) / 0.25)), 3, WHITE, 6, INK, pad=10)
    # surfer standing confused
    return c

# --- S10 chaos: gravity weird, cats/cars/wig float, wig reaches orbit
@shot(CUT[11], CUT[12])
def _s9b(t):
    t0, t1 = CUT[11], CUT[12]
    tc = wfind("n10", "Cats"); tk = wfind("n10", "Cars"); tw = wfind("n10", "wig"); to = wfind("n10", "orbit")
    up = ease((t - tw) / max(0.4, to - tw + 0.3))
    z = 1.0 * punch(t, t0); cy = 900 - 1500 * up; cx = 540
    c = Ctx(vgrad((120, 200, 255), (210, 240, 255)), (z, cx, cy), addsh(shake(t, t0, 26, 0.5), shake(t, tc, 10, 0.25, 2), shake(t, tk, 12, 0.25, 3)))
    # sky turns to space above
    c.rect(-400, -2200, 1480, -300, NAVY, None, 0)
    c.rect(-400, -500, 1480, 300, (60, 110, 200), None, 0)
    for i in range(30):
        r = random.Random(i); c.star4(r.uniform(0, 1080), r.uniform(-2100, -400), r.uniform(6, 14), (255, 248, 200))
    moon(c, 760, -1700, 200, "offended", t=t, glow=False)
    # street
    c.rect(-400, 1180, 1480, 2400, (90, 90, 110), INK, 8); c.line([(-400, 1300), (1480, 1300)], YEL, 12, caps=False)
    for i in range(5): c.rect(-60 + i * 250, 700, 140 + i * 250, 1180, [(255, 150, 120), (255, 210, 120), (160, 140, 255), (120, 220, 180), (255, 140, 190)][i], INK, 8, r=8)
    for i in range(5):
        for j in range(3): c.rect(-30 + i * 250 + (j % 2) * 90, 760 + j * 130, 30 + i * 250 + (j % 2) * 90, 840 + j * 130, (255, 250, 210), INK, 5, r=4)
    if up < 0.15: c.rot_text(540, 380, "GRAVITY GOT WEIRD", "anton", 84 * lerp(0.4, 1, back((t - t0) / 0.25)), -3, YEL, 6, INK, pad=10)
    def fl(tt, base_y, sp=260): return base_y - sp * max(0, t - tt) - 40 * ease((t - tt) / 0.3)
    if t >= tc:
        cat(c, 260, fl(tc, 1080), 0.9, math.sin(t * 2) * 0.6); cat(c, 820, fl(tc + 0.2, 1110, 220), 0.7, -math.sin(t * 2.3) * 0.7, (240, 240, 240))
    else:
        cat(c, 260, 1110, 0.9, 0); cat(c, 820, 1130, 0.7, 0, (240, 240, 240))
    car(c, 540, fl(tk, 1260, 200) if t >= tk else 1260, 1.0, math.sin(t * 1.5) * 0.3 if t >= tk else 0, RED)
    # wig rockets to orbit
    wy = 1080 - (2700 * ease((t - tw) / max(0.4, to - tw + 0.4))) if t >= tw else 1080
    if t >= tw:
        for dx in (-40, 0, 40): c.line([(560 + dx, wy + 70 + abs(dx)), (560 + dx, wy + 220 + abs(dx))], WHITE, 10)
    wig(c, 560, wy, 1.1)
    if t >= to:
        c.rot_text(540, cy - 560 + 960 - 900, "ORBIT ACHIEVED", "anton", 70 * lerp(0.4, 1, back((t - to) / 0.25)), 4, WHITE, 5, INK, pad=10)
    return c

# --- S11 alien 1-star review + Gary reply
@shot(CUT[12], CUT[13])
def _s10(t):
    t0, t1 = CUT[12], CUT[13]; tr = wfind("n11", "review")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.08, (540, 920), (540, 880)); z *= punch(t, t0)
    c = Ctx(vgrad((20, 10, 50), (60, 20, 90), ((70, 40, 120), 34), 10, 120), (z, cx, cy))
    twinkles(c, t, 11, 12, 1300)
    c.burst(540, 1500, 18, 2600, (40, 20, 80), (55, 30, 100), rot=t * 0.2) if False else None
    ufo(c, 540, 1180 + 10 * math.sin(t * 3), 1.4, t)
    alien(c, 520, 900 + 8 * math.sin(t * 3), 1.15, mouth("ALIEN", t), blink(t, 0.3), t)
    if t >= wfind("n11", "review"):
        review_card(c, 540, 470, 1.0, 1, "\"Moon has holes.\"", "Very disappointing.", "— Visitor from far away", t, wfind("n11", "review"))
    return c

@shot(CUT[13], CUT[14])
def _s10b(t):
    t0, t1 = CUT[13], CUT[14]
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.1, (540, 860), (540, 820)); z *= punch(t, t0)
    c = Ctx(vgrad((255, 120, 170), (255, 190, 90), ((255, 150, 190), 30), 3), (z, cx, cy))
    c.burst(540, 700, 22, 2600, (255, 130, 170), (255, 150, 185), rot=t * 0.2)
    review_card(c, 540, 370, 0.72, 1, "\"Moon has holes.\"", "Very disappointing.", "— Visitor from far away", t, t0 - 5)
    bubble(c, 530, 620, 700, "Those are craters. Pickup only.", BLUE, WHITE, 1, (t - t0) / 0.3, 42)
    gary(c, 540, 925, 0.95, "deadpan", mouth("GARY", t), blink(t, 0.1), (0, -0.4), "phone", t)
    return c

# --- S12 auction closes: countdown + winning bid
@shot(CUT[14], CUT[15])
def _s11(t):
    t0, t1 = CUT[14], CUT[15]; tw = wfind("n12", "winning"); tf = wfind("n12", "Five"); tx = wfind("n12", "exact")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.2, (540, 900), (540, 800)); z *= punch(t, t0)
    c = Ctx(vgrad((10, 10, 20), (30, 20, 50)), (z, cx, cy), shake(t, tf, 14, 0.3))
    # countdown clock
    rem = max(0, 3 - int((t - t0) / 0.6))
    c.rect(170, 330, 910, 560, INK, WHITE, 8, r=30)
    c.text(540, 380, "AUCTION ENDS AT MIDNIGHT", "black", 32, (200, 200, 220))
    c.text(540, 480, f"00:00:0{rem}", "anton", 120, RED if rem == 0 else WHITE)
    if t >= tw:
        a = back((t - tw) / 0.35)
        c.rect(540 - 340 * a, 650, 540 + 340 * a, 1120, YEL, INK, 9, r=36)
        if a > 0.6:
            c.text(540, 720, "WINNING BID", "black", 52, INK)
            if t >= tf: c.text(540, 860, "$5", "anton", 200 * lerp(0.4, 1, back((t - tf) / 0.25)), GREEN_D, 4, INK)
            if t >= tx: c.text(540, 1030, "EXACT CHANGE", "black", 46, RED)
    return c

@shot(CUT[15], CUT[16])
def _s11b(t):
    t0, t1 = CUT[15], CUT[16]; tm = wfind("n12", "Moon")
    z, cx, cy = cam_push(t, t0, t1, 1.25, 1.0, (540, 760), (540, 860))
    c = Ctx(vgrad(NAVY, NAVY2, ((60, 50, 140), 34), 2, 120), (z, cx, cy), shake(t, tm, 30, 0.6))
    c.burst(540, 720, 26, 2600, NAVY, (50, 44, 130), rot=t * 0.4)
    twinkles(c, t, 5, 16, 1300)
    moon(c, 540, 720, 340, "smug" if t >= tm else "neutral", bl=blink(t, 0.6), t=t, look=(0, 0.6))
    # moon holds the $5 bill with a little hand
    c.circle(780, 980, 40, MOONC, INK, 7); bill(c, 820, 900, 0.9)
    if t >= tm:
        c.rot_text(540, 330, "BUYER: THE MOON", "anton", 92 * lerp(0.4, 1, back((t - tm) / 0.25)), -4, YEL, 6, INK, pad=10)
    return c

# --- S13 it bought itself: tides back, cats down, 5-star review
@shot(CUT[16], CUT[17])
def _s12(t):
    t0, t1 = CUT[16], CUT[17]
    tt = wfind("n13", "tides"); tc = wfind("n13", "cats"); tg = wfind("n13", "Gary")
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.08, (540, 900), (540, 920)); z *= punch(t, t0)
    c = Ctx(vgrad((40, 40, 110), (120, 80, 180), ((80, 70, 170), 34), 12, 90), (z, cx, cy))
    twinkles(c, t, 13, 14, 700)
    moon(c, 540, 470, 240, "happy", bl=blink(t, 0.2), t=t)
    c.rect(-300, 1150, 1380, 2400, SAND, INK, 8)
    back_t = ease((t - tt) / 0.6)
    ocean(c, t, 1100 - 260 * back_t, 10 + 40 * back_t, SEA, SEA_L, speed=0.3 + 2.2 * back_t)
    for i, (x, col) in enumerate(((240, ORANGE), (800, (240, 240, 240)), (520, (90, 90, 90)))):
        y = lerp(200, 1080, eout((t - tc - 0.1 * i) / 0.7)) if t >= tc else 150 - 400
        if t >= tc: cat(c, x, y, 0.6, 0, col)
    if t >= tg: review_card(c, 540, 1020 if False else 860, 0.85, 5, "\"Great seller.\"", "Would buy myself again.", "— The Moon", t, tg)
    return c

@shot(CUT[17], CUT[18])
def _s12b(t):
    t0, t1 = CUT[17], CUT[18]
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.15, (540, 820), (540, 760)); z *= punch(t, t0)
    c = Ctx(vgrad((40, 40, 110), (120, 80, 180), ((80, 70, 170), 34), 12, 90), (z, cx, cy))
    c.burst(540, 700, 24, 2600, (60, 50, 140), (75, 62, 160), rot=t * 0.3)
    twinkles(c, t, 13, 14, 1200)
    moon(c, 540, 560, 300, "happy", mouth("MOON", t), blink(t, 0.4), t)
    review_card(c, 540, 1010, 0.72, 5, "\"Great seller.\"", "Would buy myself again.", "— The Moon", t, t0 - 5)
    return c

# --- S14 Gary looks at his $5, then at the ocean -> series tease
@shot(CUT[18], CUT[19])
def _s13(t):
    t0, t1 = CUT[18], CUT[19]; to = wfind("n14", "ocean")
    z, cx, cy = cam_push(t, t0, t1, 1.15, 1.0, (540, 900), (540, 900)); z *= punch(t, t0)
    c = Ctx(vgrad((255, 160, 110), (255, 210, 150)), (z, cx, cy))
    c.circle(540, 820, 160, (255, 230, 120), INK, 8)
    c.rect(-300, 1150, 1380, 2400, SAND, INK, 8)
    ocean(c, t, 900, 22, SEA, SEA_L)
    lookx = 0.6 if t >= to else -0.2; looky = -0.2 if t >= to else 1
    gary(c, 360, 900, 0.95, "smug" if t >= to else "neutral", 0, blink(t, 0.5), (lookx, looky), "cash", t)
    return c

@shot(CUT[19], CUT[20])
def _s14(t):
    t0, t1 = CUT[19], CUT[20]
    z, cx, cy = cam_push(t, t0, t1, 1.0, 1.1, (540, 900), (540, 860)); z *= punch(t, t0, 0.1)
    c = Ctx(vgrad((60, 180, 250), (30, 110, 210), ((90, 200, 255), 30), 14), (z, cx, cy), shake(t, t0 + 0.1, 16, 0.35))
    c.burst(540, 760, 24, 2600, (50, 150, 240), (70, 170, 250), rot=t * 0.3)
    listing_card(c, 540, 700, 0.78, t, t0 - 9, t0 - 9, t0 - 9, t0 - 9, "$5")
    # overwrite photo + title for OCEAN listing
    S = 0.78
    c.rect(540 - 290 * S, 700 - 320 * S, 540 + 290 * S, 700 + 40 * S, SEA, INK, 6 * S, r=20 * S)
    for k in range(3):
        pts = [(540 - 290 * S + 10 + i, 700 - 220 * S + k * 80 * S + 12 * math.sin(i / 30 + t * 3 + k)) for i in range(0, int(580 * S) - 20, 10)]
        c.line(pts, WHITE, 7, caps=False)
    c.rect(540 - 300 * S, 700 + 60 * S, 540 + 300 * S, 700 + 240 * S, WHITE, None, 0)
    c.text(540 - 290 * S, 700 + 105 * S, "OCEAN.", "black", 70 * S, INK, anchor="lm")
    c.text(540 - 290 * S, 700 + 185 * S, "Slightly wet.", "xb", 44 * S, (90, 90, 110), anchor="lm")
    a = back((t - (t0 + 0.2)) / 0.3)
    c.rot_text(520, 300, "NEW LISTING", "anton", 100 * lerp(0.4, 1, a), -4, YEL, 6, INK, pad=10)
    return c

# ---------------------------------------------------------------- captions (1x, on final frame)
CAPS = []
def build_caps():
    f = font("anton", 92)
    for l in T["lines"]:
        cur = []
        for i, w in enumerate(l["words"]):
            if cur and f.getlength(" ".join(x["w"] for x in cur + [w]).upper()) > 600:
                CAPS.append(dict(words=cur, s=cur[0]["s"], e=w["s"], spk=l["spk"])); cur = []
            cur.append(w)
            txt = " ".join(x["w"] for x in cur).upper()
            end_p = w["w"][-1] in ".,?!" 
            if len(cur) >= 3 or end_p or f.getlength(txt) > 640 or i == len(l["words"]) - 1:
                CAPS.append(dict(words=cur, s=cur[0]["s"], e=(l["words"][i + 1]["s"] if i + 1 < len(l["words"]) else l["end"] + 0.12), spk=l["spk"])); cur = []
build_caps()
SPKCOL = {"NARR": YEL, "GARY": (120, 230, 255), "BUYER": (255, 170, 210), "ALIEN": (140, 255, 120), "MOON": (255, 236, 160)}

def captions(im, t):
    g = None
    for cp in CAPS:
        if cp["s"] - 0.03 <= t < cp["e"]: g = cp
    if g is None: return
    d = ImageDraw.Draw(im); f = font("anton", 92); sp = f.getlength(" ")
    toks = [w["w"].upper().strip('"') for w in g["words"]]
    age = t - g["s"]; sc = lerp(0.85, 1.0, back(age / 0.12))
    hi = YEL if g["spk"] == "NARR" else SPKCOL[g["spk"]]
    curk = [k for k, w in enumerate(g["words"]) if w["s"] - 0.02 <= t]; curk = curk[-1] if curk else -1
    fss = [font("anton", 92 * (1.1 if k == curk else 1.0) * sc) for k in range(len(toks))]
    widths = [fs.getlength(x) for fs, x in zip(fss, toks)]; sp = 24 * sc; tot = sum(widths) + sp * (len(toks) - 1)
    x = 510 - tot / 2; y = 1240
    for k, (w, ww) in enumerate(zip(g["words"], widths)):
        on = k <= curk; cur = k == curk
        col = hi if cur else (WHITE if on else (225, 225, 230))
        d.text((x + ww / 2, y), toks[k], font=fss[k], fill=col, anchor="mm", stroke_width=9, stroke_fill=INK)
        x += ww + sp

# ---------------------------------------------------------------- frame
def frame(t, caps=True):
    for t0, t1, fn in SHOTS:
        if t0 <= t < t1: break
    r = fn(t); fl = 0
    if isinstance(r, tuple): r, fl = r
    im = r.img.reduce(SS)
    if fl > 0: im = Image.blend(im, Image.new("RGB", im.size, WHITE), min(1, fl) * 0.85)
    if caps: captions(im, t)
    return im

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "still":
        frame(float(sys.argv[2]), len(sys.argv) < 5).save(sys.argv[3]); print("ok")
    elif cmd == "chunk":
        f0, f1, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                              "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
        for n in range(f0, f1):
            p.stdin.write(frame(n / FPS).tobytes())
            if n % 60 == 0: print(n, flush=True)
        p.stdin.close(); p.wait(); print("done", out)
    elif cmd == "sheet":  # contact sheet every 1 s
        ts = [float(x) for x in np.arange(0.5, DUR, 1.0)]; cols = 10; tw_, th_ = 216, 384
        rows = math.ceil(len(ts) / cols); sh = Image.new("RGB", (cols * tw_, rows * (th_ + 24)), (30, 30, 30)); d = ImageDraw.Draw(sh)
        for i, tt in enumerate(ts):
            im = frame(tt).resize((tw_, th_)); sh.paste(im, ((i % cols) * tw_, (i // cols) * (th_ + 24) + 24)); d.text(((i % cols) * tw_ + 6, (i // cols) * (th_ + 24) + 4), f"{tt:.1f}s", fill=WHITE)
        sh.save(sys.argv[2], quality=85); print("ok", len(ts))
