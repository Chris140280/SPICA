"""NED-Client ueber den TAP-Dienst (ADQL) der NASA/IPAC Extragalactic Database.

Die klassische CGI-Schnittstelle (astroquery.ipac.ned.Ned.query_region)
bricht bei grossen Suchradien mit Timeout ab. Der TAP-Endpunkt
(NEDTAP.objdir) liefert dieselben Positionen zuverlaessig.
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

import pyvo
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

from ..config import SpicaConfig
from .common import skycoord_aus_spalten

NED_TAP_URL = "https://ned.ipac.caltech.edu/tap"


log = logging.getLogger("spica")


class NedKatalog:
    host = "ned.ipac.caltech.edu"  # fuer pro-Host-Rate-Limiting

    def __init__(self, config: SpicaConfig):
        self.config = config
        self.tap = pyvo.dal.TAPService(NED_TAP_URL)

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Liefert (Tabelle, ok). ok=False bedeutet: NED nicht erreichbar/Fehler."""
        cfg = self.config
        radius_deg = u.Quantity(radius).to_value(u.deg)

        adql = (
            "SELECT prefname, ra, dec FROM NEDTAP.objdir "
            "WHERE CONTAINS(POINT('ICRS', ra, dec), "
            f"CIRCLE('ICRS', {coord.ra.deg:.6f}, {coord.dec.deg:.6f}, {radius_deg:.6f})) = 1"
        )

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden, max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            ergebnis = self.tap.run_sync(adql, timeout=cfg.http_timeout_sekunden)
            return ergebnis.to_table()

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("NED-Abfrage fehlgeschlagen: %s", e)
            return None, False

        if tabelle is None or len(tabelle) == 0:
            return None, True
        return tabelle, True

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")
