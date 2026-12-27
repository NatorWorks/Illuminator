# Illuminator

**Fotobearbeitung mit Motiverkennung für Linux und Windows.** Illuminator erkennt Motiv, Gesichter und Himmel und verbessert Fotos mit einem Klick oder von Hand. Alles läuft auf deinem Rechner, kein Foto wird hochgeladen.

[English summary](#english)

![Illuminator mit einer Berglandschaft](docs/bilder/01_start.png)

## Herunterladen

Die fertigen Pakete liegen unter **[Releases](../../releases)**.

| System | Datei | Installieren |
|---|---|---|
| Windows 10 und 11 (64 Bit) | `.exe` | `Illuminator-1.0.1-Setup.exe` starten |
| Linux Mint 21/22, Ubuntu ab 22.04, Debian ab 12 | `.deb` | `sudo apt install ./illuminator_1.0.1_amd64.deb` |
| Fedora | `.rpm` | `sudo dnf install ./illuminator-1.0.1-1.x86_64.rpm` |
| Andere | `.AppImage` | ausführbar machen und starten |

Meldet sich Windows mit „Der Computer wurde durch Windows geschützt“, auf „Weitere Informationen“ und dann „Trotzdem ausführen“ klicken. Das Setup ist nicht signiert.

Nur für 64-Bit-Rechner (x86_64). Läuft unter X11 und Wayland.

## Funktionen

- **Automatik nach Motiv:** erkennt 15 Motivarten, dazu 7 Arbeitsweisen von „Natürlich“ bis „Schwarzweiß“
- **Nacht und Astro:** erkennt Sternenhimmel und Polarlicht, entfernt Hotpixel direkt in den RAW-Sensordaten und lässt Sterne stehen
- **KI-Entrauschung** auf Grafikkarte (Vulkan) oder Prozessor
- **Himmel:** automatische Maske, Pinsel, 8 Ersatzhimmel oder ein eigenes Foto
- **Porträt:** Augen, Zähne, Haut, Make-up und Licht für jede Person einzeln
- **75 Farblooks,** eigene `.cube`-Dateien lassen sich hinzufügen
- **Von Hand:** Kurven, Tonwerte, Farbräder, Verlaufsfilter, Flecken, Perspektive, Zuschnitt
- **Prüfen:** Histogramm, Wellenform, Vektorskop, Lupe, Fokusmaske, Softproof
- **Öffnet** RAW-Dateien der bekannten Kamerahersteller (LibRaw) und alle gängigen Bildformate
- **Speichert** JPG, TIF, PNG, DNG, WebP, AVIF und JPEG XL, einzeln oder als Stapel
- Deutsch und Englisch, dunkles und helles Aussehen

## Bilder

| | |
|---|---|
| ![Polarlicht mit entfernten Hotpixeln](docs/bilder/02_nacht.png) Nachtaufnahme, Hotpixel entfernt | ![Vorher-Nachher-Vergleich](docs/bilder/03_vergleich.png) Vorher-Nachher-Vergleich |
| ![Farblooks](docs/bilder/04_looks.png) Farblooks | ![Ersetzter Himmel](docs/bilder/05_himmel.png) Himmel ersetzen |
| ![Kurven](docs/bilder/06_kurven.png) Kurven | ![Rasteransicht](docs/bilder/07_raster.png) Rasteransicht |
| ![Speichern-Fenster](docs/bilder/08_speichern.png) Speichern | ![Helles Aussehen](docs/bilder/09_hell.png) Helles Aussehen |

**Hotpixel entfernen, vorher und nachher** (stark vergrößert und aufgehellt)

![Hotpixel vorher und nachher](docs/bilder/hotpixel.png)

## Ohne Fenster benutzen

```bash
illuminator --auto vivid -o Zielordner Ordner_mit_Fotos
illuminator --auto natural --hotpixel 50 --entrauschen 85 Nachthimmel.nef
illuminator --info
```

## Aus dem Quelltext

Gebraucht werden Python 3.12 und `gcc`.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
sh illuminator/engine/build.sh     # Rechenkern übersetzen
python -m illuminator              # starten
```

Pakete bauen: `packaging/build.sh [Pfad zur AppImage-Laufzeit]` (braucht zusätzlich `dpkg-deb`, `rpmbuild` und `mksquashfs`). Das Windows-Setup baut `windows/bauen.sh`, ebenfalls unter Linux.

## Bekannte Grenzen

- Auf Fedora und auf echten Grafikkarten bisher nicht vom Entwickler getestet. Rückmeldungen sind willkommen.
- Sehr dunkle Innenaufnahmen werden manchmal für Himmel gehalten.
- Einzelne Hotpixel können bei Stufe 50 übrig bleiben, dann den Regler höher stellen.

## Unterstützen

Illuminator ist kostenlos. Wenn es dir gefällt, freue ich mich über [einen Kaffee ☕](https://www.paypal.com/donate/?business=sascha.pape%40gmx.net&currency_code=EUR&item_name=Illuminator).

## Lizenz

© 2026 Sascha Pape. Freie Software unter der [GNU General Public License, Version 3](LICENSE) oder später, ohne Garantie.

Eingebaute Bausteine, Modelle, Looks und Trainingsbilder stehen mit Urhebern und Lizenzen in [packaging/LIZENZEN.txt](packaging/LIZENZEN.txt). Fotos in den Bildschirmfotos: Polarlicht NASA (gemeinfrei), Kaffee und Katze aus scikit-image (CC0), übrige aus [cc0pictures](https://github.com/cslr/cc0pictures) (CC0).

---

## English

**Photo editing with scene detection for Linux and Windows.** Illuminator recognises scenes, faces and sky and enhances photos with one click or full manual control. Everything runs locally, no photo is uploaded.

Highlights: 15 scene types, AI denoise, star-safe hot pixel removal in raw sensor data, sky masking and replacement, portrait tools, 75 looks plus your own `.cube` files, RAW support via LibRaw, export to JPG, TIFF, PNG, DNG, WebP, AVIF and JPEG XL. The interface is available in English and German.

Get the Windows setup, `.deb`, `.rpm` or AppImage from [Releases](../../releases). Licensed under GPL-3.0-or-later.
