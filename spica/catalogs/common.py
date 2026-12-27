"""Gemeinsame Helfer fuer den Umgang mit astropy-Tabellenspalten.

Die Kataloge liefern ihre Koordinaten uneinheitlich:
- Pan-STARRS (MAST): MaskedColumn ohne Einheit
- Gaia/NED:          MaskedColumn MIT Einheit (deg)
- SIMBAD alt:        RA in hourangle, DEC in deg

Diese Helfer konvertieren alles robust in nackte float-Arrays in Grad.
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


def spalte_als_floats(col, ziel_einheit=None) -> np.ndarray:
    """MaskedColumn/Quantity -> float-Array; maskierte Werte werden zu NaN.

    Ist `ziel_einheit` gesetzt (z. B. u.deg) und die Spalte traegt eine
    Einheit, wird konvertiert (funktioniert auch hourangle -> deg).
    """
    einheit = getattr(col, "unit", None)
    maske = np.ma.getmaskarray(col) if np.ma.isMaskedArray(col) else None

    if einheit is not None and ziel_einheit is not None:
        if hasattr(col, "quantity"):
            werte = col.quantity.to_value(ziel_einheit)
        else:
            werte = u.Quantity(col).to_value(ziel_einheit)
        werte = np.asarray(werte, dtype=float)
        if maske is not None:
            # Die Konvertierung ueber .quantity verliert die Maske - wieder anwenden
            werte = np.ma.array(werte, mask=maske)
    else:
        werte = col

    # Erst nach float konvertieren (die Maske bleibt dabei erhalten),
    # dann maskierte Werte zu NaN fuellen - in umgekehrter Reihenfolge
    # scheitert das Fuellen an Integer-Spalten.
    if np.ma.isMaskedArray(werte):
        werte = np.ma.filled(werte.astype(float), np.nan)
    else:
        werte = np.asarray(werte, dtype=float)
    return np.asarray(werte, dtype=float)


def skycoord_aus_spalten(tabelle, ra_name: str, dec_name: str) -> SkyCoord:
    """Baut einen SkyCoord (ICRS, Grad) aus zwei Tabellenspalten."""
    ra = spalte_als_floats(tabelle[ra_name], u.deg)
    dec = spalte_als_floats(tabelle[dec_name], u.deg)
    return SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
