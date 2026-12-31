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


def _als_zielwerte(quantity, ziel_einheit) -> np.ndarray:
    """Quantity -> nackte Float-Werte in `ziel_einheit`.

    VOTables kodieren RA in Stunden als unit="h". Astropy parst "h" als
    Zeit-Einheit (u.hour), nicht als hourangle - die normale Konversion
    nach deg scheitert dann mit UnitConversionError. NUR fuer u.hour
    (nicht fuer andere Zeiteinheiten wie s/min/day!) wird auf hourangle
    gemappt (1 h = 15 deg).
    """
    ziel_einheit = u.Unit(ziel_einheit)
    try:
        return quantity.to_value(ziel_einheit)
    except u.UnitConversionError:
        # Nur u.hour als hourangle behandeln, nicht alle Zeiteinheiten
        # (u.s, u.min, u.day wuerden sonst falsch um Faktor 15 skaliert).
        # is_equivalent statt physical_type-String-Vergleich (robustern
        # gegenueber astropy-Versionen ab 5.3+).
        if (quantity.unit == u.hour
                and ziel_einheit.is_equivalent(u.deg)):
            return (quantity.value * u.hourangle).to_value(ziel_einheit)
        raise


def _warne_ohne_einheit(col, ziel_einheit) -> None:
    """Loggt einmal pro (Spaltenobjekt, Ziel-Einheit), dass ohne Einheiten-Info
    konvertiert wird (Werte gelten still als Ziel-Einheit; hourangle waere
    Faktor 15 falsch).

    Der Warn-Status wird als Attribut direkt am Spaltenobjekt gespeichert
    und mit diesem garbage-collected. Das vermeidet sowohl das Memory-Leak
    eines globalen Sets als auch das Problem wiederverwendeter id()-Werte
    nach GC (das eine globale id()-Map unbrauchbar macht).
    """
    name = getattr(col, "name", None) or "<unbenannt>"
    ziel_str = str(u.Unit(ziel_einheit))

    warnte = getattr(col, "_spica_gewarnte_einheiten", None)
    if warnte is None:
        warnte = set()
        try:
            col._spica_gewarnte_einheiten = warnte
        except AttributeError:
            # Objekt erlaubt keine zusaetzlichen Attribute (z. B. nacktes
            # ndarray) - dann ohne Deduplizierung warnen.
            warnte = None

    if warnte is not None:
        if ziel_str in warnte:
            return
        warnte.add(ziel_str)

    log.warning("Spalte '%s' hat keine Einheit: Werte werden unveraendert als %s "
                "interpretiert (hourangle-Werte waeren um Faktor 15 falsch!).",
                name, ziel_str)


def spalte_als_floats(col, ziel_einheit=None) -> np.ndarray:
    """MaskedColumn/Quantity -> float-Array; maskierte Werte werden zu NaN.

    Ist `ziel_einheit` gesetzt (z. B. u.deg) und die Spalte traegt eine
    Einheit, wird konvertiert (funktioniert auch hourangle -> deg; u.hour
    aus VOTables wird bei Winkel-Zielen als hourangle behandelt). Traegt
    die Spalte keine Einheit und ist `ziel_einheit` gesetzt, werden die
    Werte unveraendert durchgereicht und einmal pro Spalte und Ziel-Einheit
    eine Warnung geloggt.
    """
    einheit = getattr(col, "unit", None)

    # Warnung bei fehlender Einheit direkt hier (nicht nur in
    # skycoord_aus_spalten), damit auch direkte Aufrufe mit ziel_einheit
    # (z. B. crawler.py, tycho.py) abgedeckt sind.
    if einheit is None and ziel_einheit is not None:
        _warne_ohne_einheit(col, ziel_einheit)

    # Daten als float-Array extrahieren, maskierte Werte -> NaN.
    # (Quantities haben per astropy-Design nie eine Maske in .value -
    # diese geht bereits bei der Quantity-Erzeugung verloren.)
    try:
        if np.ma.isMaskedArray(col):
            daten = np.ma.filled(col.astype(float), np.nan)
        else:
            daten = np.asarray(col, dtype=float)
    except (ValueError, TypeError) as e:
        name = getattr(col, "name", None) or "<unbenannt>"
        dtype = getattr(col, "dtype", "?")
        raise ValueError(
            f"Spalte '{name}' ist nicht numerisch (dtype={dtype}): {e}"
        ) from e

    # Scalar-Input (0-d) zu 1-d normalisieren, damit [0]-Zugriff
    # bei Aufrufern wie onlineinfo.py funktioniert.
    daten = np.atleast_1d(daten)

    if einheit is not None and ziel_einheit is not None:
        # Maskierte Werte sind bereits zu NaN gefuellt - die Quantity
        # wird frisch aus den sauberen Daten erzeugt, dadurch kann die
        # Konvertierung die Maske nicht verlieren.
        quantity = u.Quantity(daten, unit=einheit)
        werte = np.asarray(_als_zielwerte(quantity, ziel_einheit), dtype=float)
    else:
        werte = daten

    return np.asarray(werte, dtype=float)


def skycoord_aus_spalten(tabelle, ra_name: str, dec_name: str) -> SkyCoord:
    """Baut einen SkyCoord (ICRS, Grad) aus zwei Tabellenspalten.

    Spalten ohne Einheiten-Info werden als Grad interpretiert; die Warnung
    dafuer erfolgt in spalte_als_floats (einmal pro Spalte und Ziel-Einheit).
    Zeilen mit NaN-Koordinaten bleiben erhalten (1:1-Zeilenentsprechung zu
    den Aufrufern), werden aber gemeldet.
    """
    ra = spalte_als_floats(tabelle[ra_name], u.deg)
    dec = spalte_als_floats(tabelle[dec_name], u.deg)

    # NaN-Koordinaten nicht still weiterreichen - warnen, aber Zeilen
    # NICHT filtern (Aufrufer wie GaiaKatalog.skycoord_propagiert
    # verlassen sich auf 1:1-Zuordnung Tabellenzeile <-> SkyCoord-Eintrag).
    ungueltig = ~np.isfinite(ra) | ~np.isfinite(dec)
    if ungueltig.any():
        log.warning(
            "%d von %d Zeilen mit ungueltigen (NaN) Koordinaten in '%s'/'%s'.",
            int(ungueltig.sum()), len(ra), ra_name, dec_name)

    return SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
