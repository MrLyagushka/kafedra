"""Post-шаг пайплайна gen_books.py: даунскейл рендеров до экранного масштаба.

Показ книги <= 185x258 CSS-px (DPR3 -> 555x774), поэтому 768x1152 даёт запас
чёткости без 25 МБ RGBA-растра на книгу. boxes.json не перегенерируется:
measure() использует только отношения bbox, инвариантные к масштабу.
"""
import glob
import sys

from PIL import Image

W, H = 768, 1152
paths = sorted(glob.glob("frontend/src/assets/books/*.webp"), key=lambda p: int(p.split("/")[-1].split(".")[0]))
for p in paths:
    im = Image.open(p).convert("RGBA")
    if im.size == (W, H):
        continue
    im.resize((W, H), Image.LANCZOS).save(p, "WEBP", quality=90, method=6)
    print("DOWNSCALED", p)
print("DONE", len(paths))
