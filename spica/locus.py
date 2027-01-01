"""Datengeschaetzter stellarer Lokkus pro HEALPix-Kachel.

Statt eines festen, konfigurierten Lokkus (config.farbe_locus_*) wird das
Zentrum und die Kovarianz der stellaren Hauptsequenz in der (g-r, r-i)-
Ebene aus den PS1-Punktquellen der jeweiligen Kachel selbst geschaetzt.
Das hesabaelt der Tatsache, dass sich der stellare Lokkus mit galaktischer
Breite und Sternpopulation aendert.

Vorgehen (robust gegen Galaxien, Variable und Ausreisser):
1. Selektion: Punktquellen (nicht als ausgedehnt klassifiziert) mit
   gueltigen g/r/i-PSF-Magnituden im Helligkeitsfenster
   (config.locus_mag_min .. locus_mag_max) - schwache Sterne haben
   rauschempfindliche Farben und werden ausgeschlossen.
2. Zentrum: Median von g-r und r-i.
3. Kovarianz: nach zwei Runden 3-Sigma-Clipping (MAD-basiert) aus der
   geclipten Stichprobe; bei zu weniger Sternen (config.locus_min_sterne)
   oder singulaerer Kovarianz wird keine Schaetzung geliefert (None) und
   der Config-Fallback gilt.

Die Schaetzung wird pro Kachel in der DB gecacht (Tabelle kachel_locus,
siehe db.py) und bei wiederholten Scans wiederverwendet.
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

import logging

import numpy as np

from .catalogs.panstarrs import PanstarrsKatalog
from .filters import erweiterungs_maske, farb_indizes

log = logging.getLogger("spica")


def config_locus(config) -> dict:
    """Der konfigurierte Fallback-Lokkus im gleichen Dict-Format wie
    schaetze_locus ihn liefert (Schluessel: gr, ri, kov, n)."""
    return {
        "gr": float(config.farbe_locus_gr),
        "ri": float(config.farbe_locus_ri),
        "kov": [[float(config.farbe_locus_kov_gr_gr),
                 float(config.farbe_locus_kov_gr_ri)],
                [float(config.farbe_locus_kov_gr_ri),
                 float(config.farbe_locus_kov_ri_ri)]],
        "n": 0,
    }


def locus_aus_db_zeile(row) -> dict:
    """Wandelt eine Zeile der Tabelle kachel_locus in das Lokkus-Dict."""
    return {
        "gr": float(row["locus_gr"]),
        "ri": float(row["locus_ri"]),
        "kov": [[float(row["kov_gr_gr"]), float(row["kov_gr_ri"])],
                [float(row["kov_gr_ri"]), float(row["kov_ri_ri"])]],
        "n": int(row["n_sterne"]),
    }


def _mad_sigma(werte: np.ndarray) -> float:
    """Robuste Standardabweichung ueber die Median Absolute Deviation."""
    med = np.median(werte)
    return float(1.4826 * np.median(np.abs(werte - med)))


def schaetze_locus(tabelle, config) -> dict | None:
    """Schätzt den stellaren Lokkus aus einer PS1-MeanObject-Tabelle.

    Reine Funktion (ohne Netz/DB), vollstaendig offline testbar.
    Liefert None, wenn zu wenige geeignete Punktquellen vorliegen oder
    die Kovarianz nicht positiv definit ist - der Aufrufer faellt dann
    auf den Config-Lokkus zurueck.
    """
    if tabelle is None or len(tabelle) == 0:
        return None

    # Punktquellen: nicht als ausgedehnt klassifiziert
    erweitert = erweiterungs_maske(tabelle, config)
    mag_r = PanstarrsKatalog.mag(tabelle, "r", "PSF")
    g_r, r_i = farb_indizes(tabelle)

    fenster = (np.isfinite(mag_r)
               & (mag_r >= config.locus_mag_min)
               & (mag_r <= config.locus_mag_max))
    maske = (~erweitert & fenster & np.isfinite(g_r) & np.isfinite(r_i))
    gr = g_r[maske]
    ri = r_i[maske]
    n = len(gr)
    if n < config.locus_min_sterne:
        log.info("Lokkus-Schaetzung: nur %d geeignete Sterne "
                 "(min. %d) - Config-Fallback.", n, config.locus_min_sterne)
        return None

    # Zwei Runden 3-Sigma-Clipping (MAD-basiert) gegen Ausreisser
    for _ in range(2):
        med_gr, med_ri = float(np.median(gr)), float(np.median(ri))
        sig_gr, sig_ri = _mad_sigma(gr), _mad_sigma(ri)
        if sig_gr <= 0 or sig_ri <= 0:
            break
        behalten = ((np.abs(gr - med_gr) < 3.0 * sig_gr)
                    & (np.abs(ri - med_ri) < 3.0 * sig_ri))
        if behalten.all() or behalten.sum() < config.locus_min_sterne:
            break
        gr, ri = gr[behalten], ri[behalten]

    mittel_gr = float(np.median(gr))
    mittel_ri = float(np.median(ri))
    kov = np.cov(np.vstack([gr, ri]))
    # Posit-Definitheit sicherstellen (numerisch singulaere Faelle)
    if (not np.all(np.isfinite(kov)) or kov[0, 0] <= 0 or kov[1, 1] <= 0
            or np.linalg.det(kov) <= 0):
        log.info("Lokkus-Schaetzung: Kovarianz nicht positiv definit - "
                 "Config-Fallback.")
        return None

    return {
        "gr": mittel_gr,
        "ri": mittel_ri,
        "kov": [[float(kov[0, 0]), float(kov[0, 1])],
                [float(kov[1, 0]), float(kov[1, 1])]],
        "n": int(len(gr)),
    }
