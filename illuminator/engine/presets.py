# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Arbeitsweisen (Workflows): passende Startwerte je erkannter Motivart, dazu eigene Presets."""
import copy, json, os
from . import params as P

BASE = {"smart.enhance": 50, "smart.color": 50, "tone.contrast": 6, "tone.depth": 14, "presence.clarity": 6, "sharp.amount": 38, "sharp.masking": 30, "color.fidelity": 15}
_PORT = {"tone.depth": 6, "presence.clarity": 0, "smart.skin": 35, "smart.color": 35, "skin.smooth": 28, "skin.blemish": 30, "skin.shine": 25, "eyes.enhance": 32, "eyes.dark": 30, "face.teeth": 25, "face.lips": 15, "face.light": 12, "skin.area": "face", "sharp.masking": 50}
SCENE = {
    "portrait": _PORT, "group": {**_PORT, "skin.smooth": 18, "face.light": 6},
    "landscape": {"tone.depth": 22, "presence.clarity": 12, "presence.atmosphere": 14, "color.sky": 25, "color.greens": 15, "color.vibrancy": 14, "presence.texture": 8},
    "sunset": {"smart.color": 15, "smart.enhance": 32, "color.vibrancy": 24, "light.highlights": -22, "tone.depth": 16, "color.browns": 0},
    "night": {"smart.enhance": 30, "smart.color": 25, "tone.black": 6, "noise.auto": "medium", "noise.hot": 50, "light.highlights": -25, "color.fidelity": 30, "presence.clarity": 10},
    "snow": {"smart.enhance": 28, "light.highlights": -18, "color.tint": 30, "tone.depth": 20, "presence.texture": 12},
    "beach": {"color.sky": 28, "color.sky_recipe": "aqua", "color.vibrancy": 16, "light.highlights": -14, "presence.atmosphere": 10},
    "forest": {"color.greens": 28, "color.greens_recipe": "forest", "color.browns": 12, "color.browns_recipe": "autumn", "presence.texture": 12, "tone.depth": 20, "light.shadows": 8},
    "city": {"tone.depth": 24, "presence.clarity": 14, "presence.texture": 10, "color.vibrancy": 6},
    "animal": {"presence.texture": 16, "tone.depth": 16, "sharp.amount": 48, "smart.color": 35},
    "food": {"color.tint": 25, "color.vibrancy": 18, "light.exposure": 4, "presence.clarity": 8, "presence.texture": 8, "color.browns": 8},
    "flower": {"color.vibrancy": 10, "smart.color": 35, "color.nd": 30, "presence.texture": 8, "sharp.masking": 45},
    "underwater": {"color.filter": 60, "color.filter_type": "water", "color.tint": 60, "tone.contrast": 18, "presence.atmosphere": 25, "smart.color": 40},
    "bw": {"smart.color": 0, "color.fidelity": 0, "tone.depth": 22, "tone.contrast": 12}, "general": {}}
WORKFLOWS = {"natural": ("Natürlich", "Natural", "Dezente Korrektur, nah am Motiv.", "Subtle correction, true to the scene."), "vivid": ("Lebendig", "Vivid", "Mehr Farbe und Tiefe.", "More colour and depth."),
             "contrast": ("Dramatisch", "Dramatic", "Kräftiger Kontrast, dichte Tiefen.", "Strong contrast, dense shadows."), "soft": ("Sanft", "Soft", "Helles, weiches Licht.", "Bright, soft light."),
             "people": ("Menschen", "People", "Retusche und Hauttöne im Mittelpunkt.", "Focus on retouching and skin tones."), "restore": ("Alte Fotos", "Old photos", "Frischt verblasste Abzüge und Scans auf.", "Revives faded prints and scans."), "mono": ("Schwarzweiß", "Black & white", "Fein abgestimmte Graustufen.", "Finely tuned greyscale.")}
_W = {"vivid": {"color.vibrancy": 28, "smart.enhance": 70, "tone.depth": 26, "color.contrast": 30, "presence.clarity": 12, "color.fid_mode": "vivid"},
      "contrast": {"tone.contrast": 26, "tone.depth": 34, "presence.clarity": 26, "tone.black": 10, "light.highlights": -18, "presence.texture": 14, "vig.amount": -18, "presence.vibrance": -6},
      "soft": {"light.exposure": 6, "tone.diffusion": 26, "tone.contrast": 0, "tone.depth": 4, "presence.clarity": -8, "light.shadows": 16, "light.highlights": -12},
      "people": {**_PORT, "skin.smooth": 38, "skin.blemish": 45, "eyes.enhance": 42, "eyes.catch": 20, "face.light": 20, "makeup.blush": 10},
      "restore": {"repair.dust": 40, "repair.fade": 75, "noise.auto": "medium", "smart.enhance": 35, "smart.color": 40, "color.contrast": 20, "tone.depth": 10, "sharp.amount": 45, "sharp.masking": 45, "sharp.radius": 1.4},
      "mono": {"bw.on": True, "bw.red": 10, "bw.orange": 12, "bw.blue": -28, "bw.green": 8, "tone.contrast": 16, "tone.depth": 28, "smart.color": 0, "color.vibrancy": 0, "grain.amount": 10, "grain.size": 45}}


def workflow(name, scene):
    """Vollstaendiger Satz Startwerte (nur Abweichungen vom Grundzustand)"""
    v = {**BASE, **SCENE.get(scene, {})}
    if name == "natural":
        v = {k: (round(x * .7) if isinstance(x, (int, float)) and not isinstance(x, bool) and k not in ("sharp.masking", "noise.hot") else x) for k, x in v.items()}
    else:
        for k, x in _W.get(name, {}).items():
            c = v.get(k); v[k] = max(c, x) if isinstance(c, (int, float)) and isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 and c > 0 else x
        if name == "people" or scene in ("portrait", "group"):
            v["presence.clarity"] = min(6, v.get("presence.clarity", 0)); v["presence.texture"] = 0
    v["edit.workflow"] = name; return v


KEEP = ("geo.", "spots.", "faces.", "skymask.strokes", "edit.disabled")


def apply(p, values, keep=KEEP):
    """Setzt auf Grundwerte zurueck und legt die Werte darueber; Zuschnitt, Flecken usw. bleiben"""
    q = P.defaults()
    for k in q:
        if k.startswith(keep): q[k] = copy.deepcopy(p[k])
    c = P.clean({**q, **values}); return c


class Store:
    """Kleine JSON-Ablage fuer eigene Presets"""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f: self.d = json.load(f)
            if not isinstance(self.d, dict): self.d = {}
        except (OSError, ValueError): self.d = {}

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True); t = self.path + ".neu"
        with open(t, "w", encoding="utf-8") as f: json.dump(self.d, f, ensure_ascii=False, indent=1)
        os.replace(t, self.path)
