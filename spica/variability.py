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
from .signifikanz import chi2_variabilitaet, stetson_j


def analysiere_detektionen(detektionen: Table, config: SpicaConfig) -> dict:
    """Wertet eine Detection-Tabelle aus (reine Funktion, gut testbar).

    Liefert ein Dict mit:
      n_epochen, zeitraum_tage, baender {band: {n, std, min, max, chi2_red,
      chi2_p, stetson_j}}, max_std, var_chi2, var_stetson, var_p, variabel

    var_p ist der kleinste Chi²-p-Wert ueber die Baender mit genug Epochen
    (Grundlage fuer die FDR-Korrektur, siehe spica/fdr.py).

    Die Signifikanzkennzahlen (chi²/Stetson-J gegen die photometrischen
    Fehler) werden immer berechnet; ob sie zusaetzlich die Entscheidung
    "variabel" beeinflussen, steuert config.variabilitaet_signifikanz_aktiv.
    """
    ergebnis = {
        "n_epochen": 0,
        "zeitraum_tage": 0.0,
        "baender": {},
        "max_std": 0.0,
        "var_chi2": 0.0,
        "var_stetson": 0.0,
        "var_p": float("nan"),
        "variabel": False,
    }
    if detektionen is None or len(detektionen) == 0:
        return ergebnis

    filter_id = spalte_als_floats(detektionen["filterID"]).astype(int)
    obs_time = spalte_als_floats(detektionen["obsTime"])
    flux = spalte_als_floats(detektionen["psfFlux"])
    mag = flux_zu_mag(flux)
    # Photometrische Fehler: psfFluxErr -> Magnitudenfehler (Gauss'sche
    # Fehlerfortpflanzung, gueltig fuer flux > 0)
    if "psfFluxErr" in detektionen.colnames:
        flux_err = spalte_als_floats(detektionen["psfFluxErr"])
    else:
        flux_err = np.full(len(detektionen), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        mag_fehler = (2.5 / np.log(10.0)) * flux_err / flux
    mag_fehler = np.where(np.isfinite(flux) & (flux > 0), mag_fehler, np.nan)

    gueltig_zeit = np.isfinite(obs_time)
    if gueltig_zeit.any():
        ergebnis["n_epochen"] = int(gueltig_zeit.sum())
        ergebnis["zeitraum_tage"] = float(
            np.nanmax(obs_time) - np.nanmin(obs_time))

    max_std = 0.0
    max_chi2 = 0.0
    max_stetson = 0.0
    min_p = float("nan")
    signifikant_variabel = False
    for fid, band in FILTER_ID_BAND.items():
        maske = (filter_id == fid) & np.isfinite(mag)
        n = int(maske.sum())
        if n == 0:
            continue
        werte = mag[maske]
        fehler = mag_fehler[maske]
        std = float(np.std(werte)) if n > 1 else 0.0
        chi2_red, chi2_p, _ = chi2_variabilitaet(werte, fehler)
        j = stetson_j(werte, fehler)
        ergebnis["baender"][band] = {
            "n": n,
            "std": std,
            "min": float(np.min(werte)),
            "max": float(np.max(werte)),
            "chi2_red": chi2_red,
            "chi2_p": chi2_p,
            "stetson_j": j,
        }
        if n >= config.variabilitaet_min_epochen:
            max_std = max(max_std, std)
            if np.isfinite(chi2_red):
                max_chi2 = max(max_chi2, chi2_red)
            if np.isfinite(j):
                max_stetson = max(max_stetson, j)
            if np.isfinite(chi2_p):
                min_p = chi2_p if not np.isfinite(min_p) else min(min_p, chi2_p)
            if config.variabilitaet_signifikanz_aktiv:
                if ((np.isfinite(chi2_p)
                     and chi2_p < config.variabilitaet_p_schwelle)
                        or (np.isfinite(j)
                            and j > config.variabilitaet_stetson_schwelle)):
                    signifikant_variabel = True

    ergebnis["max_std"] = max_std
    ergebnis["var_chi2"] = max_chi2
    ergebnis["var_stetson"] = max_stetson
    ergebnis["var_p"] = min_p
    ergebnis["variabel"] = bool(
        max_std > config.variabilitaet_schwelle_mag) or signifikant_variabel
    return ergebnis


def analysiere_objekt(panstarrs: PanstarrsKatalog, obj_id: str,
                      ra: float, dec: float, config: SpicaConfig) -> dict:
    """Laedt die Detektionen eines Objekts und wertet sie aus."""
    coord = SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")
    detektionen = panstarrs.detektionen_fuer_obj(obj_id, coord)
    ergebnis = analysiere_detektionen(detektionen, config)
    ergebnis["n_detektionen_geladen"] = 0 if detektionen is None else len(detektionen)
    return ergebnis
