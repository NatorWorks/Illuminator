# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Alle Regler mit Bereich, Grundwert, Beschriftung und Hinweis. Grundwert = keine Wirkung."""
import copy

S, O, B, C_, X = "slider", "option", "bool", "color", "custom"

GREENS = {"intense": ("Sattes Grün", "Intense green", 142, 1.35, -.01), "golden": ("Goldrute", "Goldenrod", 100, 1.25, .02),
          "evergreen": ("Immergrün", "Evergreen", 152, 1.05, -.05), "tropic": ("Tropenwald", "Tropical forest", 146, 1.5, -.03),
          "forest": ("Waldgrün", "Forest green", 139, 1.0, -.07)}
BROWNS = {"mahogany": ("Mahagoni", "Mahogany", 32, 1.25, -.04), "sienna": ("Gebrannte Siena", "Burnt sienna", 44, 1.35, -.01),
          "sepia": ("Sepia", "Sepia", 68, .85, 0), "clay": ("Ton", "Clay", 50, 1.0, .02), "autumn": ("Herbst", "Autumn", 55, 1.55, .01)}
SKIES = {"royal": ("Königsblau", "Royal blue", 264, 1.45, -.07), "cerulean": ("Coelinblau", "Cerulean", 245, 1.35, -.05),
         "aqua": ("Aquamarin", "Aquamarine", 218, 1.25, -.03), "night": ("Nacht verstärken", "Night enhance", 268, 1.25, -.05),
         "nightsky": ("Nachthimmel", "Night sky", 275, 1.5, -.09), "sunset": ("Sonnenuntergang", "Sunset", 48, 1.5, -.03)}
FILTERS = {"warm85": ("Warm (stark)", "Warming (strong)", (1.0, .72, .42)), "warm81": ("Warm (sanft)", "Warming (soft)", (1.0, .87, .70)),
           "cool80": ("Kühl (stark)", "Cooling (strong)", (.45, .70, 1.0)), "cool82": ("Kühl (sanft)", "Cooling (soft)", (.75, .88, 1.0)),
           "water": ("Unterwasser", "Underwater", (1.0, .55, .50)), "deepwater": ("Unterwasser tief", "Deep underwater", (1.0, .40, .36)),
           "magenta": ("Magenta (gegen Grün)", "Magenta (against green)", (1.0, .68, 1.0)), "green": ("Grün (gegen Magenta)", "Green (against magenta)", (.75, 1.0, .75)),
           "gold": ("Gold", "Gold", (1.0, .80, .35)), "rose": ("Rosé", "Rose", (1.0, .68, .74)), "teal": ("Petrol", "Teal", (.45, .92, .95)), "violet": ("Violett", "Violet", (.78, .62, 1.0))}
GRAIN_PRESETS = {"subtle": ("Dezent", "Subtle", 18, 35, 40, 0, 0), "medium": ("Mittel", "Medium", 35, 50, 50, 0, 0), "heavy": ("Kräftig", "Heavy", 62, 65, 65, 0, 0),
                 "bw50": ("SW 50 feinkörnig", "B&W 50 fine", 14, 20, 35, 0, 0), "bw100": ("SW 100 flachkristallin", "B&W 100 tabular", 20, 28, 35, 0, 0),
                 "bw400": ("SW 400 klassisch", "B&W 400 classic", 42, 52, 62, 0, 5), "bw3200": ("SW 3200 grob", "B&W 3200 coarse", 78, 78, 75, 0, -10),
                 "col50": ("Dia 50", "Slide 50", 12, 22, 35, 25, 0), "col200": ("Farbe 200", "Colour 200", 28, 42, 50, 45, 0),
                 "col400": ("Farbe 400", "Colour 400", 36, 48, 50, 50, -5), "tung800": ("Kunstlicht 800", "Tungsten 800", 52, 60, 60, 60, -25)}
BANDS = [("red", "Rot", "Red", 27), ("orange", "Orange", "Orange", 58), ("yellow", "Gelb", "Yellow", 102), ("green", "Grün", "Green", 142),
         ("aqua", "Türkis", "Aqua", 195), ("blue", "Blau", "Blue", 256), ("purple", "Violett", "Purple", 300), ("magenta", "Magenta", "Magenta", 342)]
STRENGTH3 = [("low", "Niedrig", "Low"), ("medium", "Mittel", "Medium"), ("high", "Hoch", "High")]


def _d(d):
    return [(k, v[0], v[1]) for k, v in d.items()]


def s(key, de, en, lo, hi, dv, tde="", ten="", adv=False):
    return dict(k=key, t=S, de=de, en=en, lo=lo, hi=hi, d=dv, tde=tde, ten=ten or tde)


def o(key, de, en, opts, dv, tde="", ten=""):
    return dict(k=key, t=O, de=de, en=en, opts=opts, d=dv, tde=tde, ten=ten or tde)


def b(key, de, en, dv=False, tde="", ten=""):
    return dict(k=key, t=B, de=de, en=en, d=dv, tde=tde, ten=ten or tde)


def c(key, de, en, dv, tde="", ten=""):
    return dict(k=key, t=C_, de=de, en=en, d=dv, tde=tde, ten=ten or tde)


def x(key, dv):
    return dict(k=key, t=X, de="", en="", d=dv, tde="", ten="")


def _adj(p):
    return [("exposure", "Belichtung", "Exposure"), ("contrast", "Kontrast", "Contrast"), ("highlights", "Lichter", "Highlights"),
            ("shadows", "Tiefen", "Shadows"), ("whites", "Weiß", "Whites"), ("blacks", "Schwarz", "Blacks")]


# (id, deutsch, englisch, gruppe, regler)
SECTIONS = [
    ("smart", "Intelligente Bearbeitung", "Smart Editing", "quick", [
        s("enhance", "Verbessern", "Enhance", 0, 200, 0, "Verbessert Licht und Kontrast passend zu diesem Foto. 50 ist ein guter Start.", "Improves light and contrast for this photo. 50 is a good start."),
        s("color", "Farbe", "Color", 0, 100, 0, "Belebt matte Farben und entfernt Farbstiche.", "Revives dull colours and removes colour casts."),
        s("skin", "Hautton", "Skin tone", 0, 150, 0, "Bringt Hauttöne in einen natürlichen Bereich.", "Brings skin tones into a natural range.")]),
    ("tone", "Ton", "Tone", "develop", [
        s("exposure", "Belichtung (Automatik)", "Exposure (auto)", 0, 150, 0, "Korrigiert das Licht bereichsweise: Dunkles wird geöffnet, Helles bleibt erhalten.", "Corrects light area by area: opens dark parts, keeps bright ones."),
        o("strength", "Stärke der Automatik", "Auto strength", STRENGTH3, "medium"),
        b("face_aware", "Gesichter berücksichtigen", "Face-aware exposure", True, "Richtet die Helligkeit nach erkannten Gesichtern aus.", "Balances brightness towards detected faces."),
        s("contrast", "Superkontrast", "Super contrast", 0, 50, 0, "Gibt flauen Fotos Tiefe und Biss.", "Adds depth and pop to flat photos."),
        s("diffusion", "Lichtdiffusion", "Light diffusion", 0, 100, 0, "Macht das Licht weicher.", "Softens the light."),
        s("depth", "Tiefe", "Depth", 0, 100, 0, "Verstärkt den Kontrast von Bildpunkt zu Bildpunkt.", "Increases local contrast."),
        o("depth_mode", "Art der Tiefe", "Depth type", [("contrast", "Kontrast", "Contrast"), ("definition", "Definition", "Definition")], "contrast"),
        s("white", "Weißpunkt", "White point", 0, 100, 0, "Hellt die hellsten Stellen bis reinweiß auf.", "Pushes the brightest parts to pure white."),
        s("black", "Schwarzpunkt", "Black point", 0, 100, 0, "Legt fest, wo Schwarz beginnt.", "Sets where black begins.")]),
    ("light", "Licht", "Light", "develop", [
        s("exposure", "Belichtung", "Exposure", -100, 100, 0, "±100 entspricht ±2,5 Blendenstufen.", "±100 equals ±2.5 stops."), s("contrast", "Kontrast", "Contrast", -100, 100, 0),
        s("highlights", "Lichter", "Highlights", -100, 100, 0), s("shadows", "Tiefen", "Shadows", -100, 100, 0),
        s("whites", "Weiß", "Whites", -100, 100, 0), s("blacks", "Schwarz", "Blacks", -100, 100, 0)]),
    ("levels", "Tonwerte", "Levels", "develop", [x("data", {k: [0, 1.0, 255, 0, 255] for k in ("rgb", "r", "g", "b")})]),
    ("curves", "Kurven", "Curves", "develop", [
        x("data", {k: [[0, 0], [1, 1]] for k in ("l", "rgb", "r", "g", "b")}),
        s("p_hi", "Lichter", "Highlights", -100, 100, 0), s("p_li", "Helle Töne", "Lights", -100, 100, 0),
        s("p_da", "Dunkle Töne", "Darks", -100, 100, 0), s("p_sh", "Tiefen", "Shadows", -100, 100, 0)]),
    ("presence", "Präsenz", "Presence", "develop", [
        s("texture", "Textur", "Texture", -100, 100, 0, "Feine Strukturen wie Stoff, Fell oder Rinde.", "Fine structure such as fabric, fur or bark."),
        s("clarity", "Klarheit", "Clarity", -100, 100, 0, "Kontrast in den Mitteltönen, ohne Säume an Kanten.", "Midtone contrast without halos."),
        s("atmosphere", "Atmosphäre", "Atmosphere", -100, 100, 0, "Nach rechts Dunst entfernen, nach links Dunst hinzufügen.", "Right removes haze, left adds it."),
        s("vibrance", "Dynamik", "Vibrancy", -100, 100, 0), s("saturation", "Sättigung", "Saturation", -100, 100, 0)]),
    ("color", "Farbe", "Color", "develop", [
        s("contrast", "Farbkontrast", "Color contrast", 0, 200, 0, "Frischt verblasste Farben auf, jeder Farbkanal einzeln.", "Restores faded colours channel by channel."),
        s("fidelity", "Farbtreue", "Fidelity", 0, 100, 0, "Führt ins Violette verschobenes Blau zurück.", "Maps shifted purples back to blue."),
        o("fid_mode", "Farbtreue-Art", "Fidelity mode", [("standard", "Standard", "Standard"), ("vivid", "Lebendig", "Vivid")], "standard"),
        s("vibrancy", "Lebendigkeit", "Vibrancy", 0, 100, 0, "Sättigt nur matte Farben nach.", "Only boosts dull colours."),
        s("tint", "Farbstich entfernen", "Tint correction", 0, 100, 0),
        o("tint_mode", "Stärke", "Strength", [("min", "Minimal", "Minimum"), ("std", "Standard", "Default"), ("strong", "Stärker", "Stronger"), ("max", "Maximal", "Maximum")], "std"),
        s("sky", "Himmel tönen", "Sky toning", 0, 100, 0), o("sky_recipe", "Himmelsfarbe", "Sky recipe", _d(SKIES), "cerulean"),
        b("sky_mask", "Nur den Himmel (Maske)", "Sky only (mask)", False, "Erkennt den Himmel und tönt nur ihn.", "Finds the sky and tones only that."),
        s("greens", "Grüntöne", "Greens", 0, 100, 0), o("greens_recipe", "Grün-Rezept", "Greens recipe", _d(GREENS), "intense"),
        s("browns", "Brauntöne", "Browns", 0, 100, 0), o("browns_recipe", "Braun-Rezept", "Browns recipe", _d(BROWNS), "sienna"),
        s("filter", "Farbfilter", "Corrective filter", 0, 200, 0, "Wie ein farbiges Glas vor dem Objektiv.", "Like a coloured glass in front of the lens."),
        o("filter_type", "Filter", "Filter", _d(FILTERS), "warm81"),
        s("nd", "Farbdämpfung", "Neutral density", 0, 200, 0, "Zähmt übersättigte Stellen.", "Tames oversaturated areas.")]),
    ("skintone", "Hautton", "Skin Tone", "portrait", [
        s("balance", "Hautton-Ausgleich", "Skin tone balance", 0, 150, 0), s("warmth", "Wärme", "Warmth", -100, 100, 0),
        s("light", "Helligkeit", "Brightness", -100, 100, 0),
        s("cast", "Farbstich der Haut", "Skin cast removal", 0, 100, 0, "Gleicht das ganze Bild anhand der Hauttöne ab.", "Balances the whole photo from its skin tones.")]),
    ("sharp", "Schärfen", "Sharpening", "develop", [
        s("amount", "Betrag", "Amount", 0, 150, 0), s("radius", "Radius", "Radius", 0.4, 4.0, 1.0),
        s("masking", "Maskieren", "Masking", 0, 100, 25, "Begrenzt das Schärfen weich auf Kanten.", "Eases sharpening onto edges.")]),
    ("noise", "Rauschreduzierung", "Noise Reduction", "develop", [
        s("hot", "Hotpixel entfernen", "Remove hot pixels", 0, 100, 0, "Entfernt leuchtende und tote Bildpunkte des Sensors, Sterne bleiben stehen. 50 ist ein guter Start.", "Removes glowing and dead sensor pixels, stars stay. 50 is a good start."),
        s("ai", "KI-Entrauschung", "AI denoise", 0, 100, 0, "Ein neuronales Netz trennt Rauschen von echten Details. Rechnet einmal je Foto, danach wirkt der Regler sofort.", "A neural network separates noise from real detail. Runs once per photo, then the slider reacts instantly."),
        o("ai_power", "KI-Stärke", "AI power", [("soft", "Dezent", "Subtle"), ("std", "Standard", "Default"), ("strong", "Stark", "Strong")], "std"),
        o("auto", "Klassische Automatik", "Classic automatic", [("off", "Aus", "Off")] + STRENGTH3, "off", "Misst das Rauschen im Foto und wählt die Stärke selbst.", "Measures the noise and picks the strength."),
        s("luma", "Helligkeitsrauschen", "Luminance", 0, 100, 0), s("chroma", "Farbrauschen", "Color", 0, 100, 0), s("detail", "Details erhalten", "Detail", 0, 100, 40)]),
    ("repair", "Alte Fotos auffrischen", "Restore Old Photos", "target", [
        s("dust", "Staub & Kratzer", "Dust & scratches", 0, 100, 0, "Findet feine helle und dunkle Störungen und füllt sie aus der Umgebung.", "Finds thin bright and dark defects and fills them from around."),
        s("size", "Größe der Störungen", "Defect size", 1, 40, 12), s("fade", "Verblasste Farben", "Faded colours", 0, 100, 0, "Bringt Schwarz, Weiß und Farbgleichgewicht zurück.", "Restores black, white and colour balance.")]),
    ("skyrep", "Himmel ersetzen", "Replace Sky", "target", [
        x("id", ""), s("blend", "Deckkraft", "Opacity", 0, 100, 100), s("shift", "Verschieben", "Position", -100, 100, 0), s("scale", "Größe", "Scale", 50, 200, 100), b("flip", "Spiegeln", "Flip"),
        s("match", "Vordergrund angleichen", "Match foreground", 0, 100, 35, "Überträgt die Lichtstimmung des neuen Himmels.", "Transfers the mood of the new sky.")]),
    ("blur", "Unschärfe", "Blur", "target", [
        s("bg", "Hintergrund", "Background", 0, 100, 0, "Erkennt Personen und zeichnet den Rest weich.", "Finds people and blurs the rest."), s("tilt", "Tilt-Shift", "Tilt-shift", 0, 100, 0, "Miniatur-Effekt mit scharfem Streifen.", "Miniature effect with a sharp band."),
        s("pos", "Lage des Streifens", "Band position", 0, 100, 50), s("width", "Breite des Streifens", "Band width", 2, 100, 25), s("rot", "Winkel", "Angle", -90, 90, 0)]),
    ("faces", "Gesichter", "Face Selection", "portrait", [x("off", []), x("manual", [])]),
    ("eyes", "Augen", "Eyes", "portrait", [
        s("enhance", "Augen betonen", "Eye enhancement", 0, 100, 0), s("enlarge", "Augen vergrößern", "Eye enlarge", 0, 100, 0),
        s("red", "Rote Augen entfernen", "Red-eye removal", 0, 100, 0), s("dark", "Augenringe", "Dark circles", 0, 100, 0), s("catch", "Lichtreflexe", "Catchlights", 0, 100, 0),
        o("catch_style", "Form", "Style", [("umbrella", "Schirm", "Umbrella"), ("ring", "Ringlicht", "Ring light"), ("softbox", "Softbox", "Softbox"), ("dish", "Beauty-Dish", "Beauty dish"), ("outdoor", "Draußen", "Outdoors")], "softbox")]),
    ("face", "Gesicht", "Face", "portrait", [
        s("portrait", "Porträt gesamt", "Portrait", 0, 200, 100, "Skaliert die gesamte Retusche.", "Scales all retouching at once."),
        s("contour", "Konturieren", "Face contouring", 0, 100, 0), s("teeth", "Zähne aufhellen", "Teeth whitening", 0, 100, 0),
        s("lips", "Lippen schärfen", "Lip sharpening", 0, 100, 0), s("light", "Gesichtslicht", "Face light", 0, 100, 0),
        s("depth", "Tiefe im Licht", "Light depth", 0, 100, 0), s("feather", "Weiche Kante", "Feather", 0, 100, 25), x("per_face", {})]),
    ("skin", "Haut", "Skin", "portrait", [
        s("smooth", "Haut glätten", "Perfectly smooth", 0, 100, 0),
        o("area", "Bereich", "Area", [("face", "Nur Gesicht", "Face only"), ("body", "Ganzer Körper", "Full body")], "body"),
        o("strength", "Stärke", "Strength", [("subtle", "Dezent", "Subtle"), ("std", "Standard", "Default"), ("super", "Sehr glatt", "Super smooth")], "std"),
        s("blemish", "Makel entfernen", "Blemish removal", 0, 100, 0), s("shine", "Glanz entfernen", "Shine removal", 0, 100, 0)]),
    ("makeup", "Make-up", "Makeup", "portrait", [
        s("tone", "Grundierung", "Foundation", 0, 100, 0), c("tone_col", "Farbe", "Shade", "#d9a37f"),
        s("blush", "Rouge", "Blush", 0, 100, 0), c("blush_col", "Farbe", "Shade", "#e0707a"),
        s("lip", "Lippenstift", "Lipstick", 0, 100, 0), c("lip_col", "Farbe", "Shade", "#b8324a")]),
    ("look", "Farblook", "Color Grading", "color", [
        x("id", ""), s("strength", "Stärke", "Strength", 0, 100, 70), s("contrast", "Look-Kontrast", "Look contrast", -100, 100, 0), s("saturation", "Look-Sättigung", "Look saturation", -100, 100, 0)]),
    ("wheels", "Farbräder", "Color Wheels", "color", [
        x("data", {k: [0, 0, 0] for k in ("sh", "mid", "hi", "all")}), s("balance", "Balance", "Balance", -100, 100, 0)]),
    ("sel", "Selektive Farbe", "Selective Color", "color", [x("data", {k[0]: [0, 0, 0] for k in BANDS})]),
    ("bw", "Schwarzweiß", "Black & White", "color", [
        b("on", "Schwarzweiß einschalten", "Convert to black & white")] + [s(k, de, en, -100, 100, 0) for k, de, en, _ in BANDS] + [
        s("tone", "Tonung", "Toning", 0, 100, 0), c("tone_col", "Tonungsfarbe", "Toning color", "#a07850")]),
    ("grad", "Verlaufsfilter", "Graduated Filter", "target", [x("items", [])]),
    ("skymask", "Himmelsmaske", "Sky Mask", "target", [
        s("clouds", "Wolken", "Clouds", 0, 100, 100, "Niedriger: Wolken bleiben unberührt.", "Lower values keep clouds untouched."), s("black", "Schwarzpunkt", "Black point", 0, 255, 0),
        s("mid", "Mittelpunkt", "Midpoint", 0.1, 5, 1.0), s("white", "Weißpunkt", "White point", 0, 255, 255),
        s("feather", "Weiche Kante", "Feather", 0, 25, 0), s("shift", "Kante verschieben", "Shift edge", -100, 100, 0), x("strokes", [])]),
    ("spots", "Fleckenentfernung", "Spot Removal", "target", [x("items", [])]),
    ("finish", "Nachbearbeitung", "Finishing Tools", "finish", [
        s("temp", "Farbtemperatur", "Temperature", -100, 100, 0), s("tint", "Tönung", "Tint", -100, 100, 0),
        s("exposure", "Belichtung", "Exposure", -100, 100, 0), s("contrast", "Kontrast", "Contrast", -100, 100, 0)]),
    ("vig", "Vignette", "Vignette", "finish", [
        s("amount", "Betrag", "Amount", -100, 100, 0), s("mid", "Mittelpunkt", "Midpoint", 0, 100, 50), s("feather", "Weiche Kante", "Feather", 0, 100, 50),
        s("cx", "Mitte X", "Center X", 0, 100, 50), s("cy", "Mitte Y", "Center Y", 0, 100, 50)]),
    ("grain", "Filmkorn", "Film Grain", "finish", [
        s("amount", "Betrag", "Amount", 0, 100, 0), s("size", "Größe", "Size", 0, 100, 50), s("rough", "Unregelmäßigkeit", "Roughness", 0, 100, 50),
        o("blend", "Mischung", "Blend", [("0", "Weiches Licht", "Soft light"), ("1", "Korn mischen", "Grain merge"), ("2", "Ineinanderkopieren", "Overlay"), ("3", "Hartes Licht", "Hard light"), ("4", "Lineares Licht", "Linear light"), ("5", "Strahlendes Licht", "Vivid light"), ("6", "Additiv", "Additive")], "0"),
        s("color", "Farbe", "Color", 0, 100, 0), s("tone", "Ton", "Tone", -100, 100, 0)]),
    ("frame", "Rahmen", "Frame", "finish", [
        s("width", "Breite", "Width", 0, 100, 0, "Der Rahmen legt sich über den Bildrand.", "The frame covers the photo's edge."), c("color", "Farbe", "Colour", "#ffffff"), s("line", "Innenlinie", "Inner line", 0, 100, 0), c("line_col", "Linienfarbe", "Line colour", "#202020"), s("bottom", "Unten breiter", "Wider bottom", 0, 100, 0)]),
    ("geo", "Zuschneiden & Ausrichten", "Crop & Straighten", "finish", [
        x("crop", [0., 0., 1., 1.]), x("ratio", "free"), s("angle", "Drehen", "Straighten", -45, 45, 0), s("ph", "Perspektive waagerecht", "Perspective horizontal", -100, 100, 0),
        s("pv", "Perspektive senkrecht", "Perspective vertical", -100, 100, 0), x("rot90", 0), b("fliph", "Waagerecht spiegeln", "Flip horizontally"), b("flipv", "Senkrecht spiegeln", "Flip vertically")]),
    ("edit", "Bearbeitung", "Edit", "hidden", [s("develop", "Entwickeln", "Develop", 0, 200, 100), b("invert", "Invertieren", "Invert"), x("workflow", ""), x("disabled", [])]),
]
SPEC = {f"{sec[0]}.{ctl['k']}": ctl for sec in SECTIONS for ctl in sec[4]}
DEFAULTS = {k: v["d"] for k, v in SPEC.items()}
GEO_SECTIONS = ("geo", "spots")

SIDE0 = dict(exposure=0, contrast=0, highlights=0, shadows=0, whites=0, blacks=0, temp=0, tint=0, saturation=0, vibrance=0,
             texture=0, clarity=0, atmosphere=0, sky=0, sky_recipe="cerulean", greens=0, greens_recipe="intense", browns=0, browns_recipe="sienna",
             wheels={"sh": [0, 0, 0], "mid": [0, 0, 0], "hi": [0, 0, 0], "all": [0, 0, 0]})


def new_grad(shape="linear"):
    g = dict(shape=shape, on=True, blend=100, aspect=0, size=100, feather=50, rot=0, cx=.5, cy=.5, invert=False, a=copy.deepcopy(SIDE0), b=copy.deepcopy(SIDE0))
    if shape == "sky":
        g["a"].update(highlights=-15, vibrance=12); g["b"].update(shadows=10)
    return g


def defaults():
    return copy.deepcopy(DEFAULTS)


def clean(p):
    """Gespeicherte Werte uebernehmen, Unbekanntes und Ungueltiges verwerfen."""
    out = defaults()
    for k, v in (p or {}).items():
        sp = SPEC.get(k)
        if not sp:
            continue
        try:
            if sp["t"] == S:
                v = min(sp["hi"], max(sp["lo"], float(v)))
            elif sp["t"] == O and v not in [q[0] for q in sp["opts"]]:
                continue
            elif sp["t"] == B:
                v = bool(v)
            elif sp["t"] == X and type(v) is not type(sp["d"]) and not (isinstance(v, (int, float)) and isinstance(sp["d"], (int, float))):
                continue
        except (TypeError, ValueError):
            continue
        out[k] = copy.deepcopy(v)
    return out


def changed(p, sec):
    pre = sec + "."
    return any(k.startswith(pre) and p[k] != DEFAULTS[k] for k in DEFAULTS)


def diff(p):
    return {k: copy.deepcopy(v) for k, v in p.items() if v != DEFAULTS.get(k)}
