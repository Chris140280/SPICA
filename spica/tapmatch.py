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

import logging
import time

import astropy.units as u
from astropy.table import Table
import pyvo

from .config import SpicaConfig

log = logging.getLogger("spica")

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


# ADQL-Join: hochgeladene PS1-Positionen gegen gaiadr3.gaia_source.
# Die Ergebnis-Spalten sind bewusst wie bei der klassischen Kegelsuche
# benannt, damit die bestehenden Gaia-Helfer (skycoord, klassifikation,
# g_mag, Propagation) unveraendert darauf arbeiten koennen.
GAIA_UPLOAD_QUERY = """
SELECT k.recno AS recno,
       g.source_id AS source_id,
       g.ra AS ra, g.dec AS dec,
       g.pmra AS pmra, g.pmdec AS pmdec,
       g.ref_epoch AS ref_epoch,
       g.phot_g_mean_mag AS phot_g_mean_mag,
       g.classprob_dsc_combmod_star AS classprob_dsc_combmod_star,
       g.classprob_dsc_combmod_galaxy AS classprob_dsc_combmod_galaxy,
       g.classprob_dsc_combmod_quasar AS classprob_dsc_combmod_quasar
FROM TAP_UPLOAD.ps1 AS k
JOIN gaiadr3.gaia_source AS g
  ON CONTAINS(POINT('ICRS', g.ra, g.dec),
              CIRCLE('ICRS', k.ra, k.dec, {radius_deg})) = 1
"""


class GaiaTapUpload:
    """Gaia-Abgleich per TAP-Upload der PS1-Positionen.

    Statt die komplette Gaia-Tabelle einer Kachel herunterzuladen (ROW_LIMIT-
    Problem in sternreichen Feldern, grosse Datenmengen), werden nur die
    PS1-Positionen hochgeladen. Der Server liefert ausschliesslich die
    Gaia-Quellen in der Naehe der PS1-Objekte zurueck - mit allen Spalten,
    die der Crawler braucht (Position, Eigenbewegung, G-Mag, DSC-Klassifikatoren).

    Wirft eine Exception bei Fehlschlag - der Crawler faellt dann auf die
    klassische Kegelsuche zurueck (und deaktiviert den Upload nach mehreren
    Fehlschlagen fuer die Rest-Sitzung).
    """

    host = "gea.esac.esa.int"  # fuer pro-Host-Rate-Limiting

    def __init__(self, config: SpicaConfig):
        self.config = config
        self.tap = pyvo.dal.TAPService(config.gaia_tap_url)

    def suchradius_deg(self) -> float:
        """Upload-Radius in Grad: groesser als alle clientseitigen Match-
        Radien plus Reserve fuer die Eigenbewegungs-Propagation (Gaia-
        Epoche 2016.0 vs. PS1-Epoche)."""
        cfg = self.config
        radien = [cfg.match_radius_arcsec, cfg.konflikt_suchradius_arcsec]
        if cfg.heller_nachbar_aktiv:
            radien.append(cfg.heller_nachbar_radius_arcsec)
        reserve_arcsec = 10.0  # PM-Reserve (z. B. Barnard-stark: ~10 "/yr)
        return (max(radien) + reserve_arcsec) / 3600.0

    def abfrage(self, ra_werte, dec_werte) -> Table:
        """Liefert eine Gaia-Tabelle nur mit Quellen in der Naehe der
        uebergebenen PS1-Positionen. Wirft bei Fehlschlag eine Exception."""
        cfg = self.config
        tabelle = Table({
            "recno": list(range(len(ra_werte))),
            "ra": [float(r) for r in ra_werte],
            "dec": [float(d) for d in dec_werte],
        })
        query = GAIA_UPLOAD_QUERY.format(
            radius_deg=f"{self.suchradius_deg():.8f}")
        ergebnis = self._execute(query, {"ps1": tabelle})
        res = ergebnis.to_table()
        return res if res is not None else Table()

    def _execute(self, query: str, uploads: dict):
        """Sync zuerst, async als Fallback (Gaia-TAP ist schwankend)."""
        cfg = self.config
        try:
            return self.tap.run_sync(
                query, uploads=uploads, timeout=cfg.http_timeout_sekunden)
        except Exception as e:
            log.info("Gaia-TAP sync fehlgeschlagen (%s) - versuche async.",
                     str(e)[:100])

        job = self.tap.submit_job(query, uploads=uploads).run()
        deadline = time.monotonic() + cfg.http_timeout_sekunden
        while time.monotonic() < deadline:
            phase = str(job.phase).upper()
            if phase == "COMPLETED":
                return job.fetch_result()
            if phase in ("ERROR", "ABORTED"):
                raise RuntimeError(f"Gaia-TAP-Job ended with phase {phase}")
            time.sleep(2.0)
        raise TimeoutError("Gaia-TAP-Upload: Zeitlimit ueberschritten")
