"""Bonus-Kataloge ueber IRSA: AllWISE und 2MASS.

Beide Kataloge decken den gesamten Himmel im Infrarot ab. Ein Treffer verwirft
einen Kandidaten sofort (das Objekt ist irgendwo katalogisiert), aber ihr
Fehlen zaehlt nicht als Begruendung - die Band-Vergleichbarkeit mit den
optischen PS1-Magnituden ist zu unsicher.

IRSA ist langsam (~15 s pro kleiner Kegelsuche), daher generative
Time-outs und Retries.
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
from astroquery.ipac.irsa import Irsa
from tenacity import retry, stop_after_attempt, wait_exponential
import logging

from ..config import SpicaConfig
from .common import skycoord_aus_spalten


log = logging.getLogger("spica")


class IrsaKatalog:
    """Basis fuer IRSA-Kataloge (AllWISE, 2MASS)."""

    host = "irsa.ipac.caltech.edu"  # fuer pro-Host-Rate-Limiting

    katalog_name = ""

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
            # Achtung: Irsa.query_region akzeptiert KEIN timeout-Kwarg
            # (astroquery-Standard-Timeout gilt; Retries fangen Timeouts ab).
            return Irsa.query_region(
                coord, catalog=self.katalog_name, spatial="Cone",
                radius=u.Quantity(radius).to(u.deg))

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("IRSA-Abfrage (%s) fehlgeschlagen: %s", self.katalog_name, e)
            return None, False

        if tabelle is None or len(tabelle) == 0:
            return None, True
        return tabelle, True

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")


class AllWiseKatalog(IrsaKatalog):
    katalog_name = "allwise_p3as_psd"


class TwoMassKatalog(IrsaKatalog):
    katalog_name = "fp_psc"


class CatWiseKatalog(IrsaKatalog):
    """CatWISE2020: WISE-basierter IR-Katalog mit Eigenbewegungen.

    Deckt den gesamten Himmel ab und enthaelt schwächere Quellen als AllWISE.
    Tabellenname an IRSA-TAP verifiziert: catwise_2020 (Spalten ra/dec).
    """
    katalog_name = "catwise_2020"
