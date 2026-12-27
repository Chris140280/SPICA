"""Rendert das SPICA-Icon (Design siehe spica_icon.svg) als PNG-Exporte.

Hintergrund: cairosvg benoetigt eine systemweite cairo-Bibliothek, die unter
Windows nicht ohne Weiteres verfuegbar ist. Dieser Renderer zeichnet das
gleiche Design mit Pillow nach (4-fache Supersampling-Kantenqualitaet).

Aufruf:  py assets/make_icon_png.py
"""

#
# SPICA - Survey Pipeline for Identifying Celestial Anomalies
# Copyright (C) 2026 CHFDev - Christian Franke
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parent
SVG_GROESSE = 512          # Design-Koordinaten wie in der SVG
SS = 4                     # Supersampling-Faktor
GROESSEN = [2048, 1024, 512, 256, 128, 64, 32]

# Farbpalette (wie SVG)
HINTERGRUND_INNEN = (20, 35, 80)
HINTERGRUND_MITTE = (11, 19, 48)
HINTERGRUND_AUSSEN = (5, 7, 15)
GITTER_FARBE = (34, 51, 95)
STERNE_FARBE = (157, 180, 230)
SPIKE_FARBE = (232, 244, 255)
SPIKE_DIAG_FARBE = (207, 232, 255)
KERN_FARBE = (255, 255, 255)
ANOMALIE_FARBE = (255, 180, 84)
WORTMARKA_OBEN = (255, 255, 255)
WORTMARKA_UNTEN = (185, 205, 242)
VOLLER_NAME_FARBE = (169, 189, 232)
CAPTION_FARBE = (142, 163, 208)

STERNSYSTEM = (232, 205)   # Hauptstern-Zentrum (SVG-Koordinaten)
ANOMALIE = (356, 126)      # Fadenkreuz-Zentrum

HINTERGRUND_STERNE = [
    (86, 92, 2.5, 0.8), (140, 52, 1.8, 0.5), (408, 66, 2.2, 0.7),
    (452, 180, 1.6, 0.5), (64, 228, 2.0, 0.6), (118, 300, 1.5, 0.45),
    (46, 352, 2.4, 0.7), (196, 86, 1.6, 0.5), (300, 52, 2.0, 0.6),
    (472, 300, 2.2, 0.65), (428, 356, 1.7, 0.5), (92, 428, 1.8, 0.5),
    (452, 428, 2.0, 0.55), (330, 300, 1.5, 0.4), (160, 356, 1.8, 0.5),
    (388, 240, 1.5, 0.45), (250, 120, 1.4, 0.4), (60, 150, 1.5, 0.45),
]


def s(wert):
    """SVG-Koordinate -> Supersampling-Pixel."""
    return wert * SS


def radialer_verlauf(groesse, zentrum, radien_farben):
    """Radialer Farbverlauf als RGBA-Bild.

    radien_farben: Liste von (radius_anteil 0..1, (r,g,b), alpha 0..1)
    """
    w = h = groesse
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = zentrum
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    max_dist = max(cx, cy, w - cx, h - cy)
    t = np.clip(dist / max_dist, 0, 1)

    bild = np.zeros((h, w, 4), dtype=np.uint8)
    for i in range(len(radien_farben) - 1):
        t0, farbe0, a0 = radien_farben[i]
        t1, farbe1, a1 = radien_farben[i + 1]
        maske = (t >= t0) & (t <= t1)
        if not maske.any():
            continue
        lokal = (t[maske] - t0) / max(t1 - t0, 1e-6)
        for k in range(3):
            bild[..., k][maske] = (farbe0[k] + (farbe1[k] - farbe0[k]) * lokal).astype(np.uint8)
        bild[..., 3][maske] = (a0 + (a1 - a0) * lokal).astype(np.uint8) * 255 // 255
    # alpha als float sauber setzen
    alpha = np.zeros((h, w), dtype=np.float64)
    for i in range(len(radien_farben) - 1):
        t0, _, a0 = radien_farben[i]
        t1, _, a1 = radien_farben[i + 1]
        maske = (t >= t0) & (t <= t1)
        lokal = (t[maske] - t0) / max(t1 - t0, 1e-6)
        alpha[maske] = a0 + (a1 - a0) * lokal
    bild[..., 3] = (np.clip(alpha, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(bild, "RGBA")


def font(pfad_kandidaten, groesse):
    for name in pfad_kandidaten:
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            return ImageFont.truetype(str(p), groesse)
    return ImageFont.load_default()


def text_mit_abstand(draw, mittig_x, y, text, fnt, farbe, abstand):
    """Zeichnet Text zeichenweise mit Letter-Spacing, horizontal zentriert."""
    breiten = [draw.textlength(ch, font=fnt) for ch in text]
    gesamt = sum(breiten) + abstand * (len(text) - 1)
    x = mittig_x - gesamt / 2
    for ch, b in zip(text, breiten):
        draw.text((x, y), ch, font=fnt, fill=farbe)
        x += b + abstand


def icon_rendern():
    W = s(SVG_GROESSE)
    bild = Image.new("RGBA", (W, W), (0, 0, 0, 0))

    # --- Hintergrund: radialer Verlauf ---
    hz = radialer_verlauf(
        W, (s(512 * 0.46), s(512 * 0.38)),
        [(0.0, HINTERGRUND_INNEN, 1.0),
         (0.55, HINTERGRUND_MITTE, 1.0),
         (1.0, HINTERGRUND_AUSSEN, 1.0)],
    )
    bild = Image.alpha_composite(bild, hz)

    # Maske: abgerundetes Rechteck (rx=112)
    maske = Image.new("L", (W, W), 0)
    ImageDraw.Draw(maske).rounded_rectangle(
        [0, 0, W - 1, W - 1], radius=s(112), fill=255)

    overlay = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    # --- HEALPix-Rautengitter ---
    gitter = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gitter)
    for c in (-384, -192, 0, 192, 384):  # Steigung +1: y = x + c
        gd.line([(s(-128), s(-128 + c)), (s(640), s(640 + c))],
                fill=(*GITTER_FARBE, 90), width=max(1, s(2) // 2))
    for c in (128, 320, 512, 704, 896):  # Steigung -1: y = -x + c
        gd.line([(s(-128), s(128 + c)), (s(640), s(-640 + c))],
                fill=(*GITTER_FARBE, 90), width=max(1, s(2) // 2))
    overlay = Image.alpha_composite(overlay, gitter)
    d = ImageDraw.Draw(overlay)

    # --- Hintergrundsterne ---
    for x, y, r, a in HINTERGRUND_STERNE:
        d.ellipse([s(x - r), s(y - r), s(x + r), s(y + r)],
                  fill=(*STERNE_FARBE, int(a * 255)))

    # --- Hauptstern ---
    sx, sy = STERNSYSTEM
    glow = radialer_verlauf(
        s(190), (s(95), s(95)),
        [(0.0, (191, 233, 255), 0.85), (0.45, (95, 184, 255), 0.30),
         (1.0, (95, 184, 255), 0.0)],
    )
    overlay.alpha_composite(glow, (int(s(sx - 95)), int(s(sy - 95))))
    d = ImageDraw.Draw(overlay)

    # diagonale Spikes
    for dx, dy in ((1, -1), (-1, -1), (1, 1), (-1, 1)):
        spitze = (sx + dx * 56, sy + dy * 56)
        basis1 = (sx + dx * 5 - dy * 5, sy + dy * 5 + dx * 5)
        basis2 = (sx + dx * 5 + dy * 5, sy + dy * 5 - dx * 5)
        d.polygon([(s(sx), s(sy)), (s(basis1[0]), s(basis1[1])),
                   (s(spitze[0]), s(spitze[1])), (s(basis2[0]), s(basis2[1]))],
                  fill=(*SPIKE_DIAG_FARBE, 140))

    # Hauptspikes (Duenn dreieckig)
    d.polygon([(s(sx), s(sy - 125)), (s(sx + 7), s(sy)), (s(sx - 7), s(sy))],
              fill=(*SPIKE_FARBE, 255))
    d.polygon([(s(sx), s(sy + 125)), (s(sx + 7), s(sy)), (s(sx - 7), s(sy))],
              fill=(*SPIKE_FARBE, 255))
    d.polygon([(s(sx - 125), s(sy)), (s(sx), s(sy - 6)), (s(sx), s(sy + 6))],
              fill=(*SPIKE_FARBE, 255))
    d.polygon([(s(sx + 125), s(sy)), (s(sx), s(sy - 6)), (s(sx), s(sy + 6))],
              fill=(*SPIKE_FARBE, 255))

    # Kern mit weichem Schein
    schein = radialer_verlauf(
        s(60), (s(30), s(30)),
        [(0.0, (223, 242, 255), 0.55), (1.0, (223, 242, 255), 0.0)],
    )
    overlay.alpha_composite(schein, (int(s(sx - 30)), int(s(sy - 30))))
    d = ImageDraw.Draw(overlay)
    d.ellipse([s(sx - 23), s(sy - 23), s(sx + 23), s(sy + 23)], fill=(*KERN_FARBE, 255))
    d.ellipse([s(sx - 23), s(sy - 23), s(sx + 23), s(sy + 23)],
              outline=(191, 233, 255, 220), width=max(1, s(2) // 2))
    d.ellipse([s(sx - 10), s(sy - 10), s(sx + 10), s(sy + 10)], fill=(*KERN_FARBE, 255))

    # --- Anomalie: Fadenkreuz ---
    ax, ay = ANOMALIE
    aglow = radialer_verlauf(
        s(60), (s(30), s(30)),
        [(0.0, (255, 217, 160), 0.9), (1.0, (255, 180, 84), 0.0)],
    )
    overlay.alpha_composite(aglow, (int(s(ax - 30)), int(s(ay - 30))))
    d = ImageDraw.Draw(overlay)

    # gestrichelter Ring (4 Bogensegmente)
    r_ring = 36
    for start in (-45, 45, 135, 225):
        d.arc([s(ax - r_ring), s(ay - r_ring), s(ax + r_ring), s(ay + r_ring)],
              start=start + 8, end=start + 82,
              fill=(*ANOMALIE_FARBE, 255), width=max(2, int(s(5))))

    # Tick-Marken
    for x1, y1, x2, y2 in ((0, -56, 0, -44), (0, 44, 0, 56),
                           (-56, 0, -44, 0), (44, 0, 56, 0)):
        d.line([s(ax + x1), s(ay + y1), s(ax + x2), s(ay + y2)],
               fill=(*ANOMALIE_FARBE, 255), width=max(2, int(s(5))))

    d.ellipse([s(ax - 8), s(ay - 8), s(ax + 8), s(ay + 8)], fill=(*ANOMALIE_FARBE, 255))
    d.ellipse([s(ax - 3), s(ay - 3), s(ax + 3), s(ay + 3)], fill=(255, 243, 224, 255))

    # --- Wortmarke ---
    f_wort = font(["segoeuib.ttf", "arialbd.ttf"], s(68))
    f_name = font(["segoeui.ttf", "arial.ttf"], s(15))
    f_caption = font(["segoeui.ttf", "arial.ttf"], s(17))
    # vertikaler Verlauf fuer die Wortmarke: Text als Maske einfaerben
    wort_layer = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wort_layer)
    text_mit_abstand(wd, s(256), s(349), "SPICA", f_wort, (255, 255, 255, 255), s(12))
    # Verlauf von oben (weiss) nach unten (hellblau) ueber die Textmaske legen
    verlauf = np.zeros((W, W, 4), dtype=np.uint8)
    yy = np.linspace(0, 1, W)[:, None]
    for k in range(3):
        verlauf[..., k] = (WORTMARKA_OBEN[k] + (WORTMARKA_UNTEN[k] - WORTMARKA_OBEN[k]) * yy).astype(np.uint8)
    verlauf[..., 3] = 255
    verlauf_bild = Image.fromarray(verlauf, "RGBA")
    wort_mask = wort_layer.split()[3]
    bild_wort = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    bild_wort.paste(verlauf_bild, (0, 0), wort_mask)
    overlay = Image.alpha_composite(overlay, bild_wort)
    d = ImageDraw.Draw(overlay)

    text_mit_abstand(d, s(256), s(425),
                     "Survey Pipeline for Identifying Celestial Anomalies",
                     f_name, (*VOLLER_NAME_FARBE, 255), s(0.5))
    text_mit_abstand(d, s(256), s(460), "CHFDev \u2013 Christian Franke",
                     f_caption, (*CAPTION_FARBE, 255), s(1))

    # --- Maske anwenden und exportieren ---
    bild = Image.alpha_composite(bild, overlay)
    bild.putalpha(maske)

    for ziel in GROESSEN:
        out = bild.resize((ziel, ziel), Image.LANCZOS)
        pfad = ASSETS / f"spica_icon_{ziel}.png"
        out.save(pfad)
        print(f"geschrieben: {pfad.name} ({ziel}x{ziel})")

    # ICO fuer Windows (EXE-Icon) aus der 256er-Variante
    ico = bild.resize((256, 256), Image.LANCZOS)
    ico_pfad = ASSETS / "spica_icon.ico"
    ico.save(ico_pfad, sizes=[(16, 16), (32, 32), (48, 48), (64, 64),
                              (128, 128), (256, 256)])
    print(f"geschrieben: {ico_pfad.name}")


if __name__ == "__main__":
    icon_rendern()
