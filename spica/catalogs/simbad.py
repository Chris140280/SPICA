"""SIMBAD-Client mit Mirror-Failover und Verfuegbarkeits-Cache.

Hintergrund: Der SIMBAD-Hauptserver (CDS Strassburg) ist seit Dezember 2026
wegen eines Sicherheitsvorfalls offline (HTTP 404 auf allen TAP-Endpunkten).
Die Mirrors sind teilweise ueberlastet (simbad.harvard.edu beantwortet volle
Abfragen derzeit mit "TAP service too busy", waehrend simbad.cfa.harvard.edu
denselben Abfragen bedient). Dieser Client
- registriert konfigurierte Mirror bei astroquery (dessen Server-Liste
  fest validiert wird),
- prueft der Reihe nach alle konfigurierten Server (capabilities-Endpunkt),
- merkt sich den funktionierenden Server,
- wechselt bei Abfragefehlern sofort auf den naechsten Mirror, statt
  SIMBAD nach einem Einzelfehler fuer 30 min komplett zu pausieren,
- und pausiert erst nach einem Totalausfall aller Mirror.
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
from astroquery.simbad import Simbad, conf as simbad_conf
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
        self._gestoert: set[str] = set()  # in dieser Instanz ausgefallene Mirror

    @property
    def host(self) -> str:
        """Aktiver SIMBAD-Mirror (fuer pro-Host-Rate-Limiting)."""
        return self.aktiver_server or self.config.simbad_server[0]

    # --- Verfuegbarkeit ---------------------------------------------------

    @staticmethod
    def _registriere_bei_astroquery(server: str):
        """Tragt einen Mirror in astroquerys feste Server-Liste ein.

        astroquery validiert `simbad_server` gegen `conf.servers_list` und
        wirft sonst einen ValueError. Zusaetzliche Mirror (z. B.
        simbad.cfa.harvard.edu) werden deshalb zur Laufzeit nachgetragen.
        """
        if server not in simbad_conf.servers_list:
            simbad_conf.servers_list.append(server)

    def _server_antwortet(self, server: str) -> bool:
        url = f"https://{server}/simbad/sim-tap/capabilities"
        try:
            r = requests.get(url, timeout=self.config.simbad_probe_timeout_sekunden)
            return r.status_code == 200
        except requests.RequestException:
            return False

    def _finde_server(self) -> str | None:
        """Erster erreichbarer Mirror, der nicht als gestoert markiert ist."""
        for server in self.config.simbad_server:
            if server in self._gestoert:
                continue
            if self._server_antwortet(server):
                return server
        return None

    def _aktivieren(self, server: str):
        self._registriere_bei_astroquery(server)
        self.aktiver_server = server
        self._client = Simbad(simbad_server=server)

    def verfuegbar(self) -> bool:
        """True, wenn ein SIMBAD-Server erreichbar ist (mit Cache)."""
        if self.aktiver_server is not None:
            return True
        jetzt = time.time()
        if jetzt < self._naechster_versuch:
            return False
        if self._naechster_versuch > 0:
            # Pause nach Totalausfall ist abgelaufen: Markierungen
            # zuruecksetzen, damit alle Mirror erneut geprueft werden.
            self._gestoert.clear()
            self._naechster_versuch = 0.0
        server = self._finde_server()
        if server is None:
            self._naechster_versuch = jetzt + self.config.simbad_wiederholung_sekunden
            return False
        self._aktivieren(server)
        return True

    def _als_gestoert_markieren(self, server: str):
        """Markiert einen Mirror als ausgefallen (fuer diese Instanz)."""
        self._gestoert.add(server)
        if self.aktiver_server == server:
            self.aktiver_server = None
            self._client = None

    # --- Abfrage ----------------------------------------------------------

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Liefert (Tabelle, ok). ok=False bedeutet: kein Mirror erreichbar.

        Schlaegt die Abfrage auf einem Mirror fehl (z. B. "TAP service too
        busy" oder Timeout), wird dieser als gestoert markieren und sofort
        der naechste konfigurierte Mirror versucht. Erst wenn alle Mirror
        erschöpft sind, pausiert der Client
        (simbad_wiederholung_sekunden).
        """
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

        while True:
            server = self.aktiver_server
            try:
                tabelle = _query()
            except Exception as e:
                log.warning("SIMBAD-Abfrage auf %s fehlgeschlagen: %s",
                            server, str(e)[:120])
                self._als_gestoert_markieren(server)
                if not self.verfuegbar():
                    log.warning("SIMBAD: alle Mirror erschöpft, pausiere.")
                    return None, False
                log.info("SIMBAD-Failover auf %s", self.aktiver_server)
                continue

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
