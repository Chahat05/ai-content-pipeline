"""Contact sheet of stills at given times: python contact_sheet.py out.jpg 0.5 3 7.2 ..."""
import os, sys, subprocess
from PIL import Image
out = sys.argv[1]; ts = sys.argv[2:]
os.makedirs("qa", exist_ok=True)
ims = []
for t in ts:
    subprocess.run(["python3", "render.py", "still", t, f"qa/_{t}.png"], check=True, capture_output=True)
    ims.append(Image.open(f"qa/_{t}.png").resize((360, 640)))
n = min(6, len(ims)); rows = (len(ims) + n - 1) // n
m = Image.new("RGB", (360 * n, 640 * rows), (20, 20, 20))
for i, im in enumerate(ims): m.paste(im, ((i % n) * 360, (i // n) * 640))
m.save(out, quality=82)
