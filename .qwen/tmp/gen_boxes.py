import glob
import json
import re

from PIL import Image

files = sorted(glob.glob("frontend/src/assets/books/*.webp"),
               key=lambda p: int(re.search(r"(\d+)\.webp$", p).group(1)))
boxes = []
for p in files:
    im = Image.open(p)
    b = im.getchannel("A").point(lambda v: 255 if v >= 250 else 0).getbbox()
    boxes.append({"x": b[0], "y": b[1], "w": im.size[0], "h": im.size[1], "bh": b[3] - b[1]})
with open("frontend/src/assets/books/boxes.json", "w") as f:
    json.dump(boxes, f)
print("BOXES", len(boxes))
