"""Evidenz-Score: transparente, versionierte Bewertung eines Kandidaten.

Der Score komponiert die vorhandenen Pruef-Flags zu einer Zahl 0..100.
Wissenschaftliche Ansprueche:
- **Transparent:** Jede Komponente wird mit Punkten und Begruendung
  ausgegeben (`bewerte` liefert die Komponentenliste mit).
- **Versioniert:** Aenderungen an Gewichten/Logik erhoehen EVIDENZ_VERSION,
  damit Scores aus verschiedenen Software-Ständen vergleichbar bleiben.
- **Kein Black-Box:** Die Gewichte sind bewusst einfach und dokumentiert;
  der Score ist eine Priorisierungshilfe, kein Entdeckungsbeweis.

Positive Komponenten (Auffaelligkeit), negative (bekannte Erklaerung /
Artefakt-Hinweis). Das menschliche Review-Urteil fliesst bewusst NICHT
ein - Maschine und Mensch bleiben getrennt.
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

from .config import SpicaConfig
from .signifikanz import farb_signifikanz

EVIDENZ_VERSION = "1.2"

# Katalogluecken: Fehlen in einem Katalog mit Vollstaendigkeitsgrenze,
# nachdem das Objekt heller als deren Grenze ist (sonst zaehlt es nicht).
GEWICHT_LUECKE = {"gaia": 25.0, "simbad": 15.0, "ned": 15.0}
GEWICHT_FARBE_MAX = 15.0       # skaliert mit Mahalanobis-Distanz (5/Sigma)
GEWICHT_FARBE_FALLBACK = 8.0   # wenn Farben nicht berechenbar
GEWICHT_KONFLIKT = 20.0        # Gaia "Stern" vs. PS1 "ausgedehnt"
GEWICHT_ERWEITERT = 10.0       # PS1-Morphologie: ausgedehnt
GEWICHT_VARIABEL = 10.0
GEWICHT_VARIABEL_SIGNIFIKANT = 5.0  # zusaetzlich bei chi2_red > 3
GEWICHT_ARTEFAKT_NACHBAR = -15.0    # heller Nachbarstern (Spikes/Ghosts)
GEWICHT_MULTIFILTER = -10.0         # weniger PS1-Filter als gefordert
GEWICHT_TNS = -30.0                  # bekannter Transient im TNS
GEWICHT_ALERTS = -20.0               # Aktivitaet in ZTF-Alert-Streams


def _get(row, schluessel, default=None):
    """Toleranter Zugriff auf sqlite3.Row und dict."""
    try:
        if schluessel in row.keys():
            wert = row[schluessel]
            return default if wert is None else wert
    except (AttributeError, KeyError, IndexError):
        pass
    return default


def bewerte(row, config: SpicaConfig | None = None) -> tuple[float, list[dict]]:
    """Bewertet einen Kandidaten.

    Liefert (score 0..100, komponenten). Jede Komponente ist ein Dict mit
    name, punkte und begruendung - so ist jeder Score-Wert nachvollziehbar.
    """
    if config is None:
        config = SpicaConfig()
    grund = _get(row, "grund", "") or ""
    punkte = 0.0
    komponenten: list[dict] = []

    def add(name, wert, begruendung):
        nonlocal punkte
        punkte += wert
        komponenten.append({"name": name, "punkte": wert,
                            "begruendung": begruendung})

    # Katalogluecken (nur wenn als Grund vermerkt, d.h. hell genug)
    for katalog, gewicht in GEWICHT_LUECKE.items():
        if f"luecke:{katalog}" in grund:
            add(f"luecke:{katalog}", gewicht,
                f"heller als {katalog}-Vollstaendigkeitsgrenze, dort nicht gelistet")

    # Farb-Auffaelligkeit, skaliert mit der Mahalanobis-Distanz zum Lokkus.
    # Bevorzugt wird die beim Scan gespeicherte Distanz (farb_d, gegen den
    # datengeschaetzten Kachel-Lokkus); sonst wird gegen den Config-Lokkus
    # gerechnet. Liegt ein FDR-q-Wert vor (farb_q) und ist die Auffaelligkeit
    # nach der Multiple-Testing-Korrektur nicht mehr signifikant
    # (q >= config.fdr_alpha), werden keine Punkte vergeben.
    if "farbe_auffaellig" in grund:
        d = _get(row, "farb_d", float("nan"))
        if not (d is not None and np.isfinite(d)):
            d, _p = farb_signifikanz(_get(row, "farb_gr", float("nan")),
                                     _get(row, "farb_ri", float("nan")), config)
        q = _get(row, "farb_q", float("nan"))
        q_vorhanden = q is not None and np.isfinite(q)
        if np.isfinite(d):
            if (config.fdr_aktiv and q_vorhanden and q >= config.fdr_alpha):
                add("farbe", 0.0,
                    f"{d:.1f} Sigma ausserhalb des Lokkus, nach FDR-Korrektur "
                    f"nicht signifikant (q={q:.3g} >= {config.fdr_alpha:g})")
            else:
                wert = min(GEWICHT_FARBE_MAX, 5.0 * d)
                zusatz = f" (FDR-q={q:.3g})" if q_vorhanden else ""
                add("farbe", wert,
                    f"{d:.1f} Sigma ausserhalb des stellaren Lokkus{zusatz}")
        else:
            add("farbe", GEWICHT_FARBE_FALLBACK,
                "ausserhalb des Farbfensters (Distanz nicht berechenbar)")

    if "konflikt:gaia_stern" in grund:
        add("konflikt:gaia_stern", GEWICHT_KONFLIKT,
            "Gaia klassifiziert als Stern, PS1-Morphologie als ausgedehnt")

    if _get(row, "erweitert", 0):
        add("erweitert", GEWICHT_ERWEITERT,
            "PS1-Morphologie: PSF- minus Kron-Magnitude ueber Schwelle")

    if _get(row, "variabel", 0):
        add("variabel", GEWICHT_VARIABEL,
            f"Helligkeitsstreuung ueber PS1-Epochen (std={_get(row, 'var_std')})")
        chi2 = _get(row, "var_chi2")
        if chi2 is not None and np.isfinite(chi2) and chi2 > 3.0:
            q = _get(row, "var_q", float("nan"))
            if (config.fdr_aktiv and q is not None and np.isfinite(q)
                    and q >= config.fdr_alpha):
                add("variabel_signifikant", 0.0,
                    f"chi2_red={chi2:.1f}, nach FDR-Korrektur nicht "
                    f"signifikant (q={q:.3g} >= {config.fdr_alpha:g})")
            else:
                add("variabel_signifikant", GEWICHT_VARIABEL_SIGNIFIKANT,
                    f"Variabilitaet hochsignifikant (chi2_red={chi2:.1f})")

    # Abzuege: bekannte Erklaerungen / Artefakt-Hinweise
    if "artefakt:heller_nachbar" in grund:
        add("artefakt:heller_nachbar", GEWICHT_ARTEFAKT_NACHBAR,
            "sehr heller Nachbarstern im Umkreis (Spikes/Ghosts moeglich)")
    if "multifilter:" in grund:
        add("multifilter", GEWICHT_MULTIFILTER,
            "in weniger PS1-Filtern nachgewiesen als gefordert")
    if _get(row, "tns_name", ""):
        add("tns", GEWICHT_TNS,
            f"im Transient Name Server gelistet: {_get(row, 'tns_name')}")
    if _get(row, "alerts_aktiv", 0):
        add("alerts", GEWICHT_ALERTS, "Aktivitaet in ZTF-Alert-Streams")

    score = min(100.0, max(0.0, punkte))
    return round(score, 1), komponenten


def annotiere(rows, config: SpicaConfig | None = None) -> list[dict]:
    """Dict-Kopien der Zeilen, ergaenzt um evidenz_score/-version/-details.

    Fuer den Export: die zusaetzlichen Spalten werden so unabhaengig vom
    Aufrufpfad (GUI, CLI-Report, Export pro Kachel) konsistent befuellt.
    """
    if config is None:
        config = SpicaConfig()
    annotiert = []
    for row in rows:
        if hasattr(row, "keys"):
            daten = {k: row[k] for k in row.keys()}
        else:
            daten = dict(row)
        score, komponenten = bewerte(daten, config)
        daten["evidenz_score"] = score
        daten["evidenz_version"] = EVIDENZ_VERSION
        daten["evidenz_details"] = "; ".join(
            f"{k['name']} {k['punkte']:+.0f}" for k in komponenten)
        annotiert.append(daten)
    return annotiert
