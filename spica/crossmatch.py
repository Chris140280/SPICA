"""Positionsabgleich zwischen Pan-STARRS-Funden und Referenzkatalogen.

Kernlogik (Kandidatenflut-Eindaemmung):
- Kataloge mit Vollstaendigkeitsgrenze (Gaia, SIMBAD, NED): Das Fehlen eines
  Objekts zaehlt nur als "Katalogluecke", wenn das Objekt HELLER als die
  Grenze des Katalogs ist. Schwächere Objekte sind dort erwartungsgemaess
  nicht enthalten.
- Bonus-Kataloge (AllWISE, 2MASS, SDSS): Ein Treffer verwirft den Kandidaten
  sofort; ihr Fehlen zaehlt nicht als Gruend.
- Eng matched (innerhalb des Match-Radius) Objekte gelten als bekannt und
  werden nie als Kandidat gespeichert.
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


def naechste_distanz_arcsec(quellen: SkyCoord, referenz: SkyCoord) -> np.ndarray:
    """Fuer jede Quelle die Entfernung zum naechsten Referenzobjekt in Bogensekunden."""
    _, abstand, _ = quellen.match_to_catalog_sky(referenz)
    return abstand.to_value(u.arcsec)


def analysiere_abgleich(
    quellen: SkyCoord,
    best_mag: np.ndarray,
    referenzen_mit_limit: dict[str, tuple[SkyCoord, float]],
    bonus_referenzen: dict[str, SkyCoord],
    match_radius_arcsec: float,
) -> dict:
    """Analysiert den Abgleich und liefert alle Masken.

    Parameters
    ----------
    quellen : SkyCoord der PS1-Objekte
    best_mag : beste PS1-Helligkeit je Objekt (NaN = unbekannt)
    referenzen_mit_limit : {name: (SkyCoord, limit_mag)}
    bonus_referenzen : {name: SkyCoord}
    match_radius_arcsec : Match-Radius

    Returns
    -------
    dict mit:
      luecke_maske     - Objekt heller als Kataloglimit und dort ungematcht
      gruende          - Liste von Grund-Strings je Objekt ("luecke:gaia,...")
      eng_match        - innerhalb Match-Radius in ANY Limit-Katalog getroffen
      bonus_verworfen  - in einem Bonus-Katalog getroffen
    """
    n = len(quellen)
    gruende = [""] * n
    eng_match = np.zeros(n, dtype=bool)
    bonus_verworfen = np.zeros(n, dtype=bool)
    luecke_maske = np.zeros(n, dtype=bool)

    for name, ref in bonus_referenzen.items():
        if ref is None or len(ref) == 0:
            continue
        distanz = naechste_distanz_arcsec(quellen, ref)
        bonus_verworfen |= distanz <= match_radius_arcsec

    for name, (ref, limit) in referenzen_mit_limit.items():
        if ref is None or len(ref) == 0:
            continue
        distanz = naechste_distanz_arcsec(quellen, ref)
        getroffen = distanz <= match_radius_arcsec
        eng_match |= getroffen
        hell_genug = np.isfinite(best_mag) & (best_mag <= limit)
        luecke = ~getroffen & hell_genug
        luecke_maske |= luecke
        for i in np.where(luecke)[0]:
            gruende[i] = (gruende[i] + "," if gruende[i] else "") + f"luecke:{name}"

    return {
        "luecke_maske": luecke_maske,
        "gruende": gruende,
        "eng_match": eng_match,
        "bonus_verworfen": bonus_verworfen,
    }
