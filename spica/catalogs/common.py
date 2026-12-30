"""Gemeinsame Helfer fuer den Umgang mit astropy-Tabellenspalten.

Die Kataloge liefern ihre Koordinaten uneinheitlich:
- Pan-STARRS (MAST): MaskedColumn ohne Einheit
- Gaia/NED:          MaskedColumn MIT Einheit (deg)
- SIMBAD alt:        RA in hourangle (VOTable unit="h"), DEC in deg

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

import logging

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord

log = logging.getLogger("spica")

# Spaltennamen, fuer die bereits vor fehlender Einheiten-Info gewarnt wurde
_GEWARNTE_SPALTEN: set[str] = set()


def _als_zielwerte(quantity, ziel_einheit) -> np.ndarray:
    """Quantity -> nackte Float-Werte in `ziel_einheit`.

    VOTables kodieren RA in Stunden als unit="h". Astropy parst "h" als
    Zeit-Einheit (physical_type "time"), nicht als hourangle - die normale
    Konversion nach deg scheitert dann mit UnitConversionError. Fuer
    Winkel-Ziele wird time deshalb ueber hourangle gemappt (1 h = 15 deg).
    """
    ziel_einheit = u.Unit(ziel_einheit)
    try:
        return quantity.to_value(ziel_einheit)
    except u.UnitConversionError:
        if (quantity.unit.physical_type == "time"
                and ziel_einheit.physical_type == "angle"):
            stunden = quantity.to_value(u.hour)
            return stunden * 15.0 * (1.0 * u.deg).to_value(ziel_einheit)
        raise


def _warne_ohne_einheit(col, ziel_einheit) -> None:
    """Loggt einmal pro Spaltenname, dass ohne Einheiten-Info konvertiert
    wird (Werte gelten still als Ziel-Einheit; hourangle waere Faktor 15 falsch)."""
    name = getattr(col, "name", None) or "<unbenannt>"
    if name in _GEWARNTE_SPALTEN:
        return
    _GEWARNTE_SPALTEN.add(name)
    log.warning("Spalte '%s' hat keine Einheit: Werte werden unveraendert als %s "
                "interpretiert (hourangle-Werte waeren um Faktor 15 falsch!).",
                name, u.Unit(ziel_einheit))


def spalte_als_floats(col, ziel_einheit=None) -> np.ndarray:
    """MaskedColumn/Quantity -> float-Array; maskierte Werte werden zu NaN.

    Ist `ziel_einheit` gesetzt (z. B. u.deg) und die Spalte traegt eine
    Einheit, wird konvertiert (funktioniert auch hourangle -> deg; Zeit-
    Einheiten wie "h" aus VOTables werden bei Winkel-Zielen als hourangle
    behandelt). Traegt die Spalte keine Einheit, werden die Werte
    unveraendert durchgereicht (skycoord_aus_spalten loggt dafuer einmal
    pro Spalte eine Warnung).
    """
    einheit = getattr(col, "unit", None)
    maske = np.ma.getmaskarray(col) if np.ma.isMaskedArray(col) else None

    if einheit is not None and ziel_einheit is not None:
        if hasattr(col, "quantity"):
            quantity = col.quantity
        else:
            quantity = u.Quantity(col)
        werte = np.asarray(_als_zielwerte(quantity, ziel_einheit), dtype=float)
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
    """Baut einen SkyCoord (ICRS, Grad) aus zwei Tabellenspalten.

    Spalten ohne Einheiten-Info werden als Grad interpretiert; das wird
    einmal pro Spaltenname geloggt (hourangle-Werte waeren Faktor 15 falsch).
    """
    for name in (ra_name, dec_name):
        if getattr(tabelle[name], "unit", None) is None:
            _warne_ohne_einheit(tabelle[name], u.deg)
    ra = spalte_als_floats(tabelle[ra_name], u.deg)
    dec = spalte_als_floats(tabelle[dec_name], u.deg)
    return SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
