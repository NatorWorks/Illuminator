# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sascha Pape
"""Start: Oberflaeche, Zusatzprogramm (--edit) oder Stapel ohne Fenster (--auto)"""
import argparse, os, sys


def main():
    from illuminator import __about__ as AB
    if getattr(sys, "frozen", False):   # Browser und Dateimanager sollen die Bibliotheken des Systems benutzen
        o = os.environ.pop("LD_LIBRARY_PATH_ORIG", None); os.environ.pop("LD_LIBRARY_PATH", None)
        if o: os.environ["LD_LIBRARY_PATH"] = o
    a = argparse.ArgumentParser(prog="illuminator", description="Illuminator - Fotobearbeitung mit Motiverkennung"); a.add_argument("fotos", nargs="*"); a.add_argument("--version", action="version", version=f"{AB.NAME} {AB.VERSION}"); a.add_argument("--edit", metavar="DATEI", help="als Zusatzprogramm: Datei bearbeiten und zurueckschreiben"); a.add_argument("--auto", metavar="ARBEITSWEISE", help="ohne Fenster verbessern: natural, vivid, contrast, soft, people, restore, mono"); a.add_argument("-o", "--ordner", default="", help="Zielordner fuer --auto"); a.add_argument("--format", default="jpg"); a.add_argument("--qualitaet", type=int, default=92); a.add_argument("--bits", type=int, default=8); a.add_argument("--gpu", default=None, help="auto, off oder Name der Karte"); a.add_argument("--info", action="store_true", help="Grafikkarte und Bibliotheken anzeigen"); a.add_argument("--ki-test", action="store_true", help=argparse.SUPPRESS); a.add_argument("--entrauschen", type=int, default=0, metavar="0-100", help="KI-Entrauschung bei --auto"); a.add_argument("--hotpixel", type=int, default=0, metavar="0-100", help="Hotpixel entfernen bei --auto"); a.add_argument("--gpu-test", help=argparse.SUPPRESS); n = a.parse_args()
    if n.ki_test:
        from illuminator.engine import ai; ai.self_test(); sys.stdout.flush(); os._exit(0)
    if n.gpu_test:
        from illuminator.engine.gpu import GPU; GPU.start(n.gpu_test, direct=True); GPU.stop(); os._exit(0)
    if n.info:
        from illuminator.engine.gpu import GPU; import cv2, rawpy, PySide6; GPU.start(n.gpu or "auto"); print(f"{AB.NAME} {AB.VERSION}\nQt {PySide6.__version__}, OpenCV {cv2.__version__}, LibRaw {'.'.join(map(str, rawpy.libraw_version))}\nKarten: {', '.join(GPU.names) or 'keine'}\nVerwendet: {GPU.name if GPU.ok else 'Prozessor (' + GPU.err + ')'}"); [print(f"  {k}: Prozessor {x * 1000:.0f} ms, Karte {y * 1000:.0f} ms -> {'Karte' if GPU.use[k] else 'Prozessor'}") for k, (x, y) in GPU.speed.items()]; GPU.stop(); from illuminator.engine import ai; ai.want = n.gpu or "auto"; ai.choose(); print("KI-Entrauschung:", ai.info); return 0
    if n.auto:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); from illuminator.engine import io, presets; from illuminator.engine.gpu import GPU; from PySide6.QtGui import QGuiApplication; app = QGuiApplication([]); from illuminator.ui.work import export_one
        if n.auto not in presets.WORKFLOWS: a.error("Arbeitsweise unbekannt: " + n.auto)
        if n.format not in io.FORMATS: a.error("Format unbekannt: " + n.format)
        GPU.start(n.gpu or "auto"); fs = [os.path.join(p, f) for p in n.fotos if os.path.isdir(p) for f in sorted(os.listdir(p)) if io.is_photo(f)] + [p for p in n.fotos if not os.path.isdir(p)]; bad = 0
        for i, f in enumerate(fs):
            try: print(export_one(dict(path=os.path.abspath(f), params=None, auto=n.auto, ki=max(0, min(100, n.entrauschen)), hot=max(0, min(100, n.hotpixel))), dict(fmt=n.format, quality=n.qualitaet, bits=n.bits, folder=n.ordner and os.path.abspath(n.ordner), strip_gps=False), i + 1), flush=True)
            except Exception as e: bad += 1; print(f"{f}: {e}", file=sys.stderr)
        GPU.stop(); return 1 if bad else 0
    from illuminator.ui.main import run
    return run(n.fotos, os.path.abspath(n.edit) if n.edit else None)


if __name__ == "__main__":
    sys.exit(main())
