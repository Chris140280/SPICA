"""Variabilitaetsanalyse ueber die PS1-Detection-Tabelle (Einzelepochen).

Fuer einen Kandidaten werden alle Einzelmessungen (Epochen) geladen und
pro Filter eine Magnituden-Zeitreihe gebaut:
    mag = 8.9 - 2.5 * log10(psfFlux)   (psfFlux in Jy, AB-System)
Ein Objekt gilt als variabel, wenn die Standardabweichung in mindestens
einem Band mit genug Epochen ueber der konfigurierten Schwelle liegt.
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
from astropy.table import Table

from .catalogs.panstarrs import PanstarrsKatalog, FILTER_ID_BAND, flux_zu_mag
from .catalogs.common import spalte_als_floats
from .config import SpicaConfig


def analysiere_detektionen(detektionen: Table, config: SpicaConfig) -> dict:
    """Wertet eine Detection-Tabelle aus (reine Funktion, gut testbar).

    Liefert ein Dict mit:
      n_epochen, zeitraum_tage, baender {band: {n, std, min, max}},
      max_std, variabel
    """
    ergebnis = {
        "n_epochen": 0,
        "zeitraum_tage": 0.0,
        "baender": {},
        "max_std": 0.0,
        "variabel": False,
    }
    if detektionen is None or len(detektionen) == 0:
        return ergebnis

    filter_id = spalte_als_floats(detektionen["filterID"]).astype(int)
    obs_time = spalte_als_floats(detektionen["obsTime"])
    flux = spalte_als_floats(detektionen["psfFlux"])
    mag = flux_zu_mag(flux)

    gueltig_zeit = np.isfinite(obs_time)
    if gueltig_zeit.any():
        ergebnis["n_epochen"] = int(gueltig_zeit.sum())
        ergebnis["zeitraum_tage"] = float(
            np.nanmax(obs_time) - np.nanmin(obs_time))

    max_std = 0.0
    for fid, band in FILTER_ID_BAND.items():
        maske = (filter_id == fid) & np.isfinite(mag)
        n = int(maske.sum())
        if n == 0:
            continue
        werte = mag[maske]
        std = float(np.std(werte)) if n > 1 else 0.0
        ergebnis["baender"][band] = {
            "n": n,
            "std": std,
            "min": float(np.min(werte)),
            "max": float(np.max(werte)),
        }
        if n >= config.variabilitaet_min_epochen:
            max_std = max(max_std, std)

    ergebnis["max_std"] = max_std
    ergebnis["variabel"] = bool(max_std > config.variabilitaet_schwelle_mag)
    return ergebnis


def analysiere_objekt(panstarrs: PanstarrsKatalog, obj_id: str,
                      ra: float, dec: float, config: SpicaConfig) -> dict:
    """Laedt die Detektionen eines Objekts und wertet sie aus."""
    coord = SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
    detektionen = panstarrs.detektionen_fuer_obj(obj_id, coord)
    ergebnis = analysiere_detektionen(detektionen, config)
    ergebnis["n_detektionen_geladen"] = 0 if detektionen is None else len(detektionen)
    return ergebnis
