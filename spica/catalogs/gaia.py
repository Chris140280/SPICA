"""Gaia-DR3-Client (ESA-Archiv via astroquery.gaia, Kegelsuche).

Neben den Positionen werden die DSC-Klassifikatoren ausgelesen
(classprob_dsc_combmod_star/galaxy/quasar), um Klassifikationskonflikte
zu erkennen: Gaia sagt "Stern", PS1-Morphologie sagt "ausgedehnt".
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
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astroquery.gaia import Gaia
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

from ..config import SpicaConfig
from .common import spalte_als_floats, skycoord_aus_spalten

KLASSIFIKATIONS_SPALTEN = {
    "stern": "classprob_dsc_combmod_star",
    "galaxie": "classprob_dsc_combmod_galaxy",
    "quasar": "classprob_dsc_combmod_quasar",
}


log = logging.getLogger("spica")


class GaiaKatalog:
    def __init__(self, config: SpicaConfig):
        self.config = config
        # astroquery-Standard ist ROW_LIMIT=50 - viel zu klein fuer Himmelsfelder
        Gaia.ROW_LIMIT = config.gaia_row_limit

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool, bool]:
        """Liefert (Tabelle, ok, abgeschnitten).

        abgeschnitten=True bedeutet: ROW_LIMIT erreicht, Ergebnis moeglicherweise
        unvollstaendig (dann lieber keine Kandidaten aus dieser Kachel speichern).
        """
        cfg = self.config

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            job = Gaia.cone_search_async(coord, radius=radius)
            return job.get_results()

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("Gaia-Abfrage fehlgeschlagen: %s", e)
            return None, False, False

        if tabelle is None or len(tabelle) == 0:
            return None, True, False

        abgeschnitten = len(tabelle) >= cfg.gaia_row_limit
        return tabelle, True, abgeschnitten

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")

    @staticmethod
    def klassifikation(tabelle: Table, klasse: str) -> np.ndarray:
        """Wahrscheinlichkeits-Array fuer eine DSC-Klasse ('stern', 'galaxie',
        'quasar'); NaN wenn die Spalte fehlt."""
        spalte = KLASSIFIKATIONS_SPALTEN[klasse]
        if spalte not in tabelle.colnames:
            return np.full(len(tabelle), np.nan)
        return spalte_als_floats(tabelle[spalte])
