"""Weitere Bonus-Kataloge via TAP: VLASS (Radio) und eROSITA (Roentgen).

VLASS (VLA Sky Survey): Radio-Katalog des Karl G. Jansky Very Large Array,
ueber den CIRADA-TAP-Dienst (Canadian Initiative for Radio Astronomy
Data Analysis) abgefragt.

eROSITA: Roentgen-Katalog des eROSITA-Instruments (SRG-Mission),
ueber den MPE-TAP-Dienst abgefragt.

Beide Kataloge sind Bonus-Kataloge: Ein Treffer verwirft den Kandidaten
sofort (bekannter Radio-/Roentgen-Gegenpart), ihr Fehlen zaehlt nicht
als Begruendung (Footprint-/Empfindlichkeits-Unsicherheit).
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
import pyvo
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import SpicaConfig
from .common import skycoord_aus_spalten

log = logging.getLogger("spica")

# TAP-Endpunkte
# VLASS: CIRADA (https://cirada.ca/tap) ist die kanonische Quelle, aus manchen
# Netzen aber nicht erreichbar (ConnectTimeout). Deshalb per Default aus
# (nutze_vlass=False). Keine verifizierte TAP-Alternative bekannt.
VLASS_TAP_URL = "https://cirada.ca/tap"

# eROSITA: Das MPE (erosita.mpe.mpg.de) ist aus manchen Netzen nicht erreichbar.
# HEASARC hostet den eROSITA-DE-DR1-Hauptkatalog als erass1main (verifiziert:
# erreichbat, Spalten ra/dec, Kegelsuche funktioniert). WICHTIG: eROSITA-DE DR1
# deckt nur die WESTLICHE galaktische Hemisphaere ab (180° < l < 360°); Treffer
# im Osten sind nicht zu erwarten. Als Bonus-Katalog unkritisch.
EROSITA_TAP_URL = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap"


class TapBonusKatalog:
    """Basis fuer TAP-basierte Bonus-Kataloge (VLASS, eROSITA)."""

    tap_url = ""
    tabelle = ""
    ra_spalte = "ra"
    dec_spalte = "dec"
    where_zusatz = ""  # z. B. "has_xp_spectra = 'TRUE'" (optional)

    def __init__(self, config: SpicaConfig):
        self.config = config
        self._tap = None

    @property
    def host(self) -> str:
        """Hostname der TAP-URL (fuer pro-Host-Rate-Limiting)."""
        from urllib.parse import urlparse
        return urlparse(self.tap_url).hostname or ""

    @property
    def tap(self):
        if self._tap is None:
            self._tap = pyvo.dal.TAPService(self.tap_url)
        return self._tap

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Liefert (Tabelle, ok). ok=False bei Timeout/Fehler."""
        cfg = self.config
        radius_deg = u.Quantity(radius).to_value(u.deg)

        adql = (
            f"SELECT * FROM {self.tabelle} "
            f"WHERE CONTAINS(POINT('ICRS', {self.ra_spalte}, {self.dec_spalte}), "
            f"CIRCLE('ICRS', {coord.ra.deg:.6f}, {coord.dec.deg:.6f}, {radius_deg:.6f})) = 1"
            + (f" AND {self.where_zusatz}" if self.where_zusatz else "")
        )

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _query():
            ergebnis = self.tap.run_sync(adql, timeout=cfg.http_timeout_sekunden)
            return ergebnis.to_table()

        try:
            tabelle = _query()
        except Exception as e:
            log.warning("%s-Abfrage fehlgeschlagen: %s", self.tabelle, e)
            return None, False

        if tabelle is None or len(tabelle) == 0:
            return None, True
        return tabelle, True

    def skycoord(self, tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, self.ra_spalte, self.dec_spalte)


class VlassKatalog(TapBonusKatalog):
    """VLASS (VLA Sky Survey) - Radio-Katalog via CIRADA TAP.

    HINWEIS: cirada.ca war zum Testzeitpunkt aus dem Zielnetz nicht
    erreichbar (ConnectTimeout). Daher nutze_vlass=False per Default.
    """
    tap_url = VLASS_TAP_URL
    tabelle = "vlass.vlass1q"
    ra_spalte = "ra"
    dec_spalte = "dec"


class ErositaKatalog(TapBonusKatalog):
    """eROSITA-DE DR1 - Roentgen-Katalog via HEASARC TAP (erass1main).

    Deckt nur die westliche galaktische Hemisphaere ab (DR1 der
    deutschen Konsortialhaelfte). Auf dem Rest des Himmels liefert
    die Abfrage korrekt 0 Treffer.
    """
    tap_url = EROSITA_TAP_URL
    tabelle = "erass1main"
    ra_spalte = "ra"
    dec_spalte = "dec"


# NVSS: NRAO VLA Sky Survey — 1,4 GHz (20 cm), DEC > -40°.
# Deckt das gesamte PS1-Footprint ab (DEC > -30°). ~2 Mio. Quellen.
# Via HEASARC TAP verifiziert erreichbar (Live-Test: 42 Quellen in
# 0,5°-Kegel bei DEC +45°, 3,5 s). Ersatz fuer VLASS (cirada.ca
# nicht erreichbar). Gleiches Frequenzband wie VLASS (1,4 GHz).
NVSS_TAP_URL = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap"


class NvssKatalog(TapBonusKatalog):
    """NVSS (NRAO VLA Sky Survey) - Radio-Katalog via HEASARC TAP.

    1,4 GHz (20 cm), Himmelsabdeckung DEC > -40° — deckt das gesamte
    PS1-Footprint ab. ~2 Mio. Quellen. Positionsgenauigkeit ~1-2".
    Fluss-Spalte: flux_20_cm (mJy).

    Ergaenzt/ersetzt VLASS (cirada.ca aus dem Zielnetz nicht
    erreichbar). Gleicher TAP-Dienst wie eROSITA (HEASARC).
    """
    tap_url = NVSS_TAP_URL
    tabelle = "nvss"
    ra_spalte = "ra"
    dec_spalte = "dec"
