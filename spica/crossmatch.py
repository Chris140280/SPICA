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


def likelihood_ratio(distanz_arcsec: np.ndarray, sigma_arcsec: float,
                     dichte_pro_arcsec2: float) -> np.ndarray:
    """Likelihood Ratio fuer den naechsten Referenznachbarn.

    Vereinfachte Form nach Sutherland & Saunders (1992, MNRAS 259, 413):
        LR = exp(-d² / (2 sigma²)) / (2 pi sigma² rho)
    mit d = Distanz in arcsec, sigma = kombinierter Positionsfehler,
    rho = lokale Referenzdichte pro Quadratbogensekunde.

    LR >> 1: Treffer ist wahrscheinlich echte Identifikation.
    LR << 1: Zufallstreffer bei dieser Dichte wahrscheinlicher.
    Ungueltige Eingaben (sigma/rho <= 0, NaN-Distanzen) -> LR 0.
    """
    d = np.asarray(distanz_arcsec, dtype=float)
    if sigma_arcsec <= 0 or dichte_pro_arcsec2 <= 0:
        return np.zeros_like(d)
    with np.errstate(over="ignore", invalid="ignore"):
        lr = np.exp(-d ** 2 / (2.0 * sigma_arcsec ** 2)) / (
            2.0 * np.pi * sigma_arcsec ** 2 * dichte_pro_arcsec2)
    return np.where(np.isfinite(d), lr, 0.0)


def analysiere_abgleich(
    quellen: SkyCoord,
    best_mag: np.ndarray,
    referenzen_mit_limit: dict[str, tuple[SkyCoord, float]],
    bonus_referenzen: dict[str, SkyCoord],
    match_radius_arcsec: float,
    *,
    match_modus: str = "radius",
    lr_kontakte: dict | None = None,
    match_radien: dict[str, float] | None = None,
) -> dict:
    """Analysiert den Abgleich und liefert alle Masken.

    Parameters
    ----------
    quellen : SkyCoord der PS1-Objekte
    best_mag : beste PS1-Helligkeit je Objekt (NaN = unbekannt)
    referenzen_mit_limit : {name: (SkyCoord, limit_mag)}
    bonus_referenzen : {name: SkyCoord}
    match_radius_arcsec : Standard-Match-Radius (Modus "radius")
    match_modus : "radius" (Default, bisheriges Verhalten) oder "likelihood"
    lr_kontakte : {name: {"sigma_arcsec", "dichte_pro_arcsec2", "schwelle"}}
        LR-Parameter je Katalog; nur im Modus "likelihood" ausgewertet.
        Kataloge ohne Eintrag fallen auf den Radius-Modus zurueck.
    match_radien : {name: radius_arcsec} — katalogspezifische Match-Radien,
        die den Standardradius ueberschreiben. Hintergrund: SIMBAD/NED liefern
        keine Eigenbewegungen; ihre J2000-Koordinaten sind gegenueber PS1
        (~2014) um mu * 14 Jahre verschoben. Fuer diese Kataloge wird ein
        grosszuegigerer Radius benoetigt (siehe Config).

    Returns
    -------
    dict mit:
      luecke_maske     - Objekt heller als Kataloglimit und dort ungematcht
      gruende          - Liste von Grund-Strings je Objekt ("luecke:gaia,...")
      eng_match        - innerhalb Match-Kriterium in ANY Limit-Katalog getroffen
      bonus_verworfen  - in einem Bonus-Katalog getroffen
      lr               - {name: LR-Array} fuer im LR-Modus gepruefte Kataloge
    """
    n = len(quellen)
    gruende = [""] * n
    eng_match = np.zeros(n, dtype=bool)
    bonus_verworfen = np.zeros(n, dtype=bool)
    luecke_maske = np.zeros(n, dtype=bool)
    lr_ausgabe: dict[str, np.ndarray] = {}

    def radius_fuer(name: str) -> float:
        """Katalogspezifischer Radius oder Standardradius."""
        if match_radien and name in match_radien:
            return match_radien[name]
        return match_radius_arcsec

    def getroffen_maske(name: str, distanz: np.ndarray) -> np.ndarray:
        """Match-Kriterium je nach Modus (Radius oder Likelihood Ratio)."""
        if (match_modus == "likelihood" and lr_kontakte
                and name in lr_kontakte):
            k = lr_kontakte[name]
            lr = likelihood_ratio(distanz, k["sigma_arcsec"],
                                 k["dichte_pro_arcsec2"])
            lr_ausgabe[name] = lr
            return lr >= k.get("schwelle", 1.0)
        return distanz <= radius_fuer(name)

    for name, ref in bonus_referenzen.items():
        if ref is None or len(ref) == 0:
            continue
        distanz = naechste_distanz_arcsec(quellen, ref)
        bonus_verworfen |= getroffen_maske(name, distanz)

    for name, (ref, limit) in referenzen_mit_limit.items():
        if ref is None or len(ref) == 0:
            continue
        distanz = naechste_distanz_arcsec(quellen, ref)
        getroffen = getroffen_maske(name, distanz)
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
        "lr": lr_ausgabe,
    }
