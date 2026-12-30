"""Optionales ML-Ranking (Isolation Forest) als Priorisierungshilfe.

WICHTIG - wissenschaftliche Einordnung:
- Das Ranking ist eine HEURETIK zur Vorpriorisierung, kein Entdeckungs-
  beweis und kein Ersatz fuer die menschliche Pruefung.
- scikit-learn ist eine OPTIONALE Abhaengigkeit (nicht in
  requirements.txt): ohne installiertes sklearn verhält sich SPICA
  genau wie bisher (ml_verfuegbar() == False, alle Funktionen degradieren
  sauber zu leeren Ergebnissen).
- Aktivierung nur ueber config.nutze_ml_ranking = True; Default ist aus.
- Der Isolation Forest wird bei jedem Aufruf neu auf der aktuellen
  Kandidatenstichprobe trainiert (random_state fixiert fuer
  Reproduzierbarkeit). Je groesser und repräsenter die Stichprobe,
  desto aussagekraeftiger das Ranking.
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

try:
    from sklearn.ensemble import IsolationForest
    SKLEARN_VERFUEGBAR = True
except ImportError:  # optionale Abhaengigkeit
    SKLEARN_VERFUEGBAR = False

# Merkmale fuer das Ranking (numerische Kandidatenfelder)
MERKMALE = ["mag_g", "mag_r", "mag_i", "farb_gr", "farb_ri",
            "var_std", "sichtungen"]


def ml_verfuegbar() -> bool:
    """True, wenn scikit-learn installiert ist."""
    return SKLEARN_VERFUEGBAR


def _merkmalsmatrix(rows) -> np.ndarray:
    """Merkmalsmatrix mit Median-Imputation fuer fehlende Werte."""
    X = np.array([
        [float(row[k]) if row[k] is not None else np.nan for k in MERKMALE]
        for row in rows
    ], dtype=float)
    # Spaltenmediane (nan-tolerant) fuer Imputation
    mediane = np.nanmedian(X, axis=0)
    mediane = np.where(np.isfinite(mediane), mediane, 0.0)
    indizes = np.where(~np.isfinite(X))
    X[indizes] = mediane[indizes[1]]
    return X


def ranke_kandidaten(rows, config) -> dict[str, float]:
    """Isolation-Forest-Anomalie-Scores je obj_id.

    Liefert {obj_id: score} - hoeher = anomaler gegenueber der Stichprobe.
    Bei fehlendem sklearn, deaktivierter Config oder zu kleiner Stichprobe
    wird ein leeres Dict geliefert (sauberes Degradieren).
    """
    if not SKLEARN_VERFUEGBAR or not config.nutze_ml_ranking:
        return {}
    if len(rows) < config.ml_min_stichprobe:
        return {}
    X = _merkmalsmatrix(rows)
    modell = IsolationForest(contamination=config.ml_contamination,
                             random_state=42)
    modell.fit(X)
    # score_samples: niedriger = anomaler -> negieren, damit hoeher = anomaler
    scores = -modell.score_samples(X)
    return {row["obj_id"]: float(s) for row, s in zip(rows, scores)}
