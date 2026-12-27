"""Serverseitiger Katalogabgleich per TAP-Upload (fuer SIMBAD vorbereitet).

SIMBAD-TAP unterstuetzt das Hochladen eigener Tabellen und ADQL-Joins
(dokumentiert im CDS-Angebot). Damit laesst sich der Abgleich vieler
Kandidaten in EINER Anfrage erledigen, statt jeden Kandidaten einzeln
abzufragen.

WICHTIG: Der SIMBAD-Hauptserver (CDS) ist seit Dezember 2026 wegen eines
Sicherheitsvorfalls offline. Dieser Codepfad ist daher vorbereitet, aber
nicht live testbar; er wird automatisch aktiviert, sobald ein SIMBAD-
Mirror wieder erreichbar ist. Schlaegt der Upload fehl (z. B. weil ein
Mirror keine Uploads erlaubt), faellt der Aufrufer auf die klassische
Einzelabfrage zurueck.

NED-TAP erlaubt laut Live-Test keine Uploads ("Uploads are not allowed by
this service") - fuer NED bleibt der lokale Abgleich.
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

import astropy.units as u
from astropy.table import Table
import pyvo

from .config import SpicaConfig

# ADQL-Join: eigene Tabelle TAP_UPLOAD.kandidaten gegen SIMBAD basic.
# Der Join ueber eine CIRCLE pro Zeile ist in ADQL nicht direkt moeglich,
# daher nutzen wir den SIMBAD-eigenen Ortsindex ueber einen JOIN auf
# die Himmelsregion (cone um jede Kandidatenposition via CROSSJOIN+CONTAINS).
UPLOAD_QUERY = """
SELECT k.recno AS recno, b.main_id AS main_id,
       DISTANCE(POINT('ICRS', k.ra, k.dec), POINT('ICRS', b.ra, b.dec)) AS dist_deg
FROM TAP_UPLOAD.kandidaten AS k
JOIN basic AS b
  ON CONTAINS(POINT('ICRS', b.ra, b.dec),
              CIRCLE('ICRS', k.ra, k.dec, {radius_deg})) = 1
"""


class TapAbgleich:
    """Upload-basierter Abgleich gegen einen TAP-Dienst (z. B. SIMBAD)."""

    def __init__(self, config: SpicaConfig, tap_url: str):
        self.config = config
        self.tap = pyvo.dal.TAPService(tap_url)

    def matched_recno(self, ra_werte, dec_werte,
                      match_radius_arcsec: float) -> set[int]:
        """Liefert die recno-Werte der Kandidaten mit SIMBAD-Treffer.

        Wirft eine Exception, wenn der Dienst keine Uploads erlaubt oder
        nicht erreichbar ist - der Aufrufer faellt dann zurueck.
        """
        radius_deg = match_radius_arcsec / 3600.0
        tabelle = Table({
            "recno": list(range(len(ra_werte))),
            "ra": list(ra_werte),
            "dec": list(dec_werte),
        })
        query = UPLOAD_QUERY.format(radius_deg=f"{radius_deg:.8f}")
        ergebnis = self.tap.run_sync(
            query, uploads={"kandidaten": tabelle},
            timeout=self.config.http_timeout_sekunden)
        res = ergebnis.to_table()
        if res is None or len(res) == 0:
            return set()
        return {int(r) for r in res["recno"]}
