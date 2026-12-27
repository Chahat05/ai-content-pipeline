"""cover.jpg 1080x1920: hook frame (no captions) + 5 big words"""
import sys
from PIL import Image, ImageDraw, ImageFilter
import render as R
im = R.frame(1.6, caps=False).convert("RGB")
d = ImageDraw.Draw(im)
# darken lower band for legibility
ov = Image.new("RGBA", im.size, (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
for i in range(860):
    od.line([(0, 1060 + i), (1080, 1060 + i)], fill=(10, 8, 30, int(200 * min(1, i / 140))))
im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB"); d = ImageDraw.Draw(im)
def big(txt, y, size, fill):
    f = R.font("anton", size)
    while f.getlength(txt) > 860: size -= 4; f = R.font("anton", size)
    d.text((540, y), txt, font=f, fill=fill, anchor="mm", stroke_width=14, stroke_fill=R.INK)
big("HE SOLD THE MOON", 1170, 150, R.WHITE)
big("FOR $5", 1370, 250, R.YEL)
im.save(sys.argv[1], quality=92)
im.resize((270, 480)).save(sys.argv[2], quality=90)
print("ok")
