"""Validierung der Pipeline gegen den annotierten Referenzdatensatz.

Der Referenzdatensatz ("Gold-Standard") besteht aus den menschlich
bewerteten Kandidaten der Datenbank (Review-Workflow, siehe review.py):
- positiv  : mensch_status = 'interessant'
- negativ  : mensch_status = 'verworfen'
- 'offen'  : nicht annotiert, fliesst nicht in die Validierung ein

Die Validierung bewertet jeden Referenz-Kandidaten mit dem Evidenz-Score
(evidenz.py) und vergleicht die Vorhersage mit dem menschlichen Urteil:
- Konfusionsmatrix bei einer Score-Schwelle (config.validierung_score_schwelle)
- Sensitivitaet (Recall), Spezifitaet, Precision, F1
- ROC-AUC ueber alle Schwellen (rangbasiert, Mann-Whitney-U)

Wichtig: Die menschlich verworfenen Kandidaten sind ueberwiegend Artefakte
und bekannte Objekte - die Metriken messen also, wie gut der Score
"interessante" von "verwerfbaren" Kandidaten trennt, nicht die absolute
Entdeckungswahrscheinlichkeit neuer Objekte. Fuer letztere waeren externe
Labels (z. B. bekannte Variable aus Gaia/ASAS-SN) noetig; der CSV-Export
(referenz_csv) liefert dafuer die Grundlage.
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

import csv
from pathlib import Path

import numpy as np

from .evidenz import annotiere

STATUS_POSITIV = "interessant"
STATUS_NEGATIV = "verworfen"


def referenzdatensatz(db) -> list:
    """Alle menschlich annotierten Kandidaten (positiv und negativ)."""
    cur = db.conn.execute(
        """SELECT * FROM kandidaten
           WHERE mensch_status IN (?, ?)
           ORDER BY id""",
        (STATUS_POSITIV, STATUS_NEGATIV))
    return cur.fetchall()


def bewertungs_paare(rows, config) -> list[tuple[float, bool]]:
    """(Evidenz-Score, ist_positiv) je Referenzobjekt.

    Zeilen ohne gueltigen Review-Status werden uebersprungen.
    """
    paare: list[tuple[float, bool]] = []
    for row in annotiere(rows, config):
        status = row.get("mensch_status")
        if status == STATUS_POSITIV:
            paare.append((float(row["evidenz_score"]), True))
        elif status == STATUS_NEGATIV:
            paare.append((float(row["evidenz_score"]), False))
    return paare


def roc_auc(paare: list[tuple[float, bool]]) -> float:
    """ROC-AUC ueber alle Score-Schwellen (Mann-Whitney-U mit Tie-Korrektur).

    Nan, wenn keine positiven oder keine negativen Beispiele vorliegen.
    """
    posit = [s for s, pos in paare if pos]
    negativ = [s for s, pos in paare if not pos]
    n_pos, n_neg = len(posit), len(negativ)
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    alle = sorted([(s, 1) for s in posit] + [(s, 0) for s in negativ],
                  key=lambda t: t[0])
    # Mittlere Raenge bei Bindungen (Ties)
    rang_summe_pos = 0.0
    i = 0
    while i < len(alle):
        j = i
        while j + 1 < len(alle) and alle[j + 1][0] == alle[i][0]:
            j += 1
        mittel_rang = (i + j) / 2.0 + 1.0  # 1-basiert
        rang_summe_pos += mittel_rang * sum(1 for k in range(i, j + 1)
                                           if alle[k][1] == 1)
        i = j + 1
    u = rang_summe_pos - n_pos * (n_pos + 1) / 2.0
    return u / (n_pos * n_neg)


def metriken(paare: list[tuple[float, bool]], schwelle: float) -> dict:
    """Konfusionsmatrix und Guetemaße bei einer Score-Schwelle."""
    tp = sum(1 for s, pos in paare if pos and s >= schwelle)
    fn = sum(1 for s, pos in paare if pos and s < schwelle)
    fp = sum(1 for s, pos in paare if not pos and s >= schwelle)
    tn = sum(1 for s, pos in paare if not pos and s < schwelle)

    def quotient(zaehler, nenner):
        return zaehler / nenner if nenner else float("nan")

    sens = quotient(tp, tp + fn)
    prec = quotient(tp, tp + fp)
    if np.isfinite(sens) and np.isfinite(prec) and (sens + prec) > 0:
        f1 = 2.0 * sens * prec / (sens + prec)
    else:
        f1 = float("nan")

    return {
        "schwelle": schwelle,
        "n_gesamt": len(paare),
        "n_positiv": tp + fn,
        "n_negativ": tn + fp,
        "tp": tp, "fn": fn, "fp": fp, "tn": tn,
        "sensitivitaet": sens,
        "spezifizitaet": quotient(tn, tn + fp),
        "precision": prec,
        "f1": f1,
        "roc_auc": roc_auc(paare),
    }


def validierung_bericht(db, config, schwelle: float | None = None) -> dict:
    """Vollstaendiger Validierungsbericht ueber die Datenbank."""
    if schwelle is None:
        schwelle = config.validierung_score_schwelle
    rows = referenzdatensatz(db)
    paare = bewertungs_paare(rows, config)
    ergebnis = metriken(paare, schwelle)
    ergebnis["hinweis"] = (
        "Metriken messen die Trennung 'interessant' vs. 'verworfen' im "
        "menschlichen Review, nicht die absolute Entdeckungsrate.")
    return ergebnis


def referenz_csv(rows, pfad, config) -> Path:
    """Exportiert den Referenzdatensatz mit Evidenz-Scores als CSV.

    Grundlage fuer externe Labels (z. B. Abgleich mit bekannten Variablen-
    katalogen) und fuer die Dokumentation der Validierung.
    """
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    annotiert = annotiere(rows, config)
    spalten = ["obj_id", "ra", "dec", "mag_r", "grund", "mensch_status",
               "evidenz_score", "evidenz_version", "evidenz_details",
               "farb_d", "farb_p", "farb_q", "var_p", "var_q"]
    with open(pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(spalten)
        for row in annotiert:
            writer.writerow([row.get(k) for k in spalten])
    return pfad
