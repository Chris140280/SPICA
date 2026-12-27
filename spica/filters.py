"""Filter: Morphologie (Stern vs. Galaxie) und Farb-Cuts.

Morphologie: Bei einer Punktquelle ist PSF- == Kron-Helligkeit. Bei einer
Galaxie sammelt die Kron-Apertur mehr Licht (Kron ist heller, also kleinerer
Zahlenwert): PSFMag - KronMag > 0. Die Schwelle wird fehlerbewusst dynamisch
angehoben (Magnitudenfehler + Rauschzuschlag bei schwachen Objekten), damit
nicht tausende schwache Sterne faelschlich als "ausgedehnt" gelten.

Farb-Cuts: Objekte, deren g-r / r-i-Farben ausserhalb des stellaren Lokkus
liegen, erhalten das Flag "farbe_auffaellig" (QSOs, unusual objects).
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
from astropy.table import Table

from .catalogs.panstarrs import PanstarrsKatalog
from .config import SpicaConfig


def erweiterungs_maske(tabelle: Table, config: SpicaConfig) -> np.ndarray:
    """True fuer Objekte, die in mindestens einem Band als ausgedehnt gelten.

    Die effektive Schwelle je Band ist:
        max(basis_schwelle, fehler_faktor * kombinierter_mag_fehler)
        + mag_abschwaechung * max(0, beste_mag - mag_referenz)
    """
    n = len(tabelle)
    erweitert = np.zeros(n, dtype=bool)
    beste_mag = PanstarrsKatalog.beste_psf_mag(tabelle)

    for band in ("g", "r", "i"):
        psf = PanstarrsKatalog.mag(tabelle, band, "PSF")
        kron = PanstarrsKatalog.mag(tabelle, band, "Kron")
        gueltig = (np.isfinite(psf) & np.isfinite(kron)
                   & (psf > 0) & (kron > 0) & (psf < 90) & (kron < 90))

        schwelle = np.full(n, config.extended_schwelle)

        if config.extended_nutze_fehler:
            psf_err = PanstarrsKatalog.mag_fehler(tabelle, band, "PSF")
            kron_err = PanstarrsKatalog.mag_fehler(tabelle, band, "Kron")
            kombi_err = np.sqrt(psf_err ** 2 + kron_err ** 2)
            kombi_err = np.where(np.isfinite(kombi_err), kombi_err, 0.0)
            schwelle = np.maximum(schwelle, config.extended_fehler_faktor * kombi_err)

        if config.extended_mag_abschwaechung > 0:
            zuschlag = config.extended_mag_abschwaechung * np.maximum(
                0.0, np.where(np.isfinite(beste_mag), beste_mag, 99.0)
                - config.extended_mag_referenz)
            schwelle = schwelle + zuschlag

        erweitert |= gueltig & ((psf - kron) > schwelle)

    return erweitert


def farb_indizes(tabelle: Table) -> tuple[np.ndarray, np.ndarray]:
    """Liefert (g-r, r-i) als float-Arrays; nicht berechenbar = NaN."""
    g = PanstarrsKatalog.mag(tabelle, "g", "PSF")
    r = PanstarrsKatalog.mag(tabelle, "r", "PSF")
    i = PanstarrsKatalog.mag(tabelle, "i", "PSF")

    def differenz(a, b):
        with np.errstate(invalid="ignore"):
            d = a - b
        gueltig = (np.isfinite(a) & np.isfinite(b) & (a > 0) & (b > 0)
                   & (a < 90) & (b < 90))
        return np.where(gueltig, d, np.nan)

    return differenz(g, r), differenz(r, i)


def farb_auffaellig(g_r: np.ndarray, r_i: np.ndarray,
                    config: SpicaConfig) -> np.ndarray:
    """True fuer Objekte ausserhalb des konfigurierten Farbfensters.

    Nur Objekte mit beiden gueltigen Farben werden bewertet.
    """
    if not config.farbe_aktiv:
        return np.zeros(len(g_r), dtype=bool)
    beide_gueltig = np.isfinite(g_r) & np.isfinite(r_i)
    ausserhalb = ((g_r < config.farbe_gr_min) | (g_r > config.farbe_gr_max)
                  | (r_i < config.farbe_ri_min) | (r_i > config.farbe_ri_max))
    return beide_gueltig & ausserhalb
