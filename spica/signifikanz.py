"""Statistische Signifikanztests fuer die wissenschaftliche Kandidatenpruefung.

Reine Funktionen (ohne Netz, ohne DB), damit sie vollstaendig offline
testbar sind:

- chi2_variabilitaet : reduziertes Chi² und p-Wert einer Magnituden-Zeitreihe
                       gegen ihre photometrischen Fehler (Konstanz-Hypothese)
- stetson_j          : Stetson-J-Index (Stetson 1996; Sokolovsky et al. 2017),
                       robust gegen Ausreisser und ungleiche Fehler
- mahalanobis_distanz: Mahalanobis-Distanz in der Farb-Farbebene gegen einen
                       stellaren Lokkus mit Kovarianzmatrix
- farb_signifikanz   : Komfort-Wrapper fuer die konfigurierten Lokkus-Parameter

Referenzen:
  Stetson, P. B. 1996, PASP 108, 851
  Sokolovsky et al. 2017, MNRAS 472, 265 (Form des J-Index)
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
from scipy.stats import chi2 as chi2_vert


def _endliche_paare(werte, fehler) -> tuple[np.ndarray, np.ndarray]:
    """Nur endliche Werte mit positivem Fehler behalten."""
    w = np.asarray(werte, dtype=float)
    f = np.asarray(fehler, dtype=float)
    maske = np.isfinite(w) & np.isfinite(f) & (f > 0)
    return w[maske], f[maske]


def chi2_variabilitaet(werte, fehler) -> tuple[float, float, int]:
    """Reduziertes Chi², p-Wert und n gegen die Konstanz-Hypothese.

    Liefert (chi2_reduziert, p_wert, n). Bei weniger als 2 gueltigen
    Messungen: (nan, nan, n).
    """
    w, f = _endliche_paare(werte, fehler)
    n = len(w)
    if n < 2:
        return float("nan"), float("nan"), n
    mittel = float(np.mean(w))
    chi2 = float(np.sum(((w - mittel) / f) ** 2))
    dof = n - 1
    return chi2 / dof, float(chi2_vert.sf(chi2, dof)), n


def stetson_j(werte, fehler) -> float:
    """Stetson-J-Index einer Magnituden-Zeitreihe.

    J = sqrt(n/(n-1)) * (1/n) * Sum |m_i - mittel| / sigma_i
    (Vorzeichen von P_i ist hier stets positiv, da P_i quadratisch ist.)
    Fuer konstante Sterne mit gaussianen Fehlern gilt E[J] ~ 0.8;
    Variable haben J deutlich groesser 1. Bei n < 2: nan.
    """
    w, f = _endliche_paare(werte, fehler)
    n = len(w)
    if n < 2:
        return float("nan")
    mittel = float(np.mean(w))
    faktor = np.sqrt(n / (n - 1.0))
    return float(faktor * np.mean(np.abs(w - mittel) / f))


def mahalanobis_distanz(x, y, mittel: tuple[float, float],
                        kov: np.ndarray) -> float:
    """Mahalanobis-Distanz des Punktes (x, y) zum Lokkus mit Kovarianz `kov`.

    `kov` ist eine 2x2-Matrix. Bei singulaerer Matrix oder nicht endlichen
    Eingaben wird nan geliefert.
    """
    if not (np.isfinite(x) and np.isfinite(y)):
        return float("nan")
    k = np.asarray(kov, dtype=float)
    if k.shape != (2, 2) or not np.all(np.isfinite(k)):
        return float("nan")
    d = np.array([x - mittel[0], y - mittel[1]], dtype=float)
    try:
        inv = np.linalg.inv(k)
    except np.linalg.LinAlgError:
        return float("nan")
    q = float(d @ inv @ d)
    if q < 0:  # numerischer Ausreisser bei fast singulaerer Matrix
        return float("nan")
    return float(np.sqrt(q))


def farb_signifikanz(farb_gr: float, farb_ri: float, config,
                     locus: dict | None = None) -> tuple[float, float]:
    """(Mahalanobis-Distanz, p-Wert) der Farben gegen den stellaren Lokkus.

    Die Lokkus-Parameter kommen standardmaessig aus der Config
    (farbe_locus_*); ueber `locus` kann ein datengeschaetzter Kachel-Lokkus
    uebergeben werden (Dict mit Schluesseln "gr", "ri", "kov" als 2x2-
    Matrix, siehe spica/locus.py). d² ist bei 2 freien Graden chi²-verteilt,
    der p-Wert ist die Ueberschreitungswahrscheinlichkeit der Lokkus-
    Hypothese.
    """
    if locus is None:
        mittel = (config.farbe_locus_gr, config.farbe_locus_ri)
        kov = np.array([
            [config.farbe_locus_kov_gr_gr, config.farbe_locus_kov_gr_ri],
            [config.farbe_locus_kov_gr_ri, config.farbe_locus_kov_ri_ri],
        ])
    else:
        mittel = (locus["gr"], locus["ri"])
        kov = np.asarray(locus["kov"], dtype=float)
    d = mahalanobis_distanz(farb_gr, farb_ri, mittel, kov)
    if not np.isfinite(d):
        return float("nan"), float("nan")
    return d, float(chi2_vert.sf(d * d, 2))
