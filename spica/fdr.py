"""Multiple-Testing-Korrektur (FDR) fuer die Signifikanztests.

Die einzelnen p-Werte (Farb-Signifikanz gegen den stellaren Lokkus,
Chi²-Variabilitaet) sind Einzel-test-p-Werte. Bei hunderten bis tausenden
geprueften Objekten wuerden ohne Korrektur einige "signifikante" Ergebnisse
rein zufaellig auftreten. Hier werden sie nach Benjamini & Hochberg (1995)
auf q-Werte korrigiert (False Discovery Rate).

Familien-Definition (dokumentiert, bewusst einfach):
- Farb-Familie:  alle aktiven (nicht verworfenen) Kandidaten in der
  Datenbank mit endlichem farb_p.
- Variabilitaets-Familie: alle aktiven Kandidaten mit endlichem var_p.
Die q-Werte werden in die Spalten farb_q bzw. var_q geschrieben und vom
Evidenz-Score (evidenz.py) ausgewertet: q >= config.fdr_alpha gilt nach der
Korrektur als nicht mehr signifikant.

Referenzen:
  Benjamini, Y. & Hochberg, Y. 1995, JRSS B 57, 289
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

log = logging.getLogger("spica")


def benjamini_hochberg(p_werte) -> np.ndarray:
    """Q-Werte (FDR-korrigierte p-Werte) nach Benjamini & Hochberg 1995.

    NaN-Eintraege bleiben NaN und zaehlen nicht zur Familie der Tests.
    Die q-Werte sind monoton in den p-Werten und auf [0, 1] begrenzt.
    """
    p = np.asarray(p_werte, dtype=float)
    q = np.full(p.shape, np.nan)
    gueltig = np.isfinite(p)
    if not gueltig.any():
        return q
    pv = np.clip(p[gueltig], 0.0, 1.0)
    n = len(pv)
    ordnung = np.argsort(pv, kind="stable")
    sortiert = pv[ordnung]
    # q_(i) = min_{j >= i} (n / j * p_(j))  (von hinten kumuliertes Minimum)
    rang = np.arange(1, n + 1, dtype=float)
    roh = n / rang * sortiert
    kumm = np.minimum.accumulate(roh[::-1])[::-1]
    kumm = np.clip(kumm, 0.0, 1.0)
    ergebnis = np.empty(n, dtype=float)
    ergebnis[ordnung] = kumm
    q[gueltig] = ergebnis
    return q


def q_werte_aktualisieren(db, config) -> dict:
    """Berechnet die FDR-q-Werte ueber alle aktiven Kandidaten neu und
    schreibt farb_q/var_q in die Datenbank zurueck.

    Wird nach einem Scan-Lauf und auf Abruf (CLI `fdr`) aufgerufen.
    Liefert eine Statistik: {"aktiv", "farb_n", "farb_signifikant",
    "var_n", "var_signifikant"}. Bei config.fdr_aktiv = False geschieht
    nichts ("aktiv" = False).
    """
    stats = {"aktiv": False, "farb_n": 0, "farb_signifikant": 0,
             "var_n": 0, "var_signifikant": 0}
    if not config.fdr_aktiv:
        return stats
    stats["aktiv"] = True
    alpha = config.fdr_alpha

    rows = db.signifikanz_werte()
    if not rows:
        return stats

    # Farb-Familie
    farb = [(r["id"], r["farb_p"]) for r in rows
            if r["farb_p"] is not None and np.isfinite(r["farb_p"])]
    if farb:
        q = benjamini_hochberg([p for _, p in farb])
        db.q_werte_setzen_batch(
            [(rid, float(qi)) for (rid, _), qi in zip(farb, q)], "farb_q")
        stats["farb_n"] = len(farb)
        stats["farb_signifikant"] = int(
            sum(1 for qi in q if np.isfinite(qi) and qi < alpha))

    # Variabilitaets-Familie
    var = [(r["id"], r["var_p"]) for r in rows
           if r["var_p"] is not None and np.isfinite(r["var_p"])]
    if var:
        q = benjamini_hochberg([p for _, p in var])
        db.q_werte_setzen_batch(
            [(rid, float(qi)) for (rid, _), qi in zip(var, q)], "var_q")
        stats["var_n"] = len(var)
        stats["var_signifikant"] = int(
            sum(1 for qi in q if np.isfinite(qi) and qi < alpha))

    log.info("FDR-Korrektur: %d Farb-p-Werte (%d signifikant bei alpha=%.3g), "
             "%d Variabilitaets-p-Werte (%d signifikant).",
             stats["farb_n"], stats["farb_signifikant"], alpha,
             stats["var_n"], stats["var_signifikant"])
    return stats
