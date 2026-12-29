"""SkyBoT-Client (IMCCE): bekannte Solar-System-Objekte an einer Position.

Pan-STARRS mittelt Einzelbelichtungen verschiedener Nächte - bewegte
Objekte (Asteroiden, Kometen) erscheinen dabei als scheinbar stationäre
Quellen, die in keinem Stern- oder Galaxienkatalog stehen. Der Abgleich
gegen SkyBoT zu den PS1-Beobachtungsepochen filtert diese heraus.

SkyBoT rechnet die Ephemeriden serverseitig fuer den angegeben
Beobachterstandort (MPC-Code; F51 = Pan-STARRS1, Haleakala) und Epoche.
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

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astropy.time import Time
from astroquery.imcce import Skybot
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import SpicaConfig
from .common import spalte_als_floats

log = logging.getLogger("spica")


def zeit_aus_obstime(wert: float) -> Time:
    """PS1-Detection-obsTime -> Time.

    Die Detection-Tabelle liefert je nach Release MJD (~55000) oder
    JD (~2455000); anhand der Groessenordnung unterschieden."""
    return Time(float(wert), format="jd" if float(wert) > 2_000_000 else "mjd")


class SkybotKatalog:
    host = "ssp.imcce.fr"  # fuer pro-Host-Rate-Limiting

    def __init__(self, config: SpicaConfig):
        self.config = config

    def _retry_deco(self):
        cfg = self.config
        return retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )

    def abfrage(self, coord: SkyCoord, epoch: Time,
                radius_arcsec: float) -> tuple[Table | None, bool]:
        """Kegelsuche in SkyBoT zu einer Epoche.

        Liefert (tabelle, ok). ok=False bedeutet: Dienst nicht erreichbar
        oder Fehler - die Nachpruefung sollte dann abbrechen statt still
        "keine Treffer" zu melden.
        """
        cfg = self.config

        @self._retry_deco()
        def _query():
            return Skybot.cone_search(
                coord, radius_arcsec * u.arcsec,
                epoch=epoch,
                location=cfg.skybot_beobachter_code)

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("SkyBoT-Abfrage fehlgeschlagen: %s", str(e)[:120])
            return None, False
        return tabelle, True

    @staticmethod
    def treffer_namen(tabelle: Table | None,
                      match_radius_arcsec: float) -> list[str]:
        """Namen der SkyBoT-Objekte innerhalb des Match-Radius.

        SkyBoT liefert `centerdist` (Abstand zum Kegelzentrum in
        Bogensekunden) mit; danach wird clientseitig gefiltert.
        """
        if tabelle is None or len(tabelle) == 0:
            return []
        if "centerdist" not in tabelle.colnames:
            return []
        dist = spalte_als_floats(tabelle["centerdist"])
        maske = np.isfinite(dist) & (dist <= match_radius_arcsec)
        namen = []
        for i in np.where(maske)[0]:
            # Number/Name koennen maskiert sein (z. B. '--' bei unnummerierten
            # Objekten) - maskierte Werte ueberspringen
            roh_nummer = tabelle["Number"][i] if "Number" in tabelle.colnames else ""
            roh_name = tabelle["Name"][i] if "Name" in tabelle.colnames else "?"
            number = "" if np.ma.is_masked(roh_nummer) else str(roh_nummer)
            name = "" if np.ma.is_masked(roh_name) else str(roh_name)
            label = f"{number} {name}".strip()
            if label and label not in namen:
                namen.append(label)
        return namen