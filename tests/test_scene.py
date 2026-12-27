# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Misst die eingebaute Szenenerkennung an echten Testfotos: python test_scene.py ORDNER_seg_test"""
import sys, os, glob; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2, collections
from illuminator.engine import analyze as A
M = {"mountain": ("landscape", "snow", "sunset", "forest"), "glacier": ("snow", "landscape"), "forest": ("forest", "sunset"), "buildings": ("city", "night"), "street": ("city", "night"), "sea": ("beach", "sunset")}; ok = n = 0
for c, good in M.items():
    r = collections.Counter()
    for f in sorted(glob.glob(f"{sys.argv[1]}/{c}/*.jpg"))[::int(sys.argv[2]) if len(sys.argv) > 2 else 6]: im = cv2.cvtColor(cv2.imread(f), cv2.COLOR_BGR2RGB); r[A.scene(im, [], *A.sky(im)[::-1])[0]] += 1
    h = sum(r[k] for k in good); ok += h; n += sum(r.values()); print(c, f"{h / sum(r.values()):.3f}", dict(r))
print(f"passendes Motiv: {ok / n:.4f} ({n} Fotos)")
