"""SDSS-Katalog (Sloan Digital Sky Survey) als Bonus-Referenz.

SDSS deckt nur einen Teil des Himmels ab (vorwiegend nordliche
Galaxiekappe). Ein Treffer verwirft Kandidaten; das Fehlen zaehlt nicht
als Begruendung (Footprint-Unsicherheit).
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
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astroquery.sdss import SDSS
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

from ..config import SpicaConfig
from .common import skycoord_aus_spalten


log = logging.getLogger("spica")


class SdssKatalog:
    def __init__(self, config: SpicaConfig):
        self.config = config

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Liefert (Tabelle, ok). ok=False bei Timeout/Fehler."""
        cfg = self.config

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            # SDSS.query_region limitiert radius auf 3 Bogenminuten (serverseitig).
            # Fuer grosse Kacheln daher den Rechteck-Modus (width/height) nutzen:
            # ein Quadrat der Kantenlaenge 2*radius umschliesst den Suchkreis.
            # (Nicht cos(dec)-korrigiert -> bei hoher Deklination ein Superset,
            # fuer einen Bonus-Katalog unkritisch.)
            return SDSS.query_region(
                coord, width=2 * u.Quantity(radius).to(u.deg),
                spectro=False, timeout=cfg.http_timeout_sekunden)

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("SDSS-Abfrage fehlgeschlagen: %s", e)
            return None, False

        if tabelle is None or len(tabelle) == 0:
            return None, True
        return tabelle, True

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")
