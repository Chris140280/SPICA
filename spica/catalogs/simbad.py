"""SIMBAD-Client mit Mirror-Failover und Verfügbarkeits-Cache.

Hintergrund: Der SIMBAD-Hauptserver (CDS Straßburg) ist seit Dezember 2026
wegen eines Sicherheitsvorfalls offline (HTTP 404 auf allen TAP-Endpunkten).
Die Mirrors (Harvard, IDIA) sind teilweise überlastet. Dieser Client
- prueft der Reihe nach alle konfigurierten Server (capabilities-Endpunkt),
- merkt sich den funktionierenden Server,
- und pausiert nach einem Totalausfall, statt bei jeder Kachel erneut
  Timeouts abzuwarten.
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

import time
import requests
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astroquery.simbad import Simbad
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

from ..config import SpicaConfig
from .common import skycoord_aus_spalten


log = logging.getLogger("spica")


class SimbadKatalog:
    def __init__(self, config: SpicaConfig):
        self.config = config
        self.aktiver_server: str | None = None
        self._client: Simbad | None = None
        self._naechster_versuch: float = 0.0  # UNIX-Zeit; bis dahin nicht erneut pruefen

    @property
    def host(self) -> str:
        """Aktiver SIMBAD-Mirror (fuer pro-Host-Rate-Limiting)."""
        return self.aktiver_server or self.config.simbad_server[0]

    # --- Verfuegbarkeit ---------------------------------------------------

    def _server_antwortet(self, server: str) -> bool:
        url = f"https://{server}/simbad/sim-tap/capabilities"
        try:
            r = requests.get(url, timeout=self.config.simbad_probe_timeout_sekunden)
            return r.status_code == 200
        except requests.RequestException:
            return False

    def _finde_server(self) -> str | None:
        for server in self.config.simbad_server:
            if self._server_antwortet(server):
                return server
        return None

    def verfuegbar(self) -> bool:
        """True, wenn ein SIMBAD-Server erreichbar ist (mit Cache)."""
        if self.aktiver_server is not None:
            return True
        if time.time() < self._naechster_versuch:
            return False
        server = self._finde_server()
        if server is None:
            self._naechster_versuch = time.time() + self.config.simbad_wiederholung_sekunden
            return False
        self.aktiver_server = server
        self._client = Simbad(simbad_server=server)
        return True

    # --- Abfrage ----------------------------------------------------------

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Liefert (Tabelle, ok). ok=False bedeutet: SIMBAD war nicht erreichbar."""
        if not self.verfuegbar():
            return None, False

        cfg = self.config

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden, max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            return self._client.query_region(coord, radius=radius)

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("SIMBAD-Abfrage fehlgeschlagen: %s", e)
            # Server zwischendurch ausgefallen -> als nicht verfuegbar markieren
            self.aktiver_server = None
            self._client = None
            self._naechster_versuch = time.time() + self.config.simbad_wiederholung_sekunden
            return None, False

        if tabelle is None or len(tabelle) == 0:
            return None, True
        return tabelle, True

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        """Tolerant gegen altes (RA/DEC) und neues Schema (ra/dec).

        Die Hilfsfunktion konvertiert Einheiten automatisch nach Grad
        (auch hourangle aus dem alten Schema).
        """
        if "ra" in tabelle.colnames and "dec" in tabelle.colnames:
            return skycoord_aus_spalten(tabelle, "ra", "dec")
        return skycoord_aus_spalten(tabelle, "RA", "DEC")
