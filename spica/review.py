"""Review-Protokoll: Checkliste, Zweitpruefung und Inter-Rater-Reliabilitaet.

Werkzeuge fuer eine strukturierte, messbare menschliche Kandidatenpruefung:
- CHECKLISTE: standardisierte Pruefpunkte (Artefakte + astrophysikalisch)
- cohens_kappa: Uebereinstimmung zwischen Erst- und Zweitpruefung
  (Cohen 1960) ueber die Review-Status
- checkliste_parsen: fehlertolerantes Lesen der gespeicherten Checkliste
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

import json

# Standardisierte Pruef-Checkliste (Artefakt-Ausschluss + astrophysikalische
# Pruefung). Die IDs werden in der DB gespeichert (JSON-Liste).
CHECKLISTE: list[tuple[str, str]] = [
    ("artefakt_bleeding", "Bleeding/Ghosts um helle Sterne ausgeschlossen"),
    ("artefakt_multiepoch", "In mehreren Epochen/Filtern nachgewiesen"),
    ("artefakt_rand", "Nicht am Kachel-/Bildrand"),
    ("astro_farben", "Farben gegen stellaren Lokkus geprueft"),
    ("astro_literatur", "SIMBAD/NED-Literatur und Klassifikation geprueft"),
    ("astro_fremdsurvey", "Unabhaengige Surveys gegengeprueft"),
]

STATUS_WERTE = ("offen", "interessant", "verworfen")


def cohens_kappa(paare) -> float:
    """Cohen's Kappa ueber (Ersturteil, Zweiturteil)-Paare.

    kappa = (po - pe) / (1 - pe) mit po = beobachtete Uebereinstimmung,
    pe = zufaellig erwartete Uebereinstimmung aus den Randverteilungen.
    Liefert nan bei keinen Paaren oder wenn pe == 1 (alle Urteile in
    einer Kategorie -> Kappa nicht definiert).
    """
    paare = [(a, b) for a, b in paare if a and b]
    n = len(paare)
    if n == 0:
        return float("nan")
    kategorien = sorted({a for a, _ in paare} | {b for _, b in paare})
    po = sum(1 for a, b in paare if a == b) / n
    pe = 0.0
    for k in kategorien:
        pa = sum(1 for a, _ in paare if a == k) / n
        pb = sum(1 for _, b in paare if b == k) / n
        pe += pa * pb
    if pe >= 1.0:
        return float("nan")
    return (po - pe) / (1.0 - pe)


def checkliste_parsen(json_text) -> set[str]:
    """Liest die gespeicherte Checklisten-JSON fehlertolerant als Set."""
    if not json_text:
        return set()
    try:
        daten = json.loads(json_text)
    except (ValueError, TypeError):
        return set()
    if isinstance(daten, list):
        return {str(x) for x in daten}
    return set()
