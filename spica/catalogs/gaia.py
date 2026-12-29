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

import logging
import time
import warnings

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astropy.time import Time
from astroquery.gaia import Gaia
import pyvo
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import SpicaConfig
from .common import spalte_als_floats, skycoord_aus_spalten

KLASSIFIKATIONS_SPALTEN = {
    "stern": "classprob_dsc_combmod_star",
    "galaxie": "classprob_dsc_combmod_galaxy",
    "quasar": "classprob_dsc_combmod_quasar",
}


log = logging.getLogger("spica")

# Nur die Spalten, die der Crawler wirklich braucht (statt der vollen
# Zeile mit ~100 Spalten, die astroquery standardmaessig uebertrigt)
TAP_SPALTEN = ("ra", "dec", "pmra", "pmdec", "ref_epoch",
               "phot_g_mean_mag",
               "classprob_dsc_combmod_star",
               "classprob_dsc_combmod_galaxy",
               "classprob_dsc_combmod_quasar")

TAP_KEGELSUCHE_QUERY = """
SELECT {spalten}
FROM gaiadr3.gaia_source
WHERE CONTAINS(POINT('ICRS', ra, dec),
               CIRCLE('ICRS', {ra:.8f}, {dec:.8f}, {radius:.8f})) = 1
"""

# Serverseitiges Zeilenlimit fuer anonyme TAP-Anfragen (Live-Test 12/2026)
TAP_ANONYM_ZEILENLIMIT = 50000


class GaiaKatalog:
    host = "gea.esac.esa.int"  # fuer pro-Host-Rate-Limiting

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

    def abfrage_tap(self, coord: SkyCoord, radius) -> tuple[Table | None, bool, bool]:
        """Spaltenreduzierte Kegelsuche ueber das Gaia-TAP (async).

        Uebertrigt nur die benoetigten Spalten statt der vollen Zeile und
        ist auch in sternreichen Feldern schnell (Live-Test: dichtestes
        Feld in ~7 s). Anonyme Anfragen werden serverseitig bei 50.000
        Zeilen gekuerzt - dann abgeschnitten=True und die Kachel wird
        wie beim ROW_LIMIT uebersprungen.

        Liefert (tabelle, ok, abgeschnitten)."""
        cfg = self.config
        radius_deg = u.Quantity(radius).to_value(u.deg)
        query = TAP_KEGELSUCHE_QUERY.format(
            spalten=", ".join(TAP_SPALTEN),
            ra=coord.ra.deg, dec=coord.dec.deg, radius=radius_deg)
        try:
            tap = pyvo.dal.TAPService(cfg.gaia_tap_url)
            job = tap.submit_job(query).run()
            deadline = time.monotonic() + cfg.http_timeout_sekunden
            while time.monotonic() < deadline:
                phase = str(job.phase).upper()
                if phase == "COMPLETED":
                    break
                if phase in ("ERROR", "ABORTED"):
                    raise RuntimeError(f"Gaia-TAP-Job: {phase}")
                time.sleep(2.0)
            else:
                raise TimeoutError("Gaia-TAP-Kegelsuche: Zeitlimit ueberschritten")

            with warnings.catch_warnings(record=True) as meldungen:
                warnings.simplefilter("always")
                tabelle = job.fetch_result().to_table()
            gekuerzt = any(
                "truncat" in str(w.message).lower()
                or "overflow" in str(w.message).lower()
                for w in meldungen)
            abgeschnitten = (gekuerzt or (tabelle is not None
                                          and len(tabelle) >= TAP_ANONYM_ZEILENLIMIT))
            if tabelle is None or len(tabelle) == 0:
                return None, True, False
            return tabelle, True, abgeschnitten
        except Exception as e:
            log.warning("Gaia-TAP-Kegelsuche fehlgeschlagen: %s", str(e)[:120])
            return None, False, False

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")

    @staticmethod
    def skycoord_propagiert(tabelle: Table, ziel_epoche: float) -> SkyCoord:
        """Gaia-Positionen mit Eigenbewegung auf `ziel_epoche` (Jahr) propagieren.

        Gaia DR3 Positionen beziehen sich auf ref_epoch (2016.0); PS1-Mittel-
        positionen auf ~2012-2014. Schnell wandernde Sterne (nahe Rote Zwerge)
        stehen sonst mehrere Bogensekunden neben ihrer PS1-Position und
        erzeugen Scheinkandidaten ("Katalogluecke"). Zeilen ohne gueltige
        Eigenbewegung behalten ihre Originalposition.
        """
        basis = GaiaKatalog.skycoord(tabelle)
        if "pmra" not in tabelle.colnames or "pmdec" not in tabelle.colnames:
            return basis

        pmra = spalte_als_floats(tabelle["pmra"])
        pmdec = spalte_als_floats(tabelle["pmdec"])
        gueltig = np.isfinite(pmra) & np.isfinite(pmdec)
        if not gueltig.any():
            return basis

        if "ref_epoch" in tabelle.colnames:
            ref = spalte_als_floats(tabelle["ref_epoch"])
            ref = np.where(np.isfinite(ref), ref, 2016.0)
        else:
            ref = np.full(len(tabelle), 2016.0)

        with warnings.catch_warnings():
            # ohne Distanzangabe rechnet erfa mit Parallaxe 0 (lineare
            # Winkelpropagation) - genau das, was wir brauchen
            warnings.simplefilter("ignore")
            c = SkyCoord(
                ra=basis.ra, dec=basis.dec,
                pm_ra_cosdec=pmra * u.mas / u.yr,
                pm_dec=pmdec * u.mas / u.yr,
                frame="icrs",
                obstime=Time(ref, format="jyear"),
            )
            prop = c.apply_space_motion(
                new_obstime=Time(ziel_epoche, format="jyear"))

        ra = np.asarray(prop.ra.deg, dtype=float)
        dec = np.asarray(prop.dec.deg, dtype=float)
        # Zeilen ohne gueltige PM (NaN-Ergebnis) auf Originalposition zuruecksetzen
        ra[~gueltig] = basis.ra.deg[~gueltig]
        dec[~gueltig] = basis.dec.deg[~gueltig]
        return SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")

    def skycoord_fuer_abgleich(self, tabelle: Table, config: SpicaConfig) -> SkyCoord:
        """Gaia-Koordinaten fuer den Abgleich: optional auf die PS1-Epoche
        propagiert (Eigenbewegungs-Korrektur), sonst Original-epoche."""
        if config.eigenbewegung_korrektur:
            return GaiaKatalog.skycoord_propagiert(tabelle, config.ps1_referenz_epoche)
        return GaiaKatalog.skycoord(tabelle)

    @staticmethod
    def g_mag(tabelle: Table) -> np.ndarray:
        """Gaia-G-Helligkeiten als float-Array (NaN wenn Spalte fehlt)."""
        for spalte in ("phot_g_mean_mag", "Gmag"):
            if spalte in tabelle.colnames:
                return spalte_als_floats(tabelle[spalte])
        return np.full(len(tabelle), np.nan)

    @staticmethod
    def klassifikation(tabelle: Table, klasse: str) -> np.ndarray:
        """Wahrscheinlichkeits-Array fuer eine DSC-Klasse ('stern', 'galaxie',
        'quasar'); NaN wenn die Spalte fehlt."""
        spalte = KLASSIFIKATIONS_SPALTEN[klasse]
        if spalte not in tabelle.colnames:
            return np.full(len(tabelle), np.nan)
        return spalte_als_floats(tabelle[spalte])
