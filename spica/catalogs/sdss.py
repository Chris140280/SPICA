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
    host = "skyserver.sdss.org"  # fuer pro-Host-Rate-Limiting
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

    def spektrum_abfragen(self, coord: SkyCoord,
                          suchradius_arcsec: float = 3.0) -> tuple | None:
        """Laedt das SDSS-Spektrum next zur Position.

        Liefert (wellenlaenge, flux, modell) als numpy-Arrays oder None,
        wenn kein Spektrum verfuegbar ist.
        """
        cfg = self.config

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            # Erst photometrischen Treffer finden, dann Spektrum laden
            tab = SDSS.query_region(
                coord, radius=suchradius_arcsec * u.arcsec,
                spectro=True, timeout=cfg.http_timeout_sekunden)
            if tab is None or len(tab) == 0:
                return None
            # Nächstes Objekt mit Spektrum
            ref = SdssKatalog.skycoord(tab)
            idx, abstand, _ = coord.match_to_catalog_sky(ref)
            if abstand.to_value(u.arcsec) > suchradius_arcsec:
                return None
            row = tab[idx]
            spec = SDSS.get_spectra(matches=tab[idx:idx + 1],
                                    timeout=cfg.http_timeout_sekunden)
            if spec is None or len(spec) == 0:
                return None
            return spec[0]

        try:
            hdul = _query()
        except Exception as e:
            log.warning("SDSS-Spektrum-Abfrage fehlgeschlagen: %s", e)
            return None

        if hdul is None:
            return None

        try:
            import numpy as np
            data = hdul[1].data
            # SDSS-Spektrum: wellenlaenge = 10**(COEFF0 + COEFF1 * pixel)
            coeff0 = hdul[1].header.get("COEFF0", 0)
            coeff1 = hdul[1].header.get("COEFF1", 1)
            pixel = np.arange(len(data["flux"]))
            wellenlaenge = 10 ** (coeff0 + coeff1 * pixel)
            flux = np.array(data["flux"], dtype=float)
            modell = (np.array(data["model"], dtype=float)
                      if "model" in data.columns else None)
            hdul.close()
            return wellenlaenge, flux, modell
        except Exception as e:
            log.warning("SDSS-Spektrum-Parsing fehlgeschlagen: %s", e)
            return None
