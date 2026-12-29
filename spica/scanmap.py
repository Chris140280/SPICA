"""Scan-Karte: HEALPix-Kachelstatus als Himmelsbild fuer die Dashboard-Animation.

Die Karte nutzt eine equirektangulaere Projektion (RA 0..360 Grad von links
nach rechts, DEC +90..-90 Grad von oben nach unten). Jedes Bildpixel wird
seiner HEALPix-Kachel zugeordnet und mit der Statusfarbe der Kachel
eingefaerbt. Zusaetzlich macht die Karte von Anfang an Struktur sichtbar:
- der PS1-Fussabdruck (Deklination > dec_min) hebt sich vom Rest ab,
- ein RA/Dec-Gitter (alle 30 Grad) dient zur Orientierung,
- Kacheln mit aktiven Kandidaten erhalten pulsierende orange Marker.

Das Modul ist bewusst ohne tkinter/PIL gehalten (nur numpy + astropy), damit
es unabhaengig von der GUI testbar bleibt. Die GUI macht aus dem
RGB-Array ein PhotoImage.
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

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy_healpix import HEALPix

# Farben (RGB) fuer die Kachel-Status
FARBE_UNBEKANNT = (28, 38, 60)        # dunkles Blau: noch nicht gescannt
FARBE_AUSSERHALB = (48, 48, 52)       # grau: ausserhalb PS1-Fussabdruck
FARBE_UEBERSPRUNGEN = (75, 75, 95)    # grau-blau: per Filter uebersprungen
FARBE_FERTIG = (35, 150, 75)          # gruen: fertig gescannt
FARBE_FEHLER = (200, 60, 60)          # rot: technischer Fehler
FARBE_REFERENZ_FEHLT = (180, 140, 50)  # braun: kein Limit-Katalog erreichbar
FARBE_KANDIDAT = (235, 165, 40)       # orange: Kachel mit aktiven Kandidaten

STATUS_FARBEN = {
    "FERTIG": FARBE_FERTIG,
    "FEHLER": FARBE_FEHLER,
    "UEBERSPRUNGEN": FARBE_UEBERSPRUNGEN,
    "AUSSERHALB": FARBE_AUSSERHALB,
    "REFERENZ_FEHLT": FARBE_REFERENZ_FEHLT,
}

# Farbe des Radar-Sweeps (helles Cyan) und des Orientierungsgitters
SWEEP_FARBE = np.array([130, 205, 255], dtype=float)
GITTER_FARBE = np.array([70, 85, 110], dtype=float)
MARKER_FARBE = np.array([255, 190, 60], dtype=float)

# Cache: Deklination je Kachel-ID (deterministisch, einmalig je nside)
_TILE_DEC_CACHE: dict[int, np.ndarray] = {}


def _tile_dec(nside: int) -> np.ndarray:
    """Deklination des Kachelzentrums je pixel_id (gecacht)."""
    if nside not in _TILE_DEC_CACHE:
        hp = HEALPix(nside=nside, frame="icrs")
        ids = np.arange(12 * nside * nside)
        _TILE_DEC_CACHE[nside] = hp.healpix_to_skycoord(ids).dec.deg
    return _TILE_DEC_CACHE[nside]


def pixel_raster(nside: int, breite: int, hoehe: int) -> np.ndarray:
    """Ordnet jedem Bildpixel seine HEALPix-Kachel-ID zu.

    Einmalig zu berechnen (die Zuordnung aendert sich nicht), danach wird
    nur noch umgefaerbt. Liefert ein int64-Array der Form (hoehe, breite).
    """
    hp = HEALPix(nside=nside, frame="icrs")
    ra = (np.arange(breite) + 0.5) / breite * 360.0
    dec = 90.0 - (np.arange(hoehe) + 0.5) / hoehe * 180.0
    ra_gitter, dec_gitter = np.meshgrid(ra, dec)
    coord = SkyCoord(ra=ra_gitter.ravel() * u.deg,
                     dec=dec_gitter.ravel() * u.deg, frame="icrs")
    ids = hp.skycoord_to_healpix(coord)
    return np.asarray(ids, dtype=np.int64).reshape(hoehe, breite)


def farb_tabelle(nside: int, kachel_status: dict, kandidat_pixel) -> np.ndarray:
    """Baut die Farbtabelle (12*nside^2, 3) aus Status-Dict und Kandidaten.

    kachel_status: {pixel_id: status_string}; unbekannte Kacheln bleiben
    dunkel. kandidat_pixel: Iterable von Kachel-IDs mit aktiven Kandidaten
    (ueberschreibt die Statusfarbe mit Orange).
    """
    n = 12 * nside * nside
    farben = np.empty((n, 3), dtype=np.uint8)
    farben[:] = FARBE_UNBEKANNT
    for pid, status in kachel_status.items():
        if 0 <= pid < n:
            farben[pid] = STATUS_FARBEN.get(status, FARBE_UNBEKANNT)
    for pid in kandidat_pixel:
        if 0 <= pid < n:
            farben[pid] = FARBE_KANDIDAT
    return farben


def karte_einfoerben(raster: np.ndarray, farben: np.ndarray) -> np.ndarray:
    """Wendet die Farbtabelle auf das Raster an -> RGB-Bild (hoehe, breite, 3)."""
    return farben[raster]


def basis_karte(nside: int, raster: np.ndarray, kachel_status: dict,
                kandidat_pixel, dec_min_panstarrs: float = -30.0,
                gitter: bool = True) -> np.ndarray:
    """Komplettes Basisbild: Statusfarben + Fussabdruck + Gitter.

    - Kacheln mit Status erhalten ihre Statusfarbe, Kandidaten-Kacheln orange.
    - NOCH NICHT gescannte Kacheln unterhalb `dec_min_panstarrs` erhalten die
      "ausserhalb"-Farbe - so ist die PS1-Fussabdruck-Grenze schon vor dem
      ersten Scan als Struktur sichtbar (statt einer fast schwarzen Flaeche).
    - Ein RA/Dec-Gitter alle 30 Grad dient zur Orientierung.
    """
    n = 12 * nside * nside
    farben = farb_tabelle(nside, kachel_status, kandidat_pixel)
    bild = karte_einfoerben(raster, farben)

    # Fussabdruck-Schattierung nur fuer Kacheln OHNE vorhandenen Status
    hat_status = np.zeros(n, dtype=bool)
    for pid in kachel_status:
        if 0 <= pid < n:
            hat_status[pid] = True
    unbekannt = ~hat_status[raster]
    if unbekannt.any():
        dec = _tile_dec(nside)[raster]
        bild[unbekannt & (dec < dec_min_panstarrs)] = FARBE_AUSSERHALB

    if gitter:
        h, w = bild.shape[:2]
        for ra in range(0, 360, 30):
            x = min(int(ra / 360.0 * w), w - 1)
            bild[:, x] = (bild[:, x] * 0.45 + GITTER_FARBE * 0.55).astype(np.uint8)
        for dec in range(-60, 91, 30):
            y = int((90.0 - dec) / 180.0 * h)
            if 0 <= y < h:
                bild[y, :] = (bild[y, :] * 0.45 + GITTER_FARBE * 0.55).astype(np.uint8)
    return bild


def kandidat_zentren(nside: int, kandidat_pixel) -> list[tuple[float, float]]:
    """RA/Dec der Kandidaten-Kacheln als (ra_grad, dec_grad)-Liste.

    Einmalig bei jedem Status-Refresh zu berechnen; die GUI reicht die
    Zentren zusammen mit einer Puls-Phase an `marker_zeichnen` weiter.
    """
    ids = np.array(sorted(int(p) for p in kandidat_pixel
                          if 0 <= int(p) < 12 * nside * nside), dtype=int)
    if len(ids) == 0:
        return []
    hp = HEALPix(nside=nside, frame="icrs")
    c = hp.healpix_to_skycoord(ids)
    return list(zip(c.ra.deg.tolist(), c.dec.deg.tolist()))


def marker_zeichnen(bild: np.ndarray, zentren: list[tuple[float, float]],
                    phase: float = 0.0, radius: int = 3) -> np.ndarray:
    """Zeichnet pulsierende orange Marker auf Kandidaten-Kacheln (Kopie).

    phase: Puls-Phase in Radiant; die Helligkeit oszilliert zwischen
    30 % und 100 %, damit Kandidaten auch im Leerlauf ins Auge fallen.
    """
    if not zentren:
        return bild
    out = bild.copy()
    h, w = out.shape[:2]
    helligkeit = 0.65 + 0.35 * np.sin(phase)
    farbe = np.clip(MARKER_FARBE * helligkeit, 0, 255).astype(np.uint8)
    r = max(1, int(radius))
    for ra, dec in zentren:
        x = int(ra / 360.0 * w) % w
        y = min(max(int((90.0 - dec) / 180.0 * h), 0), h - 1)
        for dy in range(-r, r + 1):
            yy = y + dy
            if not 0 <= yy < h:
                continue
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    out[yy, (x + dx) % w] = farbe
    return out


def radar_sweep(bild: np.ndarray, position: float, trail: int = 28,
                staerke: float = 0.55) -> np.ndarray:
    """Zeichnet einen Radar-Sweep (vertikale Linie mit Nachleuchten).

    position: x-Position in Pixel (float, wird modulo Bildbreite gelegt).
    Der Sweep laeuft von links nach rechts und beginnt am rechten Rand
    wieder von vorn. Liefert eine veraenderte Kopie, das Original bleibt
    unveraendert.
    """
    hoehe, breite = bild.shape[:2]
    out = bild.copy()
    x0 = int(position) % breite
    for i in range(trail):
        x = (x0 - i) % breite
        alpha = staerke * (1.0 - i / trail)
        spalte = out[:, x].astype(float)
        out[:, x] = (spalte * (1.0 - alpha)
                     + SWEEP_FARBE * alpha).astype(np.uint8)
    return out
